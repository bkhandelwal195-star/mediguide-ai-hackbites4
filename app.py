import json
import streamlit as st
from analyzer import (
    analyze_health_input,
    answer_in_thread,
    extract_text_from_upload,
    run_self_checks,
)
from db import (
    append_user_message,
    create_or_login_user,
    export_user_vault_snapshot,
    get_user_lab_trends,
    import_user_vault_snapshot,
    init_db,
    list_user_vault_records,
    load_user_vault_record,
    save_vault_record,
    update_user_language,
    update_vault_routine,
)

st.set_page_config(page_title="MediGuide AI — Health Vault & Care Chat", layout="wide")
init_db()

if "self_check_issues" not in st.session_state:
    st.session_state["self_check_issues"] = run_self_checks()
if "user" not in st.session_state:
    st.session_state["user"] = None
if "active_record_id" not in st.session_state:
    st.session_state["active_record_id"] = None
if "upload_counter" not in st.session_state:
    st.session_state["upload_counter"] = 0


def _render_login_screen():
    st.title("MediGuide AI")
    st.caption("Private Health Vault, Lab Trend Tracker & Medicine/Doubt Chat • Educational Aid Only (Not a Medical Diagnosis)")

    if st.session_state.get("self_check_issues"):
        st.warning("Self-check notice: " + " | ".join(st.session_state["self_check_issues"]))

    col_g, col_e = st.columns(2)

    with col_g:
        st.subheader("Continue with Google")
        st.write("Sign in with your Google account email to open your private Health Vault and chat history.")
        g_email = st.text_input("Google Account Email", placeholder="you@gmail.com", key="g_email")
        g_name = st.text_input("Display Name (optional)", placeholder="Your Name", key="g_name")
        if st.button("Continue with Google", type="primary", use_container_width=True):
            try:
                user = create_or_login_user(
                    email=g_email,
                    display_name=g_name,
                    pin="google-auth",
                    auth_provider="google",
                )
                st.session_state["user"] = user
                st.session_state["active_record_id"] = None
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

    with col_e:
        st.subheader("Sign In / Sign Up with Email & PIN")
        st.write("Create a PIN-protected workspace where only your saved reports and chats stay visible.")
        e_email = st.text_input("Email Address", placeholder="member@example.com", key="e_email")
        e_name = st.text_input("Full Name", placeholder="Your Name", key="e_name")
        e_pin = st.text_input("4+ Digit Vault PIN", type="password", placeholder="e.g. 4829", key="e_pin")
        if st.button("Enter Private Workspace", use_container_width=True):
            try:
                user = create_or_login_user(
                    email=e_email,
                    display_name=e_name,
                    pin=e_pin,
                    auth_provider="email_pin",
                )
                st.session_state["user"] = user
                st.session_state["active_record_id"] = None
                st.rerun()
            except Exception as exc:
                st.error(str(exc))


if not st.session_state["user"]:
    _render_login_screen()
    st.stop()

user = st.session_state["user"]
user_id = user["user_id"]

with st.sidebar:
    st.markdown(f"### {user['display_name']}")
    st.caption(f"{user['email']} • `{user['auth_provider']}`")

    language = st.selectbox(
        "Language / ಭಾಷೆ",
        ["English", "Kannada"],
        index=0 if user.get("preferred_lang", "English") == "English" else 1,
    )
    if language != user.get("preferred_lang"):
        update_user_language(user_id, language)
        st.session_state["user"]["preferred_lang"] = language

    use_ai = st.toggle("Use Gemini AI (with local fallback)", value=True)

    if st.button("+ New Upload / Health Check", use_container_width=True):
        st.session_state["active_record_id"] = None
        st.session_state["upload_counter"] += 1
        st.rerun()

    st.divider()
    st.markdown("### My Health Vault (DigiLocker)")
    vault_list = list_user_vault_records(user_id)
    if not vault_list:
        st.caption(
            "ನಿಮ್ಮ ವಾಲ್ಟ್ ಇನ್ನೂ ಖಾಲಿಯಾಗಿದೆ. ಮೇಲಿನಿಂದ ವರದಿ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ ಅಥವಾ ಬರೆಯಿರಿ."
            if language == "Kannada"
            else "Your Vault is empty. Upload a report or type health notes to store records here."
        )
    else:
        for item in vault_list:
            badge = "🩺" if item["is_medical"] else "📄"
            label = f"{badge} {item['title']} ({item['created_at']})"
            if st.button(label, key=f"vault_btn_{item['id']}", use_container_width=True):
                st.session_state["active_record_id"] = item["id"]
                st.rerun()

    with st.expander("Vault Backup / Restore"):
        st.download_button(
            "Download My Vault Backup (.json)",
            data=export_user_vault_snapshot(user_id),
            file_name=f"mediguide_vault_{user_id}.json",
            mime="application/json",
            use_container_width=True,
        )
        backup_file = st.file_uploader("Restore Vault Backup", type=["json"], key="vault_restore_up")
        if backup_file and st.button("Restore Records", use_container_width=True):
            try:
                count = import_user_vault_snapshot(user_id, backup_file.getvalue().decode("utf-8"))
                st.success(f"Restored {count} record(s) to your Vault.")
                st.rerun()
            except Exception:
                st.error("Invalid backup file format.")

    st.divider()
    if st.button("Sign Out", use_container_width=True):
        st.session_state["user"] = None
        st.session_state["active_record_id"] = None
        st.rerun()

st.title("MediGuide AI — Personal Health Vault & Chat")
st.caption("Educational comprehension & doctor-visit preparation aid only — not a medical diagnosis or prescription.")

active_id = st.session_state.get("active_record_id")
active_record = load_user_vault_record(user_id, active_id) if active_id else None

if active_id and not active_record:
    st.session_state["active_record_id"] = None
    active_record = None

if not active_record:
    st.subheader(
        "ಹೊಸ ವರದಿ ಅಥವಾ ಔಷಧಿ ವಿವರ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ"
        if language == "Kannada"
        else "Upload a Report or Type Health / Medicine Notes"
    )
    st.info(
        "Example to type or paste: \"Fasting Blood Glucose 124 mg/dL, TSH 5.4 mIU/L, take tablet after breakfast and follow up in 2 weeks.\" "
        "Or upload a genuine medical PDF, photo, or text file below."
    )

    uploader_key = f"main_uploader_{st.session_state['upload_counter']}"
    uploaded = st.file_uploader(
        "Upload PDF, image, or TXT file",
        type=["pdf", "png", "jpg", "jpeg", "webp", "heic", "heif", "txt"],
        key=uploader_key,
    )

    if uploaded is not None:
        size_kb = max(1, round(len(uploaded.getvalue()) / 1024))
        st.success(f"Selected file: **{uploaded.name}** ({size_kb} KB)")
        if uploaded.type and uploaded.type.startswith("image/"):
            try:
                st.image(uploaded, caption="Uploaded preview", width=260)
            except Exception:
                pass

    doc_title = st.text_input(
        "Record Title (optional)",
        placeholder="e.g., Dec Blood Test or Morning Prescription",
        key=f"doc_title_{st.session_state['upload_counter']}",
    )
    notes_input = st.text_area(
        "Or paste / type report text or medicine notes here",
        height=130,
        placeholder="Type report values, symptoms, or medicine schedule here...",
        key=f"notes_input_{st.session_state['upload_counter']}",
    )

    if st.button("Analyze & Save to My Vault", type="primary"):
        extracted_txt = ""
        extract_note = ""
        if uploaded is not None:
            extracted_txt, extract_note = extract_text_from_upload(uploaded)
            if not extracted_txt.strip():
                extracted_txt = (
                    f"Uploaded image/file: {uploaded.name}. "
                    "Please review this attached medical or medicine file and ask follow-up questions in chat."
                )

        combined_raw = "\n".join(x for x in [notes_input.strip(), extracted_txt.strip()] if x).strip()
        if not combined_raw:
            st.error(
                "ದಯವಿಟ್ಟು ವರದಿ ಪಠ್ಯವನ್ನು ಬರೆಯಿರಿ ಅಥವಾ ಫೈಲ್ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ."
                if language == "Kannada"
                else "Please upload a file or type/paste report or medicine notes first."
            )
        else:
            analysis = analyze_health_input(combined_raw, language=language, use_ai=use_ai)
            if extract_note:
                analysis["summary_text"] = f"{analysis['summary_text']}\n\n*{extract_note}*"
            chosen_title = doc_title.strip() or (uploaded.name if uploaded else "Health Note")
            new_rec_id, is_new = save_vault_record(
                user_id=user_id,
                title=chosen_title,
                doc_category=analysis["doc_category"],
                is_medical=analysis["is_medical"],
                redacted_text=analysis["redacted_text"],
                summary_text=analysis["summary_text"],
                triage=analysis["triage"],
                lab_rows=analysis["lab_rows"],
                routine_items=analysis["routine_items"],
            )
            if is_new:
                append_user_message(
                    user_id=user_id,
                    record_id=new_rec_id,
                    role="assistant",
                    content=analysis["summary_text"],
                    attachment_name=uploaded.name if uploaded else "",
                )
            st.session_state["active_record_id"] = new_rec_id
            st.session_state["upload_counter"] += 1
            st.rerun()

else:
    st.subheader(f"📁 {active_record['title']}")
    st.caption(f"Saved: {active_record['created_at']} • Category: {active_record['doc_category']}")

    triage = active_record.get("triage") or {}
    if triage.get("banner"):
        st.info(f"**{triage.get('level', 'Guidance')}:** {triage['banner']}")

    if active_record.get("lab_rows"):
        st.markdown("#### Lab Comparison")
        st.dataframe(
            [
                {
                    "Marker": r["Marker"],
                    "Your Value": r["Your Value"],
                    "Reference Range": r["Reference Range"],
                    "Status": r["Status"],
                }
                for r in active_record["lab_rows"]
            ],
            use_container_width=True,
        )

    trends = get_user_lab_trends(user_id)
    if len(trends) >= 2:
        with st.expander("My Saved Lab History Across Visits"):
            st.dataframe(
                [
                    {
                        "Date": t["recorded_at"],
                        "Marker": t["marker"],
                        "Value": f"{t['value_num']:g} {t['unit']}",
                        "Status": t["status"],
                    }
                    for t in trends
                ],
                use_container_width=True,
            )

    routine_items = active_record.get("routine_items") or []
    if routine_items:
        st.markdown("#### Daily Care & Follow-Up Checklist")
        updated = False
        for idx, item in enumerate(routine_items):
            checked = st.checkbox(
                item["task"],
                value=bool(item.get("done", False)),
                key=f"chk_{active_record['id']}_{idx}",
            )
            if checked != bool(item.get("done", False)):
                routine_items[idx]["done"] = checked
                updated = True
        if updated:
            update_vault_routine(user_id, active_record["id"], routine_items)

    brief_payload = {
        "record_title": active_record["title"],
        "saved_at": active_record["created_at"],
        "triage": triage,
        "lab_rows": [
            {k: v for k, v in r.items() if k not in ("Plain Meaning", "Kannada Meaning")}
            for r in (active_record.get("lab_rows") or [])
        ],
        "routine_items": routine_items,
        "questions_to_ask_doctor": triage.get("doctor_questions", []),
        "recent_chat_notes": [
            {"role": m["role"], "content": m["content"][:300]}
            for m in (active_record.get("messages") or [])[-6:]
        ],
    }
    st.download_button(
        "Download Doctor Visit Brief (JSON)",
        data=json.dumps(brief_payload, indent=2),
        file_name=f"doctor_brief_{active_record['id']}.json",
        mime="application/json",
    )

    st.divider()
    st.markdown("#### Doubt & Medicine Chat Thread")
    for msg in active_record.get("messages") or []:
        with st.chat_message(msg["role"]):
            if msg.get("attachment_name"):
                st.caption(f"Attachment: {msg['attachment_name']}")
            st.markdown(msg["content"])

    attached = None
    try:
        chat_prompt = st.chat_input(
            "Ask a doubt (even with typos) or attach a medicine strip/report photo...",
            accept_file=True,
            file_type=["png", "jpg", "jpeg", "webp", "heic", "heif", "pdf", "txt"],
        )
        if chat_prompt:
            user_msg_text = (getattr(chat_prompt, "text", "") or "").strip()
            files_list = getattr(chat_prompt, "files", None) or []
            attached = files_list[0] if files_list else None
        else:
            user_msg_text = ""
    except TypeError:
        attached = st.file_uploader(
            "Optional: attach medicine strip or report photo",
            type=["png", "jpg", "jpeg", "webp", "heic", "heif", "pdf", "txt"],
            key=f"chat_att_{active_record['id']}",
        )
        user_msg_text = (st.chat_input("Ask a doubt (even with typos)...") or "").strip()

    if user_msg_text or attached is not None:
        attach_name = attached.name if attached else ""
        display_user_msg = user_msg_text or ("Uploaded a medicine/report file." if attached else "")
        append_user_message(
            user_id=user_id,
            record_id=active_record["id"],
            role="user",
            content=display_user_msg,
            attachment_name=attach_name,
        )

        reply_text, f_status = answer_in_thread(
            user_text=user_msg_text,
            chat_history=active_record.get("messages") or [],
            report_context=active_record.get("redacted_text") or "",
            lab_rows=active_record.get("lab_rows") or [],
            attached_file=attached,
            language=language,
            use_ai=use_ai,
        )
        if f_status:
            reply_text = f"{reply_text}\n\n*File status: {f_status}*"

        append_user_message(
            user_id=user_id,
            record_id=active_record["id"],
            role="assistant",
            content=reply_text,
        )
        st.rerun()
