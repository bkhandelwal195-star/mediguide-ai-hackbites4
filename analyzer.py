import io
import os
import re
from PIL import Image, ImageOps
from pypdf import PdfReader
from privacy import assess_document_relevance, redact_pii

TYPO_FIXES = {
    "hemoglibin": "hemoglobin",
    "haemoglibin": "hemoglobin",
    "hb": "hemoglobin",
    "suger": "sugar",
    "glukose": "glucose",
    "thyriod": "thyroid",
    "thryoid": "thyroid",
    "medicin": "medicine",
    "medicne": "medicine",
    "tablat": "tablet",
    "folow": "follow",
    "followup": "follow-up",
    "folowup": "follow-up",
    "rechek": "recheck",
    "weaknes": "weakness",
    "fatige": "fatigue",
    "vitmin": "vitamin",
    "kanada": "kannada",
    "undrstand": "understand",
    "explian": "explain",
}

REFERENCE_SPECS = [
    (
        "Fasting Blood Glucose",
        ["fasting glucose", "fasting blood sugar", "fbs", "glucose", "sugar"],
        70.0,
        100.0,
        "mg/dL",
        "Measures blood sugar after fasting; higher numbers need doctor review and meal/activity tracking.",
        "ಉಪವಾಸದ ನಂತರದ ರಕ್ತದ ಸಕ್ಕರೆ ಮಟ್ಟವನ್ನು ತೋರಿಸುತ್ತದೆ; ಹೆಚ್ಚಿದ್ದರೆ ವೈದ್ಯರ ಸಲಹೆ ಮತ್ತು ಆಹಾರ/ನಡಿಗೆ ಗಮನ ಮುಖ್ಯ.",
    ),
    (
        "HbA1c",
        ["hba1c", "a1c", "glycated hemoglobin"],
        4.0,
        5.7,
        "%",
        "Shows average blood sugar over roughly 2–3 months.",
        "ಕಳೆದ 2–3 ತಿಂಗಳ ಸರಾಸರಿ ರಕ್ತದ ಸಕ್ಕರೆ ಮಟ್ಟವನ್ನು ಸೂಚಿಸುತ್ತದೆ.",
    ),
    (
        "TSH (Thyroid)",
        ["tsh", "thyroid", "thyriod"],
        0.4,
        4.0,
        "mIU/L",
        "Helps evaluate thyroid gland activity; out-of-range levels should be reviewed with a doctor.",
        "ಥೈರಾಯ್ಡ್ ಗ್ರಂಥಿಯ ಕಾರ್ಯವನ್ನು ಅರಿಯಲು ಸಹಾಯಕ; ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಗಿಂತ ಹೊರಗಿದ್ದರೆ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.",
    ),
    (
        "Hemoglobin",
        ["hemoglobin", "haemoglobin", "hb", "hemoglibin"],
        12.0,
        17.0,
        "g/dL",
        "Carries oxygen in red blood cells; low levels can relate to tiredness or iron deficiency.",
        "ಕೆಂಪು ರಕ್ತ ಕಣಗಳಲ್ಲಿ ಆಮ್ಲಜನಕ ಸಾಗಿಸುತ್ತದೆ; ಕಡಿಮೆಯಿದ್ದರೆ ಸುಸ್ತು ಅಥವಾ ಕಬ್ಬಿಣದ ಕೊರತೆಯ ಸಾಧ್ಯತೆ ಇರಬಹುದು.",
    ),
    (
        "Vitamin D",
        ["vitamin d", "vit d", "25-oh", "cholecalciferol"],
        20.0,
        100.0,
        "ng/mL",
        "Supports bone health and muscle function.",
        "ಮೂಳೆಗಳ ಆರೋಗ್ಯ ಮತ್ತು ಸ್ನಾಯುಗಳ ಕಾರ್ಯಕ್ಕೆ ಸಹಕಾರಿ.",
    ),
]


def normalize_typos(text: str) -> str:
    if not text:
        return ""
    tokens = re.split(r"(\b\w+\b)", text)
    out = []
    for tok in tokens:
        low = tok.lower()
        if low in TYPO_FIXES:
            rep = TYPO_FIXES[low]
            out.append(rep.capitalize() if tok[:1].isupper() else rep)
        else:
            out.append(tok)
    return "".join(out)


def _get_gemini_client():
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        try:
            import streamlit as st
            api_key = str(st.secrets.get("GEMINI_API_KEY", "")).strip()
        except Exception:
            api_key = ""
    if not api_key:
        return None
    try:
        from google import genai
        return genai.Client(api_key=api_key)
    except Exception:
        return None


def _read_pdf_text(raw_bytes: bytes) -> str:
    try:
        reader = PdfReader(io.BytesIO(raw_bytes))
        pages = []
        for idx, page in enumerate(reader.pages[:20]):
            ptxt = (page.extract_text() or "").strip()
            if ptxt:
                pages.append(f"[Page {idx + 1}] {ptxt}")
        return "\n".join(pages).strip()[:15000]
    except Exception:
        return ""


def _prepare_pil_image(raw_bytes: bytes):
    try:
        img = Image.open(io.BytesIO(raw_bytes))
        img = ImageOps.exif_transpose(img).convert("RGB")
        img.thumbnail((1600, 1600))
        return img
    except Exception:
        return None


def extract_text_from_upload(uploaded_file) -> tuple[str, str]:
    if uploaded_file is None:
        return "", "No file attached."

    name = (uploaded_file.name or "upload").strip()
    low = name.lower()
    try:
        raw_bytes = uploaded_file.getvalue()
    except Exception:
        return "", "Could not read file bytes. Try re-uploading."

    if not raw_bytes:
        return "", "Uploaded file is empty."

    if low.endswith(".txt"):
        txt = raw_bytes.decode("utf-8", errors="ignore").strip()
        return txt, "Extracted text from TXT file." if txt else "TXT file contained no text."

    if low.endswith(".pdf"):
        combined = _read_pdf_text(raw_bytes)
        if combined:
            return combined, "Extracted text from PDF."

        client = _get_gemini_client()
        if client and len(raw_bytes) <= 8 * 1024 * 1024:
            try:
                from google.genai import types
                resp = client.models.generate_content(
                    model="gemini-2.5-flash",
                    contents=[
                        "Extract visible medical report numbers, medicine names, and care instructions accurately without guessing.",
                        types.Part.from_bytes(data=raw_bytes, mime_type="application/pdf"),
                    ],
                )
                ocr_txt = (resp.text or "").strip()
                if ocr_txt:
                    return ocr_txt[:15000], "Extracted text from scanned PDF using Vision OCR."
            except Exception:
                pass
        return "", "Could not extract text from PDF (add GEMINI_API_KEY in Secrets for scanned PDFs or paste text below)."

    if low.endswith((".png", ".jpg", ".jpeg", ".webp", ".heic", ".heif")):
        client = _get_gemini_client()
        if not client:
            return "", "GEMINI_API_KEY not found—type or paste report/medicine details below so values can be read."
        img = _prepare_pil_image(raw_bytes)
        if img is None:
            return "", "Could not decode image format—type or paste report/medicine details below."
        try:
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[
                    "Extract all visible text, lab test names, numbers, units, and medicine names/instructions accurately without guessing.",
                    img,
                ],
            )
            txt = (resp.text or "").strip()
            return txt, "Read text from image." if txt else "No readable text detected in image—type or paste details below."
        except Exception:
            return "", "Image OCR temporarily unavailable—type or paste report/medicine details below."

    return "", "Unsupported file type. Upload .txt, .pdf, .png, .jpg, .jpeg, or .webp."


def extract_lab_rows(text: str) -> list[dict]:
    normalized = normalize_typos(text or "").lower()
    found = []
    seen_markers = set()

    for marker, aliases, low_t, high_t, unit, plain_en, plain_kn in REFERENCE_SPECS:
        if marker in seen_markers:
            continue
        for alias in aliases:
            pattern = rf"\b{re.escape(alias)}\b[^\d\n]{{0,25}}(\d+(?:\.\d+)?)"
            m = re.search(pattern, normalized)
            if m:
                try:
                    val = float(m.group(1))
                except ValueError:
                    continue
                if val < low_t:
                    status = "Below Reference Range"
                    severity = "Moderate" if val < low_t * 0.75 else "Mild"
                elif val > high_t:
                    status = "Above Reference Range"
                    severity = "High" if val > high_t * 1.4 else "Moderate"
                else:
                    status = "Within Reference Range"
                    severity = "Normal"

                found.append({
                    "Marker": marker,
                    "Your Value": f"{val:g} {unit}",
                    "NumericValue": val,
                    "Unit": unit,
                    "Reference Range": f"{low_t:g}–{high_t:g} {unit}",
                    "Status": status,
                    "Severity": severity,
                    "Plain Meaning": plain_en,
                    "Kannada Meaning": plain_kn,
                })
                seen_markers.add(marker)
                break
    return found


def build_triage_and_questions(lab_rows: list[dict], language: str = "English") -> dict:
    high_or_low = [r for r in (lab_rows or []) if r.get("Status") != "Within Reference Range"]
    severe = [r for r in high_or_low if r.get("Severity") == "High"]

    if severe:
        level = "Prompt Doctor Check Recommended"
        banner_en = "One or more markers are well outside typical reference ranges. Please arrange a prompt review with a qualified doctor."
        banner_kn = "ಒಂದು ಅಥವಾ ಹೆಚ್ಚಿನ ಮೌಲ್ಯಗಳು ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಯಿಂದ ಸಾಕಷ್ಟು ಹೊರಗಿವೆ. ದಯವಿಟ್ಟು ಶೀಘ್ರದಲ್ಲೇ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ."
    elif high_or_low:
        level = "Routine Doctor Review Suggested"
        banner_en = "Some values sit outside reference ranges. Note these markers for your upcoming doctor visit and follow care routines steadily."
        banner_kn = "ಕೆಲವು ಮೌಲ್ಯಗಳು ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿಗಿಂತ ಭಿನ್ನವಾಗಿವೆ. ಮುಂದಿನ ವೈದ್ಯರ ಭೇಟಿಯಲ್ಲಿ ಇವುಗಳನ್ನು ಚರ್ಚಿಸಿ ಮತ್ತು ಸೂಚನೆಗಳನ್ನು ಪಾಲಿಸಿ."
    else:
        level = "General Care & Routine Follow-Up"
        banner_en = "No high-priority abnormal values flagged here. Keep steady daily habits and follow scheduled check-ups."
        banner_kn = "ಇಲ್ಲಿ ತಕ್ಷಣದ ಹೆಚ್ಚಿನ ಅಪಾಯದ ಸೂಚನೆ ಕಂಡುಬಂದಿಲ್ಲ. ದೈನಂದಿನ ಅಭ್ಯಾಸಗಳನ್ನು ನಿಯಮಿತವಾಗಿ ಮುಂದುವರಿಸಿ."

    questions = []
    for r in high_or_low[:3]:
        if language == "Kannada":
            questions.append(f"ನನ್ನ {r['Marker']} ಮೌಲ್ಯ ({r['Your Value']}) ಕುರಿತು ಮುಂದಿನ ಹಂತ ಮತ್ತು ಮರುಪರೀಕ್ಷೆ ಯಾವಾಗ ಬೇಕಾಗಬಹುದು?")
        else:
            questions.append(f"For my {r['Marker']} ({r['Your Value']}, {r['Status']}), what lifestyle steps and recheck timeline do you recommend?")

    if not questions:
        questions = [
            "ನನ್ನ ಪ್ರಸ್ತುತ ಔಷಧಿ/ದೈನಂದಿನ ದಿನಚರಿಯನ್ನು ಹೇಗೆ ಮುಂದುವರಿಸಬೇಕು ಮತ್ತು ಮುಂದಿನ ಭೇಟಿ ಯಾವಾಗ?"
            if language == "Kannada"
            else "How should I continue my current routine, and when is my next routine check-up?"
        ]

    return {
        "level": level,
        "banner": banner_kn if language == "Kannada" else banner_en,
        "doctor_questions": questions,
    }


def extract_routine_items(text: str, language: str = "English") -> list[dict]:
    lines = [
        ln.strip(" -•\t")
        for ln in (text or "").splitlines()
        if len(ln.strip()) > 5 and not ln.strip().lower().startswith("uploaded image/file:")
    ]
    cues = [
        ln for ln in lines
        if re.search(r"(?i)\b(take|tablet|tab|capsule|syrup|morning|evening|night|after food|before food|follow|recheck|walk|water|diet)\b", ln)
    ]
    if not cues:
        cues = [
            "ವೈದ್ಯರ ಸೂಚನೆಯಂತೆ ಔಷಧಿ/ದಿನಚರಿಯನ್ನು ಪಾಲಿಸಿ" if language == "Kannada" else "Follow prescribed timing and daily routine as advised",
            "ಮುಂದಿನ ವೈದ್ಯರ ಮರುಪರಿಶೀಲನಾ ದಿನಾಂಕವನ್ನು ಗಮನಿಸಿ" if language == "Kannada" else "Note your follow-up review date and questions",
        ]
    return [{"task": c[:140], "done": False} for c in cues[:5]]


def translate_text_for_display(text: str, target_language: str, use_ai: bool = True) -> str:
    if not text or not use_ai:
        return text
    has_kannada = bool(re.search(r"[\u0c80-\u0cff]", text))
    if target_language == "Kannada" and has_kannada:
        return text
    if target_language == "English" and not has_kannada:
        return text

    client = _get_gemini_client()
    if not client:
        return text
    try:
        resp = client.models.generate_content(
            model="gemini-2.5-flash",
            contents=(
                f"Translate or rewrite the following health summary/checklist clearly into {target_language}. "
                "Keep all numbers, units, and markdown formatting intact. Never diagnose or prescribe.\n\n"
                f"{text[:3000]}"
            ),
        )
        out = (resp.text or "").strip()
        return out if out else text
    except Exception:
        return text


def analyze_health_input(raw_text: str, language: str = "English", use_ai: bool = True) -> dict:
    cleaned_typos = normalize_typos((raw_text or "").strip())
    lab_rows = extract_lab_rows(cleaned_typos)
    redacted_text, masked_count = redact_pii(cleaned_typos)
    relevance = assess_document_relevance(redacted_text, lab_rows)

    if not relevance["is_medical"]:
        msg = (
            f"### ಗಮನಿಸಿ: ಇದು ವೈದ್ಯಕೀಯ ವರದಿ ಅಥವಾ ಔಷಧಿ ದಾಖಲೆಯಂತಿಲ್ಲ\n"
            f"- {relevance['reason']}\n"
            f"- ತಪ್ಪಾದ ಲ್ಯಾಬ್ ಹೋಲಿಕೆ ಅಥವಾ ವೈದ್ಯಕೀಯ ನಿರ್ಣಯವನ್ನು ತಪ್ಪಿಸಲು ಇದನ್ನು ವೈದ್ಯಕೀಯ ವರದಿಯಾಗಿ ವಿಶ್ಲೇಷಿಸಲಾಗಿಲ್ಲ.\n"
            f"- ದಯವಿಟ್ಟು ಲ್ಯಾಬ್ ವರದಿ, ಪ್ರಿಸ್ಕ್ರಿಪ್ಷನ್ ಅಥವಾ ಔಷಧಿ ಪಟ್ಟಿಯನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ ಅಥವಾ ಬರೆಯಿರಿ."
            if language == "Kannada"
            else f"### Not a Medical Report or Prescription\n"
            f"- {relevance['reason']}\n"
            f"- To prevent false lab matches or misleading health guidance, this was not analyzed as a clinical report.\n"
            f"- Please upload or paste a genuine lab report, prescription, or medicine note."
        )
        return {
            "is_medical": False,
            "doc_category": relevance["category"],
            "redacted_text": redacted_text,
            "masked_count": masked_count,
            "lab_rows": [],
            "triage": {"level": "Non-Medical File", "banner": relevance["reason"], "doctor_questions": []},
            "routine_items": [],
            "summary_text": msg,
        }

    triage = build_triage_and_questions(lab_rows, language=language)
    routine_items = extract_routine_items(redacted_text, language=language)

    lab_bullets = []
    for r in lab_rows[:6]:
        meaning = r["Kannada Meaning"] if language == "Kannada" else r["Plain Meaning"]
        lab_bullets.append(f"- **{r['Marker']}** ({r['Your Value']}, Ref: {r['Reference Range']} — *{r['Status']}*): {meaning}")

    if not lab_bullets:
        lab_bullets.append(
            "- ನಿರ್ದಿಷ್ಟ ಲ್ಯಾಬ್ ಸಂಖ್ಯೆಗಳು ಕಂಡುಬಂದಿಲ್ಲ; ಟಿಪ್ಪಣಿ ಮತ್ತು ಸೂಚನೆಗಳನ್ನು ಆಧರಿಸಿ ವಿವರಿಸಲಾಗಿದೆ."
            if language == "Kannada"
            else "- No numeric lab table rows detected; summarizing care notes and instructions."
        )

    routine_bullets = [f"- {item['task']}" for item in routine_items]
    local_summary = (
        "### ಸರಳ ವಿವರಣೆ (ಕನ್ನಡ)\n" + "\n".join(lab_bullets) + "\n\n### ದೈನಂದಿನ ಪಾಲನೆ\n" + "\n".join(routine_bullets)
        if language == "Kannada"
        else "### Plain-Language Summary\n" + "\n".join(lab_bullets) + "\n\n### Everyday Care & Follow-Up\n" + "\n".join(routine_bullets)
    )

    final_summary = local_summary
    if use_ai:
        client = _get_gemini_client()
        if client:
            lang_rule = (
                "Write the ENTIRE response strictly in Kannada script (ಕನ್ನಡ), except standard lab marker names/units if needed."
                if language == "Kannada"
                else "Write the ENTIRE response strictly in clear, simple English."
            )
            prompt = (
                f"You are MediGuide AI, an educational health-literacy assistant. {lang_rule}\n"
                "Explain the redacted health text and lab findings in simple, calm everyday words. "
                "Never diagnose disease or prescribe medication doses.\n\n"
                f"Redacted Text:\n{redacted_text[:2500]}\n\n"
                f"Lab Rows: {[ {k: v for k, v in x.items() if k not in ('Plain Meaning', 'Kannada Meaning')} for x in lab_rows ]}"
            )
            try:
                resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
                ai_txt = (resp.text or "").strip()
                if ai_txt:
                    final_summary = ai_txt
            except Exception:
                pass

    return {
        "is_medical": True,
        "doc_category": relevance["category"],
        "redacted_text": redacted_text,
        "masked_count": masked_count,
        "lab_rows": lab_rows,
        "triage": triage,
        "routine_items": routine_items,
        "summary_text": final_summary,
    }


def answer_in_thread(
    user_text: str,
    chat_history: list[dict],
    report_context: str,
    lab_rows: list[dict],
    attached_file=None,
    language: str = "English",
    use_ai: bool = True,
) -> tuple[str, str]:
    fixed_q = normalize_typos((user_text or "").strip())
    file_txt = ""
    file_status = ""
    if attached_file is not None:
        file_txt, file_status = extract_text_from_upload(attached_file)
        file_txt, _ = redact_pii(normalize_typos(file_txt))

    combined_q = " ".join(part for part in [fixed_q, file_txt] if part).strip()
    if not combined_q:
        return (
            "ದಯವಿಟ್ಟು ನಿಮ್ಮ ಪ್ರಶ್ನೆ ಬರೆಯಿರಿ ಅಥವಾ ಔಷಧಿ/ವರದಿ ಚಿತ್ರವನ್ನು ಲಗತ್ತಿಸಿ."
            if language == "Kannada"
            else "Please type a question or attach a medicine/report image.",
            file_status,
        )

    q_low = combined_q.lower()
    matched = [
        r for r in (lab_rows or [])
        if any(
            alias in q_low
            for spec in REFERENCE_SPECS
            if spec[0] == r.get("Marker")
            for alias in spec[1]
        )
    ]

    if matched and not file_txt:
        lines = []
        for r in matched[:4]:
            m_desc = r["Kannada Meaning"] if language == "Kannada" else r["Plain Meaning"]
            lines.append(f"- **{r['Marker']}**: **{r['Your Value']}** (Ref: {r['Reference Range']} — *{r['Status']}*). {m_desc}")
        suffix = (
            "\n\nಖಚಿತ ನಿರ್ಧಾರ ಮತ್ತು ಪ್ರಮಾಣಕ್ಕಾಗಿ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ."
            if language == "Kannada"
            else "\n\nPlease confirm exact next steps with your doctor."
        )
        return "\n".join(lines) + suffix, file_status

    if use_ai:
        client = _get_gemini_client()
        if client:
            lang_rule = (
                "Respond strictly in Kannada (ಕನ್ನಡ)."
                if language == "Kannada"
                else "Respond strictly in English."
            )
            history_snippet = "\n".join(
                f"{m.get('role', 'user').upper()}: {m.get('content', '')[:300]}"
                for m in (chat_history or [])[-6:]
            )
            prompt = (
                f"You are MediGuide AI inside a patient's personal health chat thread. {lang_rule}\n"
                "If the user shared a medicine label/photo or asked about a medicine's use or timing, explain its general purpose "
                "and any visible timing cues simply, and advise confirming exact dosing/timing with a doctor or pharmacist. "
                "Never diagnose or prescribe.\n\n"
                f"Active Record Context:\n{(report_context or '')[:1500]}\n\n"
                f"Recent Chat:\n{history_snippet}\n\n"
                f"Current Message:\n{combined_q[:1500]}"
            )
            try:
                resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
                txt = (resp.text or "").strip()
                if txt:
                    return txt, file_status
            except Exception:
                pass

    if file_txt:
        return (
            f"ಚಿತ್ರ/ದಾಖಲೆಯಿಂದ ಓದಲಾದ ಅಂಶ:\n> {file_txt[:400]}\n\nಔಷಧಿ ಬಳಕೆ ಮತ್ತು ಸಮಯವನ್ನು ವೈದ್ಯರು ಅಥವಾ ಔಷಧಾಲಯದವರೊಂದಿಗೆ ದೃಢಪಡಿಸಿಕೊಳ್ಳಿ."
            if language == "Kannada"
            else f"Extracted from attachment:\n> {file_txt[:400]}\n\nPlease verify medicine purpose, meal timing, and dosage with your doctor or pharmacist.",
            file_status,
        )

    return (
        "ಈ ವರದಿ ಅಥವಾ ಔಷಧಿ ವಿವರದ ಆಧಾರದ ಮೇಲೆ ಸರಳ ಮಾಹಿತಿ ನೀಡಬಹುದು; ವೈದ್ಯಕೀಯ ನಿರ್ಧಾರಕ್ಕೆ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ."
        if language == "Kannada"
        else "I can help clarify general terms and care steps from your record—please confirm medical decisions with your doctor.",
        file_status,
    )


def run_self_checks() -> list[str]:
    issues = []
    if normalize_typos("my suger and thyriod") != "my sugar and thyroid":
        issues.append("Typo normalization failed on sugar/thyroid.")
    red, cnt = redact_pii("Patient Name: Ramesh Kumar, Phone: 9876543210, Fasting Glucose 124 mg/dL")
    if cnt < 2 or "9876543210" in red:
        issues.append("PII redaction failed to mask phone/name.")
    non_med = assess_document_relevance("Tax Invoice GSTIN 29ABCDE1234F1Z5 Purchase Order Total Amount Rs 5000")
    if non_med["is_medical"]:
        issues.append("Non-medical invoice was misclassified as medical.")
    med_res = analyze_health_input("Fasting Blood Glucose 124 mg/dL, TSH 5.4 mIU/L, take tablet after food", use_ai=False)
    if not med_res["is_medical"] or len(med_res["lab_rows"]) < 2:
        issues.append("Medical lab extraction/triage failed.")
    return issues
