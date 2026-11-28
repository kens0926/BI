"""
question_service.py — 模組 3：稽核題庫（查核程式）管理，含 Excel 批次匯入／匯出。
"""

from db_manager import DatabaseManager
from services.errors import ValidationError


IMPORT_COLUMNS = [
    "topic_code", "process_cycle", "topic_name", "control_objective",
    "audit_procedure", "sample_method", "common_finding_type", "is_active",
]

HEADER_ALIASES = {
    "topic_code": "topic_code",
    "題目編號": "topic_code",
    "process_cycle": "process_cycle",
    "作業循環": "process_cycle",
    "topic_name": "topic_name",
    "查核主題": "topic_name",
    "control_objective": "control_objective",
    "控制目標": "control_objective",
    "audit_procedure": "audit_procedure",
    "查核步驟與抽樣": "audit_procedure",
    "查核步驟與抽樣方法": "audit_procedure",
    "查核步驟": "audit_procedure",
    "sample_method": "sample_method",
    "抽樣方法": "sample_method",
    "抽樣方法建議": "sample_method",
    "common_finding_type": "common_finding_type",
    "常見缺失類型": "common_finding_type",
    "is_active": "is_active",
    "啟用": "is_active",
}


def _cell_str(value) -> str:
    return "" if value is None else str(value).strip()


class QuestionService:
    def __init__(self, db: DatabaseManager):
        self.db = db

    # ---------- CRUD ----------
    def add_question(self, process_cycle: str, topic_code: str, topic_name: str,
                     audit_procedure: str, control_objective: str = "",
                     sample_method: str = "", common_finding_type: str = "",
                     is_active: int = 1) -> int:
        if not topic_code or not topic_name or not audit_procedure:
            raise ValidationError("題目編號、查核主題與查核步驟為必填")

        with self.db.transaction() as conn:
            cur = conn.cursor()
            cycle = cur.execute(
                "SELECT id FROM process_cycles WHERE code = ? OR name = ?",
                (process_cycle.strip(), process_cycle.strip())).fetchone()
            if not cycle:
                raise ValidationError(f"找不到作業循環：{process_cycle}")

            cur.execute("""
                INSERT INTO question_bank
                    (process_cycle_id, topic_code, topic_name, control_objective,
                     audit_procedure, sample_method, common_finding_type, is_active)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (topic_code)
                DO UPDATE SET
                    process_cycle_id = excluded.process_cycle_id,
                    topic_name = excluded.topic_name,
                    control_objective = excluded.control_objective,
                    audit_procedure = excluded.audit_procedure,
                    sample_method = excluded.sample_method,
                    common_finding_type = excluded.common_finding_type,
                    is_active = excluded.is_active
            """, (cycle["id"], topic_code.strip(), topic_name.strip(), control_objective,
                  audit_procedure, sample_method, common_finding_type, int(is_active)))
            return cur.lastrowid

    def search_questions(self, cycle: str = "", keyword: str = "", active_only: bool = True) -> list[dict]:
        sql = """
            SELECT q.id, c.code AS cycle_code, c.name AS cycle_name, q.topic_code,
                   q.topic_name, q.control_objective, q.audit_procedure,
                   q.sample_method, q.common_finding_type, q.is_active
            FROM question_bank q
            JOIN process_cycles c ON c.id = q.process_cycle_id
        """
        conditions: list[str] = []
        params: list = []
        if cycle:
            conditions.append("(c.code = ? OR c.name = ?)")
            params.extend([cycle, cycle])
        if keyword:
            like = f"%{keyword}%"
            conditions.append("(q.topic_code LIKE ? OR q.topic_name LIKE ? OR q.audit_procedure LIKE ?)")
            params.extend([like, like, like])
        if active_only:
            conditions.append("q.is_active = 1")
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY c.code, q.topic_code"
        with self.db.transaction() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def toggle_active(self, question_id: int, is_active: bool) -> None:
        with self.db.transaction() as conn:
            conn.execute("UPDATE question_bank SET is_active = ? WHERE id = ?",
                         (1 if is_active else 0, question_id))

    def delete_question(self, question_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM question_bank WHERE id = ?", (question_id,))

    # ---------- Excel 匯入／匯出 ----------
    def import_from_excel(self, file_path: str) -> dict:
        """
        匯入題庫：第一列為表頭，支援英文欄位名或匯出格式中文表頭。
        回傳 {"created": n, "updated": n, "errors": [..]}；整批以一個事務完成。
        """
        from openpyxl import load_workbook

        wb = load_workbook(file_path, read_only=True)
        try:
            ws = wb.active
            rows = list(ws.iter_rows(values_only=True))
        finally:
            wb.close()
        if not rows:
            raise ValidationError("Excel 檔案是空的")

        header = [HEADER_ALIASES.get(_cell_str(c).lower(), "") for c in rows[0]]
        missing = [c for c in IMPORT_COLUMNS if c not in header]
        if missing:
            raise ValidationError(f"Excel 缺少必要欄位：{', '.join(missing)}")

        index = {col: header.index(col) for col in IMPORT_COLUMNS}
        created = updated = 0
        errors: list[str] = []

        with self.db.transaction() as conn:
            cur = conn.cursor()
            for line_no, raw in enumerate(rows[1:], start=2):
                values = [raw[index[col]] if index[col] < len(raw) else None for col in IMPORT_COLUMNS]
                code = _cell_str(values[0])
                cycle = _cell_str(values[1])
                name = _cell_str(values[2])
                procedure = _cell_str(values[4])

                if not code:
                    errors.append(f"第 {line_no} 列：題目編號為空，已略過")
                    continue
                if not cycle or not name or not procedure:
                    errors.append(f"第 {line_no} 列：作業循環／查核主題／查核步驟不可為空")
                    continue

                cycle_row = cur.execute(
                    "SELECT id FROM process_cycles WHERE code = ? OR name = ?", (cycle, cycle)).fetchone()
                if not cycle_row and " " in cycle:
                    prefix = cycle.split(None, 1)[0]
                    cycle_row = cur.execute(
                        "SELECT id FROM process_cycles WHERE code = ? OR name = ?", (prefix, prefix)).fetchone()
                if not cycle_row:
                    errors.append(f"第 {line_no} 列：作業循環「{cycle}」不存在")
                    continue

                before = cur.execute("SELECT id FROM question_bank WHERE topic_code = ?", (code,)).fetchone()
                active_raw = _cell_str(values[7]) or "1"
                active = 1 if active_raw.lower() in ("1", "y", "true", "是") else 0
                cur.execute("""
                    INSERT INTO question_bank
                        (process_cycle_id, topic_code, topic_name, control_objective,
                         audit_procedure, sample_method, common_finding_type, is_active)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT (topic_code)
                    DO UPDATE SET
                        process_cycle_id = excluded.process_cycle_id,
                        topic_name = excluded.topic_name,
                        control_objective = excluded.control_objective,
                        audit_procedure = excluded.audit_procedure,
                        sample_method = excluded.sample_method,
                        common_finding_type = excluded.common_finding_type,
                        is_active = excluded.is_active
                """, (cycle_row["id"], code, name, _cell_str(values[3]), procedure,
                      _cell_str(values[5]), _cell_str(values[6]), active))
                if before:
                    updated += 1
                else:
                    created += 1

        return {"created": created, "updated": updated, "errors": errors}

    def export_to_excel(self, file_path: str) -> str:
        from openpyxl import Workbook
        from openpyxl.styles import Font

        wb = Workbook()
        ws = wb.active
        ws.title = "稽核題庫"
        headers = ["題目編號", "作業循環", "查核主題", "控制目標", "查核步驟與抽樣",
                   "抽樣方法", "常見缺失類型", "啟用"]
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True)

        for q in self.search_questions(active_only=False):
            ws.append([q["topic_code"], f"{q['cycle_code']} {q['cycle_name']}", q["topic_name"],
                       q["control_objective"] or "", q["audit_procedure"] or "",
                       q["sample_method"] or "", q["common_finding_type"] or "",
                       "是" if q["is_active"] else "否"])

        for column_letter, width in zip("ABCDEFGH", (12, 20, 34, 26, 50, 18, 22, 8)):
            ws.column_dimensions[column_letter].width = width
        wb.save(file_path)
        return file_path
