import csv
import io
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from src.db import EXPORTS_DIR

EXPORT_COLUMNS = [
    "Sản phẩm",
    "Chủ đề seeding",
    "Mục tiêu seeding",
    "Bài đăng",
    "Tên thành viên",
    "Nội dung bình luận",
    "Trạng thái cmt",
    "Câu hỏi",
    "Câu trả lời",
    "Ghi chú",
]


def build_export_rows(
    product_name: str,
    topic: str,
    goal: str,
    script_rows: List[Dict[str, Any]],
) -> List[List[str]]:
    """Convert script_rows into flat 10-column rows (one interaction per row)."""
    rows: List[List[str]] = []
    for r in script_rows:
        rows.append(
            [
                product_name,
                topic,
                goal,
                str(r.get("post_content", "") or ""),
                str(r.get("member_name", "") or ""),
                str(r.get("comment_content", "") or ""),
                str(r.get("comment_status", "Chưa cmt") or "Chưa cmt"),
                str(r.get("question", "") or ""),
                str(r.get("answer", "") or ""),
                str(r.get("note", "") or ""),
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
    """Export approved seeding script to a formatted .xlsx file."""
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)
    if output_path is None:
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        safe_name = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in product_name)[:35]
        output_path = EXPORTS_DIR / f"seeding_{safe_name}_{ts}.xlsx"

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Kich ban Seeding"

    # Styles
    header_fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    header_font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    body_font = Font(name="Calibri", size=11)
    alt_fill = PatternFill(start_color="F4F7FA", end_color="F4F7FA", fill_type="solid")
    thin_border_side = Side(border_style="thin", color="D0D7DE")
    cell_border = Border(
        left=thin_border_side, right=thin_border_side, top=thin_border_side, bottom=thin_border_side
    )

    # Write header
    ws.append(EXPORT_COLUMNS)
    for col_idx in range(1, len(EXPORT_COLUMNS) + 1):
        cell = ws.cell(row=1, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = cell_border
    ws.row_dimensions[1].height = 28

    # Write data rows
    flat_rows = build_export_rows(product_name, topic, goal, script_rows)
    for row_idx, row_vals in enumerate(flat_rows, start=2):
        ws.append(row_vals)
        is_alt = row_idx % 2 == 1
        for col_idx in range(1, len(EXPORT_COLUMNS) + 1):
            cell = ws.cell(row=row_idx, column=col_idx)
            cell.font = body_font
            cell.alignment = Alignment(vertical="top", wrap_text=True)
            cell.border = cell_border
            if is_alt:
                cell.fill = alt_fill

    # Column widths
    col_widths = [24, 26, 24, 42, 18, 38, 16, 30, 34, 24]
    for col_idx, width in enumerate(col_widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width

    ws.freeze_panes = "A2"
    wb.save(str(output_path))
    return output_path


def export_to_csv_bytes(
    product_name: str,
    topic: str,
    goal: str,
    script_rows: List[Dict[str, Any]],
) -> bytes:
    """Export UTF-8 with BOM CSV bytes for easy import into Google Sheets."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(EXPORT_COLUMNS)
    for r in build_export_rows(product_name, topic, goal, script_rows):
        writer.writerow(r)
    return buf.getvalue().encode("utf-8-sig")


def upload_to_google_drive_as_sheet(xlsx_path: Path) -> Tuple[bool, str]:
    """Optional: upload the .xlsx file to Google Drive (convertible to Google Sheets) via gdrive CLI."""
    try:
        res = subprocess.run(
            ["gdrive", "upload", str(xlsx_path)],
            capture_output=True,
            text=True,
            timeout=20,
        )
        if res.returncode == 0:
            return True, res.stdout.strip() or "Đã tải file lên Google Drive thành công."
        return False, res.stderr.strip() or res.stdout.strip() or "Không thể tải lên Google Drive."
    except FileNotFoundError:
        return False, "Không tìm thấy lệnh gdrive CLI trên máy."
    except Exception as e:
        return False, str(e)
