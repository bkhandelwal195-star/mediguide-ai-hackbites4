import re


def redact_pii(text: str) -> tuple[str, list[str]]:
    redacted = text or ""
    removed_types = []

    patterns = [
        (
            "Patient/Doctor Name",
            r"(?i)\b(?:patient\s*name|name|mr\.?|mrs\.?|ms\.?|dr\.?)\s*[:\-]?\s*[A-Za-z][A-Za-z\s\.]{1,35}",
            "[REDACTED_NAME]",
        ),
        (
            "Phone Number",
            r"\b(?:\+91[\-\s]?)?[6-9]\d{9}\b",
            "[REDACTED_PHONE]",
        ),
        (
            "Email",
            r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b",
            "[REDACTED_EMAIL]",
        ),
        (
            "ID / Aadhaar",
            r"\b\d{4}[\s\-]?\d{4}[\s\-]?\d{4}\b",
            "[REDACTED_ID]",
        ),
        (
            "Date of Birth",
            r"(?i)\b(?:dob|date\s*of\s*birth)\s*[:\-]?\s*\d{1,2}[\/\-]\d{1,2}[\/\-]\d{2,4}",
            "[REDACTED_DOB]",
        ),
    ]

    for label, pat, repl in patterns:
        new_text, count = re.subn(pat, repl, redacted)
        if count > 0:
            removed_types.append(f"{label} ({count})")
            redacted = new_text

    return redacted, removed_types
