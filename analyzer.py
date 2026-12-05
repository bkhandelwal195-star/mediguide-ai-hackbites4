import io
import os
import re
from PIL import Image
from pypdf import PdfReader
from reference_labs import compare_labs_against_dataset
from privacy import redact_pii

KANNADA_PHRASE_MAP = {
    "after breakfast": "ಬೆಳಗಿನ ಉಪಹಾರದ ನಂತರ",
    "empty stomach": "ಖಾಲಿ ಹೊಟ್ಟೆಯಲ್ಲಿ",
    "before breakfast": "ಬೆಳಗಿನ ಉಪಹಾರಕ್ಕೆ ಮೊದಲು",
    "daily": "ಪ್ರತಿದಿನ",
    "do not stop early": "ಮಧ್ಯದಲ್ಲಿ ನಿಲ್ಲಿಸಬೇಡಿ",
    "weakness": "ದೌರ್ಬಲ್ಯ",
    "fatigue": "ಆಯಾಸ",
    "follow-up": "ಮರುಪರಿಶೀಲನೆ",
    "recheck": "ಮತ್ತೆ ಪರೀಕ್ಷಿಸಿ",
    "supplements": "ಪೂರಕ ಮಾತ್ರೆಗಳು",
    "walk": "ನಡಿಗೆ",
    "hydrated": "ಸಾಕಷ್ಟು ನೀರು ಕುಡಿಯಿರಿ",
}


def _get_gemini_client():
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        from google import genai
        return genai.Client(api_key=api_key)
    except Exception:
        return None


def extract_text_from_upload(uploaded_file) -> str:
    """Supports .txt, .pdf, and prescription/report images (.png, .jpg, .jpeg, .webp)."""
    if uploaded_file is None:
        return ""
    name = uploaded_file.name.lower()
    if name.endswith(".txt"):
        return uploaded_file.read().decode("utf-8", errors="ignore")
    if name.endswith(".pdf"):
        reader = PdfReader(uploaded_file)
        text = "\n".join(page.extract_text() or "" for page in reader.pages).strip()
        return text if text else "[Scanned PDF detected — upload a clear photo or paste text below.]"
    if name.endswith((".png", ".jpg", ".jpeg", ".webp")):
        client = _get_gemini_client()
        if not client:
            return "[Image uploaded — set GEMINI_API_KEY for automatic prescription photo OCR, or type key lines below.]"
        try:
            img = Image.open(io.BytesIO(uploaded_file.read()))
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[
                    "Transcribe the visible medical text, lab values, and schedule instructions from this image faithfully. Do not invent missing words.",
                    img,
                ],
            )
            return (resp.text or "").strip()
        except Exception:
            return "[Could not read image right now — please type or paste the report text below.]"
    return ""


def _unique_preserve_order(items: list[str]) -> list[str]:
    seen = set()
    out = []
    for item in items:
        key = item.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(item.strip())
    return out


def extract_time_cues(text: str) -> list[str]:
    raw = re.findall(r"(?i)\b(?:in\s+)?\d+\s*(?:to\s*\d+\s*)?(?:day|days|week|weeks|month|months)\b", text)
    return _unique_preserve_order(raw)


def extract_schedule_cues(text: str) -> list[str]:
    cues = []
    patterns = [
        r"(?i)\bafter\s+(?:breakfast|lunch|dinner|food|meals)\b",
        r"(?i)\bbefore\s+(?:breakfast|lunch|dinner|food|meals)\b",
        r"(?i)\bempty\s+stomach\b",
        r"(?i)\b(?:once|twice|thrice)\s+daily\b",
        r"(?i)\bdo\s+not\s+stop\s+early\b",
    ]
    for pat in patterns:
        cues.extend(re.findall(pat, text))
    return _unique_preserve_order(cues)


def extract_action_items(text: str) -> list[str]:
    actions = []
    keywords = ("take", "start", "continue", "recheck", "repeat", "review", "follow", "eat", "walk", "avoid", "do not stop")
    for line in re.split(r"[.\n]+", text):
        clean = re.sub(r"(?i)^plan\s*:\s*", "", line.strip())
        if len(clean) > 8 and any(k in clean.lower() for k in keywords):
            actions.append(clean)
    return _unique_preserve_order(actions)[:6]


def _translate_cues_kannada(text: str) -> list[str]:
    lower = text.lower()
    matched = []
    for en, kn in KANNADA_PHRASE_MAP.items():
        if en in lower:
            matched.append(f"**{en}** → {kn}")
    return matched


def _call_gemini_text(prompt: str) -> str | None:
    client = _get_gemini_client()
    if not client:
        return None
    try:
        resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
        return (resp.text or "").strip()
    except Exception:
        return None


def analyze_medical_note(raw_text: str, language: str = "English") -> dict:
    lab_rows = compare_labs_against_dataset(raw_text)
    time_cues = extract_time_cues(raw_text)
    schedule_cues = extract_schedule_cues(raw_text)
    actions = extract_action_items(raw_text)
    redacted_text, masked_items = redact_pii(raw_text)
    kn_phrases = _translate_cues_kannada(raw_text)

    lab_summary_lines = [
        f"- **{r['Marker']}**: {r['Your Value']} (*{r['Status']}*; normal {r['Reference Range']}) — "
        f"{r['Kannada Meaning'] if language == 'Kannada' else r['Plain Meaning']}"
        for r in lab_rows
    ]
    if not lab_summary_lines:
        lab_summary_lines = [
            "- ಪಟ್ಟಿಯಲ್ಲಿರುವ ನಿರ್ದಿಷ್ಟ ಲ್ಯಾಬ್ ಮೌಲ್ಯಗಳು ಪತ್ತೆಯಾಗಿಲ್ಲ; ಕೆಳಗಿನ ಸೂಚನೆಗಳನ್ನು ಪರಿಶೀಲಿಸಿ."
            if language == "Kannada"
            else "- No numeric lab markers matched the 20-marker dataset; review extracted schedule and instructions below."
        ]

    if language == "Kannada":
        phrase_block = ("\n\n### ಮುಖ್ಯ ಪದಗಳ ಅರ್ಥ (Key Terms)\n" + "\n".join(f"- {p}" for p in kn_phrases)) if kn_phrases else ""
        fallback_summary = (
            "### ಸರಳ ವಿವರಣೆ (Plain Summary)\n"
            + "\n".join(lab_summary_lines)
            + phrase_block
            + "\n\n### ಮುಂದೇನು ಮಾಡಬೇಕು (Key Next Steps)\n"
            + ("\n".join(f"- {a}" for a in actions) if actions else "- ವೈದ್ಯರ ಸೂಚನೆಗಳನ್ನು ನಿಯಮಿತವಾಗಿ ಪಾಲಿಸಿ.")
            + "\n\n*ಸೂಚನೆ: ಇದು ವೈದ್ಯಕೀಯ ರೋಗನಿರ್ಣಯವಲ್ಲ. ಯಾವುದೇ ಬದಲಾವಣೆಗೆ ನಿಮ್ಮ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.*"
        )
    else:
        sched_block = ("\n\n### Routine & Timing Cues\n" + "\n".join(f"- **{s}**" for s in schedule_cues)) if schedule_cues else ""
        fallback_summary = (
            "### Plain-Language Breakdown\n"
            + "\n".join(lab_summary_lines)
            + sched_block
            + "\n\n### Action Steps Before Follow-Up\n"
            + ("\n".join(f"- {a}" for a in actions) if actions else "- Follow the prescribed routine until your review date.")
            + "\n\n*Note: Educational comprehension aid only—not a medical diagnosis.*"
        )

    prompt = (
        f"You are MediGuide AI, a cautious patient-comprehension assistant. Respond in {language} using clean, spaced bullet points.\n"
        "Explain the anonymized medical note simply, explain why completing the doctor's initial plan before the follow-up matters, "
        "and list 3 practical questions to ask the doctor. Do NOT diagnose or prescribe.\n\n"
        f"Anonymized Note:\n{redacted_text}\n\n"
        f"Dataset Comparison:\n{lab_rows}\n\n"
        f"Detected Time Cues: {time_cues} | Schedule Cues: {schedule_cues}"
    )
    ai_text = _call_gemini_text(prompt)

    return {
        "lab_rows": lab_rows,
        "time_cues": time_cues,
        "schedule_cues": schedule_cues,
        "actions": actions,
        "redacted_text": redacted_text,
        "masked_items": masked_items,
        "summary": ai_text if ai_text else fallback_summary,
        "mode": "Gemini AI (PII-Redacted)" if ai_text else "Local Deterministic + Dataset Mode",
    }


def answer_patient_question(question: str, raw_text: str, lab_rows: list[dict], language: str = "English") -> str:
    redacted_text, _ = redact_pii(raw_text)
    prompt = (
        f"You are MediGuide AI answering a patient's follow-up question in {language}.\n"
        "Format your reply with clean short bullet points and clear headings (max 3 short sections) so it is easy to scan—never write a dense wall of text.\n"
        "Answer ONLY using the provided anonymized report, lab comparison, and general health-literacy education. Never prescribe or diagnose.\n\n"
        f"Anonymized Report:\n{redacted_text}\n\n"
        f"Lab Dataset Comparison:\n{lab_rows}\n\n"
        f"Patient Question: {question}"
    )
    ai_reply = _call_gemini_text(prompt)
    if ai_reply:
        return ai_reply

    q_low = question.lower()
    matched = [r for r in lab_rows if r["Marker"].lower() in q_low]
    cues = extract_time_cues(raw_text)
    sched = extract_schedule_cues(raw_text)
    actions = extract_action_items(raw_text)

    sections = []

    if matched:
        for r in matched:
            meaning = r["Kannada Meaning"] if language == "Kannada" else r["Plain Meaning"]
            sections.append(
                f"#### 1. Your {r['Marker']} Result\n"
                f"- **Measured Value:** `{r['Your Value']}` (Normal range: `{r['Reference Range']}`)\n"
                f"- **Status:** **{r['Status']}**\n"
                f"- **What It Means:** {meaning}"
            )

    if any(w in q_low for w in ("when", "follow", "days", "stop", "tablet", "medicine", "why", "how", "eat", "food", "plan")) or not matched:
        cue_txt = ", ".join(cues) if cues else "your scheduled review date"
        sched_txt = ", ".join(sched) if sched else "as written in your care plan"
        action_bullets = "\n".join(f"- {a}" for a in actions[:3]) if actions else "- Follow your doctor's prescribed routine daily."
        step_num = "2" if matched else "1"
        sections.append(
            f"#### {step_num}. Care Plan & Why Finishing the Course Matters\n"
            f"{action_bullets}\n"
            f"- **Timing & Schedule:** `{sched_txt}` | **Review Window:** `{cue_txt}`\n"
            f"- **Why Not Stop Early:** Starter supplements and medicines build levels gradually over the full review window so your doctor can measure real progress at your next test."
        )

    sections.append(
        "> **Safety Reminder:** Confirm any dose changes or new symptoms directly with your doctor before stopping early."
    )
    return "\n\n".join(sections)
