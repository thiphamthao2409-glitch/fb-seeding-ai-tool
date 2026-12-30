import json
import os
import re
from typing import Any, Dict, List, Optional

from dotenv import load_dotenv

load_dotenv()


# Local fast-check patterns for Facebook policy / exaggerated medical claims
SENSITIVE_PATTERNS = [
    (r"\b(trị dứt điểm|chữa khỏi|đặc trị|cam kết 100%|hiệu quả tức thì|trắng bật tông sau 1 lần)\b",
     "Cam kết quá mức / từ ngữ y tế dễ bị Facebook hạn chế phân phối"),
    (r"\b(bệnh lý|viêm nha chu nặng|tụt nướu nặng|nhiễm trùng)\b",
     "Nhắc đến bệnh lý nặng dễ vi phạm chính sách sức khỏe của Facebook"),
    (r"\b(rẻ nhất thị trường|tốt nhất thế giới|số 1 việt nam|duy nhất)\b",
     "Từ ngữ khẳng định tuyệt đối dễ bị gắn cờ quảng cáo"),
    (r"\b(inbox|ib|mua ngay|chốt đơn|giá sốc|sale sập sàn|link shopee)\b",
     "Từ ngữ bán hàng lộ liễu, làm mất tính tự nhiên của seeding"),
]


def _extract_json(text: str) -> Any:
    """Safely extract JSON from model response text."""
    text = text.strip()
    # Strip markdown code fences if present
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    if fence_match:
        text = fence_match.group(1).strip()
    return json.loads(text)


def _call_llm(
    prompt: str,
    system_instruction: str,
    provider: str = "gemini",
    api_key: Optional[str] = None,
    model_name: Optional[str] = None,
) -> str:
    provider = (provider or os.getenv("AI_PROVIDER", "gemini")).lower().strip()

    if provider == "openai":
        from openai import OpenAI

        key = (api_key or os.getenv("OPENAI_API_KEY", "")).strip()
        if not key:
            raise ValueError("Chưa cấu hình OPENAI_API_KEY. Vui lòng nhập API Key trong phần Cài đặt hoặc file .env.")
        if not key.isascii() or " " in key:
            raise ValueError(
                "OPENAI_API_KEY không hợp lệ (đang chứa ký tự tiếng Việt hoặc khoảng trắng). "
                "Vui lòng dán mã key thật (bắt đầu bằng 'sk-...')."
            )
        client = OpenAI(api_key=key)
        model = model_name or "gpt-4o-mini"
        resp = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": system_instruction},
                {"role": "user", "content": prompt},
            ],
            response_format={"type": "json_object"},
            temperature=0.8,
        )
        return resp.choices[0].message.content or "{}"

    # Default: Google Gemini
    from google import genai
    from google.genai import types

    key = (api_key or os.getenv("GEMINI_API_KEY", "")).strip()
    if not key:
        raise ValueError("Chưa cấu hình GEMINI_API_KEY. Vui lòng nhập API Key trong phần Cài đặt hoặc file .env.")
    if not key.isascii() or " " in key:
        raise ValueError(
            "GEMINI_API_KEY không hợp lệ (đang chứa chữ tiếng Việt hoặc khoảng trắng, ví dụ dán nhầm chữ mẫu). "
            "Hãy vào https://aistudio.google.com/apikey để tạo và dán mã key thật (bắt đầu bằng 'AIza...')."
        )
    client = genai.Client(api_key=key)
    model = model_name or "gemini-3.5-flash-lite"
    resp = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_instruction,
            response_mime_type="application/json",
            temperature=0.85,
        ),
    )
    return resp.text or "{}"


def _build_product_context(
    product: Dict[str, Any],
    competitors: Optional[List[Dict[str, Any]]] = None,
    past_campaigns: Optional[List[Dict[str, Any]]] = None,
) -> str:
    parts = [
        f"- Tên sản phẩm: {product.get('name', '')}",
        f"- Phân loại / Biến thể: {product.get('variant', 'Không có') or 'Không có'}",
        f"- Nhóm ngành hàng: {product.get('category', '')}",
        f"- Đặc điểm nổi bật: {product.get('highlights', '')}",
        f"- Thành phần / Cấu tạo: {product.get('ingredients', '')}",
        f"- Công dụng: {product.get('benefits', '')}",
        f"- Phù hợp với nhu cầu: {product.get('target_needs', '')}",
        f"- Cách sử dụng: {product.get('usage', '') or 'Chưa ghi chú'}",
    ]
    if product.get("notes"):
        parts.append(f"- Ghi chú thêm: {product['notes']}")

    if competitors:
        parts.append("\nTHÔNG TIN ĐỐI THỦ CẠNH TRANH THAM KHẢO:")
        for c in competitors[:2]:
            parts.append(
                f"  + Nhóm {c.get('industry_group', '')}: Đối thủ ({c.get('competitors_list', '')}) | "
                f"Giá/bán: {c.get('price_sales', '')} | Ưu điểm mình: {c.get('pros', '')} | Nhược điểm cần lưu ý: {c.get('cons', '')}"
            )

    if past_campaigns:
        recent_topics = [c.get("topic", "") for c in past_campaigns[:5] if c.get("topic")]
        if recent_topics:
            parts.append("\nCÁC CHỦ ĐỀ ĐÃ SEEDING TRƯỚC ĐÂY (TRÁNH TRÙNG LẶP):")
            for t in recent_topics:
                parts.append(f"  + {t}")

    return "\n".join(parts)


SYSTEM_BASE = """Bạn là chuyên gia lập kế hoạch và viết nội dung Seeding Facebook tự nhiên tại Việt Nam (đặc biệt trong các hội nhóm niềng răng, chăm sóc răng miệng, review đồ dùng hằng ngày).
NGUYÊN TẮC BẮT BUỘC:
1. Chỉ sử dụng ĐÚNG thông tin sản phẩm được cung cấp. TUYỆT ĐỐI KHÔNG tự ý bịa thêm thành phần, nồng độ, công dụng hoặc cam kết y khoa chưa được xác nhận.
2. Văn phong đời thường, ngắn gọn như người thật nhắn tin/bình luận trên Facebook; ưu tiên ngôn ngữ Gen Z tự nhiên (có thể dùng từ viết tắt như: ko, đc, mn, thui, í, nha, z, oke... một cách vừa phải, đúng ngữ cảnh, không gượng gạo).
3. Tránh văn phong quảng cáo, sáo rỗng, dài dòng hoặc kêu gọi mua hàng lộ liễu.
4. Luôn trả về JSON hợp lệ theo đúng cấu trúc được yêu cầu."""


def generate_ideas(
    product: Dict[str, Any],
    goal: str,
    competitors: Optional[List[Dict[str, Any]]] = None,
    past_campaigns: Optional[List[Dict[str, Any]]] = None,
    count: int = 5,
    provider: str = "gemini",
    api_key: Optional[str] = None,
) -> List[Dict[str, str]]:
    ctx = _build_product_context(product, competitors, past_campaigns)
    prompt = f"""Dựa vào thông tin sản phẩm dưới đây và mục tiêu seeding: "{goal}", hãy đề xuất {count} chủ đề/ý tưởng seeding Facebook phù hợp, gần gũi với nỗi đau/thắc mắc thật của khách hàng và không trùng với các chủ đề đã làm.

THÔNG TIN SẢN PHẨM:
{ctx}

Trả về JSON dạng:
{{
  "ideas": [
    {{
      "title": "Tên chủ đề ngắn gọn, thu hút",
      "pain_point": "Vấn đề/nỗi đau khách hàng đang gặp",
      "angle": "Góc tiếp cận seeding tự nhiên (chia sẻ trải nghiệm, hỏi xin review, so sánh nhẹ...)",
      "suggested_format": "Gợi ý dạng bài (vd: Bài tâm sự + ảnh chụp góc học tập/nhà tắm, Bài hỏi đáp trong group niềng răng)"
    }}
  ]
}}"""
    raw = _call_llm(prompt, SYSTEM_BASE, provider=provider, api_key=api_key)
    data = _extract_json(raw)
    return data.get("ideas", [])


def generate_plan(
    product: Dict[str, Any],
    goal: str,
    topic: str,
    num_posts: int = 2,
    competitors: Optional[List[Dict[str, Any]]] = None,
    provider: str = "gemini",
    api_key: Optional[str] = None,
) -> List[Dict[str, Any]]:
    ctx = _build_product_context(product, competitors)
    prompt = f"""Hãy lập kế hoạch triển khai seeding gồm {num_posts} bài đăng theo thứ tự hợp lý cho:
- Mục tiêu: "{goal}"
- Chủ đề đã chọn: "{topic}"

THÔNG TIN SẢN PHẨM:
{ctx}

Yêu cầu: Sắp xếp bài nào đăng trước, bài nào đăng sau để tạo mạch tự nhiên (ví dụ: bài 1 mở thảo luận/hỏi kinh nghiệm -> bài 2 chia sẻ review chi tiết/so sánh).
Trả về JSON dạng:
{{
  "plan": [
    {{
      "step_order": 1,
      "post_type": "Loại bài đăng (vd: Bài hỏi đáp xin review / Bài chia sẻ trải nghiệm)",
      "main_angle": "Nội dung chính của bài đăng",
      "dialogue_direction": "Hướng phát triển bình luận, câu hỏi và câu trả lời đi kèm"
    }}
  ]
}}"""
    raw = _call_llm(prompt, SYSTEM_BASE, provider=provider, api_key=api_key)
    data = _extract_json(raw)
    return data.get("plan", [])


def generate_script(
    product: Dict[str, Any],
    goal: str,
    topic: str,
    plan_items: List[Dict[str, Any]],
    members: List[str],
    comments_per_post: int = 4,
    competitors: Optional[List[Dict[str, Any]]] = None,
    provider: str = "gemini",
    api_key: Optional[str] = None,
) -> List[Dict[str, Any]]:
    ctx = _build_product_context(product, competitors)
    members_str = ", ".join(members) if members else "Bạn A (Chủ thớt), Bạn B, Bạn C, Bạn D"
    plan_str = json.dumps(plan_items, ensure_ascii=False, indent=2)

    prompt = f"""Hãy viết chi tiết bài đăng và kịch bản hội thoại seeding trên Facebook dựa trên kế hoạch sau:
- Mục tiêu: "{goal}"
- Chủ đề: "{topic}"
- Danh sách thành viên tham gia: {members_str}
- Số lượt tương tác/bình luận mỗi bài: khoảng {comments_per_post} lượt.

KẾ HOẠCH ĐÃ DUYỆT:
{plan_str}

THÔNG TIN SẢN PHẨM (CHỈ DÙNG ĐÚNG THÔNG TIN NÀY):
{ctx}

YÊU CẦU QUAN TRỌNG:
- Mỗi bài đăng có 1 thành viên đăng bài (có thể gộp dòng đầu hoặc tách rõ), sau đó các thành viên khác vào bình luận, đặt câu hỏi, trả lời qua lại tự nhiên.
- Đa dạng cách diễn đạt giữa các bài và giữa các bình luận, tuyệt đối không lặp ý.
- Dùng văn phong Gen Z đời thường, ngắn gọn, có từ viết tắt tự nhiên (ko, đc, mn, thui, í, nha, rùi...) vừa phải, đúng ngữ cảnh.
- Không gộp toàn bộ hội thoại vào 1 dòng: mỗi lượt bình luận / hỏi / đáp là 1 phần tử riêng trong mảng `rows`.
- Trong mỗi phần tử của `rows`:
  + `post_index`: số thứ tự bài (1, 2, ...)
  + `post_content`: nội dung bài đăng (ghi đầy đủ ở dòng đầu tiên của bài đó hoặc lặp lại ngắn gọn nếu cần, nhưng tốt nhất chỉ ghi đầy đủ ở dòng đầu tiên của mỗi bài, các dòng bình luận sau để trống `""` hoặc ghi `[Bài X]` để bảng Excel sạch sẽ — hãy ghi đầy đủ ở dòng 1 của bài (người đăng bài), các dòng bình luận tiếp theo của bài đó để `""`)
  + `member_name`: tên thành viên (chọn từ danh sách thành viên)
  + `comment_content`: nội dung bình luận của thành viên đó (nếu là dòng đăng bài chính thì ghi "[Đăng bài]" hoặc lời dẫn ngắn nếu có, còn nếu bình luận thì ghi bình luận tự nhiên)
  + `comment_status`: mặc định ghi `"Chưa cmt"`
  + `question`: câu hỏi thành viên đặt ra (nếu có, không có thì để `""`)
  + `answer`: câu trả lời phản hồi (nếu có, không có thì để `""`)
  + `note`: ghi chú vai trò/mục đích lượt này (vd: "Chủ thớt đăng bài", "Hỏi về mùi vị", "Chủ thớt rep giải đáp")

Trả về JSON dạng:
{{
  "rows": [
    {{
      "post_index": 1,
      "post_content": "...",
      "member_name": "...",
      "comment_content": "...",
      "comment_status": "Chưa cmt",
      "question": "...",
      "answer": "...",
      "note": "..."
    }}
  ]
}}"""
    raw = _call_llm(prompt, SYSTEM_BASE, provider=provider, api_key=api_key)
    data = _extract_json(raw)
    rows = data.get("rows", [])
    for r in rows:
        r.setdefault("comment_status", "Chưa cmt")
    return rows


def edit_script_part(
    product: Dict[str, Any],
    rows: List[Dict[str, Any]],
    target_index: int,
    instruction: str,
    mode: str = "edit_row",
    provider: str = "gemini",
    api_key: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """
    mode:
      - 'edit_row': modify ONLY rows[target_index] according to instruction
      - 'regen_row': regenerate ONLY rows[target_index] naturally fitting surrounding context
      - 'regen_all': regenerate the entire rows list according to instruction
    """
    ctx = _build_product_context(product)
    rows_json = json.dumps(rows, ensure_ascii=False, indent=2)

    if mode in ("edit_row", "regen_row"):
        target_row = json.dumps(rows[target_index], ensure_ascii=False, indent=2)
        action_desc = (
            f"CHỈ CHỈNH SỬA duy nhất dòng số {target_index} theo yêu cầu: \"{instruction}\"."
            if mode == "edit_row"
            else f"TẠO LẠI duy nhất dòng số {target_index} với cách diễn đạt mới tự nhiên hơn (yêu cầu thêm: \"{instruction or 'giữ mạch hội thoại tự nhiên'}\")."
        )
        prompt = f"""{action_desc}
KHÔNG ĐƯỢC thay đổi cấu trúc các trường, và chỉ trả về JSON của đúng 1 dòng đã sửa đó.

THÔNG TIN SẢN PHẨM:
{ctx}

NGỮ CẢNH TOÀN BỘ KỊCH BẢN (để giữ sự liên kết):
{rows_json}

DÒNG CẦN SỬA (index {target_index}):
{target_row}

Trả về JSON dạng:
{{
  "row": {{
    "post_index": {rows[target_index].get("post_index", 1)},
    "post_content": "...",
    "member_name": "...",
    "comment_content": "...",
    "question": "...",
    "answer": "...",
    "note": "..."
  }}
}}"""
        raw = _call_llm(prompt, SYSTEM_BASE, provider=provider, api_key=api_key)
        data = _extract_json(raw)
        updated = list(rows)
        if "row" in data and isinstance(data["row"], dict):
            updated[target_index] = data["row"]
        return updated

    # regen_all
    prompt = f"""Hãy viết lại toàn bộ kịch bản hội thoại dưới đây theo yêu cầu: "{instruction or 'Tự nhiên hơn, đa dạng câu chữ hơn'}".
Giữ nguyên cấu trúc các trường và đảm bảo đúng thông tin sản phẩm.

THÔNG TIN SẢN PHẨM:
{ctx}

KỊCH BẢN HIỆN TẠI:
{rows_json}

Trả về JSON dạng:
{{
  "rows": [ ... ]
}}"""
    raw = _call_llm(prompt, SYSTEM_BASE, provider=provider, api_key=api_key)
    data = _extract_json(raw)
    return data.get("rows", rows)


def local_policy_precheck(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Fast deterministic check for sensitive/salesy words without needing an API call."""
    issues = []
    for idx, r in enumerate(rows):
        combined = " ".join(
            [
                str(r.get("post_content", "")),
                str(r.get("comment_content", "")),
                str(r.get("question", "")),
                str(r.get("answer", "")),
            ]
        )
        for pattern, reason in SENSITIVE_PATTERNS:
            for m in re.finditer(pattern, combined, flags=re.IGNORECASE):
                issues.append(
                    {
                        "row_index": idx,
                        "severity": "Cảnh báo",
                        "category": "Từ ngữ nhạy cảm / Vi phạm FB",
                        "original_text": m.group(0),
                        "reason": reason,
                        "suggestion": "Nên đổi sang cách nói chia sẻ trải nghiệm cá nhân nhẹ nhàng hơn.",
                    }
                )
    return issues


def check_content(
    product: Dict[str, Any],
    rows: List[Dict[str, Any]],
    provider: str = "gemini",
    api_key: Optional[str] = None,
) -> Dict[str, Any]:
    """Run local precheck + AI deep check for spelling, product accuracy, and FB policy."""
    local_issues = local_policy_precheck(rows)
    ctx = _build_product_context(product)
    rows_json = json.dumps(rows, ensure_ascii=False, indent=2)

    prompt = f"""Hãy kiểm tra kỹ toàn bộ kịch bản seeding dưới đây theo 3 tiêu chí:
1. Lỗi chính tả tiếng Việt (trừ các từ viết tắt Gen Z có chủ đích như ko, đc, mn, thui, í, nha).
2. Độ chính xác thông tin sản phẩm: có chi tiết nào bị sai lệch hoặc tự ý thêm thành phần/công dụng không có trong thông tin sản phẩm gốc không?
3. Từ ngữ nhạy cảm hoặc có nguy cơ vi phạm chính sách Facebook (tuyên bố y khoa quá mức, cam kết 100%, ngôn từ bán hàng lộ liễu).

THÔNG TIN SẢN PHẨM GỐC:
{ctx}

KỊCH BẢN CẦN KIỂM TRA:
{rows_json}

Trả về JSON dạng:
{{
  "overall_status": "An toàn" hoặc "Cần lưu ý",
  "summary": "Nhận xét tổng quan ngắn gọn",
  "issues": [
    {{
      "row_index": 0,
      "severity": "Cao" hoặc "Trung bình" hoặc "Nhẹ",
      "category": "Thông tin sản phẩm" hoặc "Chính sách Facebook" hoặc "Chính tả",
      "original_text": "Đoạn text có vấn đề",
      "reason": "Giải thích ngắn gọn",
      "suggestion": "Đề xuất cách diễn đạt thay thế"
    }}
  ]
}}"""
    raw = _call_llm(prompt, SYSTEM_BASE, provider=provider, api_key=api_key)
    data = _extract_json(raw)
    ai_issues = data.get("issues", [])
    all_issues = local_issues + ai_issues
    status = "Cần lưu ý" if all_issues else data.get("overall_status", "An toàn")
    return {
        "overall_status": status,
        "summary": data.get("summary", "Đã hoàn tất kiểm tra nội dung."),
        "issues": all_issues,
    }
