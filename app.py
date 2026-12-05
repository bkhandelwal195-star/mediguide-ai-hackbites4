from datetime import date
import pandas as pd
import streamlit as st
from analyzer import analyze_medical_note, answer_patient_question, extract_text_from_upload
from db import (
    add_checkin,
    get_checkins,
    get_plan,
    init_db,
    verify_or_register_user,
)
from reference_labs import SAMPLE_NOTES, load_reference_dataset

st.set_page_config(page_title="MediGuide AI", page_icon="🩺", layout="centered")
init_db()

st.markdown(
    """
    <style>
    .block-container {max-width: 760px; padding-top: 1.1rem; padding-bottom: 2.2rem;}
    .hero-banner {
        background: linear-gradient(135deg, #134e4a 0%, #1e3a8a 100%);
        color: #ffffff;
        padding: 16px 18px;
        border-radius: 12px;
        margin-bottom: 12px;
    }
    .hero-banner h2 {margin: 0 0 4px 0; font-size: 1.3rem; color: #ffffff;}
    .hero-banner p {margin: 0; font-size: 0.9rem; color: #dbeafe;}
    </style>
    """,
    unsafe_allow_html=True,
)

UI = {
    "English": {
        "title": "MediGuide AI",
        "sub": "Upload a report or document, see clear results right away, and tap if anything is unclear.",
        "tabs": ["Report", "Ask Inline", "Profile & Logs"],
        "upload_lbl": "Upload report, multi-page PDF, study PDF, or photo (.txt, .pdf, .png, .jpg, .webp)",
        "sample_lbl": "Or pick a sample to test",
        "analyze_btn": "Analyze Now",
        "uploaded_ok": "Uploaded:",
        "results_ok": "Done! Here is what was found:",
        "plain_hdr": "Everyday Words vs. Doctor Details",
        "ask_title": "Don't understand? Tap here to ask",
        "ask_btn": "Get Answer",
        "profile_hdr": "Account & Saved Activity",
    },
    "Kannada": {
        "title": "MediGuide AI",
        "sub": "ವರದಿ ಅಥವಾ ದಾಖಲೆ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ, ತಕ್ಷಣ ಫಲಿತಾಂಶ ನೋಡಿ, ಅರ್ಥವಾಗದಿದ್ದರೆ ಇಲ್ಲೇ ಕೇಳಿ.",
        "tabs": ["ವರದಿ", "ಇಲ್ಲೇ ಕೇಳಿ", "ಪ್ರೊಫೈಲ್ ಮತ್ತು ದಾಖಲೆ"],
        "upload_lbl": "ವರದಿ, ಬಹು-ಪುಟ PDF, ಅಧ್ಯಯನ PDF ಅಥವಾ ಫೋಟೋ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ (.txt, .pdf, .png, .jpg, .webp)",
        "sample_lbl": "ಅಥವಾ ಪರೀಕ್ಷಿಸಲು ಮಾದರಿ ಆರಿಸಿ",
        "analyze_btn": "ಈಗಲೇ ವಿಶ್ಲೇಷಿಸಿ",
        "uploaded_ok": "ಅಪ್‌ಲೋಡ್ ಆಗಿದೆ:",
        "results_ok": "ಸಿದ್ಧವಾಗಿದೆ! ಮುಖ್ಯ ವಿವರಗಳು:",
        "plain_hdr": "ಸರಳ ಮಾತು vs ವೈದ್ಯರ ವಿವರ",
        "ask_title": "ಅರ್ಥವಾಗಲಿಲ್ಲವೇ? ಇಲ್ಲಿ ತಟ್ಟಿ ಕೇಳಿ",
        "ask_btn": "ಉತ್ತರ ಪಡೆಯಿರಿ",
        "profile_hdr": "ಖಾತೆ ಮತ್ತು ಉಳಿಸಿದ ವಿವರಗಳು",
    },
}

STATUS_MAP = {
    "English": {
        "Below Reference Range": "Low",
        "Above Reference Range": "High",
        "Within Reference Range": "Normal",
    },
    "Kannada": {
        "Below Reference Range": "ಕಡಿಮೆ (Low)",
        "Above Reference Range": "ಹೆಚ್ಚು (High)",
        "Within Reference Range": "ಸಾಮಾನ್ಯ (Normal)",
    },
}

with st.sidebar:
    st.markdown("### 🩺 MediGuide AI")
    language = st.radio("Language / ಭಾಷೆ", ["English", "Kannada"], horizontal=True)
    st.caption(
        "• ವೈಯಕ್ತಿಕ ಮಾಹಿತಿಯನ್ನು ಮರೆಮಾಡಿದ ನಂತರವೇ ಹಿನ್ನೆಲೆಯಲ್ಲಿ ವಿಶ್ಲೇಷಿಸಲಾಗುತ್ತದೆ.\n• ಇದು ವೈದ್ಯಕೀಯ ರೋಗನಿರ್ಣಯವಲ್ಲ."
        if language == "Kannada"
        else "• Personal info is masked locally before background AI calls.\n• Educational guide only—not a medical diagnosis."
    )

T = UI[language]

st.markdown(
    f"""
    <div class="hero-banner">
        <h2>🩺 {T['title']}</h2>
        <p>{T['sub']}</p>
    </div>
    """,
    unsafe_allow_html=True,
)

tab_report, tab_ask, tab_profile = st.tabs(T["tabs"])

# --- FRONT SCREEN: FRESH START, NO PRE-LOADED DEMO OR PAST HISTORY ---
with tab_report:
    with st.container(border=True):
        uploaded = st.file_uploader(
            T["upload_lbl"],
            type=["txt", "pdf", "png", "jpg", "jpeg", "webp"],
            key="main_upload_widget",
        )
        sample_choice = st.selectbox(T["sample_lbl"], ["—"] + list(SAMPLE_NOTES.keys()), index=0)

        if uploaded is not None:
            sig = f"upload:{uploaded.name}:{uploaded.size}"
            if st.session_state.get("source_sig") != sig:
                st.session_state["source_sig"] = sig
                st.session_state["report_text_val"] = extract_text_from_upload(uploaded)
                st.session_state["source_label"] = uploaded.name
                st.session_state["analysis_result"] = None
        elif sample_choice != "—":
            sig = f"sample:{sample_choice}"
            if st.session_state.get("source_sig") != sig:
                st.session_state["source_sig"] = sig
                st.session_state["report_text_val"] = SAMPLE_NOTES[sample_choice]
                st.session_state["source_label"] = sample_choice
                st.session_state["analysis_result"] = None

        if st.session_state.get("source_label"):
            st.success(f"✅ {T['uploaded_ok']} **{st.session_state['source_label']}**")

        current_val = st.session_state.get("report_text_val", "")
        with st.expander("View / Edit Extracted Text", expanded=bool(current_val and uploaded is None and sample_choice == "—")):
            edited = st.text_area(
                "Report Text",
                value=current_val,
                height=115,
                placeholder="Paste lab lines, multi-page notes, or study text if needed...",
                label_visibility="collapsed",
            )
            st.session_state["report_text_val"] = edited

        go_btn = st.button(T["analyze_btn"], type="primary", use_container_width=True)

    active_text = st.session_state.get("report_text_val", "").strip()
    if go_btn:
        if not active_text:
            st.warning(
                "Please upload a file or pick a sample first."
                if language == "English"
                else "ಮೊದಲು ಫೈಲ್ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ ಅಥವಾ ಮಾದರಿ ಆರಿಸಿ."
            )
        else:
            try:
                st.session_state["analysis_result"] = analyze_medical_note(active_text, language=language)
                st.session_state["analysis_lang"] = language
            except Exception as exc:
                st.error(f"Could not analyze input cleanly: {exc}")

    result = st.session_state.get("analysis_result")
    if result is not None and st.session_state.get("analysis_lang") != language and active_text:
        try:
            result = analyze_medical_note(active_text, language=language)
            st.session_state["analysis_result"] = result
            st.session_state["analysis_lang"] = language
        except Exception:
            pass

    if result is not None:
        st.success(f"✨ {T['results_ok']} ({result.get('doc_type', 'Document')})")

        if result.get("lab_rows"):
            st.subheader(T["plain_hdr"])
            for row in result["lab_rows"]:
                status_text = STATUS_MAP[language].get(row["Status"], row["Status"])
                with st.container(border=True):
                    st.markdown(f"**{row['Marker']}** — `{status_text}`")
                    st.write(f"**Everyday meaning:** {row.get('Everyday Meaning', row['Plain Meaning'])}")
                    clinical_note = row["Kannada Meaning"] if language == "Kannada" else row["Plain Meaning"]
                    st.caption(
                        f"Doctor / Lab details: {row['Your Value']} (Normal: {row['Reference Range']}) — {clinical_note}"
                    )

        st.markdown(result.get("summary", ""))

        with st.expander("Privacy & Redacted Text Check", expanded=False):
            if result.get("masked_items"):
                st.caption("Modified/masked before background AI: " + ", ".join(result["masked_items"]))
            st.code(result.get("redacted_text", "")[:2500])

        with st.expander(f"💬 {T['ask_title']}", expanded=False):
            quick_prompt = st.selectbox(
                "Quick questions",
                [
                    "What could these results mean in simple words?",
                    "Why should I not stop medicine early?",
                    "Summarize the main points clearly",
                ],
                key="inline_quick_select",
            )
            q_text = st.text_input("Type your question (typos okay)", value=quick_prompt, key="inline_q_box")
            if st.button(T["ask_btn"], key="inline_submit_btn"):
                if not q_text.strip():
                    st.warning("Type a question first.")
                else:
                    try:
                        ans = answer_patient_question(q_text.strip(), active_text, result.get("lab_rows", []), language=language)
                        st.markdown(ans)
                    except Exception as exc:
                        st.error(f"Could not answer right now: {exc}")

# --- DEDICATED INLINE ASK VIEW ---
with tab_ask:
    st.subheader(f"💬 {T['ask_title']}")
    txt_for_ask = st.session_state.get("report_text_val", "").strip()
    rows_for_ask = (st.session_state.get("analysis_result") or {}).get("lab_rows", [])
    if not txt_for_ask:
        st.info("Upload or select a report/document on the **Report** tab first.")
    else:
        tab2_question = st.text_input("Ask anything (typos okay)", placeholder="e.g. Why is my hemoglobn low or what does this study pdf say?", key="tab2_input")
        if st.button(T["ask_btn"], type="primary", key="tab2_btn"):
            if tab2_question.strip():
                try:
                    ans = answer_patient_question(tab2_question.strip(), txt_for_ask, rows_for_ask, language=language)
                    with st.container(border=True):
                        st.markdown(ans)
                except Exception as exc:
                    st.error(f"Could not answer right now: {exc}")

# --- PROFILE & SAVED LOGS (KEPT OFF THE FRONT SCREEN) ---
with tab_profile:
    st.subheader(T["profile_hdr"])
    acc_name = st.selectbox("Account", ["demo_patient", "private_user_2"])
    acc_pin = st.text_input("PIN", value="1234" if acc_name == "demo_patient" else "5678", type="password", max_chars=8)
    is_ok, auth_text = verify_or_register_user(acc_name, acc_pin)
    if not is_ok:
        st.error(auth_text)
    else:
        st.success(auth_text)
        plan_info = get_plan(acc_name)
        st.caption(f"Follow-up date: {plan_info['follow_up_date']} • {plan_info['reminder_note']}")

        with st.form("profile_log_form", clear_on_submit=True):
            c1, c2 = st.columns(2)
            sev_val = c1.slider("Symptom level (1–5)", 1, 5, 3)
            adh_val = c2.selectbox("Followed plan?", ["Yes", "Partly", "No"])
            note_val = st.text_input("Note")
            if st.form_submit_button("Save Log"):
                add_checkin(acc_name, date.today().isoformat(), sev_val, adh_val, note_val)
                st.success("Saved")

        saved_rows = get_checkins(acc_name)
        if saved_rows:
            st.dataframe(pd.DataFrame(saved_rows)[["checkin_date", "severity", "adherence", "note"]], use_container_width=True, hide_index=True)

        brief_out = "\n".join(
            f"{item['checkin_date']}: severity {item['severity']}/5 ({item['adherence']}) - {item['note']}"
            for item in saved_rows[-5:]
        )
        st.download_button("Download Brief (.txt)", data=brief_out or "No logs yet.", file_name=f"{acc_name}_brief.txt")
        with st.expander("20-Marker Reference Table"):
            st.dataframe(load_reference_dataset(), use_container_width=True, hide_index=True)
