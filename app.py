import json
import streamlit as st
from analyzer import (
    analyze_health_input,
    answer_in_thread,
    extract_text_from_upload,
    run_self_checks,
    translate_text_for_display,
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

st.set_page_config(page_title="MediGuide AI — Health Workspace & Profile", layout="wide")
init_db()

if "self_check_issues" not in st.session_state:
    st.session_state["self_check_issues"] = run_self_checks()
if "user" not in st.session_state:
    st.session_state["user"] = None
if "page" not in st.session_state:
    st.session_state["page"] = "new"  # "new" | "profile"
if "active_record_id" not in st.session_state:
    st.session_state["active_record_id"] = None
if "upload_counter" not in st.session_state:
    st.session_state["upload_counter"] = 0


def _go_new_check():
    st.session_state["page"] = "new"
    st.session_state["active_record_id"] = None
    st.session_state["upload_counter"] += 1


def _go_profile(record_id: int | None = None):
    st.session_state["page"] = "profile"
    if record_id is not None:
        st.session_state["active_record_id"] = record_id


def _render_login_screen():
    st.title("MediGuide AI")
    st.caption("Private Health Vault & Care Chat • Educational Aid Only (Not a Medical Diagnosis)")

    if st.session_state.get("self_check_issues"):
        st.warning("Self-check notice: " + " | ".join(st.session_state["self_check_issues"]))

    col_g, col_e = st.columns(2)

    with col_g:
        st.subheader("Continue with Google")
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
                st.session_state["page"] = "new"
                st.session_state["active_record_id"] = None
                st.rerun()
            except Exception as exc:
                st.error(str(exc))

    with col_e:
        st.subheader("Sign In / Sign Up with Email & PIN")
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
                st.session_state["page"] = "new"
                st.session_state["active_record_id"] = None
                st.rerun()
            except Exception as exc:
                st.error(str(exc))


if not st.session_state["user"]:
    _render_login_screen()
    st.stop()

user = st.session_state["user"]
user_id = user["user_id"]

# Top navigation bar (works on mobile & desktop without needing the sidebar arrow)
nav1, nav2, nav3, nav4 = st.columns([2, 2, 1.5, 1.5])
with nav1:
    if st.button(
        "➕ New Health Check" if st.session_state["page"] != "new" else "➕ New Health Check (Active)",
        use_container_width=True,
        type="primary" if st.session_state["page"] == "new" else "secondary",
    ):
        _go_new_check()
        st.rerun()
with nav2:
    if st.button(
        "👤 My Profile & Saved Vault" if st.session_state["page"] != "profile" else "👤 My Profile (Active)",
        use_container_width=True,
        type="primary" if st.session_state["page"] == "profile" else "secondary",
    ):
        _go_profile()
        st.rerun()
with nav3:
    language = st.selectbox(
        "Language",
        ["English", "Kannada"],
        index=0 if user.get("preferred_lang", "English") == "English" else 1,
        key="top_lang_select",
        label_visibility="collapsed",
    )
    if language != user.get("preferred_lang"):
        update_user_language(user_id, language)
        st.session_state["user"]["preferred_lang"] = language
        st.rerun()
with nav4:
    if st.button("Sign Out", use_container_width=True):
        st.session_state["user"] = None
        st.session_state["page"] = "new"
        st.session_state["active_record_id"] = None
        st.rerun()

use_ai = st.toggle("Use Gemini AI (with local fallback)", value=True)
st.caption("Educational comprehension & doctor-visit preparation aid only — not a medical diagnosis or prescription.")


def _render_record_detail(record: dict):
    st.markdown(f"### 📁 {record['title']}")
    st.caption(f"Saved: {record['created_at']} • Category: {record['doc_category']} • Language: {language}")

    triage = record.get("triage") or {}
    if triage.get("banner"):
        banner_show = translate_text_for_display(triage["banner"], language, use_ai=use_ai)
        st.info(f"**{triage.get('level', 'Guidance')}:** {banner_show}")

    if record.get("lab_rows"):
        st.markdown("#### Lab Comparison")
        st.dataframe(
            [
                {
                    "Marker": r["Marker"],
                    "Your Value": r["Your Value"],
                    "Reference Range": r["Reference Range"],
                    "Status": r["Status"],
                }
                for r in record["lab_rows"]
            ],
            use_container_width=True,
        )

    routine_items = record.get("routine_items") or []
    if routine_items:
        st.markdown("#### Daily Care & Follow-Up Checklist")
        updated = False
        for idx, item in enumerate(routine_items):
            task_show = translate_text_for_display(item["task"], language, use_ai=use_ai)
            checked = st.checkbox(
                task_show,
                value=bool(item.get("done", False)),
                key=f"chk_{record['id']}_{idx}_{language}",
            )
            if checked != bool(item.get("done", False)):
                routine_items[idx]["done"] = checked
                updated = True
        if updated:
            update_vault_routine(user_id, record["id"], routine_items)

    brief_payload = {
        "record_title": record["title"],
        "saved_at": record["created_at"],
        "triage": triage,
        "lab_rows": [
            {k: v for k, v in r.items() if k not in ("Plain Meaning", "Kannada Meaning")}
            for r in (record.get("lab_rows") or [])
        ],
        "routine_items": routine_items,
        "questions_to_ask_doctor": triage.get("doctor_questions", []),
        "recent_chat_notes": [
            {"role": m["role"], "content": m["content"][:300]}
            for m in (record.get("messages") or [])[-6:]
        ],
    }
    st.download_button(
        "Download Doctor Visit Brief (JSON)",
        data=json.dumps(brief_payload, indent=2),
        file_name=f"doctor_brief_{record['id']}.json",
        mime="application/json",
    )

    st.divider()
    st.markdown("#### Saved Chat & Doubt Thread")
    for msg in record.get("messages") or []:
        with st.chat_message(msg["role"]):
            if msg.get("attachment_name"):
                st.caption(f"Attachment: {msg['attachment_name']}")
            msg_show = (
                translate_text_for_display(msg["content"], language, use_ai=use_ai)
                if msg["role"] == "assistant"
                else msg["content"]
            )
            st.markdown(msg_show)

    attached = None
    try:
        chat_prompt = st.chat_input(
            "Ask a follow-up (even with typos) or attach a medicine/report photo...",
            accept_file=True,
            file_type=["png", "jpg", "jpeg", "webp", "heic", "heif", "pdf", "txt"],
            key=f"chat_in_{record['id']}",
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
            key=f"chat_att_{record['id']}",
        )
        user_msg_text = (st.chat_input("Ask a follow-up (even with typos)...", key=f"chat_fb_{record['id']}") or "").strip()

    if user_msg_text or attached is not None:
        attach_name = attached.name if attached else ""
        display_user_msg = user_msg_text or ("Uploaded a medicine/report file." if attached else "")
        append_user_message(
            user_id=user_id,
            record_id=record["id"],
            role="user",
            content=display_user_msg,
            attachment_name=attach_name,
        )

        reply_text, f_status = answer_in_thread(
            user_text=user_msg_text,
            chat_history=record.get("messages") or [],
            report_context=record.get("redacted_text") or "",
            lab_rows=record.get("lab_rows") or [],
            attached_file=attached,
            language=language,
            use_ai=use_ai,
        )
        if f_status:
            reply_text = f"{reply_text}\n\n*File status: {f_status}*"

        append_user_message(
            user_id=user_id,
            record_id=record["id"],
            role="assistant",
            content=reply_text,
        )
        st.rerun()


if st.session_state["page"] == "profile":
    st.title("My Profile & Saved Health Vault")
    st.markdown(f"**Name:** {user['display_name']}  |  **Account:** `{user['email']}`  |  **Sign-In:** `{user['auth_provider']}`")

    with st.expander("Vault Backup / Restore (.json)"):
        st.download_button(
            "Download My Vault Backup (.json)",
            data=export_user_vault_snapshot(user_id),
            file_name=f"mediguide_vault_{user_id}.json",
            mime="application/json",
        )
        backup_file = st.file_uploader("Restore Vault Backup", type=["json"], key="profile_vault_restore")
        if backup_file and st.button("Restore Records"):
            try:
                count = import_user_vault_snapshot(user_id, backup_file.getvalue().decode("utf-8"))
                st.success(f"Restored {count} record(s) to your Profile Vault.")
                st.rerun()
            except Exception:
                st.error("Invalid backup file format.")

    trends = get_user_lab_trends(user_id)
    if trends:
        st.markdown("### Saved Lab Trend History")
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

    st.divider()
    st.markdown("### All Saved Searches, Reports & Chats")
    records = list_user_vault_records(user_id)
    if not records:
        st.info("No records saved yet. Run a search or upload on **New Health Check**—it saves here automatically.")
    else:
        for item in records:
            badge = "🩺" if item["is_medical"] else "📄"
            is_selected = st.session_state.get("active_record_id") == item["id"]
            if st.button(
                f"{badge} {item['title']}  •  {item['created_at']}" + ("  [Viewing]" if is_selected else ""),
                key=f"prof_rec_{item['id']}",
                use_container_width=True,
            ):
                st.session_state["active_record_id"] = item["id"]
                st.rerun()

        selected_id = st.session_state.get("active_record_id")
        if selected_id:
            loaded = load_user_vault_record(user_id, selected_id)
            if loaded:
                st.divider()
                _render_record_detail(loaded)

else:
    st.title("MediGuide AI — New Health Check & Search")
    st.info(
        "Every analysis or search you run is **automatically saved to My Profile**. "
        "Whenever you want past reports, trends, or chats, open **My Profile & Saved Vault**."
    )

    u_key = st.session_state["upload_counter"]
    uploaded = st.file_uploader(
        "Upload PDF, image, or TXT file",
        type=["pdf", "png", "jpg", "jpeg", "webp", "heic", "heif", "txt"],
        key=f"new_up_{u_key}",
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
        "Record / Search Title (optional)",
        placeholder="e.g., Fasting Sugar & Thyroid Check",
        key=f"new_title_{u_key}",
    )
    notes_input = st.text_area(
        "Type or paste lab values, medicine schedule, or health question",
        height=130,
        placeholder="e.g., Fasting Blood Glucose 124 mg/dL, TSH 5.4 mIU/L, take tablet after breakfast...",
        key=f"new_notes_{u_key}",
    )

    if st.button("Analyze & Auto-Save to Profile", type="primary"):
        extracted_txt = ""
        extract_note = ""
        if uploaded is not None:
            extracted_txt, extract_note = extract_text_from_upload(uploaded)
            if not extracted_txt.strip():
                extracted_txt = (
                    f"Uploaded image/file ({uploaded.name}) with no readable text extracted automatically. "
                    "Please enter or paste key report values or medicine details below if needed."
                )

        combined_raw = "\n".join(x for x in [notes_input.strip(), extracted_txt.strip()] if x).strip()
        if not combined_raw:
            st.error(
                "ದಯವಿಟ್ಟು ವರದಿ/ಪ್ರಶ್ನೆ ಬರೆಯಿರಿ ಅಥವಾ ಫೈಲ್ ಅಪ್‌ಲೋಡ್ ಮಾಡಿ."
                if language == "Kannada"
                else "Please upload a file or type/paste health notes or a question first."
            )
        else:
            analysis = analyze_health_input(combined_raw, language=language, use_ai=use_ai)
            if extract_note:
                analysis["summary_text"] = f"{analysis['summary_text']}\n\n*{extract_note}*"
            chosen_title = doc_title.strip() or (uploaded.name if uploaded else notes_input.strip()[:45] or "Health Search")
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
                if notes_input.strip():
                    append_user_message(
                        user_id=user_id,
                        record_id=new_rec_id,
                        role="user",
                        content=notes_input.strip(),
                        attachment_name=uploaded.name if uploaded else "",
                    )
                append_user_message(
                    user_id=user_id,
                    record_id=new_rec_id,
                    role="assistant",
                    content=analysis["summary_text"],
                    attachment_name=uploaded.name if uploaded and not notes_input.strip() else "",
                )
            st.success("Saved to **My Profile & Saved Vault**.")
            st.markdown(analysis["summary_text"])
            if st.button("Open Full Record & Chat in My Profile"):
                _go_profile(new_rec_id)
                st.rerun()
