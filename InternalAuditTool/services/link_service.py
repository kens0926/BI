"""NAS／URL 常用連結看板服務。"""

from db_manager import DatabaseManager
from services.errors import ValidationError


class LinkService:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def list_categories(self) -> list[str]:
        with self.db.transaction() as conn:
            rows = conn.execute("SELECT name FROM link_categories ORDER BY id").fetchall()
        return [row["name"] for row in rows]

    def add_category(self, name: str) -> None:
        name = name.strip()
        if not name:
            raise ValidationError("分類名稱不可為空。")
        with self.db.transaction() as conn:
            conn.execute("INSERT INTO link_categories (name) VALUES (?)", (name,))

    def delete_category(self, name: str) -> None:
        with self.db.transaction() as conn:
            category = conn.execute(
                "SELECT id FROM link_categories WHERE name=?", (name,)
            ).fetchone()
            if not category:
                return
            used = conn.execute(
                "SELECT COUNT(*) AS c FROM resource_links WHERE category_id=?", (category["id"],)
            ).fetchone()["c"]
            if used:
                raise ValidationError("此分類仍有連結，請先移動或刪除連結。")
            conn.execute("DELETE FROM link_categories WHERE id=?", (category["id"],))

    def list_links(self, category: str = "", keyword: str = "") -> list[dict]:
        sql = """SELECT l.*, c.name AS category
                 FROM resource_links l
                 JOIN link_categories c ON c.id=l.category_id"""
        conditions, params = [], []
        if category:
            conditions.append("c.name=?")
            params.append(category)
        if keyword:
            conditions.append("(l.name LIKE ? OR l.address LIKE ? OR IFNULL(l.note,'') LIKE ?)")
            pattern = f"%{keyword}%"
            params.extend([pattern, pattern, pattern])
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY c.id, l.name"
        with self.db.transaction() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [dict(row) for row in rows]

    def save_link(self, link_id: int | None, name: str, link_type: str,
                  address: str, category: str, note: str, operator: str = "") -> None:
        name, address = name.strip(), address.strip()
        if not name or not address:
            raise ValidationError("名稱與連結／路徑不可為空。")
        if link_type not in ("nas", "url"):
            raise ValidationError("連結類型無效。")
        with self.db.transaction() as conn:
            category_row = conn.execute(
                "SELECT id FROM link_categories WHERE name=?", (category,)
            ).fetchone()
            if not category_row:
                raise ValidationError("請選擇有效分類。")
            if link_id:
                conn.execute(
                    """UPDATE resource_links
                       SET name=?, link_type=?, address=?, category_id=?, note=?,
                           updated_by=?, updated_at=CURRENT_TIMESTAMP
                       WHERE id=?""",
                    (name, link_type, address, category_row["id"], note.strip(), operator, link_id),
                )
            else:
                conn.execute(
                    """INSERT INTO resource_links
                       (name, link_type, address, category_id, note, updated_by)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (name, link_type, address, category_row["id"], note.strip(), operator),
                )

    def delete_link(self, link_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM resource_links WHERE id=?", (link_id,))
