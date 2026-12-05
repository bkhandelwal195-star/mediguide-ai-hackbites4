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

st.set_page_config(page_title="MediGuide AI", page_icon="🩺", layout="wide")
init_db()

UI_TEXT = {
    "English": {
        "subtitle": "Simple report explanation, direct answers, recovery tracking, and doctor brief.",
        "tabs": ["1. Report & Results", "2. Ask Any Question", "3. Daily Log", "4. Doctor Brief"],
        "upload_hdr": "Upload Your Report or Pick a Sample",
        "sample_lbl": "Sample Report",
        "upload_lbl": "Upload report file or photo (.txt, .pdf, .png, .jpg)",
        "text_lbl": "Report Text (Auto-filled on upload; you can edit)",
        "analyze_btn": "Analyze Report Now",
        "ready_banner": "Analysis Ready — Your Key Health Takeaways Are Shown Below",
        "plain_hdr": "What Your Report Means in Simple Words",
        "privacy_ok": "Privacy Mask Active — Personal details hidden before AI:",
        "table_hdr": "Full Lab Value Comparison (20-Marker Dataset)",
        "ask_hdr": "Ask Any Question in Simple Words",
        "ask_sub": "Tap a quick question or type your own below.",
        "ask_btn": "Get Simple Answer",
        "log_hdr": "Daily Recovery & Medicine Log",
        "save_log": "Save Today's Check-In",
        "brief_hdr": "Doctor Follow-Up Brief",
        "dl_brief": "Download Follow-Up Brief (.txt)",
    },
    "Kannada": {
        "subtitle": "ಸರಳ ವರದಿ ವಿವರಣೆ, ನೇರ ಪ್ರಶ್ನೋತ್ತರ, ದೈನಂದಿನ ಆರೋಗ್ಯ ದಾಖಲೆ ಮತ್ತು ವೈದ್ಯರ ಸಾರಾಂಶ.",
        "tabs": ["1. ವರದಿ ಮತ್ತು ಫಲಿತಾಂಶ", "2. ಪ್ರಶ್ನೆ ಕೇಳಿ", "3. ದೈನಂದಿನ ದಾಖಲೆ", "4. ವೈದ್ಯರ ಸಾರಾಂಶ"],
        "upload_hdr": "ನಿಮ್ಮ ವರದಿಯನ್ನು ಅಪ್‌ಲೋಡ್ ಮಾಡಿ ಅಥವಾ ಮಾದರಿ ಆಯ್ಕೆಮಾಡಿ",
        "sample_lbl": "ಮಾದರಿ ವರದಿ",
        "upload_lbl": "ವರದಿ ಫೈಲ್ ಅಥವಾ ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ (.txt, .pdf, .png, .jpg)",
        "text_lbl": "ವರದಿಯ ಪಠ್ಯ (ಅಪ್‌ಲೋಡ್ ಮಾಡಿದ ತಕ್ಷಣ ತುಂಬುತ್ತದೆ)",
        "analyze_btn": "ಈಗಲೇ ವರದಿ ವಿಶ್ಲೇಷಿಸಿ",
        "ready_banner": "ವಿಶ್ಲೇಷಣೆ ಸಿದ್ಧವಾಗಿದೆ — ನಿಮ್ಮ ಮುಖ್ಯ ಆರೋಗ್ಯ ವಿವರಗಳು ಕೆಳಗಿವೆ",
        "plain_hdr": "ಸರಳ ಕನ್ನಡದಲ್ಲಿ ನಿಮ್ಮ ವರದಿಯ ಅರ್ಥ",
        "privacy_ok": "ಗೌಪ್ಯತೆ ರಕ್ಷಣೆ ಸಕ್ರಿಯ — ವೈಯಕ್ತಿಕ ವಿವರಗಳನ್ನು ಮರೆಮಾಡಲಾಗಿದೆ:",
        "table_hdr": "ಸಂಪೂರ್ಣ ಲ್ಯಾಬ್ ಮೌಲ್ಯಗಳ ಹೋಲಿಕೆ (20-ಪರೀಕ್ಷೆಗಳ ಪಟ್ಟಿ)",
        "ask_hdr": "ನಿಮ್ಮ ವರದಿಯ ಬಗ್ಗೆ ಸರಳವಾಗಿ ಪ್ರಶ್ನೆ ಕೇಳಿ",
        "ask_sub": "ಕೆಳಗಿನ ಪ್ರಶ್ನೆ ಆಯ್ಕೆಮಾಡಿ ಅಥವಾ ನಿಮ್ಮದೇ ಪ್ರಶ್ನೆ ಬರೆಯಿರಿ.",
        "ask_btn": "ಸರಳ ಉತ್ತರ ಪಡೆಯಿರಿ",
        "log_hdr": "ದೈನಂದಿನ ಚೇತರಿಕೆ ಮತ್ತು ಮಾತ್ರೆ ದಾಖಲೆ",
        "save_log": "ಇಂದಿನ ದಾಖಲೆ ಉಳಿಸಿ",
        "brief_hdr": "ವೈದ್ಯರ ಭೇಟಿ ಸಾರಾಂಶ",
        "dl_brief": "ವೈದ್ಯರ ಸಾರಾಂಶ ಡೌನ್‌ಲೋಡ್ ಮಾಡಿ (.txt)",
    },
}

STATUS_KN = {
    "Below Reference Range": "ಸಾಮಾನ್ಯ ಮಟ್ಟಕ್ಕಿಂತ ಕಡಿಮೆ (Low)",
    "Above Reference Range": "ಸಾಮಾನ್ಯ ಮಟ್ಟಕ್ಕಿಂತ ಹೆಚ್ಚು (High)",
    "Within Reference Range": "ಸಾಮಾನ್ಯ ಮಟ್ಟದಲ್ಲಿದೆ (Normal)",
}

# --- Sidebar ---
with st.sidebar:
    st.title("🩺 MediGuide AI")
    language = st.radio("Language / ಭಾಷೆ", ["English", "Kannada"], horizontal=True)
    T = UI_TEXT[language]

    account_choice = st.selectbox("Account / ಖಾತೆ", ["demo_patient", "private_user_2", "Create / Custom ID"])
    if account_choice == "Create / Custom ID":
        raw_uid = st.text_input("Custom User ID", value="patient_3").strip() or "patient_3"
        default_pin = ""
    else:
        raw_uid = account_choice
        default_pin = "1234" if raw_uid == "demo_patient" else "5678"

    pin_input = st.text_input("PIN (demo: 1234 | user2: 5678)", value=default_pin, type="password", max_chars=8)
    unlocked, auth_msg = verify_or_register_user(raw_uid, pin_input)
    if not unlocked:
        st.error(auth_msg)
        st.stop()
    st.success(auth_msg)

    user_id = raw_uid
    plan = get_plan(user_id)
    try:
        due = datetime.strptime(plan["follow_up_date"], "%Y-%m-%d").date()
        days_left = (due - date.today()).days
        if days_left <= 3:
            st.warning(f"Follow-up due in {max(days_left, 0)} days ({due})")
        else:
            st.info(f"Next review in {days_left} days ({due})")
    except Exception:
        pass

    st.divider()
    st.caption(
        "• ವೈಯಕ್ತಿಕ ವಿವರಗಳನ್ನು ಸ್ಥಳೀಯವಾಗಿ ಮರೆಮಾಡಲಾಗುತ್ತದೆ.\n• ಇದು ವೈದ್ಯಕೀಯ ರೋಗನಿರ್ಣಯವಲ್ಲ."
        if language == "Kannada"
        else "• Personal details are masked locally before AI calls.\n• Simple guide only—not a medical diagnosis."
    )

st.title("🩺 MediGuide AI")
st.caption(T["subtitle"])

tab1, tab2, tab3, tab4 = st.tabs(T["tabs"])

# --- TAB 1: UPLOAD -> AUTO-ANALYZE -> IMMEDIATE TOP RESULTS ---
with tab1:
    # Top Upload / Input Bar (Compact so results appear immediately without scrolling)
    with st.container(border=True):
        st.subheader(T["upload_hdr"])
        c_up1, c_up2 = st.columns([1, 1])
        with c_up1:
            sample_choice = st.selectbox(T["sample_lbl"], list(SAMPLE_NOTES.keys()))
        with c_up2:
            uploaded = st.file_uploader(
                T["upload_lbl"],
                type=["txt", "pdf", "png", "jpg", "jpeg", "webp"],
            )

        upload_sig = f"{uploaded.name}_{uploaded.size}" if uploaded is not None else f"sample_{sample_choice}"
        if st.session_state.get("active_source_sig") != upload_sig:
            st.session_state["active_source_sig"] = upload_sig
            st.session_state["editor_note_text"] = (
                extract_text_from_upload(uploaded) if uploaded is not None else SAMPLE_NOTES[sample_choice]
            )
            st.session_state["auto_just_uploaded"] = True

        with st.expander(T["text_lbl"], expanded=False):
            note_text = st.text_area(
                T["text_lbl"],
                value=st.session_state.get("editor_note_text", SAMPLE_NOTES[sample_choice]),
                height=140,
                label_visibility="collapsed",
            )
            st.session_state["editor_note_text"] = note_text

        note_text = st.session_state.get("editor_note_text", SAMPLE_NOTES[sample_choice])
        run_btn = st.button(T["analyze_btn"], type="primary", use_container_width=True)

    # Auto-run immediately when uploaded/changed OR when Analyze button is clicked
    if (
        run_btn
        or st.session_state.pop("auto_just_uploaded", False)
        or "last_analysis" not in st.session_state
        or st.session_state.get("last_note") != note_text
        or st.session_state.get("last_lang") != language
    ):
        st.session_state["last_analysis"] = analyze_medical_note(note_text, language=language)
        st.session_state["last_note"] = note_text
        st.session_state["last_lang"] = language

    analysis = st.session_state["last_analysis"]

    # Immediate Results Card right below (visible without scrolling!)
    st.success(f"✅ {T['ready_banner']}")

    if analysis["masked_items"]:
        st.info(f"🔒 {T['privacy_ok']} **{', '.join(analysis['masked_items'])}**")

    st.subheader(T["plain_hdr"])
    if analysis["lab_rows"]:
        cols = st.columns(min(len(analysis["lab_rows"]), 3))
        for idx, r in enumerate(analysis["lab_rows"]):
            status_disp = STATUS_KN.get(r["Status"], r["Status"]) if language == "Kannada" else r["Status"]
            meaning_disp = r["Kannada Meaning"] if language == "Kannada" else r["Plain Meaning"]
            with cols[idx % 3]:
                with st.container(border=True):
                    st.markdown(f"**{r['Marker']}**: `{r['Your Value']}`")
                    if "Below" in r["Status"] or "Above" in r["Status"]:
                        st.warning(status_disp)
                    else:
                        st.success(status_disp)
                    st.write(meaning_disp)

    st.markdown(analysis["summary"])

    with st.expander(T["table_hdr"], expanded=False):
        if analysis["lab_rows"]:
            df_labs = pd.DataFrame(analysis["lab_rows"])[["Marker", "Your Value", "Reference Range", "Status"]]
            if language == "Kannada":
                df_labs["Status"] = df_labs["Status"].map(lambda s: STATUS_KN.get(s, s))
            st.dataframe(df_labs, use_container_width=True, hide_index=True)
        with st.expander("View Redacted Text Sent to AI"):
            st.code(analysis["redacted_text"])

# --- TAB 2: DIRECT QUESTION & SIMPLE ANSWER ---
with tab2:
    st.subheader(T["ask_hdr"])
    st.caption(T["ask_sub"])

    presets = (
        [
            "ನನ್ನ ವರದಿಯನ್ನು ಸರಳ ಕನ್ನಡದಲ್ಲಿ ವಿವರಿಸಿ",
            "ನಾನು ಮಾತ್ರೆಗಳನ್ನು ಮಧ್ಯದಲ್ಲಿ ಏಕೆ ನಿಲ್ಲಿಸಬಾರದು?",
            "ನನ್ನ ಹಿಮೋಗ್ಲೋಬಿನ್ ಕಡಿಮೆ ಇರುವುದೇಕೆ?",
        ]
        if language == "Kannada"
        else [
            "Explain my report in simple everyday words",
            "Why is my Hemoglobin low and why should I not stop early?",
            "When and how should I take my medicines?",
        ]
    )
    chosen_preset = st.selectbox("Quick Questions / ತ್ವರಿತ ಪ್ರಶ್ನೆಗಳು", ["Custom question below"] + presets)
    custom_q = st.text_input(
        "Your Question / ನಿಮ್ಮ ಪ್ರಶ್ನೆ",
        value="" if chosen_preset == "Custom question below" else chosen_preset,
    )
    if st.button(T["ask_btn"], type="primary") and custom_q.strip():
        ans = answer_patient_question(
            question=custom_q.strip(),
            raw_text=st.session_state.get("last_note", ""),
            lab_rows=analysis["lab_rows"],
            language=language,
        )
        with st.container(border=True):
            st.markdown(ans)

# --- TAB 3: DAILY LOG ---
with tab3:
    st.subheader(f"{T['log_hdr']} ({user_id})")
    with st.form("checkin_form", clear_on_submit=True):
        c1, c2, c3 = st.columns(3)
        c_date = c1.date_input("Date / ದಿನಾಂಕ", value=date.today())
        severity = c2.slider("Symptom Level (1=Mild, 5=High)", 1, 5, 3)
        adherence = c3.selectbox("Took Medicines Today?", ["Yes", "Partly", "No"])
        note = st.text_input("Short Note / ಟಿಪ್ಪಣಿ")
        if st.form_submit_button(T["save_log"], type="primary"):
            add_checkin(user_id, c_date.isoformat(), severity, adherence, note)
            st.success("Saved! / ಉಳಿಸಲಾಗಿದೆ!")

    rows = get_checkins(user_id)
    if rows:
        df_c = pd.DataFrame(rows)
        st.line_chart(df_c.set_index("checkin_date")["severity"], height=200)
        st.dataframe(df_c[["checkin_date", "severity", "adherence", "note"]], use_container_width=True, hide_index=True)

# --- TAB 4: DOCTOR BRIEF ---
with tab4:
    st.subheader(T["brief_hdr"])
    checkins = get_checkins(user_id)
    brief_lines = [
        f"MEDIGUIDE AI — FOLLOW-UP BRIEF ({date.today().isoformat()})",
        f"Account: {user_id} | Follow-Up Date: {plan['follow_up_date']}",
        "",
        "1. LAB COMPARISON:",
    ]
    for r in analysis["lab_rows"]:
        brief_lines.append(f"   - {r['Marker']}: {r['Your Value']} ({r['Status']}, Normal: {r['Reference Range']})")
    brief_lines.append("")
    brief_lines.append("2. RECENT DAILY CHECK-INS:")
    for c in checkins[-5:]:
        brief_lines.append(f"   - {c['checkin_date']}: Level {c['severity']}/5 | Followed Plan: {c['adherence']} | {c['note']}")

    brief_text = "\n".join(brief_lines)
    st.text_area("Summary for Doctor", value=brief_text, height=240)
    st.download_button(T["dl_brief"], data=brief_text, file_name=f"{user_id}_followup_brief.txt", type="primary")
