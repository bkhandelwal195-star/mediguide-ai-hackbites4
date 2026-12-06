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

st.set_page_config(page_title="MediGuide AI", layout="wide")
init_db()

if "self_check_issues" not in st.session_state:
    st.session_state["self_check_issues"] = run_self_checks()
if "user" not in st.session_state:
    st.session_state["user"] = None
if "page" not in st.session_state:
    st.session_state["page"] = "new"
if "active_record_id" not in st.session_state:
    st.session_state["active_record_id"] = None
if "upload_counter" not in st.session_state:
    st.session_state["upload_counter"] = 0


def _inject_visual_styles():
    st.markdown(
        """
        <style>
        .mg-hero {
            background: linear-gradient(135deg, #0f4c5c 0%, #1b7f79 100%);
            color: #ffffff;
            padding: 18px 20px;
            border-radius: 18px;
            margin-bottom: 14px;
        }
        .mg-hero h2 {
            margin: 0 0 4px 0;
            color: #ffffff;
            font-size: 1.45rem;
        }
        .mg-hero p {
            margin: 0;
            color: #e6f7f5;
            font-size: 0.92rem;
        }
        .mg-card {
            border: 1px solid rgba(27, 127, 121, 0.25);
            background: rgba(27, 127, 121, 0.05);
            border-radius: 16px;
            padding: 12px 14px;
            margin-bottom: 8px;
            min-height: 104px;
        }
        .mg-card-title {
            font-weight: 700;
            font-size: 0.98rem;
            margin-bottom: 4px;
        }
        .mg-card-desc {
            font-size: 0.84rem;
            opacity: 0.88;
            line-height: 1.35;
        }
        /* Make the top-right profile button circular */
        div[data-testid="stHorizontalBlock"] > div:nth-child(3) button {
            border-radius: 999px !important;
            width: 48px !important;
            height: 48px !important;
            padding: 0 !important;
            font-size: 1.25rem !important;
            line-height: 1 !important;
            margin-left: auto !important;
            display: block !important;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def _go_new_check(preset_notes: str | None = None, preset_title: str | None = None):
    st.session_state["page"] = "new"
    st.session_state["active_record_id"] = None
    st.session_state["upload_counter"] += 1
    u_key = st.session_state["upload_counter"]
    if preset_notes is not None:
        st.session_state[f"new_notes_{u_key}"] = preset_notes
    if preset_title is not None:
        st.session_state[f"new_title_{u_key}"] = preset_title


def _go_profile(record_id: int | None = None):
    st.session_state["page"] = "profile"
    if record_id is not None:
        st.session_state["active_record_id"] = record_id


def _render_login_screen():
    _inject_visual_styles()
    st.markdown(
        """
        <div class="mg-hero">
            <h2>🩺 MediGuide AI</h2>
            <p>Simple health report & medicine helper • Auto-saves to your personal vault</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    if st.session_state.get("self_check_issues"):
        st.warning("Self-check notice: " + " | ".join(st.session_state["self_check_issues"]))

    col_g, col_e = st.columns(2)

    with col_g:
        st.subheader("Quick Google Sign-In")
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
        st.subheader("Email & PIN Vault")
        e_email = st.text_input("Email Address", placeholder="member@example.com", key="e_email")
        e_name = st.text_input("Full Name", placeholder="Your Name", key="e_name")
        e_pin = st.text_input("4+ Digit Vault PIN", type="password", placeholder="e.g. 4829", key="e_pin")
        if st.button("Open Private Vault", use_container_width=True):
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

_inject_visual_styles()
user = st.session_state["user"]
user_id = user["user_id"]

# Top Bar: Left = New Check / Back, Center = Language pill, Right = Circular Profile Button
top_l, top_m, top_r = st.columns([3, 2, 1])
with top_l:
    if st.session_state["page"] == "profile":
        if st.button("← Back to Health Check", type="primary", use_container_width=True):
            _go_new_check()
            st.rerun()
    else:
        st.markdown("**🩺 MediGuide AI** • *Educational Aid Only*")
with top_m:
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
with top_r:
    profile_help = "My Profile & Saved Vault" if st.session_state["page"] != "profile" else "Profile Active"
    if st.button("👤", key="circle_profile_btn", help=profile_help):
        _go_profile()
        st.rerun()

use_ai = st.toggle("Gemini AI Assistant (auto local fallback)", value=True)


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
    st.markdown(
        f"""
        <div class="mg-hero">
            <h2>👤 {user['display_name']} — Saved Health Vault</h2>
            <p>{user['email']} • Sign-in: {user['auth_provider']} • Tap any saved item below to view trends, checklist & chat</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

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
        st.markdown("### 📈 Lab Trend History")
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
    st.markdown("### 🗂️ Saved Checks & Chats")
    records = list_user_vault_records(user_id)
    if not records:
        st.info("No saved checks yet. Tap **← Back to Health Check** to upload a file or enter notes.")
    else:
        for item in records:
            badge = "🩺" if item["is_medical"] else "📄"
            is_selected = st.session_state.get("active_record_id") == item["id"]
            if st.button(
                f"{badge} {item['title']}  •  {item['created_at']}" + ("  [Open]" if is_selected else ""),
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

    st.divider()
    if st.button("Sign Out", use_container_width=True):
        st.session_state["user"] = None
        st.session_state["page"] = "new"
        st.session_state["active_record_id"] = None
        st.rerun()

else:
    st.markdown(
        """
        <div class="mg-hero">
            <h2>Upload Report or Describe Symptoms / Medicines</h2>
            <p>Every check auto-saves to your Profile Vault (tap the circular 👤 button above anytime)</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    u_key = st.session_state["upload_counter"]
    uploaded = st.file_uploader(
        "📎 Upload lab report, prescription, medicine photo, PDF, or TXT",
        type=["pdf", "png", "jpg", "jpeg", "webp", "heic", "heif", "txt"],
        key=f"new_up_{u_key}",
    )
    if uploaded is not None:
        size_kb = max(1, round(len(uploaded.getvalue()) / 1024))
        st.success(f"Selected: **{uploaded.name}** ({size_kb} KB)")
        if uploaded.type and uploaded.type.startswith("image/"):
            try:
                st.image(uploaded, caption="Uploaded preview", width=240)
            except Exception:
                pass

    doc_title = st.text_input(
        "Title (optional)",
        placeholder="e.g., Sugar & Thyroid Report",
        key=f"new_title_{u_key}",
    )
    notes_input = st.text_area(
        "Description / Lab Values / Medicine Timing",
        height=115,
        placeholder="Type or paste values or questions, e.g., Fasting Blood Glucose 124 mg/dL, TSH 5.4 mIU/L, take tablet after food...",
        key=f"new_notes_{u_key}",
    )

    if st.button("Analyze & Save to Profile", type="primary", use_container_width=True):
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
                else "Please upload a file or type a description first."
            )
        else:
            analysis = analyze_health_input(combined_raw, language=language, use_ai=use_ai)
            if extract_note:
                analysis["summary_text"] = f"{analysis['summary_text']}\n\n*{extract_note}*"
            chosen_title = doc_title.strip() or (uploaded.name if uploaded else notes_input.strip()[:45] or "Health Check")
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
            st.success("Saved to your **Profile Vault**.")
            st.markdown(analysis["summary_text"])
            if st.button("Open Full Report & Follow-Up Chat", use_container_width=True):
                _go_profile(new_rec_id)
                st.rerun()

    st.markdown("### ⚡ Quick Feature Cards (Tap to Load & Test)")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(
            """
            <div class="mg-card">
                <div class="mg-card-title">🧪 Lab Range & Triage</div>
                <div class="mg-card-desc">Checks blood sugar, HbA1c, TSH, hemoglobin & vitamin D ranges with doctor questions.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Load Lab Sample", key="card_lab", use_container_width=True):
            _go_new_check(
                preset_title="Fasting Sugar & Thyroid Check",
                preset_notes="Fasting Blood Glucose 124 mg/dL, HbA1c 6.2%, TSH 5.4 mIU/L, Hemoglobin 13.5 g/dL",
            )
            st.rerun()

        st.markdown(
            """
            <div class="mg-card">
                <div class="mg-card-title">🌐 Kannada / English Switch</div>
                <div class="mg-card-desc">Switches explanations, triage notes & checklists between English and Kannada.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Switch to Kannada Demo", key="card_kn", use_container_width=True):
            update_user_language(user_id, "Kannada")
            st.session_state["user"]["preferred_lang"] = "Kannada"
            _go_new_check(
                preset_title="ಕನ್ನಡ ವರದಿ ಪರಿಶೀಲನೆ (Kannada Check)",
                preset_notes="Fasting Blood Glucose 118 mg/dL, take tablet after breakfast, morning walk 30 min",
            )
            st.rerun()

    with c2:
        st.markdown(
            """
            <div class="mg-card">
                <div class="mg-card-title">💊 Medicine & Care Checklist</div>
                <div class="mg-card-desc">Turns medicine timing & care notes into an interactive checklist you can tick off.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Load Medicine Sample", key="card_med", use_container_width=True):
            _go_new_check(
                preset_title="Daily Medicine & Routine",
                preset_notes="Take tablet after breakfast and night dinner, drink water, recheck sugar after 2 weeks",
            )
            st.rerun()

        st.markdown(
            """
            <div class="mg-card">
                <div class="mg-card-title">🛡️ Privacy & Non-Medical Filter</div>
                <div class="mg-card-desc">Masks personal phone/name details and flags non-medical files before analysis.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Test Non-Medical Filter", key="card_filter", use_container_width=True):
            _go_new_check(
                preset_title="Shop Bill / Invoice Filter Check",
                preset_notes="Tax Invoice GSTIN 29ABCDE1234F1Z5 Purchase Order Total Amount Rs 4200",
            )
            st.rerun()
