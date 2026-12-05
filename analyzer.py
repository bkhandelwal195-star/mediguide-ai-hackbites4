import io
import os
import re
from PIL import Image, ImageOps
from pypdf import PdfReader
from reference_labs import compare_labs_against_dataset
from privacy import redact_pii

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
)

CLINICAL_SIGNALS = (
    "patient name",
    "lab results",
    "laboratory",
    "observed value",
    "reference range",
    "chief complaint",
    "prescription",
    "follow-up",
    "recheck",
    "mg/dl",
    "g/dl",
    "iu/l",
    "pg/ml",
    "ng/ml",
)


def normalize_typos(text: str) -> str:
    if not text:
        return ""
    tokens = re.split(r"(\b\w+\b)", text)
    fixed = []
    for tok in tokens:
        low = tok.lower()
        if low in TYPO_FIXES:
            rep = TYPO_FIXES[low]
            fixed.append(rep.capitalize() if tok[:1].isupper() else rep)
        else:
            fixed.append(tok)
    return "".join(fixed)


def _dedupe_lines(lines: list[str]) -> list[str]:
    seen = set()
    out = []
    for line in lines:
        key = re.sub(r"\W+", " ", (line or "").lower()).strip()
        if key and key not in seen:
            seen.add(key)
            out.append(line.strip())
    return out


def _get_gemini_client():
    api_key = os.getenv("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        from google import genai
        return genai.Client(api_key=api_key)
    except Exception:
        return None


def classify_doc(text: str, lab_rows: list[dict] | None = None) -> str:
    low = (text or "").lower()
    if lab_rows:
        return "report_or_note"
    has_clin = any(s in low for s in CLINICAL_SIGNALS)
    study_hits = sum(1 for s in STUDY_SIGNALS if s in low)
    if not has_clin and study_hits >= 1:
        return "study_material"
    return "report_or_note"


def extract_text_from_upload(uploaded_file) -> str:
    if uploaded_file is None:
        return ""
    name = (uploaded_file.name or "").lower()
    try:
        raw_bytes = uploaded_file.getvalue()
    except Exception:
        return "[Could not read file. Please re-upload or paste text below.]"

    if not raw_bytes:
        return "[Uploaded file is empty.]"

    if name.endswith(".txt"):
        return raw_bytes.decode("utf-8", errors="ignore").strip()

    if name.endswith(".pdf"):
        try:
            reader = PdfReader(io.BytesIO(raw_bytes))
            max_pages = min(len(reader.pages), 25)
            chunks = []
            for idx in range(max_pages):
                page_txt = (reader.pages[idx].extract_text() or "").strip()
                if page_txt:
                    chunks.append(f"--- Page {idx + 1} ---\n{page_txt}")
            combined = "\n\n".join(chunks).strip()
            if combined:
                return combined[:18000]
            return "[Scanned PDF detected with no selectable text. Upload a clear screenshot/photo or paste text.]"
        except Exception:
            return "[Could not read this PDF. Try uploading screenshots or pasting text.]"

    if name.endswith((".png", ".jpg", ".jpeg", ".webp")):
        client = _get_gemini_client()
        if not client:
            return "[Photo/screenshot received. Set GEMINI_API_KEY for automatic image reading, or paste/type key lines below.]"
        try:
            img = Image.open(io.BytesIO(raw_bytes))
            img = ImageOps.exif_transpose(img).convert("RGB")
            img.thumbnail((1600, 1600))
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[
                    "Read all visible report text, lab numbers, and medicine/follow-up notes accurately without inventing missing text.",
                    img,
                ],
            )
            txt = (resp.text or "").strip()
            return txt if txt else "[No clear text found in screenshot/photo. Paste text below if needed.]"
        except Exception:
            return "[Image reading hit a temporary error. Please paste or type the text below.]"

    return "[Unsupported file type. Use .txt, .pdf, .png, .jpg, .jpeg, or .webp.]"


def _extract_care_lines(text: str) -> list[str]:
    cues = []
    for raw_sent in re.split(r"[\n\.]+", text or ""):
        s = raw_sent.strip()
        if len(s) > 8 and re.search(
            r"(?i)\b(take|start|continue|recheck|repeat|review|follow[- ]?up|eat|walk|avoid|do not stop)\b",
            s,
        ):
            cues.append(s)
    return _dedupe_lines(cues)[:5]


def _build_focused_gemini_payload(text: str, lab_rows: list[dict], extra_question: str = "") -> str:
    redacted_all, _ = redact_pii(text or "")
    lines = _dedupe_lines(
        [ln.strip() for ln in re.split(r"[\n\.]+", redacted_all) if len(ln.strip()) > 3]
    )
    relevant = [
        ln
        for ln in lines
        if any(
            k in ln.lower()
            for k in (
                "lab", "hemoglobin", "hb", "glucose", "sugar", "hba1c", "tsh",
                "vitamin", "creatinine", "cholesterol", "plan", "take", "tablet",
                "follow", "review", "day", "week", "complaint", "symptom",
            )
        )
    ]
    compact_note = "\n".join((relevant or lines)[:12])[:2500]
    compact_labs = [
        {
            "marker": r["Marker"],
            "value": r["Your Value"],
            "range": r["Reference Range"],
            "status": r["Status"],
        }
        for r in (lab_rows or [])[:8]
    ]
    part = f"Relevant Report Lines (Personal IDs Already Removed):\n{compact_note}\n\nLab Comparison:\n{compact_labs}"
    if extra_question:
        part += f"\n\nUser Question (Typos Fixed): {normalize_typos(extra_question)}"
    return part


def analyze_report_simple(raw_text: str, language: str = "English", use_ai: bool = True) -> dict:
    cleaned_typos = normalize_typos((raw_text or "").strip())
    lab_rows = compare_labs_against_dataset(cleaned_typos)
    doc_type = classify_doc(cleaned_typos, lab_rows)
    _, masked_items = redact_pii(raw_text or "")
    care_lines = [] if doc_type == "study_material" else _extract_care_lines(cleaned_typos)

    if doc_type == "study_material":
        if language == "Kannada":
            local_guide = (
                "### ಅಧ್ಯಯನ / ಸಾಮಾನ್ಯ ಮಾಹಿತಿ ದಾಖಲೆ\n"
                "- ಇದು ವೈಯಕ್ತಿಕ ಲ್ಯಾಬ್ ವರದಿ ಅಥವಾ ಚಿಕಿತ್ಸಾ ದಾಖಲೆಯಲ್ಲ; ಅಧ್ಯಯನ ಅಥವಾ ಸಾಮಾನ್ಯ ವಿಷಯದ ಪಠ್ಯವಾಗಿದೆ.\n"
                "- ಆದ್ದರಿಂದ ಇದಕ್ಕೆ ವೈಯಕ್ತಿಕ ಲ್ಯಾಬ್ ಹೋಲಿಕೆ ಅಥವಾ ವೈಯಕ್ತಿಕ ಚಿಕಿತ್ಸಾ ಕ್ರಮಗಳನ್ನು ನೀಡುವುದಿಲ್ಲ.\n"
                "- ಈ ಪಠ್ಯದ ಯಾವುದಾದರೂ ಪದ ಅಥವಾ ವಿಷಯವನ್ನು ಸರಳವಾಗಿ ಅರ್ಥಮಾಡಿಕೊಳ್ಳಲು ಕೆಳಗೆ ಕೇಳಬಹುದು."
            )
        else:
            local_guide = (
                "### Study / General Material (Not a Personal Report)\n"
                "- This looks like study or general reference text rather than a personal lab report or prescription.\n"
                "- Personal lab comparisons and personal treatment steps are not generated for study material.\n"
                "- Ask a question below if you want a simple explanation of a concept or term from the text."
            )
    else:
        meaning_lines = []
        for r in lab_rows[:6]:
            desc = r["Kannada Meaning"] if language == "Kannada" else r["Plain Meaning"]
            meaning_lines.append(f"- **{r['Marker']} ({r['Your Value']})**: {desc}")
        if not meaning_lines:
            meaning_lines.append(
                "- ಈ ದಾಖಲೆಯಲ್ಲಿ ನಿರ್ದಿಷ್ಟ ಲ್ಯಾಬ್ ಸಂಖ್ಯೆಗಳು ಕಂಡುಬಂದಿಲ್ಲ; ಟಿಪ್ಪಣಿ ಮತ್ತು ಸೂಚನೆಗಳನ್ನು ಮಾತ್ರ ತೋರಿಸಲಾಗಿದೆ."
                if language == "Kannada"
                else "- No specific lab numbers matched; showing everyday care notes and follow-up guidance."
            )

        care_block = (
            "\n".join(f"- {c}" for c in care_lines)
            if care_lines
            else (
                "- ವೈದ್ಯರು ಸೂಚಿಸಿದ ವೇಳಾಪಟ್ಟಿಯಂತೆ ನಿಯಮಿತವಾಗಿ ಅನುಸರಿಸಿ ಮತ್ತು ನಿಗದಿತ ಮರುಪರಿಶೀಲನೆಗೆ ಹೋಗಿ."
                if language == "Kannada"
                else "- Follow the doctor's routine steadily and attend your scheduled follow-up review."
            )
        )

        if language == "Kannada":
            local_guide = (
                "### ದೈನಂದಿನ ಜೀವನದಲ್ಲಿ ಇದರ ಅರ್ಥ\n"
                + "\n".join(_dedupe_lines(meaning_lines))
                + "\n\n### ಇದು ಚೇತರಿಕೆಗೆ ಹೇಗೆ ಸಹಾಯ ಮಾಡುತ್ತದೆ & ಹೇಗೆ ಪಾಲಿಸಬೇಕು\n"
                + care_block
                + "\n\n*ಸೂಚನೆ: ಇದು ಕಲಿಕೆ ಮತ್ತು ಅರ್ಥಮಾಡಿಕೊಳ್ಳಲು ಮಾತ್ರ; ವೈದ್ಯಕೀಯ ಸಲಹೆ ಅಥವಾ ರೋಗನಿರ್ಣಯವಲ್ಲ.*"
            )
        else:
            local_guide = (
                "### What It Means in Everyday Life\n"
                + "\n".join(_dedupe_lines(meaning_lines))
                + "\n\n### How It Helps Recovery & How to Follow\n"
                + care_block
                + "\n\n*Note: Educational guide only—not a medical diagnosis or prescription.*"
            )

    ai_guide = None
    engine_label = "Local Simple Guide (Privacy-Protected)"
    if use_ai:
        client = _get_gemini_client()
        if client:
            payload = _build_focused_gemini_payload(cleaned_typos, lab_rows)
            prompt = (
                f"You are MediGuide AI. Respond in {language}.\n"
                "Explain in simple, warm, everyday language (no heavy medical jargon). "
                "Keep sentences concise with no repeated phrases.\n"
                "If this is study material, say clearly it is study material and give a simple concept summary without personal medical advice.\n"
                "If it is a report/note, organize clearly into:\n"
                "1) Simple Meaning (everyday life)\n"
                "2) How It Helps Care / Recovery\n"
                "3) How to Follow Simply\n"
                "Never diagnose or prescribe.\n\n"
                f"{payload}"
            )
            try:
                resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
                txt = (resp.text or "").strip()
                if txt:
                    ai_guide = txt
                    engine_label = "Gemini AI (Only Needed Redacted Info Sent)"
            except Exception:
                ai_guide = None

    return {
        "doc_type": doc_type,
        "lab_rows": lab_rows,
        "masked_items": masked_items,
        "guide_text": ai_guide if ai_guide else local_guide,
        "engine": engine_label,
        "normalized_text": cleaned_typos,
    }


def ask_report_question(
    question: str,
    raw_text: str,
    lab_rows: list[dict],
    language: str = "English",
    use_ai: bool = True,
) -> str:
    fixed_q = normalize_typos((question or "").strip())
    fixed_note = normalize_typos((raw_text or "").strip())
    if not fixed_q:
        return "Please type a question." if language == "English" else "ದಯವಿಟ್ಟು ಪ್ರಶ್ನೆಯನ್ನು ಬರೆಯಿರಿ."

    doc_type = classify_doc(fixed_note, lab_rows)
    q_low = fixed_q.lower()

    alias_groups = {
        "glucose": ("glucose", "sugar", "fbs", "hba1c"),
        "tsh": ("tsh", "thyroid", "t3", "t4"),
        "hemoglobin": ("hemoglobin", "hb", "haemoglobin"),
        "b12": ("b12", "vitamin b12", "cobalamin"),
        "vitamin d": ("vitamin d", "vit d", "25-oh"),
    }

    matched_rows = []
    for r in (lab_rows or []):
        m_low = r["Marker"].lower()
        marker_hit = any(w in q_low for w in m_low.split() if len(w) > 2)
        alias_hit = False
        for _, terms in alias_groups.items():
            if any(t in m_low for t in terms) and any(t in q_low for t in terms):
                alias_hit = True
                break
        if marker_hit or alias_hit:
            matched_rows.append(r)

    if matched_rows:
        lines = []
        for r in matched_rows[:4]:
            meaning = r["Kannada Meaning"] if language == "Kannada" else r["Plain Meaning"]
            if language == "Kannada":
                lines.append(
                    f"- **{r['Marker']}**: **{r['Your Value']}** (ಸಾಮಾನ್ಯ ವ್ಯಾಪ್ತಿ: {r['Reference Range']} — *{r['Status']}*). {meaning}"
                )
            else:
                lines.append(
                    f"- **{r['Marker']}**: **{r['Your Value']}** (Reference: {r['Reference Range']} — *{r['Status']}*). {meaning}"
                )
        footer = (
            "\n\nಈ ಮೌಲ್ಯಗಳು ನಿಮ್ಮ ವೈದ್ಯರ ಮರುಪರಿಶೀಲನೆಯಲ್ಲಿ ದೃಢಪಡಿಸಿಕೊಳ್ಳಲು ಉಪಯುಕ್ತ; ವೈದ್ಯಕೀಯ ನಿರ್ಧಾರಕ್ಕೆ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ."
            if language == "Kannada"
            else "\n\nConfirm exact targets and next steps with your doctor at your follow-up."
        )
        return "\n".join(lines) + footer

    if use_ai:
        client = _get_gemini_client()
        if client:
            payload = _build_focused_gemini_payload(fixed_note, lab_rows, extra_question=fixed_q)
            prompt = (
                f"You are MediGuide AI answering a patient's question in {language}.\n"
                "Answer directly using the provided report lines and lab comparison in plain, everyday words. "
                "If the user asks whether a value is high or low, state the exact value, reference range, and status clearly. "
                "Never diagnose or prescribe.\n\n"
                f"{payload}"
            )
            try:
                resp = client.models.generate_content(model="gemini-2.5-flash", contents=prompt)
                txt = (resp.text or "").strip()
                if txt:
                    return txt
            except Exception:
                pass

    care = _extract_care_lines(fixed_note)
    if care and doc_type != "study_material":
        if language == "Kannada":
            return "ವರದಿಯ ಪ್ರಕಾರ ಗಮನಿಸಬೇಕಾದ ಪ್ರಮುಖ ಕ್ರಮಗಳು:\n" + "\n".join(f"- {c}" for c in care[:3])
        return "Key steps from your note to follow:\n" + "\n".join(f"- {c}" for c in care[:3])

    if doc_type == "study_material":
        return (
            "ಇದು ಅಧ್ಯಯನ ಪಠ್ಯವಾಗಿರುವುದರಿಂದ ವೈಯಕ್ತಿಕ ವೈದ್ಯಕೀಯ ಸಲಹೆ ನೀಡುವುದಿಲ್ಲ; ವಿಷಯದ ಸರಳ ಅರ್ಥವನ್ನು ಮಾತ್ರ ತಿಳಿಸಬಹುದು."
            if language == "Kannada"
            else "This is study material rather than a personal report, so I can only explain the topic simply rather than give personal medical advice."
        )

    return (
        "ಈ ವರದಿ ಅಥವಾ ಟಿಪ್ಪಣಿಯ ಆಧಾರದ ಮೇಲೆ ಸರಳ ಅರ್ಥ ಮತ್ತು ಫಾಲೋ-ಅಪ್ ಹಂತಗಳನ್ನು ವಿವರಿಸಬಹುದು; ವೈದ್ಯಕೀಯ ನಿರ್ಧಾರಕ್ಕೆ ವೈದ್ಯರನ್ನು ಸಂಪರ್ಕಿಸಿ."
        if language == "Kannada"
        else "I can explain what your report points mean and how to follow your review steps in simple words—please confirm medical decisions with your doctor."
    )
