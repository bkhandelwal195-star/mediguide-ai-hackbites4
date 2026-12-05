import io
import os
import re
from PIL import Image
from pypdf import PdfReader
from reference_labs import compare_labs_against_dataset
from privacy import redact_pii

KANNADA_PHRASE_MAP = {
    "after breakfast": "ಬೆಳಗಿನ ಉಪಹಾರದ ನಂತರ",
    "after lunch": "ಮಧ್ಯಾಹ್ನದ ಊಟದ ನಂತರ",
    "after dinner": "ರಾತ್ರಿಯ ಊಟದ ನಂತರ",
    "after meals": "ಊಟದ ನಂತರ",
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

STUDY_SIGNALS = (
    "study report",
    "study note",
    "study material",
    "chapter",
    "syllabus",
    "lecture",
    "textbook",
    "definition",
    "mechanism",
    "glucose uptake",
    "physiology",
    "biochemistry",
    "exam",
    "question bank",
    "concept",
)

CLINICAL_REPORT_SIGNALS = (
    "patient name",
    "lab results",
    "laboratory investigation",
    "observed value",
    "reference range",
    "chief complaint",
    "prescription",
    "follow-up",
    "recheck",
)


def _get_gemini_client():
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        from google import genai
        return genai.Client(api_key=api_key)
    except Exception:
        return None


def classify_document_type(text: str, lab_rows: list[dict] | None = None) -> str:
    lower = (text or "").lower()
    has_labs = bool(lab_rows)
    has_clinical = any(sig in lower for sig in CLINICAL_REPORT_SIGNALS)
    study_hits = sum(1 for sig in STUDY_SIGNALS if sig in lower)

    if not has_labs and not has_clinical and study_hits >= 1:
        return "study_material"
    if not has_labs and study_hits >= 2:
        return "study_material"
    return "report_or_note"


def extract_text_from_upload(uploaded_file) -> str:
    if uploaded_file is None:
        return ""
    name = (uploaded_file.name or "").lower()
    try:
        raw_bytes = uploaded_file.getvalue()
    except Exception:
        return "[Could not read uploaded file bytes — please re-upload or paste text.]"

    if not raw_bytes:
        return "[Uploaded file is empty.]"

    if name.endswith(".txt"):
        return raw_bytes.decode("utf-8", errors="ignore").strip()

    if name.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(raw_bytes))
            pages_text = [
                (page.extract_text() or "").strip()
                for page in reader.pages[:30]
            ]
            text = "\n".join(t for t in pages_text if t).strip()
            if text:
                return text
            return "[Scanned PDF detected — no selectable text layer found. Paste text or upload a clear image.]"
        except Exception:
            return "[Could not read this PDF file — check the file or paste text below.]"

    if name.endswith((".png", ".jpg", ".jpeg", ".webp")):
        client = _get_gemini_client()
        if not client:
            return "[Image uploaded — GEMINI_API_KEY is not configured for image OCR. Paste or type text below.]"
        try:
            img = Image.open(io.BytesIO(raw_bytes))
            img.load()
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[
                    "Transcribe visible medical or document text accurately without guessing missing words.",
                    img,
                ],
            )
            extracted = (resp.text or "").strip()
            return extracted if extracted else "[No readable text found in image — paste details below if needed.]"
        except Exception:
            return "[Could not extract text from image right now — paste text below instead.]"

    return "[Unsupported file format — upload .txt, .pdf, .png, .jpg, .jpeg, or .webp.]"


def extract_time_cues(text: str) -> list[str]:
    return re.findall(
        r"(?i)\b(?:in\s+)?\d+\s*(?:to\s*\d+\s*)?(?:day|days|week|weeks|month|months)\b",
        text or "",
    )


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
        for m in re.findall(pat, text or ""):
            if m not in cues:
                cues.append(m)
    return cues


def extract_action_items(text: str) -> list[str]:
    actions = []
    word_patterns = (
        r"\btake\b",
        r"\bstart\b",
        r"\bcontinue\b",
        r"\brecheck\b",
        r"\brepeat\b",
        r"\breview\b",
        r"\bfollow\b",
        r"\beat\b",
        r"\bwalk\b",
        r"\bavoid\b",
        r"\bdo not stop\b",
    )
    combined = re.compile("(?i)(?:" + "|".join(word_patterns) + ")")
    for line in re.split(r"[.\n]+", text or ""):
        clean = line.strip()
        if len(clean) > 8 and combined.search(clean):
            actions.append(clean)
    return actions[:6]


def _translate_cues_kannada(text: str) -> list[str]:
    lower = (text or "").lower()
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
        out = (resp.text or "").strip()
        return out if out else None
    except Exception:
        return None


def analyze_medical_note(raw_text: str, language: str = "English", use_ai: bool = True) -> dict:
    clean_input = (raw_text or "").strip()
    lab_rows = compare_labs_against_dataset(clean_input)
    doc_type = classify_document_type(clean_input, lab_rows)
    is_study = doc_type == "study_material"

    time_cues = [] if is_study else extract_time_cues(clean_input)
    schedule_cues = [] if is_study else extract_schedule_cues(clean_input)
    actions = [] if is_study else extract_action_items(clean_input)
    redacted_text, masked_items = redact_pii(clean_input)
    kn_phrases = [] if is_study else _translate_cues_kannada(clean_input)

    if is_study:
        if language == "Kannada":
            fallback_summary = (
                "### ಅಧ್ಯಯನ / ಸಾಮಾನ್ಯ ದಾಖಲೆ ಗಮನಿಸಲಾಗಿದೆ\n"
                "- ನೀವು ಅಪ್‌ಲೋಡ್ ಮಾಡಿರುವುದು ವೈಯಕ್ತಿಕ ಲ್ಯಾಬ್ ವರದಿ ಅಥವಾ ವೈದ್ಯರ ಚೀಟಿಯ ಬದಲಾಗಿ **ಅಧ್ಯಯನ ಅಥವಾ ಸಾಮಾನ್ಯ ಮಾಹಿತಿ ದಾಖಲೆ**ಯಾಗಿದೆ.\n"
                "- ಇದು ವೈಯಕ್ತಿಕ ವರದಿಯಲ್ಲದ ಕಾರಣ ಲ್ಯಾಬ್ ಮೌಲ್ಯ ಹೋಲಿಕೆ ಮತ್ತು ವೈಯಕ್ತಿಕ ಚಿಕಿತ್ಸೆ/ಅನುಸರಣಾ ಹಂತಗಳನ್ನು ನೀಡಲಾಗುವುದಿಲ್ಲ.\n"
                "- ಈ ವಿಷಯದ ಸಿದ್ಧಾಂತ ಅಥವಾ ಪದಗಳ ಅರ್ಥವನ್ನು ಸರಳವಾಗಿ ತಿಳಿದುಕೊಳ್ಳಲು ಪ್ರಶ್ನೋತ್ತರ ವಿಭಾಗದಲ್ಲಿ ಕೇಳಬಹುದು.\n\n"
                "*ಸೂಚನೆ: ಇದು ಶೈಕ್ಷಣಿಕ ವಿವರಣೆ ಮಾತ್ರ; ವೈದ್ಯಕೀಯ ರೋಗನಿರ್ಣಯ ಅಥವಾ ಸಲಹೆಯಲ್ಲ.*"
            )
        else:
            fallback_summary = (
                "### Study / General Material Detected\n"
                "- You uploaded **study or general reference material** rather than a personal lab report or prescription.\n"
                "- Because this is not a personal report, lab-range comparisons and personal care or follow-up action steps are not provided for it.\n"
                "- You can ask about specific concepts or terms from the text in the Q&A tab for simple explanations.\n\n"
                "*Note: Educational comprehension aid only—not a medical diagnosis or personal medical advice.*"
            )
        prompt = (
            f"You are MediGuide AI, an educational assistant. Respond in {language}.\n"
            "The user uploaded study/educational text rather than a personal lab report.\n"
            "State clearly in plain words that this is study/general material (not a personal lab report), "
            "so personal lab comparisons and personal medical action steps are not given. "
            "Then give a concise, easy-to-follow educational overview of the study concepts mentioned. "
            "Do NOT treat study sentences as personal prescriptions or diagnose.\n\n"
            f"Text:\n{redacted_text}"
        )
    else:
        lab_summary_lines = [
            f"- **{r['Marker']}**: {r['Your Value']} ({r['Status']}; reference {r['Reference Range']}). "
            f"{r['Kannada Meaning'] if language == 'Kannada' else r['Plain Meaning']}"
            for r in lab_rows
        ]
        if not lab_summary_lines:
            if language == "Kannada":
                lab_summary_lines = [
                    "- ಈ ಪಠ್ಯದಲ್ಲಿ ನಿರ್ದಿಷ್ಟ ಲ್ಯಾಬ್ ಸಂಖ್ಯೆಗಳು ಕಂಡುಬಂದಿಲ್ಲ; ಲಭ್ಯವಿರುವ ಟಿಪ್ಪಣಿಗಳು ಮತ್ತು ಸೂಚನೆಗಳನ್ನು ಮಾತ್ರ ತೋರಿಸಲಾಗಿದೆ."
                ]
            else:
                lab_summary_lines = [
                    "- No numeric lab values were detected in this text; showing available care notes and follow-up details instead."
                ]

        if language == "Kannada":
            phrase_block = (
                "\n\n### ಮುಖ್ಯ ಪದಗಳ ಅರ್ಥ (Key Terms)\n" + "\n".join(f"- {p}" for p in kn_phrases)
                if kn_phrases
                else ""
            )
            fallback_summary = (
                "### ಸರಳ ವಿವರಣೆ (Plain Summary)\n"
                + "\n".join(lab_summary_lines)
                + phrase_block
                + "\n\n### ಮುಂದೇನು ಮಾಡಬೇಕು (Key Next Steps)\n"
                + ("\n".join(f"- {a}" for a in actions) if actions else "- ವೈದ್ಯರ ಸೂಚನೆಗಳನ್ನು ನಿಯಮಿತವಾಗಿ ಪಾಲಿಸಿ.")
                + "\n\n*ಸೂಚನೆ: ಇದು ವೈದ್ಯಕೀಯ ರೋಗನಿರ್ಣಯವಲ್ಲ. ಯಾವುದೇ ಬದಲಾವಣೆಗೆ ನಿಮ್ಮ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ.*"
            )
        else:
            sched_block = (
                "\n\n### Detected Routine & Timing Cues\n" + "\n".join(f"- {s}" for s in schedule_cues)
                if schedule_cues
                else ""
            )
            fallback_summary = (
                "### Plain-Language Breakdown\n"
                + "\n".join(lab_summary_lines)
                + sched_block
                + "\n\n### Why Consistency Matters & Action Steps\n"
                + ("\n".join(f"- {a}" for a in actions) if actions else "- Follow the prescribed routine until your review date.")
                + "\n\n*Note: Educational comprehension aid only—not a medical diagnosis.*"
            )

        prompt = (
            f"You are MediGuide AI, a cautious patient-comprehension assistant. Respond in {language}.\n"
            "Explain the anonymized medical note simply, explain why completing the doctor's initial plan before the follow-up matters, "
            "and list 3 practical questions to ask the doctor. Do NOT diagnose or prescribe.\n\n"
            f"Anonymized Note:\n{redacted_text}\n\n"
            f"Dataset Comparison:\n{lab_rows}\n\n"
            f"Detected Time Cues: {time_cues} | Schedule Cues: {schedule_cues}"
        )

    ai_text = _call_gemini_text(prompt) if use_ai else None
    return {
        "doc_type": doc_type,
        "lab_rows": lab_rows,
        "time_cues": time_cues,
        "schedule_cues": schedule_cues,
        "actions": actions,
        "redacted_text": redacted_text,
        "masked_items": masked_items,
        "summary": ai_text if ai_text else fallback_summary,
        "mode": "Gemini AI (PII-Redacted)" if ai_text else "Local Deterministic Mode",
    }


def answer_patient_question(
    question: str,
    raw_text: str,
    lab_rows: list[dict],
    language: str = "English",
    use_ai: bool = True,
) -> str:
    clean_text = (raw_text or "").strip()
    doc_type = classify_document_type(clean_text, lab_rows)
    redacted_text, _ = redact_pii(clean_text)

    prompt = (
        f"You are MediGuide AI answering a follow-up question in {language}.\n"
        "Answer ONLY using the provided anonymized document, lab comparison, and general health-literacy education. "
        "If the document is study material, explain the educational concept clearly without giving personal medical advice. "
        "If the answer is not in the document, say so clearly and suggest asking a doctor. Never diagnose or prescribe.\n\n"
        f"Document Type: {doc_type}\n"
        f"Anonymized Document:\n{redacted_text}\n\n"
        f"Lab Comparison:\n{lab_rows}\n\n"
        f"Question: {question}"
    )
    ai_reply = _call_gemini_text(prompt) if use_ai else None
    if ai_reply:
        return ai_reply

    q_low = (question or "").lower()
    matched = [r for r in (lab_rows or []) if r["Marker"].lower() in q_low]
    if matched:
        r = matched[0]
        meaning = r["Kannada Meaning"] if language == "Kannada" else r["Plain Meaning"]
        return (
            f"**{r['Marker']}** in your report is **{r['Your Value']}** "
            f"(reference range: **{r['Reference Range']}** — *{r['Status']}*).\n\n"
            f"{meaning}\n\nPlease confirm target levels with your doctor during your follow-up."
        )

    if doc_type == "study_material":
        if language == "Kannada":
            return (
                "ಇದು ಅಧ್ಯಯನ/ಸಾಮಾನ್ಯ ದಾಖಲೆಯಾಗಿರುವುದರಿಂದ ವೈಯಕ್ತಿಕ ವೈದ್ಯಕೀಯ ಸಲಹೆ ನೀಡಲಾಗುವುದಿಲ್ಲ. "
                "ದಾಖಲೆಯಲ್ಲಿರುವ ವಿಷಯದ ಅರ್ಥವನ್ನು ಸರಳವಾಗಿ ಅರ್ಥಮಾಡಿಕೊಳ್ಳಲು ನಿರ್ದಿಷ್ಟ ಪದ ಅಥವಾ ವಿಷಯವನ್ನು ಕೇಳಿ."
            )
        return (
            "Since this is study/general material rather than a personal lab report, I cannot give personal medical advice from it. "
            "Ask about a specific term or concept in the text and I can explain it in simple words."
        )

    cues = extract_time_cues(clean_text)
    sched = extract_schedule_cues(clean_text)
    actions = extract_action_items(clean_text)
    if any(w in q_low for w in ("when", "follow", "days", "stop", "tablet", "medicine", "why", "how", "eat", "food")):
        cue_txt = ", ".join(cues) if cues else "the review date noted by your doctor"
        sched_txt = f" ({', '.join(sched)})" if sched else ""
        act_txt = "; ".join(actions[:2]) if actions else "follow the prescribed starter plan"
        return (
            f"Based on your report, your doctor noted: **{act_txt}**{sched_txt}, "
            f"with a review timeline around **{cue_txt}**. "
            "Starter treatments often need consistent use until the follow-up test so your doctor can measure real progress—please consult your doctor before stopping early."
        )

    return (
        "Based on your uploaded report, I can help clarify any lab marker shown above, timing notes, or your follow-up schedule. "
        "For medical decisions or new symptoms, please check directly with your doctor."
    )
