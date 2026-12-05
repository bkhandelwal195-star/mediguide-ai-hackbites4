import re
from pathlib import Path
import pandas as pd

DATASET_PATH = Path("data/lab_reference_dataset.csv")

SAMPLE_NOTES = {
    "Weakness & Starter Plan (14-Day Follow-Up)": (
        "Patient Name: Ramesh K | Phone: 9876543210\n"
        "Chief Complaint: Fatigue and general weakness for 2 weeks.\n"
        "Lab Findings: Hemoglobin: 10.4 g/dL, Vitamin B12: 165 pg/dL, Vitamin D: 21 ng/mL, Fasting Blood Glucose: 94 mg/dL.\n"
        "Plan: Take prescribed iron and B12 supplements after breakfast daily. Eat iron-rich foods and stay hydrated. "
        "Starter therapy takes 2 to 3 weeks to rebuild levels—do not stop early. Recheck Hemoglobin and review in 14 days."
    ),
    "Glucose, Lipid & Thyroid Review (30-Day Follow-Up)": (
        "Patient Name: Anita Sharma | Phone: 9123456789\n"
        "Lab Findings: HbA1c: 6.4 %, Fasting Blood Glucose: 118 mg/dL, TSH: 5.2 mIU/L, LDL Cholesterol: 132 mg/dL, SGPT: 34 U/L.\n"
        "Plan: Continue morning walk 30 minutes daily, reduce refined sugar, take thyroid tablet empty stomach before breakfast. "
        "Repeat fasting glucose and TSH test in 30 days."
    ),
}


def load_reference_dataset() -> pd.DataFrame:
    return pd.read_csv(DATASET_PATH)


def compare_labs_against_dataset(text: str) -> list[dict]:
    df = load_reference_dataset()
    results = []
    lower_text = text.lower()
    for _, row in df.iterrows():
        aliases = [a.strip() for a in str(row["aliases"]).split("|") if a.strip()]
        pattern = r"(?:" + "|".join(re.escape(a) for a in aliases) + r")\s*[:\-]?\s*(\d+(?:\.\d+)?)"
        match = re.search(pattern, lower_text)
        if match:
            val = float(match.group(1))
            low = float(row["low"])
            high = float(row["high"])
            if val < low:
                status = "Below Reference Range"
            elif val > high:
                status = "Above Reference Range"
            else:
                status = "Within Reference Range"
            results.append({
                "Marker": row["marker"],
                "Your Value": f"{val} {row['unit']}",
                "Reference Range": f"{low} – {high} {row['unit']}",
                "Status": status,
                "Plain Meaning": row["plain_meaning"],
                "Kannada Meaning": row["kannada_meaning"],
            })
    return results
