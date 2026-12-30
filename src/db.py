import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
IMAGES_DIR = DATA_DIR / "images"
EXPORTS_DIR = BASE_DIR / "exports"
DB_PATH = DATA_DIR / "seeding.db"


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_connection(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db(db_path: Path = DB_PATH) -> None:
    conn = get_connection(db_path)
    try:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                category TEXT NOT NULL DEFAULT '',
                name TEXT NOT NULL,
                variant TEXT NOT NULL DEFAULT '',
                highlights TEXT NOT NULL DEFAULT '',
                ingredients TEXT NOT NULL DEFAULT '',
                benefits TEXT NOT NULL DEFAULT '',
                target_needs TEXT NOT NULL DEFAULT '',
                usage TEXT NOT NULL DEFAULT '',
                image_path TEXT NOT NULL DEFAULT '',
                notes TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                UNIQUE(name, variant)
            );

            CREATE TABLE IF NOT EXISTS competitors (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                industry_group TEXT NOT NULL,
                our_products TEXT NOT NULL DEFAULT '',
                competitors_list TEXT NOT NULL DEFAULT '',
                price_sales TEXT NOT NULL DEFAULT '',
                pros TEXT NOT NULL DEFAULT '',
                cons TEXT NOT NULL DEFAULT '',
                UNIQUE(industry_group, our_products)
            );

            CREATE TABLE IF NOT EXISTS campaigns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                product_id INTEGER REFERENCES products(id) ON DELETE SET NULL,
                product_name TEXT NOT NULL,
                goal TEXT NOT NULL DEFAULT '',
                topic TEXT NOT NULL DEFAULT '',
                plan_json TEXT NOT NULL DEFAULT '[]',
                members_json TEXT NOT NULL DEFAULT '[]',
                script_json TEXT NOT NULL DEFAULT '[]',
                compliance_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'draft',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            """
        )
        conn.commit()
    finally:
        conn.close()


# ---------------- Products CRUD ----------------

def upsert_product(data: Dict[str, Any], db_path: Path = DB_PATH) -> int:
    conn = get_connection(db_path)
    now = _now()
    try:
        cur = conn.execute(
            """
            INSERT INTO products (
                category, name, variant, highlights, ingredients,
                benefits, target_needs, usage, image_path, notes,
                created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(name, variant) DO UPDATE SET
                category = excluded.category,
                highlights = excluded.highlights,
                ingredients = excluded.ingredients,
                benefits = excluded.benefits,
                target_needs = excluded.target_needs,
                usage = CASE WHEN excluded.usage != '' THEN excluded.usage ELSE products.usage END,
                image_path = CASE WHEN excluded.image_path != '' THEN excluded.image_path ELSE products.image_path END,
                notes = CASE WHEN excluded.notes != '' THEN excluded.notes ELSE products.notes END,
                updated_at = excluded.updated_at
            """,
            (
                data.get("category", "").strip(),
                data.get("name", "").strip(),
                data.get("variant", "").strip(),
                data.get("highlights", "").strip(),
                data.get("ingredients", "").strip(),
                data.get("benefits", "").strip(),
                data.get("target_needs", "").strip(),
                data.get("usage", "").strip(),
                data.get("image_path", "").strip(),
                data.get("notes", "").strip(),
                now,
                now,
            ),
        )
        conn.commit()
        row = conn.execute(
            "SELECT id FROM products WHERE name = ? AND variant = ?",
            (data.get("name", "").strip(), data.get("variant", "").strip()),
        ).fetchone()
        return int(row["id"]) if row else cur.lastrowid
    finally:
        conn.close()


def update_product(product_id: int, data: Dict[str, Any], db_path: Path = DB_PATH) -> None:
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            UPDATE products SET
                category = ?,
                name = ?,
                variant = ?,
                highlights = ?,
                ingredients = ?,
                benefits = ?,
                target_needs = ?,
                usage = ?,
                image_path = ?,
                notes = ?,
                updated_at = ?
            WHERE id = ?
            """,
            (
                data.get("category", "").strip(),
                data.get("name", "").strip(),
                data.get("variant", "").strip(),
                data.get("highlights", "").strip(),
                data.get("ingredients", "").strip(),
                data.get("benefits", "").strip(),
                data.get("target_needs", "").strip(),
                data.get("usage", "").strip(),
                data.get("image_path", "").strip(),
                data.get("notes", "").strip(),
                _now(),
                product_id,
            ),
        )
        conn.commit()
    finally:
        conn.close()


def delete_product(product_id: int, db_path: Path = DB_PATH) -> None:
    conn = get_connection(db_path)
    try:
        conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
        conn.commit()
    finally:
        conn.close()


def list_products(db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute(
            "SELECT * FROM products ORDER BY category, name, variant"
        ).fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def get_product(product_id: int, db_path: Path = DB_PATH) -> Optional[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        row = conn.execute("SELECT * FROM products WHERE id = ?", (product_id,)).fetchone()
        return dict(row) if row else None
    finally:
        conn.close()


# ---------------- Competitors ----------------

def upsert_competitor(data: Dict[str, Any], db_path: Path = DB_PATH) -> None:
    conn = get_connection(db_path)
    try:
        conn.execute(
            """
            INSERT INTO competitors (
                industry_group, our_products, competitors_list, price_sales, pros, cons
            ) VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(industry_group, our_products) DO UPDATE SET
                competitors_list = excluded.competitors_list,
                price_sales = excluded.price_sales,
                pros = excluded.pros,
                cons = excluded.cons
            """,
            (
                data.get("industry_group", "").strip(),
                data.get("our_products", "").strip(),
                data.get("competitors_list", "").strip(),
                data.get("price_sales", "").strip(),
                data.get("pros", "").strip(),
                data.get("cons", "").strip(),
            ),
        )
        conn.commit()
    finally:
        conn.close()


def list_competitors(db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT * FROM competitors ORDER BY id").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def find_competitors_for_product(product: Dict[str, Any], db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    """Match competitor rows relevant to a given product by category or name keywords."""
    all_comps = list_competitors(db_path)
    cat = (product.get("category") or "").lower()
    name = (product.get("name") or "").lower()
    matched = []
    for c in all_comps:
        grp = (c.get("industry_group") or "").lower()
        ours = (c.get("our_products") or "").lower()
        if (cat and cat.split()[0] in grp) or any(
            kw in ours for kw in name.split() if len(kw) > 3 and kw not in ("fluocaril", "sabai", "răng", "người")
        ):
            matched.append(c)
    return matched or all_comps


# ---------------- Campaigns / Saved Content ----------------

def save_campaign(data: Dict[str, Any], campaign_id: Optional[int] = None, db_path: Path = DB_PATH) -> int:
    conn = get_connection(db_path)
    now = _now()
    plan_str = json.dumps(data.get("plan", []), ensure_ascii=False)
    members_str = json.dumps(data.get("members", []), ensure_ascii=False)
    script_str = json.dumps(data.get("script", []), ensure_ascii=False)
    comp_str = json.dumps(data.get("compliance", {}), ensure_ascii=False)
    try:
        if campaign_id:
            conn.execute(
                """
                UPDATE campaigns SET
                    product_id = ?,
                    product_name = ?,
                    goal = ?,
                    topic = ?,
                    plan_json = ?,
                    members_json = ?,
                    script_json = ?,
                    compliance_json = ?,
                    status = ?,
                    updated_at = ?
                WHERE id = ?
                """,
                (
                    data.get("product_id"),
                    data.get("product_name", ""),
                    data.get("goal", ""),
                    data.get("topic", ""),
                    plan_str,
                    members_str,
                    script_str,
                    comp_str,
                    data.get("status", "draft"),
                    now,
                    campaign_id,
                ),
            )
            conn.commit()
            return campaign_id
        else:
            cur = conn.execute(
                """
                INSERT INTO campaigns (
                    product_id, product_name, goal, topic,
                    plan_json, members_json, script_json, compliance_json,
                    status, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    data.get("product_id"),
                    data.get("product_name", ""),
                    data.get("goal", ""),
                    data.get("topic", ""),
                    plan_str,
                    members_str,
                    script_str,
                    comp_str,
                    data.get("status", "draft"),
                    now,
                    now,
                ),
            )
            conn.commit()
            return int(cur.lastrowid)
    finally:
        conn.close()


def list_campaigns(product_name: Optional[str] = None, db_path: Path = DB_PATH) -> List[Dict[str, Any]]:
    conn = get_connection(db_path)
    try:
        if product_name:
            rows = conn.execute(
                "SELECT * FROM campaigns WHERE product_name = ? ORDER BY updated_at DESC",
                (product_name,),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM campaigns ORDER BY updated_at DESC").fetchall()
        result = []
        for r in rows:
            d = dict(r)
            d["plan"] = json.loads(d.pop("plan_json") or "[]")
            d["members"] = json.loads(d.pop("members_json") or "[]")
            d["script"] = json.loads(d.pop("script_json") or "[]")
            d["compliance"] = json.loads(d.pop("compliance_json") or "{}")
            result.append(d)
        return result
    finally:
        conn.close()


def delete_campaign(campaign_id: int, db_path: Path = DB_PATH) -> None:
    conn = get_connection(db_path)
    try:
        conn.execute("DELETE FROM campaigns WHERE id = ?", (campaign_id,))
        conn.commit()
    finally:
        conn.close()
