import json
import os
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

from src.ai_engine import (
    check_content,
    edit_script_part,
    generate_ideas,
    generate_plan,
    generate_script,
    local_policy_precheck,
)
from src.db import (
    DATA_DIR,
    IMAGES_DIR,
    delete_campaign,
    delete_product,
    find_competitors_for_product,
    init_db,
    list_campaigns,
    list_competitors,
    list_products,
    save_campaign,
    update_product,
    upsert_product,
)
from src.excel_importer import import_excel_file
from src.exporter import (
    EXPORT_COLUMNS,
    build_export_rows,
    export_to_csv_bytes,
    export_to_xlsx,
    push_to_google_sheets_webhook,
)

load_dotenv()

st.set_page_config(
    page_title="AI Hỗ Trợ Seeding Facebook",
    page_icon="💬",
    layout="wide",
)

# Initialize DB & auto-import default spreadsheet on first run if empty
init_db()
DEFAULT_XLSX = DATA_DIR / "phan_tich_san_pham.xlsx"
if not list_products() and DEFAULT_XLSX.exists():
    import_excel_file(DEFAULT_XLSX)

# Session state defaults
DEFAULTS: Dict[str, Any] = {
    "ideas": [],
    "selected_topic": "",
    "plan": [],
    "script_rows": [],
    "compliance_result": None,
    "is_approved": False,
    "active_campaign_id": None,
    "last_xlsx_path": None,
}
for k, v in DEFAULTS.items():
    if k not in st.session_state:
        st.session_state[k] = v


# ---------------- Sidebar: API & Info ----------------
with st.sidebar:
    st.title("⚙️ Cấu hình AI")
    provider = st.selectbox(
        "Nhà cung cấp AI",
        options=["gemini", "openai"],
        index=0 if os.getenv("AI_PROVIDER", "gemini").lower() == "gemini" else 1,
        format_func=lambda x: "Google Gemini (Khuyên dùng)" if x == "gemini" else "OpenAI (GPT-4o-mini)",
    )
    env_key_name = "GEMINI_API_KEY" if provider == "gemini" else "OPENAI_API_KEY"
    env_key_val = os.getenv(env_key_name, "")
    if not env_key_val:
        try:
            env_key_val = st.secrets.get(env_key_name, "")
        except Exception:
            env_key_val = ""
    api_key_input = st.text_input(
        f"{env_key_name}",
        value=env_key_val,
        type="password",
        help="API Key được giữ bảo mật trong phiên làm việc hoặc đọc từ file .env cục bộ.",
    )
    if api_key_input:
        st.success("Đã sẵn sàng API Key", icon="🔑")
    else:
        st.warning("Chưa nhập API Key — hãy nhập để dùng các tính năng AI.")

    gsheet_webhook_default = os.getenv("GSHEET_WEBHOOK_URL", "")
    if not gsheet_webhook_default:
        try:
            gsheet_webhook_default = st.secrets.get("GSHEET_WEBHOOK_URL", "")
        except Exception:
            gsheet_webhook_default = ""
    gsheet_webhook = st.text_input(
        "Link Google Sheets Web App (tùy chọn)",
        value=gsheet_webhook_default,
        placeholder="https://script.google.com/macros/s/.../exec",
        help="Dán link Apps Script để bấm 1 nút xuất thẳng vào Google Sheets của bạn.",
    )

    st.divider()
    products_all = list_products()
    campaigns_all = list_campaigns()
    st.metric("Sản phẩm đã lưu", len(products_all))
    st.metric("Kịch bản đã lưu", len(campaigns_all))
    st.caption("Dữ liệu lưu cục bộ tại `data/seeding.db`.")


# ---------------- Main Tabs ----------------
tab_seeding, tab_products, tab_saved = st.tabs(
    ["✨ Tạo kịch bản Seeding", "📦 Quản lý sản phẩm", "📚 Kho nội dung đã lưu"]
)


# ==============================================================================
# TAB 1: 9-STEP SEEDING WORKFLOW
# ==============================================================================
with tab_seeding:
    st.header("Quy trình tạo kịch bản Seeding Facebook")

    if not products_all:
        st.info("Chưa có sản phẩm nào. Hãy sang tab **Quản lý sản phẩm** để thêm hoặc import file Excel.")
    else:
        # ---- Step 1 & 2: Choose product & goal ----
        col1, col2 = st.columns([1.2, 1])
        with col1:
            product_labels = {
                p["id"]: f"[{p['category']}] {p['name']}" + (f" — {p['variant']}" if p["variant"] else "")
                for p in products_all
            }
            selected_pid = st.selectbox(
                "1. Chọn sản phẩm muốn triển khai",
                options=list(product_labels.keys()),
                format_func=lambda pid: product_labels[pid],
            )
            selected_product = next(p for p in products_all if p["id"] == selected_pid)

        with col2:
            goal_preset = st.selectbox(
                "2. Mục tiêu seeding (chọn nhanh hoặc tự nhập)",
                options=[
                    "Giới thiệu sản phẩm tự nhiên",
                    "Giải đáp thắc mắc của khách hàng",
                    "Chia sẻ trải nghiệm thực tế",
                    "Tạo thảo luận / xin review so sánh",
                    "Tùy chỉnh...",
                ],
            )
            if goal_preset == "Tùy chỉnh...":
                goal = st.text_input("Nhập mục tiêu seeding cụ thể", value="")
            else:
                goal = st.text_input("Mục tiêu seeding", value=goal_preset)

        with st.expander("Xem nhanh thông tin sản phẩm & đối thủ liên quan"):
            p_col, img_col = st.columns([3, 1])
            with p_col:
                st.markdown(f"**Đặc điểm nổi bật:** {selected_product['highlights']}")
                st.markdown(f"**Thành phần / Cấu tạo:** {selected_product['ingredients']}")
                st.markdown(f"**Công dụng:** {selected_product['benefits']}")
                st.markdown(f"**Phù hợp với:** {selected_product['target_needs']}")
                if selected_product["usage"]:
                    st.markdown(f"**Cách sử dụng:** {selected_product['usage']}")
            with img_col:
                if selected_product["image_path"] and Path(selected_product["image_path"]).exists():
                    st.image(selected_product["image_path"], caption=selected_product["name"], use_container_width=True)
                else:
                    st.caption("Chưa có ảnh sản phẩm")

        matched_comps = find_competitors_for_product(selected_product)
        past_for_product = list_campaigns(selected_product["name"])

        # ---- Step 3: Find seeding ideas ----
        st.subheader("3. Tìm ý tưởng & chọn chủ đề seeding")
        idea_col1, idea_col2 = st.columns([1, 3])
        with idea_col1:
            num_ideas = st.number_input("Số ý tưởng gợi ý", min_value=3, max_value=10, value=5)
            btn_ideas = st.button("💡 AI tìm ý tưởng", type="primary", use_container_width=True)

        if btn_ideas:
            if not goal.strip():
                st.error("Vui lòng nhập mục tiêu seeding trước.")
            else:
                with st.spinner("AI đang phân tích sản phẩm và tìm ý tưởng..."):
                    try:
                        st.session_state["ideas"] = generate_ideas(
                            selected_product,
                            goal,
                            competitors=matched_comps,
                            past_campaigns=past_for_product,
                            count=int(num_ideas),
                            provider=provider,
                            api_key=api_key_input,
                        )
                    except Exception as e:
                        st.error(f"Lỗi khi gọi AI: {e}")

        if st.session_state["ideas"]:
            idea_titles = [f"{i+1}. {it.get('title', '')}" for i, it in enumerate(st.session_state["ideas"])]
            chosen_idx = st.radio(
                "Chọn 1 ý tưởng bên dưới (hoặc bấm 'AI tìm ý tưởng' để tạo mới):",
                options=list(range(len(idea_titles))),
                format_func=lambda idx: idea_titles[idx],
            )
            chosen_idea = st.session_state["ideas"][chosen_idx]
            st.caption(
                f"**Nỗi đau KH:** {chosen_idea.get('pain_point', '')} | "
                f"**Góc tiếp cận:** {chosen_idea.get('angle', '')} | "
                f"**Định dạng:** {chosen_idea.get('suggested_format', '')}"
            )
            default_topic = chosen_idea.get("title", "")
        else:
            default_topic = st.session_state.get("selected_topic", "")

        topic = st.text_input(
            "4. Chủ đề seeding đã chọn (có thể chỉnh sửa hoặc tự nhập)",
            value=default_topic,
            placeholder="Ví dụ: Mới niềng răng chọn kem đánh răng nào cho đỡ ê và sạch mắc cài?",
        )
        st.session_state["selected_topic"] = topic

        # ---- Step 5 & 6: Members, quantity & Plan ----
        st.subheader("5. Thành viên tham gia & Lên kế hoạch seeding")
        m_col1, m_col2, m_col3 = st.columns([2, 1, 1])
        with m_col1:
            members_raw = st.text_area(
                "Danh sách tên thành viên tham gia (mỗi tên một dòng hoặc cách nhau dấu phẩy)",
                value="Linh Chi\nMinh Anh\nBảo Ngọc\nTuấn Kiệt\nHà My",
                height=100,
            )
        with m_col2:
            num_posts = st.number_input("Số lượng bài đăng", min_value=1, max_value=10, value=2)
        with m_col3:
            comments_per_post = st.number_input("Số lượt bình luận / bài", min_value=2, max_value=15, value=4)

        members_list = [
            m.strip()
            for part in members_raw.replace(",", "\n").splitlines()
            for m in [part.strip()]
            if m
        ]

        if st.button("🗓️ AI lên kế hoạch seeding", use_container_width=False):
            if not topic.strip():
                st.error("Vui lòng chọn hoặc nhập chủ đề seeding.")
            else:
                with st.spinner("AI đang sắp xếp kế hoạch đăng bài và hướng hội thoại..."):
                    try:
                        st.session_state["plan"] = generate_plan(
                            selected_product,
                            goal,
                            topic,
                            num_posts=int(num_posts),
                            competitors=matched_comps,
                            provider=provider,
                            api_key=api_key_input,
                        )
                    except Exception as e:
                        st.error(f"Lỗi khi tạo kế hoạch: {e}")

        if st.session_state["plan"]:
            st.markdown("**Chỉnh sửa kế hoạch trước khi tạo nội dung:**")
            plan_df = pd.DataFrame(st.session_state["plan"])
            edited_plan_df = st.data_editor(
                plan_df,
                num_rows="dynamic",
                use_container_width=True,
                key="plan_editor",
            )
            st.session_state["plan"] = edited_plan_df.to_dict(orient="records")

        # ---- Step 7: Generate Posts & Dialogues ----
        st.subheader("6. Tạo bài đăng & chia lời thoại tự nhiên")
        if st.button("✍️ AI viết bài & tạo hội thoại", type="primary"):
            if not topic.strip():
                st.error("Vui lòng chọn hoặc nhập chủ đề seeding.")
            else:
                plan_to_use = st.session_state["plan"] or [
                    {
                        "step_order": i + 1,
                        "post_type": "Bài chia sẻ / hỏi đáp tự nhiên",
                        "main_angle": topic,
                        "dialogue_direction": "Thảo luận tự nhiên, hỏi đáp công dụng và trải nghiệm",
                    }
                    for i in range(int(num_posts))
                ]
                with st.spinner("AI đang viết bài và phân vai hội thoại Gen Z..."):
                    try:
                        rows = generate_script(
                            selected_product,
                            goal,
                            topic,
                            plan_to_use,
                            members_list,
                            comments_per_post=int(comments_per_post),
                            competitors=matched_comps,
                            provider=provider,
                            api_key=api_key_input,
                        )
                        st.session_state["script_rows"] = rows
                        st.session_state["compliance_result"] = None
                        st.session_state["is_approved"] = False
                        st.session_state["last_xlsx_path"] = None
                    except Exception as e:
                        st.error(f"Lỗi khi tạo hội thoại: {e}")

        # ---- Step 8: Review, Edit, AI-Refine & Check Content ----
        if st.session_state["script_rows"]:
            st.subheader("7. Kiểm tra & chỉnh sửa hội thoại trực tiếp")
            st.caption("Bạn có thể bấm trực tiếp vào từng ô trong bảng dưới đây để sửa câu chữ, tên thành viên hoặc ghi chú.")

            script_df = pd.DataFrame(st.session_state["script_rows"])
            # Ensure expected columns exist and keep only the clean 6 UI columns
            expected_cols = ["post_index", "post_content", "member_name", "comment_content", "comment_status", "note"]
            for col in expected_cols:
                if col not in script_df.columns:
                    script_df[col] = "Chưa cmt" if col == "comment_status" else ""
            script_df = script_df[expected_cols]
            script_df["comment_status"] = script_df["comment_status"].replace("", "Chưa cmt").fillna("Chưa cmt")

            edited_script_df = st.data_editor(
                script_df,
                num_rows="dynamic",
                use_container_width=True,
                key="script_editor",
                column_config={
                    "post_index": st.column_config.NumberColumn("Bài #", width="small"),
                    "post_content": st.column_config.TextColumn("Bài đăng", width="large"),
                    "member_name": st.column_config.TextColumn("Tên thành viên", width="small"),
                    "comment_content": st.column_config.TextColumn("Nội dung bình luận", width="large"),
                    "comment_status": st.column_config.SelectboxColumn(
                        "Trạng thái cmt",
                        options=["Chưa cmt", "Đã cmt", "Đã đăng bài"],
                        default="Chưa cmt",
                        width="small",
                    ),
                    "note": st.column_config.TextColumn("Ghi chú", width="medium"),
                },
            )
            current_rows = edited_script_df.fillna("").to_dict(orient="records")
            st.session_state["script_rows"] = current_rows

            # Targeted AI Editing Panel
            with st.expander("🤖 Yêu cầu AI chỉnh sửa hoặc tạo lại từng phần", expanded=True):
                e_col1, e_col2 = st.columns([1, 2.5])
                with e_col1:
                    row_options = list(range(len(current_rows)))
                    target_idx = st.selectbox(
                        "Chọn dòng cần sửa",
                        options=row_options,
                        format_func=lambda idx: f"Dòng {idx} (Bài {current_rows[idx].get('post_index', '')} - {current_rows[idx].get('member_name', '')})",
                    )
                with e_col2:
                    edit_instruction = st.text_input(
                        "Mô tả yêu cầu sửa",
                        placeholder="Ví dụ: viết ngắn hơn, tự nhiên hơn, dùng nhiều từ viết tắt Gen Z hơn (ko, đc, mn, thui)...",
                    )

                b_col1, b_col2, b_col3 = st.columns(3)
                with b_col1:
                    if st.button("✏️ Sửa đúng dòng đã chọn", use_container_width=True):
                        if not edit_instruction.strip():
                            st.warning("Hãy nhập yêu cầu sửa.")
                        else:
                            with st.spinner("Đang chỉnh sửa dòng được chọn..."):
                                try:
                                    st.session_state["script_rows"] = edit_script_part(
                                        selected_product, current_rows, int(target_idx), edit_instruction, mode="edit_row",
                                        provider=provider, api_key=api_key_input,
                                    )
                                    st.session_state["is_approved"] = False
                                    st.rerun()
                                except Exception as e:
                                    st.error(f"Lỗi: {e}")
                with b_col2:
                    if st.button("🔄 Tạo lại dòng đã chọn", use_container_width=True):
                        with st.spinner("Đang tạo lại dòng này..."):
                            try:
                                st.session_state["script_rows"] = edit_script_part(
                                    selected_product, current_rows, int(target_idx), edit_instruction, mode="regen_row",
                                    provider=provider, api_key=api_key_input,
                                )
                                st.session_state["is_approved"] = False
                                st.rerun()
                            except Exception as e:
                                st.error(f"Lỗi: {e}")
                with b_col3:
                    if st.button("🔁 Tạo lại toàn bộ hội thoại", use_container_width=True):
                        with st.spinner("Đang tạo lại toàn bộ kịch bản..."):
                            try:
                                st.session_state["script_rows"] = edit_script_part(
                                    selected_product, current_rows, 0, edit_instruction, mode="regen_all",
                                    provider=provider, api_key=api_key_input,
                                )
                                st.session_state["is_approved"] = False
                                st.rerun()
                            except Exception as e:
                                st.error(f"Lỗi: {e}")

            # Content & Policy Check
            st.subheader("8. Kiểm tra chính tả, thông tin sản phẩm & quy định Facebook")
            chk_col1, chk_col2 = st.columns([1, 1])
            with chk_col1:
                if st.button("🔍 Kiểm tra bằng quy tắc nhanh (Offline)", use_container_width=True):
                    issues = local_policy_precheck(current_rows)
                    st.session_state["compliance_result"] = {
                        "overall_status": "Cần lưu ý" if issues else "An toàn",
                        "summary": f"Phát hiện {len(issues)} từ ngữ nhạy cảm/bán hàng lộ liễu." if issues else "Không phát hiện từ ngữ nhạy cảm theo bộ lọc nhanh.",
                        "issues": issues,
                    }
            with chk_col2:
                if st.button("🛡️ Kiểm tra toàn diện bằng AI", type="secondary", use_container_width=True):
                    with st.spinner("AI đang đối chiếu thông tin sản phẩm, chính tả và chính sách FB..."):
                        try:
                            st.session_state["compliance_result"] = check_content(
                                selected_product, current_rows, provider=provider, api_key=api_key_input
                            )
                        except Exception as e:
                            st.error(f"Lỗi kiểm tra AI: {e}")

            comp_res = st.session_state.get("compliance_result")
            if comp_res:
                if comp_res.get("overall_status") == "An toàn" and not comp_res.get("issues"):
                    st.success(f"✅ {comp_res.get('summary', 'Nội dung an toàn.')}")
                else:
                    st.warning(f"⚠️ {comp_res.get('summary', 'Có nội dung cần lưu ý:')}")
                    for iss in comp_res.get("issues", []):
                        st.markdown(
                            f"- **Dòng {iss.get('row_index')}** [{iss.get('category')} - {iss.get('severity')}]: "
                            f"`{iss.get('original_text')}` → {iss.get('reason')}  \n"
                            f"  *Gợi ý sửa:* {iss.get('suggestion')}"
                        )

            # ---- Step 9: Export to Google Sheets ----
            st.subheader("9. Xuất sang Google Sheets")
            approved = st.checkbox(
                "✅ Tôi đã kiểm tra và duyệt nội dung trên (bắt buộc trước khi xuất)",
                value=st.session_state["is_approved"],
            )
            st.session_state["is_approved"] = approved

            gs_col1, gs_col2, gs_col3 = st.columns(3)
            with gs_col1:
                if st.button(
                    "🚀 Xuất thẳng sang Google Sheets",
                    disabled=not approved,
                    type="primary",
                    use_container_width=True,
                ):
                    if not gsheet_webhook.strip():
                        st.warning("Bạn chưa dán Link Google Sheets Web App ở thanh bên trái (xem hướng dẫn cài đặt 1 phút ngay bên dưới).")
                    else:
                        with st.spinner("Đang đẩy dữ liệu sang Google Sheets..."):
                            ok, msg = push_to_google_sheets_webhook(
                                gsheet_webhook,
                                selected_product["name"],
                                topic,
                                goal,
                                current_rows,
                            )
                            if ok:
                                st.success(msg)
                            else:
                                st.error(msg)

            with gs_col2:
                xlsx_bytes = b""
                if approved:
                    xlsx_path = export_to_xlsx(selected_product["name"], topic, goal, current_rows)
                    xlsx_bytes = xlsx_path.read_bytes()
                st.download_button(
                    "⬇️ Tải file Excel đẹp (.xlsx)",
                    data=xlsx_bytes,
                    file_name=f"seeding_{selected_product['name'][:25]}.xlsx",
                    mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                    disabled=not approved,
                    use_container_width=True,
                )

            with gs_col3:
                show_copy = st.button(
                    "📋 Copy dán vào Google Sheets",
                    disabled=not approved,
                    use_container_width=True,
                )

            if approved and show_copy:
                tsv_lines = ["\t".join(EXPORT_COLUMNS)]
                for r in build_export_rows(current_rows):
                    tsv_lines.append("\t".join(str(x).replace("\n", " ").replace("\t", " ") for x in r))
                tsv_text = "\n".join(tsv_lines)
                st.info("Bấm biểu tượng **Copy** ở góc trên bên phải khung dưới, mở [Google Sheets mới](https://sheets.new) rồi nhấn **Ctrl+V**:")
                st.code(tsv_text, language=None)

            with st.expander("📖 Hướng dẫn cài nút 'Xuất thẳng sang Google Sheets' (chỉ làm 1 lần, mất 1 phút)"):
                st.markdown(
                    """
1. Mở file Google Sheets của bạn → chọn **Tiện ích mở rộng (Extensions)** → **Apps Script**.
2. Xóa hết chữ cũ và dán đoạn code dưới đây vào → bấm **Lưu (Ctrl+S)**:
                    """
                )
                st.code(
                    """function doPost(e) {
  var data = JSON.parse(e.postData.contents);
  var ss = SpreadsheetApp.getActiveSpreadsheet();
  var sheetName = (data.product_name || "Seeding").substring(0, 30) + "_" + Utilities.formatDate(new Date(), "GMT+7", "ddMM_HHmm");
  var sheet = ss.insertSheet(sheetName);

  // Tieu de & thong tin
  sheet.getRange("A1").setValue("KỊCH BẢN SEEDING: " + data.product_name).setFontWeight("bold").setFontSize(12).setFontColor("#1F4E78");
  sheet.getRange("A2").setValue("Chủ đề: " + data.topic + " | Mục tiêu: " + data.goal).setFontStyle("italic");

  // Header bang
  var headerRange = sheet.getRange(3, 1, 1, data.headers.length);
  headerRange.setValues([data.headers]).setBackground("#1F4E78").setFontColor("#FFFFFF").setFontWeight("bold").setHorizontalAlignment("center");

  // Du lieu
  if (data.rows && data.rows.length > 0) {
    var bodyRange = sheet.getRange(4, 1, data.rows.length, data.headers.length);
    bodyRange.setValues(data.rows).setVerticalAlignment("top").setWrap(true);
    bodyRange.setBorder(true, true, true, true, true, true, "#D0D7DE", SpreadsheetApp.BorderStyle.SOLID);
    for (var i = 0; i < data.rows.length; i++) {
      var stCell = sheet.getRange(4 + i, 5);
      var val = String(data.rows[i][4] || "").toLowerCase();
      stCell.setHorizontalAlignment("center").setBackground(val.indexOf("đã") >= 0 ? "#D1E7DD" : "#FFF3CD");
    }
  }
  sheet.setColumnWidth(1, 70); sheet.setColumnWidth(2, 340); sheet.setColumnWidth(3, 140);
  sheet.setColumnWidth(4, 360); sheet.setColumnWidth(5, 120);
  sheet.setFrozenRows(3);
  return ContentService.createTextOutput("OK").setMimeType(ContentService.MimeType.TEXT);
}""",
                    language="javascript",
                )
                st.markdown(
                    """
3. Bấm **Triển khai (Deploy)** → **Tùy chọn triển khai mới (New deployment)** → chọn loại **Ứng dụng web (Web app)**.
4. Ở mục **Ai có quyền truy cập (Who has access)** chọn **Bất kỳ ai (Anyone)** → bấm **Triển khai**.
5. Copy đường link `https://script.google.com/macros/s/.../exec` dán vào ô **Link Google Sheets Web App** ở thanh bên trái (hoặc lưu vào mục **Secrets** của Streamlit với tên `GSHEET_WEBHOOK_URL = "..."`).
                    """
                )


# ==============================================================================
# TAB 2: PRODUCT MANAGEMENT
# ==============================================================================
with tab_products:
    st.header("Quản lý thông tin sản phẩm")

    with st.expander("📥 Nhập (Import) lại hoặc thêm dữ liệu từ file Excel (.xlsx)"):
        uploaded_xlsx = st.file_uploader("Chọn file Excel phân tích sản phẩm (.xlsx)", type=["xlsx"])
        if uploaded_xlsx is not None and st.button("Đọc và cập nhật vào hệ thống"):
            tmp_path = DATA_DIR / "uploaded_products.xlsx"
            tmp_path.write_bytes(uploaded_xlsx.getvalue())
            p_cnt, c_cnt, sums = import_excel_file(tmp_path)
            st.success(f"Đã nhập {p_cnt} sản phẩm/biến thể và {c_cnt} nhóm đối thủ.")
            for s in sums:
                st.write(f"- {s}")
            st.rerun()

    # Add new product
    with st.expander("➕ Thêm sản phẩm mới"):
        with st.form("add_product_form", clear_on_submit=True):
            c1, c2, c3 = st.columns(3)
            new_cat = c1.text_input("Nhóm ngành hàng", value="Kem đánh răng")
            new_name = c2.text_input("Tên sản phẩm *")
            new_var = c3.text_input("Phân loại (nếu có)")
            new_high = st.text_area("Đặc điểm nổi bật")
            new_ing = st.text_area("Thành phần / Cấu tạo")
            new_ben = st.text_area("Công dụng")
            new_needs = st.text_area("Phù hợp với nhu cầu nào")
            new_usage = st.text_area("Cách sử dụng")
            new_img = st.file_uploader("Hình ảnh sản phẩm (tùy chọn)", type=["png", "jpg", "jpeg", "webp"])
            if st.form_submit_button("Lưu sản phẩm mới"):
                if not new_name.strip():
                    st.error("Tên sản phẩm không được để trống.")
                else:
                    img_path_str = ""
                    if new_img is not None:
                        IMAGES_DIR.mkdir(parents=True, exist_ok=True)
                        dest = IMAGES_DIR / new_img.name
                        dest.write_bytes(new_img.getvalue())
                        img_path_str = str(dest)
                    upsert_product(
                        {
                            "category": new_cat,
                            "name": new_name,
                            "variant": new_var,
                            "highlights": new_high,
                            "ingredients": new_ing,
                            "benefits": new_ben,
                            "target_needs": new_needs,
                            "usage": new_usage,
                            "image_path": img_path_str,
                        }
                    )
                    st.success("Đã thêm sản phẩm mới!")
                    st.rerun()

    # List / Edit / Delete existing products
    st.subheader(f"Danh sách sản phẩm ({len(products_all)})")
    for p in products_all:
        label = f"[{p['category']}] {p['name']}" + (f" — {p['variant']}" if p["variant"] else "")
        with st.expander(label):
            with st.form(f"edit_prod_{p['id']}"):
                ec1, ec2, ec3 = st.columns(3)
                e_cat = ec1.text_input("Nhóm", value=p["category"])
                e_name = ec2.text_input("Tên sản phẩm", value=p["name"])
                e_var = ec3.text_input("Phân loại", value=p["variant"])
                e_high = st.text_area("Đặc điểm nổi bật", value=p["highlights"], height=90)
                e_ing = st.text_area("Thành phần / Cấu tạo", value=p["ingredients"], height=100)
                e_ben = st.text_area("Công dụng", value=p["benefits"], height=100)
                e_needs = st.text_area("Phù hợp với nhu cầu", value=p["target_needs"], height=90)
                e_usage = st.text_area("Cách sử dụng", value=p["usage"], height=70)
                e_img = st.file_uploader("Đổi hình ảnh sản phẩm", type=["png", "jpg", "jpeg", "webp"], key=f"img_{p['id']}")

                if p["image_path"] and Path(p["image_path"]).exists():
                    st.image(p["image_path"], width=160)

                b1, b2 = st.columns([1, 1])
                save_btn = b1.form_submit_button("💾 Cập nhật sản phẩm")
                del_btn = b2.form_submit_button("🗑️ Xóa sản phẩm")

                if save_btn:
                    img_path_str = p["image_path"]
                    if e_img is not None:
                        IMAGES_DIR.mkdir(parents=True, exist_ok=True)
                        dest = IMAGES_DIR / f"prod_{p['id']}_{e_img.name}"
                        dest.write_bytes(e_img.getvalue())
                        img_path_str = str(dest)
                    update_product(
                        p["id"],
                        {
                            "category": e_cat,
                            "name": e_name,
                            "variant": e_var,
                            "highlights": e_high,
                            "ingredients": e_ing,
                            "benefits": e_ben,
                            "target_needs": e_needs,
                            "usage": e_usage,
                            "image_path": img_path_str,
                            "notes": p.get("notes", ""),
                        },
                    )
                    st.success("Đã cập nhật!")
                    st.rerun()
                if del_btn:
                    delete_product(p["id"])
                    st.warning("Đã xóa sản phẩm.")
                    st.rerun()

    st.subheader("Bảng Đối thủ cạnh tranh (Dữ liệu tham chiếu cho AI)")
    comps = list_competitors()
    if comps:
        st.dataframe(pd.DataFrame(comps), use_container_width=True)


# ==============================================================================
# TAB 3: SAVED CONTENT MANAGEMENT
# ==============================================================================
with tab_saved:
    st.header("Kho ý tưởng, kế hoạch & kịch bản đã lưu")
    filter_prod = st.selectbox(
        "Lọc theo sản phẩm",
        options=["Tất cả"] + sorted({c["product_name"] for c in campaigns_all}),
    )
    filtered = [c for c in campaigns_all if filter_prod == "Tất cả" or c["product_name"] == filter_prod]

    if not filtered:
        st.info("Chưa có kịch bản nào được lưu.")
    else:
        for camp in filtered:
            status_badge = "✅ Đã duyệt" if camp["status"] == "approved" else "📝 Bản nháp"
            with st.expander(f"#{camp['id']} | {camp['product_name']} — {camp['topic']} ({status_badge} | {camp['updated_at']})"):
                st.markdown(f"**Mục tiêu:** {camp['goal']}")
                st.markdown(f"**Thành viên:** {', '.join(camp['members'])}")
                if camp["script"]:
                    st.dataframe(pd.DataFrame(camp["script"]), use_container_width=True)

                sc1, sc2, sc3 = st.columns(3)
                with sc1:
                    if st.button("📝 Nạp vào trình chỉnh sửa", key=f"load_{camp['id']}", use_container_width=True):
                        st.session_state["selected_topic"] = camp["topic"]
                        st.session_state["plan"] = camp["plan"]
                        st.session_state["script_rows"] = camp["script"]
                        st.session_state["compliance_result"] = camp["compliance"]
                        st.session_state["is_approved"] = camp["status"] == "approved"
                        st.session_state["active_campaign_id"] = camp["id"]
                        st.success("Đã nạp kịch bản vào tab 'Tạo kịch bản Seeding'!")
                with sc2:
                    if st.button("📊 Xuất Excel ngay", key=f"exp_{camp['id']}", use_container_width=True):
                        out = export_to_xlsx(camp["product_name"], camp["topic"], camp["goal"], camp["script"])
                        st.success(f"Đã xuất: {out}")
                with sc3:
                    if st.button("🗑️ Xóa kịch bản", key=f"del_{camp['id']}", use_container_width=True):
                        delete_campaign(camp["id"])
                        st.rerun()
