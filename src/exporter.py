import csv
import io
import json
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from src.db import EXPORTS_DIR

EXPORT_COLUMNS = [
    "Bài #",
    "Bài đăng",
    "Tên thành viên",
    "Nội dung bình luận",
    "Trạng thái",
]


def build_export_rows(script_rows: List[Dict[str, Any]]) -> List[List[str]]:
    """Convert script_rows into clean 5-column rows."""
    rows: List[List[str]] = []
    for r in script_rows:
        rows.append(
            [
                str(r.get("post_index", "") or ""),
                str(r.get("post_content", "") or ""),
                str(r.get("member_name", "") or ""),
                str(r.get("comment_content", "") or ""),
                str(r.get("comment_status", "Chưa cmt") or "Chưa cmt"),
            ]
        )
    return rows


def export_to_xlsx(
    product_name: str,
    topic: str,
    goal: str,
    script_rows: List[Dict[str, Any]],
    output_path: Optional[Path] = None,
) -> Path:
    """Export approved seeding script to a cleanly formatted .xlsx file."""
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    if output_path is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in product_name)[:35]
        output_path = EXPORTS_DIR / f"seeding_{safe_name}_{ts}.xlsx"

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Kich ban Seeding"

    # Title / Metadata banner (Rows 1-2)
    title_font = Font(name="Calibri", size=12, bold=True, color="1F4E78")
    meta_font = Font(name="Calibri", size=10, italic=True, color="4B5563")
    ws.merge_cells("A1:E1")
    ws["A1"] = f"KỊCH BẢN SEEDING: {product_name}"
    ws["A1"].font = title_font
    ws["A1"].alignment = Alignment(vertical="center")
    ws.row_dimensions[1].height = 24

    ws.merge_cells("A2:E2")
    ws["A2"] = f"Chủ đề: {topic}  |  Mục tiêu: {goal}"
    ws["A2"].font = meta_font
    ws["A2"].alignment = Alignment(vertical="center", wrap_text=True)
    ws.row_dimensions[2].height = 20

    # Table Header (Row 3)
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=11)
    post_alt_fill = PatternFill(start_color="F3F6FA", end_color="F3F6FA", fill_type="solid")
    status_pending_fill = PatternFill(start_color="FFF3CD", end_color="FFF3CD", fill_type="solid")
    status_done_fill = PatternFill(start_color="D1E7DD", end_color="D1E7DD", fill_type="solid")
    thin_side = Side(border_style="thin", color="D0D7DE")
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    ws.append(EXPORT_COLUMNS)  # Row 3
    for col_idx in range(1, len(EXPORT_COLUMNS) + 1):
        cell = ws.cell(row=3, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = cell_border
    ws.row_dimensions[3].height = 26

    # Data rows (starting Row 4)
    flat_rows = build_export_rows(script_rows)
    for idx, row_vals in enumerate(flat_rows):
        row_num = 4 + idx
        ws.append(row_vals)

        # Alternate background color by post_index for clear visual grouping
        try:
            post_num = int(float(row_vals[0])) if row_vals[0] else 1
        except ValueError:
            post_num = 1
        use_alt = post_num % 2 == 0

        for col_idx in range(1, len(EXPORT_COLUMNS) + 1):
            cell = ws.cell(row=row_num, column=col_idx)
            cell.font = body_font
            cell.border = cell_border
            if col_idx in (1, 5):
                cell.alignment = Alignment(horizontal="center", vertical="top", wrap_text=True)
            else:
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)

            if col_idx == 5:
                st_val = row_vals[4].lower()
                if "đã" in st_val:
                    cell.fill = status_done_fill
                else:
                    cell.fill = status_pending_fill
            elif use_alt:
                cell.fill = post_alt_fill

    # Column widths
    col_widths = [10, 48, 20, 48, 16]
    for col_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    ws.freeze_panes = "A4"
    wb.save(str(output_path))
    return output_path


def export_to_csv_bytes(script_rows: List[Dict[str, Any]]) -> bytes:
    """Export UTF-8 with BOM CSV bytes (5 clean columns)."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(EXPORT_COLUMNS)
    for r in build_export_rows(script_rows):
        writer.writerow(r)
    return buf.getvalue().encode("utf-8-sig")


def push_to_google_sheets_webhook(
    webhook_url: str,
    product_name: str,
    topic: str,
    goal: str,
    script_rows: List[Dict[str, Any]],
) -> Tuple[bool, str]:
    """Send formatted seeding rows directly to a Google Apps Script Web App connected to the user's Google Sheet."""
    url = (webhook_url or "").strip()
    if not url.startswith("https://script.google.com/"):
        return False, "Link Web App không hợp lệ (phải bắt đầu bằng https://script.google.com/...)."

    payload = {
        "product_name": product_name,
        "topic": topic,
        "goal": goal,
        "headers": EXPORT_COLUMNS,
        "rows": build_export_rows(script_rows),
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            body = resp.read().decode("utf-8", errors="ignore")
            return True, f"Đã xuất thẳng {len(payload['rows'])} dòng sang Google Sheets! ({body[:120]})"
    except Exception as e:
        return False, f"Lỗi khi gửi sang Google Sheets: {e}"
