"""稽核專案細部時程服務。"""

from db_manager import DatabaseManager
from services.errors import ValidationError


class ScheduleService:
    def __init__(self, db: DatabaseManager):
        self.db = db

    def list_schedules(self, plan_id: int) -> list[dict]:
        with self.db.transaction() as conn:
            rows = conn.execute(
                """SELECT * FROM project_schedules
                   WHERE plan_id = ? ORDER BY start_date, end_date, id""",
                (plan_id,),
            ).fetchall()
        return [dict(row) for row in rows]

    def create_schedule(self, plan_id: int, task_name: str, owner: str,
                        start_date: str, end_date: str, progress: int,
                        operator: str = "") -> int:
        self._validate(plan_id, task_name, start_date, end_date, progress)
        with self.db.transaction() as conn:
            cur = conn.execute(
                """INSERT INTO project_schedules
                   (plan_id, task_name, owner, start_date, end_date, progress, updated_by)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (plan_id, task_name, owner, start_date, end_date, progress, operator),
            )
            return cur.lastrowid

    def update_schedule(self, schedule_id: int, task_name: str, owner: str,
                        start_date: str, end_date: str, progress: int,
                        operator: str = "") -> None:
        self._validate(None, task_name, start_date, end_date, progress)
        with self.db.transaction() as conn:
            conn.execute(
                """UPDATE project_schedules
                   SET task_name=?, owner=?, start_date=?, end_date=?,
                       progress=?, updated_by=?, updated_at=CURRENT_TIMESTAMP
                   WHERE id=?""",
                (task_name, owner, start_date, end_date, progress, operator, schedule_id),
            )

    def delete_schedule(self, schedule_id: int) -> None:
        with self.db.transaction() as conn:
            conn.execute("DELETE FROM project_schedules WHERE id=?", (schedule_id,))

    @staticmethod
    def _validate(plan_id, task_name: str, start_date: str, end_date: str,
                  progress: int) -> None:
        if plan_id is not None and int(plan_id) <= 0:
            raise ValidationError("請先選擇稽核專案。")
        if not task_name.strip():
            raise ValidationError("工作項目不可為空。")
        if len(start_date) != 10 or len(end_date) != 10:
            raise ValidationError("日期格式應為 YYYY-MM-DD。")
        if end_date < start_date:
            raise ValidationError("結束日期不可早於開始日期。")
        if not 0 <= int(progress) <= 100:
            raise ValidationError("進度必須介於 0 到 100。")
