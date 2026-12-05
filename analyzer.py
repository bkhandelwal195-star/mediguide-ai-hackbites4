import io
import os
import re
from difflib import SequenceMatcher
from PIL import Image
from pypdf import PdfReader
from reference_labs import compare_labs_against_dataset
from privacy import redact_pii

EVERYDAY_NOTES = {
    "Hemoglobin": {
        "low": "Your blood strength is lower than usual—that is often why people feel tired, weak, or easily drained.",
        "high": "Your blood count is higher than usual—a doctor should check what is raising it.",
        "normal": "Your blood strength looks in a normal range.",
    },
    "Vitamin B12": {
        "low": "Your Vitamin B12 is low—this can cause low energy, tiredness, or a tingling/weak feeling.",
        "high": "Your Vitamin B12 is above the usual range.",
        "normal": "Your Vitamin B12 looks in a normal range.",
    },
    "Vitamin D": {
        "low": "Your Vitamin D is low—you may notice tiredness, body aches, or lower stamina.",
        "high": "Your Vitamin D is above the usual range.",
        "normal": "Your Vitamin D looks in a normal range.",
    },
    "Uric Acid": {
        "low": "Your Uric Acid is below the usual range.",
        "high": "Your Uric Acid is high—doctors often watch this when there is joint pain, stiffness, or swelling.",
        "normal": "Your Uric Acid looks in a normal range.",
    },
    "Fasting Blood Glucose": {
        "low": "Your fasting blood sugar is low—watch for shakiness, sweating, or dizziness.",
        "high": "Your fasting blood sugar is higher than usual—cutting sweets/sugary drinks and checking with your doctor helps.",
        "normal": "Your fasting blood sugar looks in a normal range.",
    },
    "HbA1c": {
        "low": "Your 3-month average sugar level is on the low side.",
        "high": "Your 3-month average blood sugar is higher than usual.",
        "normal": "Your 3-month average blood sugar looks well in range.",
    },
    "TSH": {
        "low": "Your thyroid signal (TSH) is lower than usual.",
        "high": "Your thyroid signal (TSH) is high—this can slow down body energy and cause tiredness or weight changes.",
        "normal": "Your thyroid signal (TSH) looks in a normal range.",
    },
}

RELATED_AREAS = {
    "Hemoglobin": {
        "low": "Often seen with iron/B12 deficiency or anemia patterns—commonly linked with tiredness, weakness, or low stamina.",
        "high": "Can relate to dehydration, high altitude, or elevated red-cell counts—worth checking with a doctor.",
    },
    "Vitamin B12": {
        "low": "Often linked with B12 deficiency patterns—can relate to fatigue, nerve tingling, or memory/energy dips.",
        "high": "Usually reflects recent supplementation or diet—confirm with your doctor.",
    },
    "Vitamin D": {
        "low": "Commonly linked with low sunlight exposure or Vitamin D insufficiency—often checked with bone/muscle aches or fatigue.",
        "high": "Can happen from high-dose supplements—review dosage with a doctor.",
    },
    "Fasting Blood Glucose": {
        "low": "Can relate to skipped meals, excess medication, or low blood sugar episodes—watch for dizziness or shakiness.",
        "high": "Often checked in prediabetes or diabetes screening—needs clinical correlation and diet/lifestyle review.",
    },
    "HbA1c": {
        "low": "May reflect low average glucose or lab/red-cell factors—discuss with your doctor.",
        "high": "Points toward elevated average blood sugar over ~2–3 months (prediabetes/diabetes range)—confirm with a doctor.",
    },
    "TSH": {
        "low": "Can be associated with an overactive thyroid (hyperthyroidism) pattern or thyroid medication adjustment.",
        "high": "Often associated with an underactive thyroid (hypothyroidism) pattern—commonly checked with tiredness or weight changes.",
    },
    "Uric Acid": {
        "low": "Usually less common; occasionally seen with certain diets or medications.",
        "high": "Often checked alongside gout/joint discomfort, kidney clearance, or high-purine diet patterns.",
    },
}

TYPO_FIXES = {
    "hemoglobn": "hemoglobin",
    "haemoglobin": "hemoglobin",
    "hb": "hemoglobin",
    "suger": "sugar",
    "glukose": "glucose",
    "thryoid": "thyroid",
    "thyriod": "thyroid",
    "uricacid": "uric acid",
    "vitd": "vitamin d",
    "vitb12": "vitamin b12",
    "medicin": "medicine",
    "medicne": "medicine",
    "folow": "follow",
    "stoop": "stop",
}


def everyday_explanation(marker: str, status: str) -> str:
    note = EVERYDAY_NOTES.get(marker)
    if note:
        if "Below" in status:
            return note["low"]
        if "Above" in status:
            return note["high"]
        return note["normal"]
    if "Below" in status:
        return f"Your {marker} is lower than usual—ask your doctor what this means day to day."
    if "Above" in status:
        return f"Your {marker} is higher than usual—ask your doctor how to manage it safely."
    return f"Your {marker} is within the usual range."


def _get_gemini_client():
    """Automatically initializes Gemini client in the background when GEMINI_API_KEY is available."""
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        from google import genai
        return genai.Client(api_key=api_key)
    except Exception:
        return None


def _sanitize_multi_page_text(raw_text: str) -> tuple[str, list[str]]:
    """Masks personal identifiers and removes explicit personal-identifier lines before external AI calls."""
    try:
        redacted, masked_items = redact_pii(raw_text or "")
    except Exception:
        redacted, masked_items = (raw_text or ""), []

    safe_lines = []
    for line in redacted.splitlines():
        if re.match(r"(?i)^\s*(patient\s*name|name|mr\.|mrs\.|ms\.|dr\.|phone|mobile|email|aadhaar|address|dob)\s*[:\-]", line.strip()):
            safe_lines.append("[Personal identifier line modified/removed for privacy]")
        else:
            safe_lines.append(line)
    return "\n".join(safe_lines).strip(), masked_items


def extract_text_from_upload(uploaded_file) -> str:
    """Supports 10-20+ page PDFs, .txt files, and images safely with automatic background Gemini OCR if keyed."""
    if uploaded_file is None:
        return ""
    try:
        name = (uploaded_file.name or "").lower()
        if name.endswith(".txt"):
            return uploaded_file.read().decode("utf-8", errors="ignore")
        if name.endswith(".pdf"):
            pdf_bytes = uploaded_file.read()
            reader = PdfReader(io.BytesIO(pdf_bytes))
            page_chunks = []
            max_pages = min(len(reader.pages), 30)
            for idx in range(max_pages):
                p_txt = (reader.pages[idx].extract_text() or "").strip()
                if p_txt:
                    page_chunks.append(f"--- Page {idx + 1} ---\n{p_txt}")
            combined = "\n\n".join(page_chunks).strip()
            if not combined:
                return "[Scanned PDF detected — paste text or upload clear images if GEMINI_API_KEY is configured.]"
            if len(reader.pages) > max_pages:
                combined += f"\n\n[Extracted first {max_pages} of {len(reader.pages)} pages.]"
            return combined
        if name.endswith((".png", ".jpg", ".jpeg", ".webp")):
            client = _get_gemini_client()
            if not client:
                return "[Photo uploaded — add GEMINI_API_KEY for automatic photo OCR, or type/paste details below.]"
            img = Image.open(io.BytesIO(uploaded_file.read()))
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[
                    "Extract visible lab values, symptoms, or study/care points faithfully. Omit names, phone numbers, emails, and addresses.",
                    img,
                ],
            )
            return (resp.text or "").strip() or "[Could not read text from image.]"
    except Exception:
        return "[Could not parse uploaded file cleanly — please paste text below.]"
    return ""


def _unique(items: list[str]) -> list[str]:
    seen = set()
    out = []
    for item in items:
        key = item.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out


def extract_time_cues(text: str) -> list[str]:
    return _unique(re.findall(r"(?i)\b(?:in\s+)?\d+\s*(?:to\s*\d+\s*)?(?:day|days|week|weeks|month|months)\b", text or ""))


def extract_action_items(text: str) -> list[str]:
    actions = []
    keywords = ("take", "start", "continue", "recheck", "repeat", "review", "follow", "eat", "walk", "avoid", "do not stop")
    for part in re.split(r"[.\n]+", text or ""):
        clean = re.sub(r"(?i)^plan\s*:\s*", "", part.strip())
        if 8 < len(clean) <= 220 and any(k in clean.lower() for k in keywords):
            actions.append(clean)
    return _unique(actions)[:4]


def _extract_study_highlights(text: str) -> list[str]:
    lines = []
    for raw_line in (text or "").splitlines():
        s = re.sub(r"^---\s*Page\s*\d+\s*---$", "", raw_line).strip()
        if len(s) >= 25 and not s.startswith("["):
            lines.append(s)
    return _unique(lines)[:5]


def _related_health_patterns(lab_rows: list[dict]) -> list[str]:
    hints = []
    for r in lab_rows:
        marker = r.get("Marker", "")
        status = r.get("Status", "")
        info = RELATED_AREAS.get(marker, {})
        if "Below" in status and info.get("low"):
            hints.append(f"- **{marker} (Low):** {info['low']}")
        elif "Above" in status and info.get("high"):
            hints.append(f"- **{marker} (High):** {info['high']}")
    return hints


def _normalize_typos(text: str) -> str:
    tokens = re.findall(r"[a-zA-Z0-9]+", (text or "").lower())
    vocab = [
        "hemoglobin", "glucose", "sugar", "thyroid", "uric", "acid",
        "vitamin", "cholesterol", "creatinine", "platelets", "medicine",
        "tablet", "follow", "stop", "early", "tired", "weak", "disease",
    ]
    out = []
    for tok in tokens:
        if tok in TYPO_FIXES:
            out.append(TYPO_FIXES[tok])
            continue
        if len(tok) >= 4 and tok not in vocab:
            best_w, best_r = None, 0.0
            for cand in vocab:
                ratio = SequenceMatcher(None, tok, cand).ratio()
                if ratio > best_r:
                    best_r, best_w = ratio, cand
            if best_w and best_r >= 0.76:
                out.append(best_w)
                continue
        out.append(tok)
    return " ".join(out)


def _call_gemini_background(prompt: str) -> str | None:
    """Runs Gemini automatically in the background whenever GEMINI_API_KEY is set."""
    client = _get_gemini_client()
    if not client:
        return None
    try:
        resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        return (resp.text or "").strip()
    except Exception:
        return None


def analyze_medical_note(raw_text: str, language: str = "English") -> dict:
    clean_text = (raw_text or "").strip()
    if not clean_text:
        raise ValueError("No report or document text provided.")

    try:
        lab_rows = compare_labs_against_dataset(clean_text)
    except Exception:
        lab_rows = []

    time_cues = extract_time_cues(clean_text)
    actions = extract_action_items(clean_text)
    sanitized_text, masked_items = _sanitize_multi_page_text(clean_text)
    pattern_hints = _related_health_patterns(lab_rows)
    study_highlights = _extract_study_highlights(sanitized_text) if not lab_rows else []
    doc_type = "Lab / Clinical Report" if lab_rows else "Study / General Document"

    enriched_rows = []
    for r in lab_rows:
        item = dict(r)
        item["Everyday Meaning"] = everyday_explanation(r["Marker"], r["Status"])
        enriched_rows.append(item)

    everyday_lines = [f"- **{r['Marker']}**: {r['Everyday Meaning']}" for r in enriched_rows]
    doctor_lines = [
        f"- **{r['Marker']}**: {r['Your Value']} (*{r['Status']}*, Normal: {r['Reference Range']}) — {r['Kannada Meaning'] if language == 'Kannada' else r['Plain Meaning']}"
        for r in enriched_rows
    ]
    action_lines = [f"- {a}" for a in actions] if actions else ["- Follow your doctor's instructions until your review date."]

    if enriched_rows:
        area_block = ("\n\n**Related Health Areas to Discuss (Educational):**\n" + "\n".join(pattern_hints)) if pattern_hints else ""
        if language == "Kannada":
            fallback = (
                "**ಸರಳ ಮಾತುಗಳಲ್ಲಿ (Everyday Meaning)**\n"
                + "\n".join(everyday_lines)
                + "\n\n**ವೈದ್ಯರ ವಿವರ ಮತ್ತು ಸೂಚನೆ (Doctor / Clinical Note)**\n"
                + "\n".join(doctor_lines)
                + "\n"
                + "\n".join(action_lines)
                + area_block
                + ("\n\n**ಮರುಪರಿಶೀಲನೆ ಸಮಯ:** " + ", ".join(time_cues) if time_cues else "")
                + "\n\n*ಸೂಚನೆ: ಇದು ಮಾಹಿತಿಗಾಗಿ ಮಾತ್ರ; ವೈದ್ಯಕೀಯ ರೋಗನಿರ್ಣಯವಲ್ಲ.*"
            )
        else:
            fallback = (
                "**In Everyday Words**\n"
                + "\n".join(everyday_lines)
                + "\n\n**Doctor & Clinical Details**\n"
                + "\n".join(doctor_lines)
                + "\n"
                + "\n".join(action_lines)
                + area_block
                + ("\n\n**Follow-Up Timing:** " + ", ".join(time_cues) if time_cues else "")
                + "\n\n*Note: Educational comprehension aid only—not a medical diagnosis.*"
            )
    else:
        study_block = ("\n".join(f"- {h}" for h in study_highlights) if study_highlights else "- General document/study text detected without numeric lab values.")
        if language == "Kannada":
            fallback = (
                "**ಅಧ್ಯಯನ / ಸಾಮಾನ್ಯ ದಾಖಲೆ ಸಾರಾಂಶ (Study / General Note)**\n"
                + study_block
                + "\n\n*ಸೂಚನೆ: ಇದು ಲ್ಯಾಬ್ ವರದಿಯಲ್ಲದ ಸಾಮಾನ್ಯ/ಅಧ್ಯಯನ ಪಠ್ಯವಾಗಿದೆ. ವೈದ್ಯಕೀಯ ಸಲಹೆಗೆ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.*"
            )
        else:
            fallback = (
                "**Study / Non-Report Document Summary**\n"
                + study_block
                + "\n\n*Note: Summarized as a general/study document rather than a medical diagnosis.*"
            )

    bounded_excerpt = sanitized_text[:6000]
    prompt = (
        f"You are MediGuide AI. Reply in {language} using short, clear bullet points.\n"
        f"Document Type: {doc_type}. If lab markers are present, explain them simply, mention possible related health areas "
        "(without diagnosing), and note follow-up timing. If it is a study/general document, summarize key points clearly.\n\n"
        f"Sanitized Document:\n{bounded_excerpt}\n\nLab Comparison:\n{enriched_rows}\n\nTime Cues: {time_cues}"
    )
    ai_text = _call_gemini_background(prompt)

    return {
        "lab_rows": enriched_rows,
        "time_cues": time_cues,
        "actions": actions,
        "redacted_text": sanitized_text,
        "masked_items": masked_items,
        "doc_type": doc_type,
        "pattern_hints": pattern_hints,
        "summary": ai_text if ai_text else fallback,
        "mode": "Gemini 2.5 Flash (Background Sanitized)" if ai_text else "Local Deterministic + 20-Marker Dataset",
    }


def answer_patient_question(question: str, raw_text: str, lab_rows: list[dict], language: str = "English") -> str:
    clean_q = (question or "").strip()
    if not clean_q:
        return "Please enter a question about your uploaded document or report."

    sanitized_text, _ = _sanitize_multi_page_text(raw_text or "")
    bounded_excerpt = sanitized_text[:5000]
    prompt = (
        f"Answer this user question in {language} in 3-4 short bullets, tolerating minor typos.\n"
        "Use simple everyday language first, then give exact report values/timing or related health areas (educational, not a diagnosis). "
        "If it is a study/general document, answer from that text.\n\n"
        f"Sanitized Document:\n{bounded_excerpt}\n\nLab Comparison:\n{lab_rows}\n\nQuestion: {clean_q}"
    )
    ai_reply = _call_gemini_background(prompt)
    if ai_reply:
        return ai_reply

    norm_q = _normalize_typos(clean_q)
    matched = [
        r for r in (lab_rows or [])
        if any(tok and tok in norm_q for tok in _normalize_typos(r.get("Marker", "")).split() if len(tok) >= 3)
    ]

    bullets = []
    if matched:
        r = matched[0]
        hint = RELATED_AREAS.get(r.get("Marker", ""), {}).get(
            "low" if "Below" in r.get("Status", "") else "high",
            r.get("Everyday Meaning", r.get("Plain Meaning", "")),
        )
        bullets.append(f"- **Simple words:** {r.get('Everyday Meaning', r.get('Plain Meaning', ''))}")
        bullets.append(f"- **Doctor reading:** {r['Marker']} is `{r['Your Value']}` (Normal: `{r['Reference Range']}`, Status: **{r['Status']}**).")
        bullets.append(f"- **Related health area (educational):** {hint}")
    elif any(w in norm_q for w in ("disease", "condition", "possible", "problem", "why", "tired", "weak")):
        hints = _related_health_patterns(lab_rows or [])
        if hints:
            bullets.extend(hints[:3])
        else:
            highlights = _extract_study_highlights(sanitized_text)
            if highlights:
                bullets.extend(f"- {h}" for h in highlights[:3])

    cues = extract_time_cues(raw_text or "")
    actions = extract_action_items(raw_text or "")
    if cues or actions or any(w in norm_q for w in ("when", "follow", "stop", "medicine", "tablet")):
        if actions:
            bullets.append("- **Care plan:** " + "; ".join(actions[:2]))
        if cues:
            bullets.append("- **Follow-up timing:** Around `" + ", ".join(cues) + "` — check with your doctor before stopping early.")

    if not bullets:
        highlights = _extract_study_highlights(sanitized_text)
        if highlights:
            bullets.extend(f"- {h}" for h in highlights[:3])
        else:
            bullets.append("- **Simple answer:** Ask about any test in your report (hemoglobin, sugar, thyroid, uric acid), related health areas, or follow-up timing.")
    bullets.append("*Educational guide only—confirm with your doctor.*")
    return "\n\n".join(bullets)
