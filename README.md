# Công cụ AI Hỗ Trợ Seeding Facebook

Ứng dụng chạy cục bộ trên máy tính cá nhân giúp quản lý thông tin sản phẩm, tìm ý tưởng, lập kế hoạch, viết bài & chia lời thoại Gen Z tự nhiên cho từng thành viên, kiểm tra chính tả/chính sách Facebook và xuất ra file Excel (`.xlsx`) / Google Sheets.

## Cài đặt nhanh trên máy cá nhân

1. Cài Python 3.10+ (khuyên dùng 3.12).
2. Mở terminal tại thư mục `fb_seeding_tool` và cài thư viện:
   ```bash
   pip install -r requirements.txt
   ```
3. Sao chép `.env.example` thành `.env` và điền `GEMINI_API_KEY` (lấy miễn phí/giá rẻ tại Google AI Studio) hoặc `OPENAI_API_KEY`. Bạn cũng có thể nhập trực tiếp API Key ở thanh bên trái khi mở ứng dụng.
4. Chạy ứng dụng:
   - **Windows:** nhấn đúp `run.bat`
   - **macOS / Linux:** chạy `bash run.sh` (hoặc `streamlit run app.py`)

## Cấu trúc thư mục
- `app.py` — Giao diện Streamlit 9 bước + Quản lý sản phẩm + Kho nội dung.
- `src/db.py` — Cơ sở dữ liệu SQLite (`data/seeding.db`).
- `src/excel_importer.py` — Bộ đọc file Excel đa sheet (xử lý ô gộp, cách sử dụng, bảng đối thủ).
- `src/ai_engine.py` — Kết nối Gemini / OpenAI API, sinh ý tưởng, kế hoạch, hội thoại Gen Z, sửa từng dòng, kiểm tra nội dung.
- `src/exporter.py` — Xuất file Excel `.xlsx` 9 cột và CSV cho Google Sheets.
