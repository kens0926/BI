"""
plan_service.py — 模組 2：年度稽核計畫（從風險評估衍生，含樂觀鎖更新）。
"""

from db_manager import DatabaseManager
from services.errors import ConflictError, ValidationError

PLAN_STATUSES = ("未開始", "進行中", "已結案", "取消")


def _validate_month(value: str) -> None:
    if len(value) != 7 or value[4] != "-":
        raise ValidationError("預計月份格式應為 YYYY-MM（例如 2026-05）")
    year_part, month_part = value.split("-")
    if not (year_part.isdigit() and month_part.isdigit() and 1 <= int(month_part) <= 12):
        raise ValidationError("預計月份必須為有效的 YYYY-MM（月份 01~12）")


class PlanService:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def create_plan_from_risk(self, risk_id: int, plan_year: int, planned_month: str,
                              lead_auditor: str) -> int:
        if not (1900 <= int(plan_year) <= 2100):
            raise ValidationError("計畫年度必須為 1900~2100")
        _validate_month(planned_month)

        with self.db.transaction() as conn:
            cur = conn.cursor()
            risk = cur.execute("""
                SELECT r.id, d.name AS department, c.name AS cycle_name
                FROM risk_assessments r
                JOIN departments d ON d.id = r.department_id
                JOIN process_cycles c ON c.id = r.process_cycle_id
                WHERE r.id = ?""", (risk_id,)).fetchone()
            if not risk:
                raise ValidationError("找不到風險評估紀錄")

            title = f"{risk['cycle_name']}稽核（{risk['department']}）"
            cur.execute("""
                INSERT INTO annual_plans
                    (risk_id, plan_year, audit_title, department_id, process_cycle_id,
                     planned_month, lead_auditor, status)
                VALUES (?, ?, ?,
                        (SELECT department_id FROM risk_assessments WHERE id = ?),
                        (SELECT process_cycle_id FROM risk_assessments WHERE id = ?),
                        ?, ?, '未開始')""",
                        (risk_id, int(plan_year), title, risk_id, risk_id, planned_month, lead_auditor))
            return cur.lastrowid

    def list_plans(self, plan_year: int = None, status: str = None) -> list[dict]:
        sql = """
            SELECT p.id, p.risk_id, p.plan_year, p.audit_title, d.name AS department,
                   c.name AS cycle_name, p.planned_month, p.lead_auditor,
                   p.status, p.version, r.overall_risk, r.risk_score
            FROM annual_plans p
            JOIN departments d ON d.id = p.department_id
            JOIN process_cycles c ON c.id = p.process_cycle_id
            LEFT JOIN risk_assessments r ON r.id = p.risk_id
        """
        conditions: list[str] = []
        params: list = []
        if plan_year:
            conditions.append("p.plan_year = ?")
            params.append(int(plan_year))
        if status:
            conditions.append("p.status = ?")
            params.append(status)
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY p.plan_year DESC, p.planned_month, p.audit_title"
        with self.db.transaction() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def update_plan(self, plan_id: int, expected_version: int, operator: str = "", **fields) -> dict:
        """樂觀鎖更新：若他人已修改（version 不符）→ 拋 ConflictError。"""
        allowed = {"planned_month", "lead_auditor", "status", "audit_title"}
        updates = {k: v for k, v in fields.items() if k in allowed and v is not None}
        if not updates:
            raise ValidationError("沒有任何要更新的欄位")

        if "status" in updates and updates["status"] not in PLAN_STATUSES:
            raise ValidationError(f"狀態必須為 {', '.join(PLAN_STATUSES)}")
        if "planned_month" in updates:
            _validate_month(updates["planned_month"])

        set_clause = ", ".join(f"{k} = ?" for k in updates)

        with self.db.transaction() as conn:
            cur = conn.cursor()
            cur.execute(
                f"UPDATE annual_plans SET {set_clause}, version = version + 1, updated_by = ? "
                "WHERE id = ? AND version = ?",
                list(updates.values()) + [operator, plan_id, expected_version])
            if cur.rowcount == 0:
                raise ConflictError("這筆計畫已被其他同仁更新，請重新整理後再編輯。")
            row = conn.execute("SELECT * FROM annual_plans WHERE id = ?", (plan_id,)).fetchone()
        return dict(row)

    def delete_plan(self, plan_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM annual_plans WHERE id = ?", (plan_id,))
