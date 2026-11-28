"""
risk_service.py — 模組 1：風險評估（3x3 矩陣）與參考資料（受查單位／作業循環）。
"""

from db_manager import DatabaseManager, RISK_LEVELS
from services.errors import ValidationError


class RiskService:
    def __init__(self, db: DatabaseManager):
        self.db = db

    # ---------- 參考資料 ----------
    def list_departments(self) -> list[dict]:
        with self.db.transaction() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT id, name FROM departments ORDER BY name").fetchall()]

    def list_cycles(self) -> list[dict]:
        with self.db.transaction() as conn:
            return [dict(r) for r in conn.execute(
                "SELECT id, code, name, description FROM process_cycles ORDER BY code").fetchall()]

    def _resolve_department(self, cur, name: str) -> int:
        row = cur.execute("SELECT id FROM departments WHERE name = ?", (name.strip(),)).fetchone()
        if row:
            return row["id"]
        cur.execute("INSERT INTO departments (name) VALUES (?)", (name.strip(),))
        return cur.lastrowid

    def _resolve_cycle(self, cur, code_or_name: str) -> int:
        key = code_or_name.strip()
        row = cur.execute(
            "SELECT id FROM process_cycles WHERE code = ? OR name = ?", (key, key)).fetchone()
        if row:
            return row["id"]
        raise ValidationError(f"找不到作業循環：{code_or_name}（請先建立或使用既有循環）")

    # ---------- 風險评估 ----------
    def add_assessment(self, assess_year: int, department: str, cycle: str,
                       impact_level: str, likelihood_level: str,
                       remarks: str = "", last_audit_month: str = "",
                       created_by: str = "") -> dict:
        if not assess_year or not (1900 <= int(assess_year) <= 2100):
            raise ValidationError("年度必須為 1900~2100 的年份")
        if impact_level not in RISK_LEVELS or likelihood_level not in RISK_LEVELS:
            raise ValidationError("影響程度與發生機率必須為「高／中／低」")

        score, level = self.db.calculate_risk(impact_level, likelihood_level)

        with self.db.transaction() as conn:
            cur = conn.cursor()
            dept_id = self._resolve_department(cur, department)
            cycle_id = self._resolve_cycle(cur, cycle)
            cur.execute("""
                INSERT INTO risk_assessments
                    (assess_year, department_id, process_cycle_id, impact_level,
                     likelihood_level, risk_score, overall_risk, last_audit_month,
                     remarks, created_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (assess_year, department_id, process_cycle_id)
                DO UPDATE SET
                    impact_level = excluded.impact_level,
                    likelihood_level = excluded.likelihood_level,
                    risk_score = excluded.risk_score,
                    overall_risk = excluded.overall_risk,
                    last_audit_month = excluded.last_audit_month,
                    remarks = excluded.remarks,
                    created_by = excluded.created_by
            """, (int(assess_year), dept_id, cycle_id, impact_level, likelihood_level,
                  score, level, last_audit_month or None, remarks, created_by))
        return {"score": score, "level": level}

    def list_assessments(self, assess_year: int = None, risk_level: str = None) -> list[dict]:
        sql = """
            SELECT r.id, r.assess_year, d.name AS department, c.code AS cycle_code,
                   c.name AS cycle_name, r.impact_level, r.likelihood_level,
                   r.risk_score, r.overall_risk, r.last_audit_month, r.remarks
            FROM risk_assessments r
            JOIN departments d ON d.id = r.department_id
            JOIN process_cycles c ON c.id = r.process_cycle_id
        """
        conditions: list[str] = []
        params: list = []
        if assess_year:
            conditions.append("r.assess_year = ?")
            params.append(int(assess_year))
        if risk_level:
            conditions.append("r.overall_risk = ?")
            params.append(risk_level)
        if conditions:
            sql += " WHERE " + " AND ".join(conditions)
        sql += " ORDER BY r.risk_score DESC, d.name, c.code"
        with self.db.transaction() as conn:
            return [dict(r) for r in conn.execute(sql, params).fetchall()]

    def delete_assessment(self, risk_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM risk_assessments WHERE id = ?", (risk_id,))
