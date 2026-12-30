from pathlib import Path
from typing import Any, Dict, List, Tuple
import openpyxl

from src.db import DB_PATH, init_db, upsert_competitor, upsert_product


def _clean(val: Any) -> str:
    if val is None:
        return ""
    return str(val).strip()


def _normalize_header(h: str) -> str:
    h_low = h.strip().lower()
    if "tên sản phẩm" in h_low:
        return "name"
    if "đặc điểm" in h_low:
        return "highlights"
    if "thành phần" in h_low or "cấu tạo" in h_low:
        return "ingredients"
    if "công dụng" in h_low:
        return "benefits"
    if "phân loại" in h_low:
        return "variant"
    if "nhu cầu" in h_low or "phù hợp" in h_low:
        return "target_needs"
    if "nhóm ngành hàng" in h_low:
        return "industry_group"
    if "sản phẩm sabai" in h_low:
        return "our_products"
    if "đối thủ" in h_low:
        return "competitors_list"
    if "giá" in h_low or "lượt bán" in h_low:
        return "price_sales"
    if "ưu điểm" in h_low:
        return "pros"
    if "nhược điểm" in h_low:
        return "cons"
    return h_low


def import_excel_file(
    xlsx_path: Path, db_path: Path = DB_PATH
) -> Tuple[int, int, List[str]]:
    """
    Import all sheets from the product analysis Excel workbook into SQLite.
    Returns (num_products, num_competitors, sheet_summaries).
    """
    init_db(db_path)
    wb = openpyxl.load_workbook(str(xlsx_path), data_only=True)

    products_count = 0
    competitors_count = 0
    summaries: List[str] = []

    for sheet_name in wb.sheetnames:
        ws = wb[sheet_name]

        # Build a merged-cell lookup: (row, col) -> top-left cell value
        merged_values: Dict[Tuple[int, int], Any] = {}
        for merged_range in ws.merged_cells.ranges:
            top_left_val = ws.cell(merged_range.min_row, merged_range.min_col).value
            for r in range(merged_range.min_row, merged_range.max_row + 1):
                for c in range(merged_range.min_col, merged_range.max_col + 1):
                    merged_values[(r, c)] = top_left_val

        def cell_val(r: int, c: int) -> str:
            if (r, c) in merged_values:
                return _clean(merged_values[(r, c)])
            return _clean(ws.cell(r, c).value)

        # Find header row (row 1)
        headers: Dict[int, str] = {}
        for c in range(1, ws.max_column + 1):
            raw_h = cell_val(1, c)
            if raw_h:
                headers[c] = _normalize_header(raw_h)

        if not headers:
            continue

        # Competitor sheet
        if "đối thủ" in sheet_name.lower() or "competitors_list" in headers.values():
            sheet_comp = 0
            for r in range(2, ws.max_row + 1):
                row_data = {headers[c]: cell_val(r, c) for c in headers}
                if not any(row_data.values()):
                    continue
                if row_data.get("industry_group") or row_data.get("competitors_list"):
                    upsert_competitor(row_data, db_path)
                    competitors_count += 1
                    sheet_comp += 1
            summaries.append(f"Sheet '{sheet_name}': {sheet_comp} nhóm đối thủ")
            continue

        # Product sheets
        parsed_rows: List[Dict[str, str]] = []
        sheet_usage_note = ""
        last_product_base: Dict[str, str] = {}

        for r in range(2, ws.max_row + 1):
            row_data = {headers[c]: cell_val(r, c) for c in headers}
            if not any(row_data.values()):
                continue

            first_col_val = row_data.get("name", "")
            # Check if this row is a global usage instruction footer
            if first_col_val.lower().startswith("cách sử dụng"):
                sheet_usage_note = first_col_val
                continue

            # If name is empty due to unmerged-yet continuation row (e.g., variant/target_needs continuation)
            if not first_col_val and last_product_base:
                # Merge target_needs or create variant if variant is present
                if row_data.get("variant"):
                    merged_row = dict(last_product_base)
                    merged_row["variant"] = row_data["variant"]
                    if row_data.get("target_needs"):
                        merged_row["target_needs"] = row_data["target_needs"]
                    parsed_rows.append(merged_row)
                elif row_data.get("target_needs") and parsed_rows:
                    # Append extra target_needs to the previous product row
                    prev = parsed_rows[-1]
                    prev["target_needs"] = (
                        prev.get("target_needs", "") + "\n" + row_data["target_needs"]
                    ).strip()
                continue

            # Normal product row
            row_data["category"] = sheet_name
            last_product_base = dict(row_data)

            # Check if same (name, variant) already exists in parsed_rows (due to vertically merged A..D cells)
            existing = next(
                (
                    p
                    for p in parsed_rows
                    if p.get("name") == row_data.get("name")
                    and p.get("variant", "") == row_data.get("variant", "")
                ),
                None,
            )
            if existing is not None:
                new_needs = row_data.get("target_needs", "")
                if new_needs and new_needs not in existing.get("target_needs", ""):
                    existing["target_needs"] = (
                        existing.get("target_needs", "") + "\n" + new_needs
                    ).strip()
            else:
                parsed_rows.append(row_data)

        # Attach sheet-level usage note to all products in this sheet
        sheet_prod = 0
        for p in parsed_rows:
            if sheet_usage_note and not p.get("usage"):
                p["usage"] = sheet_usage_note
            upsert_product(p, db_path)
            products_count += 1
            sheet_prod += 1

        summaries.append(f"Sheet '{sheet_name}': {sheet_prod} sản phẩm/biến thể")

    return products_count, competitors_count, summaries
