from datetime import date, datetime
import pandas as pd
import streamlit as st
from analyzer import analyze_report_simple, ask_report_question, extract_text_from_upload
from db import get_plan, init_db, save_plan, verify_or_register_user
from reference_labs import SAMPLE_NOTES

st.set_page_config(page_title="MediGuide AI", page_icon="🩺", layout="wide")
init_db()

st.markdown(
    """
    <style>
        .stApp { background-color: #f6f8fc; }
        .hero-box {
            background: linear-gradient(120deg, #0f766e 0%, #1d4ed8 100%);
            color: #ffffff;
            padding: 18px 22px;
            border-radius: 14px;
            margin-bottom: 16px;
        }
        .hero-box h2 { color: #ffffff; margin: 0 0 4px 0; font-size: 1.45rem; }
        .hero-box p { color: #e0f2fe; margin: 0; font-size: 0.95rem; }
        .soft-panel {
            background: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 14px;
            padding: 18px 20px;
            margin-bottom: 16px;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.markdown("### 🔒 Private Profile")
    acc_option = st.selectbox(
        "Profile Account",
        ["demo_patient", "private_user_2", "Create / Custom ID"],
    )
    if acc_option == "Create / Custom ID":
        uid = st.text_input("Profile ID", value="my_profile_1").strip() or "my_profile_1"
        default_pin = ""
    else:
        uid = acc_option
        default_pin = "1234" if uid == "demo_patient" else "5678"

    pin = st.text_input("Private PIN", value=default_pin, type="password", max_chars=8)
    ok, msg = verify_or_register_user(uid, pin)
    if not ok:
        st.error(msg)
        st.stop()
    st.caption(f"Unlocked: {uid}")

    plan = get_plan(uid)
    with st.expander("Edit Private Profile Details"):
        with st.form("private_profile_form"):
            p_name = st.text_input("Name (kept private to this PIN)", value=plan["patient_name"])
            c_name = st.text_input("Doctor / Clinic", value=plan["clinic_name"])
            f_date = st.date_input(
                "Follow-Up Date",
                value=datetime.strptime(plan["follow_up_date"], "%Y-%m-%d").date(),
            )
            r_note = st.text_input("Personal Care Note", value=plan["reminder_note"])
            if st.form_submit_button("Save Private Profile"):
                save_plan(uid, p_name, c_name, f_date.isoformat(), r_note)
                st.success("Saved privately.")
                plan = get_plan(uid)

    if plan["patient_name"] or plan["clinic_name"] or plan["reminder_note"]:
        st.caption(
            f"Profile: {plan['patient_name'] or '—'} | Clinic: {plan['clinic_name'] or '—'} | Follow-up: {plan['follow_up_date']}"
        )

    st.divider()
    language = st.radio("Language / ಭಾಷೆ", ["English", "Kannada"], horizontal=True)
    use_ai = st.toggle("Use Gemini AI (Privacy-Filtered)", value=True)
    st.caption("Personal IDs are removed locally before any AI call. Educational aid only—not medical advice.")

st.markdown(
    """
    <div class="hero-box">
        <h2>🩺 MediGuide AI — Upload Report, Photo, Screenshot, or PDF</h2>
        <p>Get clear, real-life explanations, care steps, and ask questions with typo tolerance—without clutter.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

st.markdown('<div class="soft-panel">', unsafe_allow_html=True)
top_a, top_b = st.columns([1.1, 1.4])
with top_a:
    sample_name = st.selectbox("Quick Sample", list(SAMPLE_NOTES.keys()))
with top_b:
    uploaded_file = st.file_uploader(
        "Upload Report, Screenshot, Prescription Photo, or 10–20 Page PDF",
        type=["txt", "pdf", "png", "jpg", "jpeg", "webp"],
    )

upload_key = f"{uploaded_file.name}:{uploaded_file.size}" if uploaded_file is not None else None
if upload_key and st.session_state.get("last_upload_key") != upload_key:
    st.session_state["last_upload_key"] = upload_key
    st.session_state["report_input_text"] = extract_text_from_upload(uploaded_file)
elif not upload_key and st.session_state.get("last_sample_name") != sample_name:
    st.session_state["last_sample_name"] = sample_name
    st.session_state["report_input_text"] = SAMPLE_NOTES[sample_name]
elif "report_input_text" not in st.session_state:
    st.session_state["report_input_text"] = SAMPLE_NOTES[sample_name]

report_text = st.text_area(
    "Report / Note Text (Editable)",
    key="report_input_text",
    height=150,
)
analyze_clicked = st.button("Get Simple Explanation", type="primary", use_container_width=True)
st.markdown("</div>", unsafe_allow_html=True)

run_sig = f"{language}|{use_ai}|{report_text}"
if analyze_clicked or "simple_result" not in st.session_state or st.session_state.get("simple_sig") != run_sig:
    st.session_state["simple_result"] = analyze_report_simple(
        report_text, language=language, use_ai=use_ai
    )
    st.session_state["simple_sig"] = run_sig

result = st.session_state.get("simple_result") or analyze_report_simple(
    report_text, language=language, use_ai=use_ai
)

st.markdown('<div class="soft-panel">', unsafe_allow_html=True)
st.caption(f"{result['engine']} • Type: {result['doc_type']}")
if result["masked_items"]:
    st.success(f"Hidden before AI: {', '.join(result['masked_items'])}")

st.markdown(result["guide_text"])

if result["lab_rows"]:
    with st.expander("View Reference Range Comparison"):
        df_labs = pd.DataFrame(result["lab_rows"])[["Marker", "Your Value", "Reference Range", "Status"]]
        st.dataframe(df_labs, use_container_width=True, hide_index=True)

st.divider()
st.markdown(
    "**Ask a Question (Typos Okay)**"
    if language == "English"
    else "**ಪ್ರಶ್ನೆ ಕೇಳಿ (ತಪ್ಪು ಕಾಗುಣಿತವಿದ್ದರೂ ಪರವಾಗಿಲ್ಲ)**"
)
q_input = st.text_input(
    "Ask anything about your report or how to follow it",
    placeholder="e.g., why hemoglibin low, how to take tablat, when folow up?",
    label_visibility="collapsed",
)
if st.button("Ask Question"):
    ans = ask_report_question(
        question=q_input,
        raw_text=report_text,
        lab_rows=result["lab_rows"],
        language=language,
        use_ai=use_ai,
    )
    st.session_state["latest_q_answer"] = ans

if st.session_state.get("latest_q_answer"):
    st.info(st.session_state["latest_q_answer"])
st.markdown("</div>", unsafe_allow_html=True)
