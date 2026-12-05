from datetime import date, datetime
import pandas as pd
import streamlit as st
from analyzer import analyze_medical_note, answer_patient_question, extract_text_from_upload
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

st.set_page_config(page_title="MediGuide AI", page_icon="🩺", layout="centered")
init_db()

with st.sidebar:
    st.title("🩺 MediGuide AI")
    st.caption("Clear Report Guide & Follow-Up Helper")

    account_choice = st.selectbox("Account", ["demo_patient", "private_user_2", "Create / Custom ID"])
    if account_choice == "Create / Custom ID":
        raw_uid = st.text_input("Custom User ID", value="patient_3").strip() or "patient_3"
        default_pin_hint = ""
    else:
        raw_uid = account_choice
        default_pin_hint = "1234" if raw_uid == "demo_patient" else "5678"

    pin_input = st.text_input(
        "PIN (demo: 1234 | user2: 5678)",
        value=default_pin_hint,
        type="password",
        max_chars=8,
    )
    unlocked, auth_msg = verify_or_register_user(raw_uid, pin_input)
    if unlocked:
        st.success(auth_msg)
    else:
        st.error(auth_msg)
        st.stop()

    user_id = raw_uid
    language = st.radio("Language / ಭಾಷೆ", ["English", "Kannada"], horizontal=True)

    plan = get_plan(user_id)
    try:
        due = datetime.strptime(plan["follow_up_date"], "%Y-%m-%d").date()
        days_left = (due - date.today()).days
        if days_left < 0:
            st.error(f"Follow-up reached ({abs(days_left)} d ago)")
        elif days_left == 0:
            st.warning("Follow-up is TODAY")
        elif days_left <= 3:
            st.warning(f"Follow-up due soon ({days_left} d)")
        else:
            st.info(f"Next review in {days_left} days ({due})")
    except Exception:
        pass

    st.divider()
    st.caption(
        "• Personal details are masked locally before AI calls.\n"
        "• PIN protects each user's saved records.\n"
        "• For understanding only—not a medical diagnosis."
    )

st.title("MediGuide AI")
st.caption("Simple report comparison, direct question answers, recovery tracking, and follow-up brief.")

tab1, tab2, tab3, tab4 = st.tabs([
    "1. Report & Dataset",
    "2. Ask Any Question",
    "3. Daily Log",
    "4. Doctor Brief",
])

with tab1:
    st.subheader("Step 1: Choose or Upload Report")
    sample_choice = st.selectbox("Sample Report", list(SAMPLE_NOTES.keys()))
    uploaded = st.file_uploader(
        "Upload file or photo (.txt, .pdf, .png, .jpg, .jpeg, .webp)",
        type=["txt", "pdf", "png", "jpg", "jpeg", "webp"],
    )
    default_text = extract_text_from_upload(uploaded) if uploaded else SAMPLE_NOTES[sample_choice]
    note_text = st.text_area("Report Text (You can edit before analyzing)", value=default_text, height=180)
    run_btn = st.button("Analyze Report & Compare Dataset", type="primary", use_container_width=True)

    if (
        run_btn
        or "last_analysis" not in st.session_state
        or st.session_state.get("last_note") != note_text
        or st.session_state.get("last_lang") != language
    ):
        st.session_state["last_analysis"] = analyze_medical_note(note_text, language=language)
        st.session_state["last_note"] = note_text
        st.session_state["last_lang"] = language

    analysis = st.session_state["last_analysis"]

    st.divider()
    st.subheader("Step 2: Privacy Check, Dataset Match & Simple Explanation")
    st.caption(f"Mode: **{analysis['mode']}**")

    if analysis["masked_items"]:
        st.success(f"Privacy Mask Active — Removed locally before AI: {', '.join(analysis['masked_items'])}")
        with st.expander("See Redacted Text Sent to AI"):
            st.code(analysis["redacted_text"])

    if analysis["lab_rows"]:
        st.markdown("**Lab Values vs. 20-Marker Reference Dataset**")
        df_labs = pd.DataFrame(analysis["lab_rows"])[["Marker", "Your Value", "Reference Range", "Status"]]
        st.dataframe(df_labs, use_container_width=True, hide_index=True)
    else:
        st.info("No numeric lab markers from the 20-marker dataset were found in this text.")

    if analysis["time_cues"]:
        st.info(f"Follow-Up Timing Found: **{', '.join(analysis['time_cues'])}**")

    st.markdown(analysis["summary"])

    if analysis["actions"]:
        st.markdown("**Quick Action Checklist Items**")
        for idx, act in enumerate(analysis["actions"]):
            c1, c2 = st.columns([5, 1])
            c1.write(f"• {act}")
            if c2.button("Add", key=f"add_act_{idx}"):
                add_checklist_item(user_id, act)
                st.toast("Added to checklist")

with tab2:
    st.subheader("Ask Any Question About Your Report")
    st.caption("Type any question in your own words—no chat loop, direct answer every time.")

    preset_q = st.selectbox(
        "Or pick a quick question",
        [
            "Custom question below",
            "What does my Hemoglobin value mean?",
            "Why should I not stop my plan early?",
            "When should I take my medicine and do my follow-up?",
        ],
    )
    question_input = st.text_input(
        "Your Question",
        value="" if preset_q == "Custom question below" else preset_q,
        placeholder="Example: What is my Vitamin B12 status and when is my next test?",
    )
    if st.button("Get Direct Answer", type="primary", use_container_width=True):
        st.session_state["direct_answer"] = answer_patient_question(
            question=question_input,
            raw_text=st.session_state.get("last_note", note_text),
            lab_rows=analysis["lab_rows"],
            language=language,
        )

    if "direct_answer" in st.session_state:
        st.divider()
        st.markdown(st.session_state["direct_answer"])

with tab3:
    st.subheader(f"Daily Check-In ({user_id})")
    with st.form("checkin_form", clear_on_submit=True):
        c_date = st.date_input("Date", value=date.today())
        severity = st.slider("Symptom Severity (1 = Mild, 5 = Severe)", 1, 5, 3)
        adherence = st.selectbox("Followed Doctor's Plan Today?", ["Yes", "Partly", "No"])
        note = st.text_input("Short Note (energy, comfort, or side effects)")
        if st.form_submit_button("Save Check-In", type="primary", use_container_width=True):
            add_checkin(user_id, c_date.isoformat(), severity, adherence, note)
            st.success("Check-in saved")

    rows = get_checkins(user_id)
    if rows:
        df_c = pd.DataFrame(rows)
        st.line_chart(df_c.set_index("checkin_date")["severity"], height=200)
        st.dataframe(df_c[["checkin_date", "severity", "adherence", "note"]], use_container_width=True, hide_index=True)
    else:
        st.info("No check-ins saved yet for this account.")

with tab4:
    st.subheader("Follow-Up Plan & Checklist")
    with st.form("plan_form"):
        p_name = st.text_input("Patient Name", value=plan["patient_name"])
        c_name = st.text_input("Doctor / Clinic", value=plan["clinic_name"])
        f_date = st.date_input("Target Follow-Up Date", value=datetime.strptime(plan["follow_up_date"], "%Y-%m-%d").date())
        r_note = st.text_input("Follow-Up Goal", value=plan["reminder_note"])
        if st.form_submit_button("Save Plan", use_container_width=True):
            save_plan(user_id, p_name, c_name, f_date.isoformat(), r_note)
            st.success("Plan saved")

    new_task = st.text_input("New Checklist Item")
    if st.button("Add Checklist Item", use_container_width=True):
        add_checklist_item(user_id, new_task)
        st.rerun()

    for it in get_checklist(user_id):
        checked = st.checkbox(it["item"], value=bool(it["done"]), key=f"chk_{it['id']}")
        if checked != bool(it["done"]):
            toggle_checklist_item(it["id"], checked)

    st.divider()
    st.subheader("Doctor Follow-Up Brief")
    checkins = get_checkins(user_id)
    brief_lines = [
        f"MEDIGUIDE AI — FOLLOW-UP BRIEF ({date.today().isoformat()})",
        f"Account: {user_id} | Patient: {plan['patient_name'] or 'N/A'} | Clinic: {plan['clinic_name'] or 'N/A'}",
        f"Target Follow-Up Date: {plan['follow_up_date']} | Goal: {plan['reminder_note']}",
        "",
        "1. LAB DATASET COMPARISON:",
    ]
    for r in analysis["lab_rows"]:
        brief_lines.append(f"   - {r['Marker']}: {r['Your Value']} ({r['Status']}, Ref: {r['Reference Range']})")
    brief_lines.append("")
    brief_lines.append("2. RECENT CHECK-INS:")
    for c in checkins[-5:]:
        brief_lines.append(f"   - {c['checkin_date']}: Severity {c['severity']}/5 | Followed Plan: {c['adherence']} | {c['note']}")
    brief_lines.append("")
    brief_lines.append("3. CHECKLIST:")
    for it in get_checklist(user_id):
        brief_lines.append(f"   - [{'x' if it['done'] else ' '}] {it['item']}")

    brief_text = "\n".join(brief_lines)
    st.text_area("Copy or Review Brief", value=brief_text, height=240)
    st.download_button(
        "Download Follow-Up Brief (.txt)",
        data=brief_text,
        file_name=f"{user_id}_followup_brief.txt",
        use_container_width=True,
    )

    with st.expander("View All 20 Reference Markers"):
        st.dataframe(load_reference_dataset(), use_container_width=True, hide_index=True)
