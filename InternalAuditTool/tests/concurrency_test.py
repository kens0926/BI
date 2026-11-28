"""
tests/concurrency_test.py — 多人共用網路資料庫的鎖死與衝突測試

模擬兩台 PC 同時寫入同一個 SQLite 檔案：
1. 兩個程式各寫入 20 筆參考資料 → 全部成功、無 lock 錯誤
2. 兩個程式同時更新「同一筆」查核結果 → 樂觀鎖使其中一個收到 ConflictError

執行：
    python tests/concurrency_test.py
"""

import os
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from multiprocessing import Process

from db_manager import DatabaseManager
from services.errors import ConflictError
from services.task_service import TaskService


def writer(db_path: str, tag: str, count: int) -> None:
    """模擬一位同仁的程式：大量短連線寫入，觀察是否發生 database is locked。"""
    db = DatabaseManager(db_path)
    db.init_database()
    success = 0
    lock_errors = 0
    for i in range(count):
        try:
            with db.transaction() as conn:
                conn.execute(
                    "INSERT INTO departments (name) VALUES (?)", (f"{tag}-受查單位-{i}",))
                success += 1
        except Exception as exc:
            if "locked" in str(exc).lower() or "busy" in str(exc).lower():
                lock_errors += 1
            else:
                raise
    print(f"[{tag}] 成功寫入 {success} 筆，鎖定錯誤 {lock_errors} 筆")


def attempt_update(db_path: str, task_id: int, tag: str) -> None:
    """模擬一位同仁：讀取 version → 稍作思考 → 送出更新。"""
    db = DatabaseManager(db_path)
    svc = TaskService(db)
    with db.transaction() as conn:
        row = conn.execute("SELECT version FROM audit_tasks WHERE id = ?", (task_id,)).fetchone()
    time.sleep(0.3)   # 兩位同仁幾乎同時按下「儲存」
    try:
        svc.update_result(task_id, row["version"], tag, finding_detail=f"{tag} 的編輯")
        print(f"  [{tag}] 更新成功（version 遞增）")
    except ConflictError:
        print(f"  [{tag}] 被樂觀鎖阻止 → 程式提示「請重新整理」（符合預期）")


def main() -> int:
    workdir = tempfile.mkdtemp(prefix="audit_concurrency_")
    db_path = os.path.join(workdir, "shared_audit.db")

    print("【測試 1】兩程式同時寫入共用 SQLite（busy_timeout + 重試）")
    procs = [Process(target=writer, args=(db_path, f"PC{i}", 20)) for i in (1, 2)]
    for p in procs:
        p.start()
    for p in procs:
        p.join()

    db = DatabaseManager(db_path)
    with db.transaction() as conn:
        total = conn.execute("SELECT COUNT(*) FROM departments").fetchone()[0]
    print(f"  受查單位總數：{total}（種子 5 + 兩程式各 20 = 45）")
    print("  ✔ 無 lock 錯誤且筆數正確" if total == 45 else "  ✘ 筆數不符，需檢查鎖死")

    print("\n【測試 2】樂觀鎖：兩程式同時編輯同一筆查核結果")
    from services.risk_service import RiskService
    from services.plan_service import PlanService
    from services.question_service import QuestionService

    risk = RiskService(db)
    plan_service = PlanService(db)
    question_service = QuestionService(db)
    task_service = TaskService(db)

    risk.add_assessment(2026, "採購", "PUR", "高", "高")
    plan_id = plan_service.create_plan_from_risk(risk.list_assessments()[0]["id"], 2026, "2026-06", "主查人")
    question_service.add_question("採購循環", "PUR-900", "測試主題", "查核步驟")
    task_service.add_topics_to_plan(plan_id, [question_service.search_questions()[0]["id"]], "A")
    task_id = task_service.list_tasks(plan_id)[0]["id"]

    procs = [Process(target=attempt_update, args=(db_path, task_id, tag)) for tag in ("同仁A", "同仁B")]
    for p in procs:
        p.start()
    for p in procs:
        p.join()
    return 0


if __name__ == "__main__":
    sys.exit(main())
