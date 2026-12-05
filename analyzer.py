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

st.set_page_config(
    page_title="MediGuide AI",
    page_icon="🩺",
    layout="wide",
)
init_db()

st.markdown(
    """
    <style>
        .stApp {
            background-color: #f4f7fb;
        }
        .mg-hero {
            background: linear-gradient(135deg, #16243b 0%, #243b61 100%);
            color: #ffffff;
            padding: 22px 26px;
            border-radius: 14px;
            margin-bottom: 16px;
            border: 1px solid rgba(255,255,255,0.12);
        }
        .mg-hero h1 {
            color: #ffffff;
            font-size: 1.65rem;
            margin: 0 0 6px 0;
        }
        .mg-hero p {
            color: #dbeafe;
            margin: 0;
            font-size: 0.98rem;
        }
        .mg-card {
            background-color: #ffffff;
            border: 1px solid #e2e8f0;
            border-radius: 12px;
            padding: 16px 18px;
            margin-bottom: 14px;
            box-shadow: 0 1px 3px rgba(15, 23, 42, 0.04);
        }
        .mg-step-title {
            font-weight: 700;
            color: #16243b;
            margin-bottom: 4px;
        }
    </style>
    """,
    unsafe_allow_html=True,
)

with st.sidebar:
    st.title("🩺 MediGuide AI")
    st.caption("Understand → Ask → Track → Prepare")

    account_choice = st.selectbox(
        "Select Account",
        ["demo_patient", "private_user_2", "Create / Custom ID"],
    )
    if account_choice == "Create / Custom ID":
        raw_uid = st.text_input("Custom User ID", value="patient_3").strip() or "patient_3"
        default_pin_hint = ""
    else:
        raw_uid = account_choice
        default_pin_hint = "1234" if raw_uid == "demo_patient" else "5678"

    pin_input = st.text_input(
        "Account PIN (demo: 1234 | user2: 5678)",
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
    response_mode = st.selectbox(
        "Response Consistency Mode",
        ["Consistent Local + Dataset", "Use Gemini AI (When Key Set)"],
        index=0,
    )
    use_ai = response_mode == "Use Gemini AI (When Key Set)"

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
    st.markdown("**Privacy & Safety Guardrails**")
    st.caption(
        "• PIN-locked per-user SQLite storage.\n"
        "• Local PII redaction strips names, phones & IDs before AI calls.\n"
        "• Educational comprehension aid only—not a medical diagnosis."
    )

st.markdown(
    """
    <div class="mg-hero">
        <h1>MediGuide AI — Making Medical Information Easier to Understand</h1>
        <p>Compare lab markers against a reference dataset, check local privacy redaction, ask grounded follow-up questions, and track care steps.</p>
    </div>
    """,
    unsafe_allow_html=True,
)

c_s1, c_s2, c_s3 = st.columns(3)
with c_s1:
    st.markdown(
        '<div class="mg-card"><div class="mg-step-title">1. Upload or Select</div>'
        "Add a report (.txt, .pdf, .png, .jpg) or sample note and check if it is a report or study material.</div>",
        unsafe_allow_html=True,
    )
with c_s2:
    st.markdown(
        '<div class="mg-card"><div class="mg-step-title">2. Compare & Ask</div>'
        "See reference range status, privacy masking, and ask grounded questions in English or Kannada.</div>",
        unsafe_allow_html=True,
    )
with c_s3:
    st.markdown(
        '<div class="mg-card"><div class="mg-step-title">3. Track & Prepare</div>'
        "Log daily check-ins, checklist items, and download a clean follow-up brief for your doctor.</div>",
        unsafe_allow_html=True,
    )

tab1, tab2, tab3, tab4 = st.tabs([
    "1. Understand & Compare",
    "2. Ask Report Chat",
    "3. Track Progress",
    "4. Follow-Up Brief",
])

with tab1:
    col_in, col_out = st.columns([1, 1.15])
    with col_in:
        st.subheader("Report / Document Input")
        sample_choice = st.selectbox("Load Sample Case", list(SAMPLE_NOTES.keys()))
        uploaded = st.file_uploader(
            "Or upload report / study file / photo (.txt, .pdf, .png, .jpg, .webp)",
            type=["txt", "pdf", "png", "jpg", "jpeg", "webp"],
        )

        upload_sig = None
        if uploaded is not None:
            upload_sig = f"{uploaded.name}:{uploaded.size}"

        if upload_sig and st.session_state.get("last_upload_sig") != upload_sig:
            st.session_state["last_upload_sig"] = upload_sig
            st.session_state["note_text_draft"] = extract_text_from_upload(uploaded)
        elif not upload_sig and "note_text_draft" not in st.session_state:
            st.session_state["note_text_draft"] = SAMPLE_NOTES[sample_choice]

        if not upload_sig and st.session_state.get("last_sample_choice") != sample_choice:
            st.session_state["last_sample_choice"] = sample_choice
            st.session_state["note_text_draft"] = SAMPLE_NOTES[sample_choice]

        note_text = st.text_area(
            "Document Text (Editable)",
            key="note_text_draft",
            height=220,
        )
        run_btn = st.button(
            "Analyze & Compare",
            type="primary",
            use_container_width=True,
        )

    state_key = f"{language}|{use_ai}|{note_text}"
    if run_btn or "analysis_cache" not in st.session_state or st.session_state.get("analysis_key") != state_key:
        st.session_state["analysis_cache"] = analyze_medical_note(
            note_text,
            language=language,
            use_ai=use_ai,
        )
        st.session_state["analysis_key"] = state_key

    analysis = st.session_state["analysis_cache"]

    with col_out:
        st.subheader("Structured Breakdown")
        st.caption(f"Mode: **{analysis['mode']}** | Document Type: **{analysis['doc_type']}**")

        if analysis["masked_items"]:
            st.success(
                f"Privacy Shield Active — Redacted locally before AI: {', '.join(analysis['masked_items'])}"
            )
            with st.expander("View Privacy-Redacted Text"):
                st.code(analysis["redacted_text"])

        if analysis["lab_rows"]:
            st.markdown("**Lab Values vs. Reference Dataset**")
            df_labs = pd.DataFrame(analysis["lab_rows"])[
                ["Marker", "Your Value", "Reference Range", "Status"]
            ]
            st.dataframe(df_labs, use_container_width=True, hide_index=True)

        if analysis["time_cues"]:
            st.info(f"Detected Follow-Up Time Cues: **{', '.join(analysis['time_cues'])}**")

        st.markdown(analysis["summary"])

        if analysis["actions"]:
            st.markdown("**Add Extracted Actions to Checklist**")
            for idx, act in enumerate(analysis["actions"]):
                c1, c2 = st.columns([5, 1])
                c1.write(f"• {act}")
                if c2.button("➕", key=f"add_act_{idx}"):
                    add_checklist_item(user_id, act)
                    st.toast("Added to checklist!")

with tab2:
    st.subheader("Ask About Your Document (Grounded Q&A)")
    st.caption(
        "Answers stay tied to your uploaded text, reference dataset comparison, and general health education."
    )

    chat_key = f"chat_history_{user_id}"
    if chat_key not in st.session_state:
        st.session_state[chat_key] = [
            {
                "role": "assistant",
                "content": "Ask a question about your uploaded document—such as a lab marker meaning, follow-up timeline, or a concept in the text.",
            }
        ]

    for msg in st.session_state[chat_key]:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])

    user_q = st.chat_input("Type your question here...")
    if user_q:
        st.session_state[chat_key].append({"role": "user", "content": user_q})
        with st.chat_message("user"):
            st.markdown(user_q)

        reply = answer_patient_question(
            question=user_q,
            raw_text=st.session_state.get("note_text_draft", ""),
            lab_rows=analysis["lab_rows"],
            language=language,
            use_ai=use_ai,
        )
        st.session_state[chat_key].append({"role": "assistant", "content": reply})
        with st.chat_message("assistant"):
            st.markdown(reply)

with tab3:
    st.subheader(f"Daily Recovery & Adherence Log ({user_id})")
    with st.form("checkin_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        c_date = c1.date_input("Date", value=date.today())
        severity = c2.slider("Symptom Severity (1 = Mild, 5 = Severe)", 1, 5, 3)
        adherence = c3.selectbox("Followed Plan Today?", ["Yes", "Partly", "No"])
        note = st.text_input("Short Note (e.g., energy level, side effects)")
        if st.form_submit_button("Save Daily Check-In", type="primary"):
            add_checkin(user_id, c_date.isoformat(), severity, adherence, note)
            st.success("Check-in saved!")

    rows = get_checkins(user_id)
    if rows:
        df_c = pd.DataFrame(rows)
        st.line_chart(df_c.set_index("checkin_date")["severity"], height=220)
        st.dataframe(
            df_c[["checkin_date", "severity", "adherence", "note"]],
            use_container_width=True,
            hide_index=True,
        )
    else:
        st.info("No check-ins logged for this account yet.")

with tab4:
    col_p, col_b = st.columns([1, 1.1])
    with col_p:
        st.subheader("Follow-Up Plan & Checklist")
        with st.form("plan_form"):
            p_name = st.text_input("Patient Name", value=plan["patient_name"])
            c_name = st.text_input("Doctor / Clinic", value=plan["clinic_name"])
            f_date = st.date_input(
                "Target Follow-Up Date",
                value=datetime.strptime(plan["follow_up_date"], "%Y-%m-%d").date(),
            )
            r_note = st.text_input("Follow-Up Goal", value=plan["reminder_note"])
            if st.form_submit_button("Save Plan"):
                save_plan(user_id, p_name, c_name, f_date.isoformat(), r_note)
                st.success("Follow-up plan saved!")

        new_task = st.text_input("Add Checklist Item")
        if st.button("Add Task"):
            add_checklist_item(user_id, new_task)
            st.rerun()

        items = get_checklist(user_id)
        for it in items:
            checked = st.checkbox(
                it["item"],
                value=bool(it["done"]),
                key=f"chk_{it['id']}",
            )
            if checked != bool(it["done"]):
                toggle_checklist_item(it["id"], checked)

    with col_b:
        st.subheader("Doctor Visit Follow-Up Brief")
        checkins = get_checkins(user_id)
        brief_lines = [
            f"MEDIGUIDE AI — FOLLOW-UP BRIEF ({date.today().isoformat()})",
            f"Account: {user_id} | Patient: {plan['patient_name'] or 'N/A'} | Clinic: {plan['clinic_name'] or 'N/A'}",
            f"Target Follow-Up Date: {plan['follow_up_date']} | Goal: {plan['reminder_note']}",
            "",
            "1. LAB DATASET COMPARISON:",
        ]
        for r in analysis["lab_rows"]:
            brief_lines.append(
                f"   - {r['Marker']}: {r['Your Value']} ({r['Status']}, Ref: {r['Reference Range']})"
            )
        brief_lines.append("")
        brief_lines.append("2. RECENT CHECK-IN TREND:")
        for c in checkins[-5:]:
            brief_lines.append(
                f"   - {c['checkin_date']}: Severity {c['severity']}/5 | Plan Followed: {c['adherence']} | {c['note']}"
            )
        brief_lines.append("")
        brief_lines.append("3. CHECKLIST STATUS:")
        for it in get_checklist(user_id):
            brief_lines.append(f"   - [{'x' if it['done'] else ' '}] {it['item']}")

        brief_text = "\n".join(brief_lines)
        st.text_area("Ready-to-Share Brief", value=brief_text, height=290)
        st.download_button(
            "Download Follow-Up Brief (.txt)",
            data=brief_text,
            file_name=f"{user_id}_followup_brief.txt",
        )

    with st.expander("Inspect Built-In Lab Reference Dataset"):
        st.dataframe(load_reference_dataset(), use_container_width=True, hide_index=True)
