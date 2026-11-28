"""
task_service.py — 模組 4/5：查核底稿（選題）與稽核結果維護、改善追蹤。
"""

import datetime

from db_manager import DatabaseManager
from services.errors import ConflictError, ValidationError

RESULT_STATUSES = ("待查核", "無異常", "發現缺失", "建議事項")
SEVERITIES = ("重大", "一般", "輕微")
CLOSE_STATUSES = ("不適用", "追蹤中", "已結案")


def _today() -> str:
    return datetime.date.today().isoformat()


class TaskService:
    def __init__(self, db: DatabaseManager):
        self.db = db

    # ---------- 選題（建立底稿清單） ----------
    def add_topics_to_plan(self, plan_id: int, question_ids: list[int], assigned_to: str = "") -> int:
        if not question_ids:
            raise ValidationError("請至少選擇一個查核主題 (Topic)")
        added = 0
        with self.db.transaction() as conn:
            cur = conn.cursor()
            for qid in question_ids:
                exists = cur.execute(
                    "SELECT id FROM audit_tasks WHERE plan_id = ? AND question_id = ?",
                    (plan_id, qid)).fetchone()
                if exists:
                    continue
                cur.execute("""
                    INSERT INTO audit_tasks (plan_id, question_id, assigned_to, result_status)
                    VALUES (?, ?, ?, '待查核')""", (plan_id, qid, assigned_to))
                cur.execute(
                    "INSERT INTO tracking_logs (task_id, action, note, logged_by) VALUES (?, ?, ?, ?)",
                    (cur.lastrowid, "選入查核主題", f"question_id={qid}", assigned_to or "系統"))
                added += 1
        return added

    def remove_task(self, task_id: int, operator: str = "") -> None:
        # audit_tasks 刪除時透過 ON DELETE CASCADE 一併清理 tracking_logs / attachments，
        # 不得在刪除後再對已不存在的 task_id 寫入 tracking_logs（會觸發 FK 失敗）。
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM audit_tasks WHERE id = ?", (task_id,))

    def list_tasks(self, plan_id: int) -> list[dict]:
        with self.db.transaction() as conn:
            rows = conn.execute("""
                SELECT t.id, t.plan_id, q.topic_code, q.topic_name, q.audit_procedure,
                       t.assigned_to, t.result_status, t.finding_severity, t.finding_detail,
                       t.recommendation, t.mgmt_response, t.due_date, t.closed_date,
                       t.close_status, t.evidence_path, t.version, t.updated_by, t.updated_at
                FROM audit_tasks t
                JOIN question_bank q ON q.id = t.question_id
                WHERE t.plan_id = ?
                ORDER BY q.topic_code""", (plan_id,)).fetchall()
        return [dict(r) for r in rows]

    # ---------- 結果維護（含樂觀鎖與驗證） ----------
    def update_result(self, task_id: int, expected_version: int, operator: str, **fields) -> dict:
        allowed = {"result_status", "finding_severity", "finding_detail", "recommendation",
                   "mgmt_response", "due_date", "close_status", "assigned_to", "evidence_path"}
        updates = {k: v for k, v in fields.items() if k in allowed and v is not None}
        if not updates:
            raise ValidationError("沒有任何要更新的欄位")

        status = updates.get("result_status")
        if status and status not in RESULT_STATUSES:
            raise ValidationError(f"查核結果必須為 {', '.join(RESULT_STATUSES)}")

        severity = updates.get("finding_severity")
        if severity is not None and severity != "" and severity not in SEVERITIES:
            raise ValidationError(f"缺失等級必須為 {', '.join(SEVERITIES)}")

        # 業務規則：發現缺失或建議事項 → 需改善期限，且追蹤狀態為「追蹤中」
        effective_status = status or self._current_status(task_id)
        if effective_status in ("發現缺失", "建議事項"):
            due = updates.get("due_date") or self._get_field(task_id, "due_date")
            if not due:
                raise ValidationError("「發現缺失」或「建議事項」必須填寫改善期限 (YYYY-MM-DD)")
            updates.setdefault("close_status", "追蹤中")
        elif effective_status == "無異常":
            updates.setdefault("close_status", "不適用")

        close = updates.get("close_status")
        if close and close not in CLOSE_STATUSES:
            raise ValidationError(f"追蹤狀態必須為 {', '.join(CLOSE_STATUSES)}")
        if close == "已結案":
            updates.setdefault("closed_date", _today())

        set_clause = ", ".join(f"{k} = ?" for k in updates)
        params = list(updates.values()) + [operator, task_id, expected_version]

        with self.db.transaction() as conn:
            cur = conn.cursor()
            cur.execute(
                f"UPDATE audit_tasks SET {set_clause}, version = version + 1, "
                "updated_by = ?, updated_at = CURRENT_TIMESTAMP "
                "WHERE id = ? AND version = ?", params)
            if cur.rowcount == 0:
                raise ConflictError("這筆查核結果已被其他同仁更新，請重新整理後再編輯。")
            note = ", ".join(f"{k}={v}" for k, v in updates.items())
            cur.execute(
                "INSERT INTO tracking_logs (task_id, action, note, logged_by) VALUES (?, ?, ?, ?)",
                (task_id, "更新查核結果", note, operator or "系統"))
            row = conn.execute("SELECT * FROM audit_tasks WHERE id = ?", (task_id,)).fetchone()
        return dict(row)

    def _current_status(self, task_id: int) -> str:
        return self._get_field(task_id, "result_status")

    def _get_field(self, task_id: int, column: str):
        with self.db.transaction() as conn:
            row = conn.execute(f"SELECT {column} FROM audit_tasks WHERE id = ?", (task_id,)).fetchone()
        return row[column] if row else None

    # ---------- 追蹤與逾期 ----------
    def overdue_tasks(self) -> list[dict]:
        with self.db.transaction() as conn:
            rows = conn.execute("""
                SELECT t.id, p.audit_title, q.topic_code, q.topic_name, t.due_date,
                       t.finding_severity, t.close_status, t.updated_by
                FROM audit_tasks t
                JOIN annual_plans p ON p.id = t.plan_id
                JOIN question_bank q ON q.id = t.question_id
                WHERE t.close_status = '追蹤中' AND t.due_date IS NOT NULL AND t.due_date < ?
                ORDER BY t.due_date""", (_today(),)).fetchall()
        return [dict(r) for r in rows]

    def history(self, plan_year: int = None, department: str = "", cycle: str = "",
               severity: str = "", status: str = "", keyword: str = "") -> list[dict]:
        sql = """
            SELECT p.plan_year, d.name AS department, c.name AS cycle_name,
                   p.audit_title, q.topic_code, q.topic_name, t.result_status,
                   t.finding_severity, t.finding_detail, t.recommendation,
                   t.mgmt_response, t.due_date, t.closed_date, t.close_status, t.updated_at
            FROM audit_tasks t
            JOIN annual_plans p ON p.id = t.plan_id
            JOIN question_bank q ON q.id = t.question_id
            JOIN departments d ON d.id = p.department_id
            JOIN process_cycles c ON c.id = p.process_cycle_id
        """
        conditions: list[str] = []
        params: list = []
        if plan_year:
            conditions.append("p.plan_year = ?")
            params.append(int(plan_year))
        if department:
            conditions.append("d.name = ?")
            params.append(department)
        if cycle:
            conditions.append("(c.code = ? OR c.name = ?)")
            params.extend([cycle, cycle])
        if severity:
            conditions.append("t.finding_severity = ?")
            params.append(severity)
        if status:
            conditions.append("t.result_status = ?")
            params.append(status)
        if keyword:
            like = f"%{keyword}%"
            conditions.append("(q.topic_name LIKE ? OR t.finding_detail LIKE ? OR t.recommendation LIKE ?)")
            params.extend([like, like, like])
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY p.plan_year DESC, p.audit_title, q.topic_code"

        with self.db.transaction() as conn:
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
        today = _today()
        for row in rows:
            row["逾期"] = "是" if (row["close_status"] == "追蹤中" and row["due_date"] and row["due_date"] < today) else ""
        return rows

    def tracking_logs(self, task_id: int) -> list[dict]:
        with self.db.transaction() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT log_date, action, note, logged_by FROM tracking_logs WHERE task_id = ? ORDER BY id DESC",
                (task_id,)).fetchall()]
