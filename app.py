from datetime import date, datetime
import pandas as pd
import streamlit as st
from analyzer import (
    analyze_medical_note,
    answer_patient_question,
    extract_text_from_upload,
)
from db import (
    add_checklist_item,
    add_checkin,
    get_checklist,
    get_checkins,
    get_plan,
    init_db,
    save_plan,
    toggle_checklist_item,
    verify_or_register_user,
)
from reference_labs import SAMPLE_NOTES, load_reference_dataset

st.set_page_config(page_title="MediGuide AI", page_icon="🩺", layout="wide")
init_db()

UI_TEXT = {
    "English": {
        "title": "MediGuide AI",
        "subtitle": "Simple comprehension, one-click follow-ups, and care tracking",
        "tab_main": "Understand & Follow Up",
        "tab_track": "Track & Brief",
        "sample_label": "Sample Case",
        "upload_label": "Upload Report / Photo / Study File (.txt, .pdf, .png, .jpg, .webp)",
        "text_label": "Document Text",
        "analyze_btn": "Analyze & Compare",
        "followup_heading": "Quick Follow-Ups (Click One)",
        "q1": "Why should I follow the plan until review?",
        "q2": "Explain my lab values in simple words",
        "q3": "What should I ask my doctor?",
        "custom_q": "Or type your own question",
        "ask_btn": "Ask",
    },
    "Kannada": {
        "title": "MediGuide AI — ಕನ್ನಡ ಸಹಾಯಕ",
        "subtitle": "ಸರಳ ವಿವರಣೆ, ಒಂದು ಕ್ಲಿಕ್ ಪ್ರಶ್ನೆಗಳು ಮತ್ತು ಫಾಲೋ-ಅಪ್",
        "tab_main": "ಅರ್ಥಮಾಡಿಕೊಳ್ಳಿ ಮತ್ತು ಕೇಳಿ",
        "tab_track": "ಟ್ರ್ಯಾಕ್ ಮತ್ತು ಬ್ರೀಫ್",
        "sample_label": "ಮಾದರಿ ವರದಿ (Sample Case)",
        "upload_label": "ವರದಿ / ಫೋಟೋ / ಅಧ್ಯಯನ ಫೈಲ್ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ (.txt, .pdf, .png, .jpg, .webp)",
        "text_label": "ದಾಖಲೆಯ ಪಠ್ಯ (Document Text)",
        "analyze_btn": "ವಿಶ್ಲೇಷಿಸಿ ಮತ್ತು ಹೋಲಿಸಿ",
        "followup_heading": "ತ್ವರಿತ ಪ್ರಶ್ನೆಗಳು (ಒಂದನ್ನು ಕ್ಲಿಕ್ ಮಾಡಿ)",
        "q1": "ಮರುಪರಿಶೀಲನೆಯವರೆಗೆ ಸೂಚನೆಯನ್ನು ಏಕೆ ಪಾಲಿಸಬೇಕು?",
        "q2": "ನನ್ನ ಲ್ಯಾಬ್ ಫಲಿತಾಂಶಗಳನ್ನು ಸರಳವಾಗಿ ವಿವರಿಸಿ",
        "q3": "ವೈದ್ಯರಲ್ಲಿ ಏನು ಕೇಳಬೇಕು?",
        "custom_q": "ಅಥವಾ ನಿಮ್ಮ ಪ್ರಶ್ನೆಯನ್ನು ಬರೆಯಿರಿ",
        "ask_btn": "ಕೇಳಿ",
    },
}

with st.sidebar:
    st.title("🩺 MediGuide AI")
    account_choice = st.selectbox(
        "Account",
        ["demo_patient", "private_user_2", "Custom ID"],
    )
    if account_choice == "Custom ID":
        raw_uid = st.text_input("Custom User ID", value="patient_3").strip() or "patient_3"
        default_pin = ""
    else:
        raw_uid = account_choice
        default_pin = "1234" if raw_uid == "demo_patient" else "5678"

    pin_input = st.text_input("PIN", value=default_pin, type="password", max_chars=8)
    unlocked, auth_msg = verify_or_register_user(raw_uid, pin_input)
    if unlocked:
        st.success(auth_msg)
    else:
        st.error(auth_msg)
        st.stop()

    user_id = raw_uid
    language = st.radio("Language / ಭಾಷೆ", ["English", "Kannada"], horizontal=True)
    response_mode = st.selectbox(
        "Mode",
        ["Consistent Local + Dataset", "Use Gemini AI (When Key Set)"],
        index=0,
    )
    use_ai = response_mode == "Use Gemini AI (When Key Set)"

    plan = get_plan(user_id)
    try:
        due = datetime.strptime(plan["follow_up_date"], "%Y-%m-%d").date()
        days_left = (due - date.today()).days
        if days_left < 0:
            st.error(f"Review date passed ({abs(days_left)} d ago)")
        elif days_left == 0:
            st.warning("Review is TODAY")
        else:
            st.info(f"Review in {days_left} days ({due})")
    except Exception:
        pass

    st.caption("Educational aid only—not a medical diagnosis.")

t = UI_TEXT[language]
st.markdown(f"### {t['title']}")
st.caption(t["subtitle"])

tab_main, tab_track = st.tabs([t["tab_main"], t["tab_track"]])

with tab_main:
    col_left, col_right = st.columns([1, 1.25])

    with col_left:
        sample_choice = st.selectbox(t["sample_label"], list(SAMPLE_NOTES.keys()))
        uploaded = st.file_uploader(
            t["upload_label"],
            type=["txt", "pdf", "png", "jpg", "jpeg", "webp"],
        )

        upload_sig = f"{uploaded.name}:{uploaded.size}" if uploaded is not None else None
        if upload_sig and st.session_state.get("last_upload_sig") != upload_sig:
            st.session_state["last_upload_sig"] = upload_sig
            st.session_state["note_text_draft"] = extract_text_from_upload(uploaded)
        elif not upload_sig and st.session_state.get("last_sample_choice") != sample_choice:
            st.session_state["last_sample_choice"] = sample_choice
            st.session_state["note_text_draft"] = SAMPLE_NOTES[sample_choice]
        elif "note_text_draft" not in st.session_state:
            st.session_state["note_text_draft"] = SAMPLE_NOTES[sample_choice]

        note_text = st.text_area(t["text_label"], key="note_text_draft", height=160)
        run_clicked = st.button(t["analyze_btn"], type="primary", use_container_width=True)

    cache_key = f"{language}|{use_ai}|{note_text}"
    if (
        run_clicked
        or "analysis_result" not in st.session_state
        or st.session_state.get("analysis_key") != cache_key
    ):
        st.session_state["analysis_result"] = analyze_medical_note(
            note_text, language=language, use_ai=use_ai
        )
        st.session_state["analysis_key"] = cache_key
        st.session_state.pop("active_followup_answer", None)

    analysis = st.session_state.get("analysis_result") or analyze_medical_note(
        note_text, language=language, use_ai=use_ai
    )

    with col_right:
        st.caption(f"{analysis['mode']} • {analysis['doc_type']}")
        if analysis["masked_items"]:
            st.success(f"Privacy Redacted: {', '.join(analysis['masked_items'])}")

        if analysis["lab_rows"]:
            df_labs = pd.DataFrame(analysis["lab_rows"])[
                ["Marker", "Your Value", "Reference Range", "Status"]
            ]
            st.dataframe(df_labs, use_container_width=True, hide_index=True, height=180)

        with st.expander("Summary & Details", expanded=True):
            st.markdown(analysis["summary"])

        st.markdown(f"**{t['followup_heading']}**")
        b1, b2, b3 = st.columns(3)
        chosen_q = None
        if b1.button(t["q1"], use_container_width=True):
            chosen_q = t["q1"]
        elif b2.button(t["q2"], use_container_width=True):
            chosen_q = t["q2"]
        elif b3.button(t["q3"], use_container_width=True):
            chosen_q = t["q3"]

        q_col1, q_col2 = st.columns([4, 1])
        typed_q = q_col1.text_input(
            t["custom_q"],
            label_visibility="collapsed",
            placeholder=t["custom_q"],
        )
        if q_col2.button(t["ask_btn"], use_container_width=True) and typed_q.strip():
            chosen_q = typed_q.strip()

        if chosen_q:
            st.session_state["active_followup_answer"] = answer_patient_question(
                question=chosen_q,
                raw_text=note_text,
                lab_rows=analysis["lab_rows"],
                language=language,
                use_ai=use_ai,
            )

        if st.session_state.get("active_followup_answer"):
            st.info(st.session_state["active_followup_answer"])

with tab_track:
    c_log, c_brief = st.columns([1, 1.1])
    with c_log:
        st.subheader(f"Check-Ins ({user_id})")
        with st.form("simple_checkin", clear_on_submit=True):
            c_date = st.date_input("Date", value=date.today())
            severity = st.slider("Severity (1–5)", 1, 5, 3)
            adherence = st.selectbox("Followed Plan?", ["Yes", "Partly", "No"])
            note = st.text_input("Note")
            if st.form_submit_button("Save Check-In", type="primary"):
                add_checkin(user_id, c_date.isoformat(), severity, adherence, note)
                st.success("Saved.")

        rows = get_checkins(user_id)
        if rows:
            df_c = pd.DataFrame(rows)
            st.dataframe(
                df_c[["checkin_date", "severity", "adherence", "note"]],
                use_container_width=True,
                hide_index=True,
            )

        for idx, act in enumerate(analysis.get("actions", [])):
            if st.button(f"➕ Checklist: {act[:45]}", key=f"chk_add_{idx}"):
                add_checklist_item(user_id, act)
                st.toast("Added")

        for it in get_checklist(user_id):
            checked = st.checkbox(it["item"], value=bool(it["done"]), key=f"item_{it['id']}")
            if checked != bool(it["done"]):
                toggle_checklist_item(it["id"], checked)

    with c_brief:
        st.subheader("Follow-Up Brief")
        checkins = get_checkins(user_id)
        brief_lines = [
            f"MediGuide AI Brief ({date.today().isoformat()}) — {user_id}",
            f"Follow-Up Date: {plan['follow_up_date']} | Note: {plan['reminder_note']}",
            "",
            "Lab Comparison:",
        ]
        for r in analysis.get("lab_rows", []):
            brief_lines.append(
                f"- {r['Marker']}: {r['Your Value']} ({r['Status']}, Ref: {r['Reference Range']})"
            )
        brief_lines.append("")
        brief_lines.append("Recent Check-Ins:")
        for c in checkins[-5:]:
            brief_lines.append(
                f"- {c['checkin_date']}: {c['severity']}/5 | {c['adherence']} | {c['note']}"
            )
        brief_text = "\n".join(brief_lines)
        st.text_area("Brief", value=brief_text, height=240)
        st.download_button(
            "Download Brief (.txt)",
            data=brief_text,
            file_name=f"{user_id}_brief.txt",
        )
        with st.expander("Reference Dataset"):
            st.dataframe(load_reference_dataset(), use_container_width=True, hide_index=True)
