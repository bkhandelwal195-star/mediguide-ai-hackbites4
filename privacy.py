import re

PII_PATTERNS = [
    (r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b", "[REDACTED_EMAIL]"),
    (r"(?<!\d)(?:\+91[\s-]?)?[6-9]\d{9}\b", "[REDACTED_PHONE]"),
    (r"\b\d{4}[\s-]?\d{4}[\s-]?\d{4}\b", "[REDACTED_ID]"),
    (r"\b(?:DOB|D\.O\.B|Date of Birth)\s*[:\-]?\s*\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b", "DOB: [REDACTED]"),
    (r"(?i)\b(?:patient\s*name|pt\.?\s*name|beneficiary\s*name)\s*[:\-]\s*[A-Za-z .]{2,40}", "Patient Name: [REDACTED]"),
    (r"(?i)\b(?:dr\.?|doctor)\s+[A-Za-z .]{2,35}", "[REDACTED_DOCTOR]"),
]

MEDICAL_KEYWORDS = {
    "glucose", "sugar", "fasting", "ppbs", "hba1c", "tsh", "thyroid", "t3", "t4",
    "hemoglobin", "haemoglobin", "hb", "cbc", "platelet", "wbc", "rbc",
    "cholesterol", "hdl", "ldl", "triglycerides", "creatinine", "urea", "bilirubin",
    "vitamin", "vit d", "b12", "calcium", "iron", "ferritin", "bp", "blood pressure",
    "prescription", "tablet", "tab", "capsule", "cap", "syrup", "mg", "mcg", "ml",
    "diagnosis", "clinical", "pathology", "laboratory", "lab", "hospital", "clinic",
    "symptom", "fever", "pain", "follow-up", "recheck", "dosage", "dose", "after food", "before food",
}

NON_MEDICAL_SIGNALS = {
    "invoice", "gstin", "tax invoice", "purchase order", "syllabus", "semester",
    "university seat number", "usn", "exam timetable", "flight", "pnr", "irctc",
    "bank statement", "ifsc", "account balance", "lease agreement", "terms and conditions",
    "study notes", "non-report document", "educational study summaries", "key study takeaways",
}


def redact_pii(text: str) -> tuple[str, int]:
    if not text:
        return "", 0
    cleaned = text
    total_masked = 0
    for pattern, replacement in PII_PATTERNS:
        cleaned, count = re.subn(pattern, replacement, cleaned)
        total_masked += count
    return cleaned, total_masked


def assess_document_relevance(text: str, lab_rows: list[dict] | None = None) -> dict:
    low = (text or "").lower()
    if not low.strip():
        return {
            "is_medical": False,
            "category": "empty_or_unreadable",
            "reason": "No readable text could be extracted from the file.",
        }

    study_or_non_med = any(
        sig in low
        for sig in (
            "study notes",
            "non-report document",
            "educational study summaries",
            "key study takeaways",
            "do not represent individual patient laboratory measurements",
        )
    )
    med_hits = sum(1 for kw in MEDICAL_KEYWORDS if re.search(rf"\b{re.escape(kw)}\b", low))
    non_med_hits = sum(1 for kw in NON_MEDICAL_SIGNALS if kw in low)
    has_labs = bool(lab_rows)

    if study_or_non_med and not has_labs:
        return {
            "is_medical": False,
            "category": "study_notes_non_report",
            "reason": "This file is an educational study note rather than an individual patient lab report or prescription.",
        }

    if has_labs or med_hits >= 2:
        return {
            "is_medical": True,
            "category": "medical_document",
            "reason": "Detected clinical markers, medication terms, or health care instructions.",
        }

    if non_med_hits >= 2 and med_hits == 0:
        return {
            "is_medical": False,
            "category": "unrelated_document",
            "reason": "This file looks like a non-medical document (such as a bill, academic paper, or receipt) rather than a health report or prescription.",
        }

    if med_hits == 1:
        return {
            "is_medical": True,
            "category": "partial_health_note",
            "reason": "Contains limited health-related text; verify details carefully.",
        }

    return {
        "is_medical": False,
        "category": "unrelated_document",
        "reason": "No medical test values, prescriptions, or health care terms were found in this document.",
    }
