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
if "page" not in st.session_state:
    st.session_state["page"] = "new"
if "active_record_id" not in st.session_state:
    st.session_state["active_record_id"] = None
if "latest_result" not in st.session_state:
    st.session_state["latest_result"] = None
if "upload_counter" not in st.session_state:
    st.session_state["upload_counter"] = 0

# Start directly in an accessible guest vault so users never hit a login wall first
if "user" not in st.session_state or not st.session_state["user"]:
    st.session_state["user"] = create_or_login_user(
        email="guest@mediguide.local",
        display_name="Guest User",
        pin="0000",
        auth_provider="guest",
    )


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
            min-height: 96px;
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
        /* Circular profile button at top right */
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


def _go_new_check(clear_result: bool = False):
    st.session_state["page"] = "new"
    st.session_state["active_record_id"] = None
    if clear_result:
        st.session_state["latest_result"] = None
        st.session_state["upload_counter"] += 1


def _go_profile(record_id: int | None = None):
    st.session_state["page"] = "profile"
    if record_id is not None:
        st.session_state["active_record_id"] = record_id


def _run_and_save_check(raw_text: str, title: str, lang: str, use_ai: bool, attachment_name: str = ""):
    user_id = st.session_state["user"]["user_id"]
    analysis = analyze_health_input(raw_text, language=lang, use_ai=use_ai)
    new_rec_id, is_new = save_vault_record(
        user_id=user_id,
        title=title,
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
            role="user",
            content=raw_text if not attachment_name else f"{raw_text} [{attachment_name}]".strip(),
            attachment_name=attachment_name,
        )
        append_user_message(
            user_id=user_id,
            record_id=new_rec_id,
            role="assistant",
            content=analysis["summary_text"],
        )
    st.session_state["latest_result"] = {
        "record_id": new_rec_id,
        "title": title,
        "summary_text": analysis["summary_text"],
        "triage": analysis["triage"],
        "lab_rows": analysis["lab_rows"],
        "routine_items": analysis["routine_items"],
    }


_inject_visual_styles()
user = st.session_state["user"]
user_id = user["user_id"]

# Top Bar: Left = Title / Back, Center = Language selector, Right = Circular Profile Button
top_l, top_m, top_r = st.columns([3, 2, 1])
with top_l:
    if st.session_state["page"] == "profile":
        if st.button("← Back to Main", width="stretch"):
            _go_new_check(clear_result=False)
            st.rerun()
    else:
        st.markdown("**🩺 MediGuide AI** • *Free Health Vault*")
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
    profile_help = "Open Profile & Saved Vault" if st.session_state["page"] != "profile" else "Profile Active"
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
            width="stretch",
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
            <h2>👤 {user['display_name']} — Saved Vault</h2>
            <p>{user['email']} • Mode: {user['auth_provider']} • Tap any saved item to view details, checklist & chat</p>
        </div>
        """,
        unsafe_allow_html=True,
    )

    with st.expander("Personal Account / Switch Profile (Optional)"):
        acc_email = st.text_input("Email", placeholder="you@gmail.com", key="prof_acc_email")
        acc_name = st.text_input("Name", placeholder="Your Name", key="prof_acc_name")
        acc_pin = st.text_input("4+ Digit PIN (leave blank for Google quick sign-in)", type="password", key="prof_acc_pin")
        c_g, c_p = st.columns(2)
        with c_g:
            if st.button("Use Google Account", width="stretch"):
                try:
                    switched = create_or_login_user(
                        email=acc_email,
                        display_name=acc_name,
                        pin="google-auth",
                        auth_provider="google",
                    )
                    st.session_state["user"] = switched
                    st.session_state["active_record_id"] = None
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))
        with c_p:
            if st.button("Open PIN Vault", width="stretch"):
                try:
                    switched = create_or_login_user(
                        email=acc_email,
                        display_name=acc_name,
                        pin=acc_pin,
                        auth_provider="email_pin",
                    )
                    st.session_state["user"] = switched
                    st.session_state["active_record_id"] = None
                    st.rerun()
                except Exception as exc:
                    st.error(str(exc))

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
            width="stretch",
        )

    st.divider()
    st.markdown("### 🗂️ Saved Checks & Chats")
    records = list_user_vault_records(user_id)
    if not records:
        st.info("No saved checks yet. Tap **← Back to Main** to upload a file, type notes, or tap a feature card.")
    else:
        for item in records:
            badge = "🩺" if item["is_medical"] else "📄"
            is_selected = st.session_state.get("active_record_id") == item["id"]
            if st.button(
                f"{badge} {item['title']}  •  {item['created_at']}" + ("  [Open]" if is_selected else ""),
                key=f"prof_rec_{item['id']}",
                width="stretch",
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
    st.markdown(
        """
        <div class="mg-hero">
            <h2>Upload Report or Describe Symptoms / Medicines</h2>
            <p>Instant results & auto-save • Tap any feature card below to run right away</p>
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

    notes_input = st.text_area(
        "Description / Lab Values / Medicine Timing",
        height=105,
        placeholder="Type values, symptoms, or medicine timing, e.g., Fasting Blood Glucose 124 mg/dL, tablet after food...",
        key=f"new_notes_{u_key}",
    )

    if st.button("Analyze Now", type="primary", width="stretch"):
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
            chosen_title = uploaded.name if uploaded else (notes_input.strip()[:45] or "Health Check")
            _run_and_save_check(
                raw_text=combined_raw,
                title=chosen_title,
                lang=language,
                use_ai=use_ai,
                attachment_name=uploaded.name if uploaded else "",
            )
            if extract_note and st.session_state["latest_result"]:
                st.session_state["latest_result"]["summary_text"] += f"\n\n*{extract_note}*"
            st.rerun()

    st.markdown("### ⚡ Tap a Feature to Run Immediately")
    c1, c2 = st.columns(2)
    with c1:
        st.markdown(
            """
            <div class="mg-card">
                <div class="mg-card-title">🧪 Lab Range & Triage</div>
                <div class="mg-card-desc">Checks sugar, HbA1c, TSH & hemoglobin ranges with doctor questions.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Run Lab Check", key="run_card_lab", width="stretch"):
            _run_and_save_check(
                raw_text="Fasting Blood Glucose 124 mg/dL, HbA1c 6.2%, TSH 5.4 mIU/L, Hemoglobin 13.5 g/dL",
                title="Lab Range & Triage Check",
                lang=language,
                use_ai=use_ai,
            )
            st.rerun()

        st.markdown(
            """
            <div class="mg-card">
                <div class="mg-card-title">🌐 Kannada Mode Demo</div>
                <div class="mg-card-desc">Switches to Kannada and runs a sample health & routine check in one tap.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Run in Kannada", key="run_card_kn", width="stretch"):
            update_user_language(user_id, "Kannada")
            st.session_state["user"]["preferred_lang"] = "Kannada"
            _run_and_save_check(
                raw_text="Fasting Blood Glucose 118 mg/dL, take tablet after breakfast, morning walk 30 min",
                title="ಕನ್ನಡ ಆರೋಗ್ಯ ಪರಿಶೀಲನೆ",
                lang="Kannada",
                use_ai=use_ai,
            )
            st.rerun()

    with c2:
        st.markdown(
            """
            <div class="mg-card">
                <div class="mg-card-title">💊 Medicine & Care Checklist</div>
                <div class="mg-card-desc">Generates a daily tablet & care checklist and saves it to your profile.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Run Medicine Routine", key="run_card_med", width="stretch"):
            _run_and_save_check(
                raw_text="Take tablet after breakfast and night dinner, drink water, walk 30 min, recheck after 2 weeks",
                title="Medicine & Care Routine",
                lang=language,
                use_ai=use_ai,
            )
            st.rerun()

        st.markdown(
            """
            <div class="mg-card">
                <div class="mg-card-title">🛡️ Privacy & Non-Medical Filter</div>
                <div class="mg-card-desc">Tests personal info redaction and non-medical bill filtering in one tap.</div>
            </div>
            """,
            unsafe_allow_html=True,
        )
        if st.button("Run Filter & Privacy Test", key="run_card_filter", width="stretch"):
            _run_and_save_check(
                raw_text="Patient Ramesh Rao, phone 9876543210, email ramesh@example.com, Tax Invoice GSTIN 29ABCDE1234F1Z5 Total Rs 4200",
                title="Privacy & Non-Medical Filter Test",
                lang=language,
                use_ai=use_ai,
            )
            st.rerun()

    latest = st.session_state.get("latest_result")
    if latest:
        st.divider()
        st.success(f"Result ready & saved to Profile Vault: **{latest['title']}**")
        st.markdown(latest["summary_text"])
        if latest.get("lab_rows"):
            st.dataframe(
                [
                    {
                        "Marker": r["Marker"],
                        "Your Value": r["Your Value"],
                        "Reference Range": r["Reference Range"],
                        "Status": r["Status"],
                    }
                    for r in latest["lab_rows"]
                ],
                width="stretch",
            )
        if st.button("Open Full Checklist & Follow-Up Chat →", type="primary", width="stretch"):
            _go_profile(latest["record_id"])
            st.rerun()
