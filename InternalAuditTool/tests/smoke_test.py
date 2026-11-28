"""
tests/smoke_test.py — 端到端自我測試（不需 GUI）

執行：
    python tests/smoke_test.py

驗證項目：
1. Schema 建立與遷移、參考資料種子
2. 3x3 風險矩陣九種組合
3. 同年度/單位/循環重複評估 → upsert 不重複
4. 年度計畫樂觀鎖（舊版本更新 → ConflictError）
5. Excel 題庫匯入／匯出
6. 選入查核主題 → 底稿清單不重複
7. 「發現缺失」未填改善期限 → ValidationError；逾期追蹤
8. Word 稽核通知單產生與內容驗證
9. Excel 報表匯出（含逾期工作表）
10. 自動備份
"""

import datetime
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from docx import Document
from openpyxl import Workbook, load_workbook

from db_manager import DatabaseManager, RISK_MATRIX
from services.errors import ConflictError, ValidationError
from services.plan_service import PlanService
from services.question_service import QuestionService
from services.report_service import ReportService
from services.risk_service import RiskService
from services.task_service import TaskService

PASS = 0
FAIL = 0


def check(label: str, condition: bool, detail: str = "") -> None:
    global PASS, FAIL
    if condition:
        PASS += 1
        print(f"  ✔ {label}")
    else:
        FAIL += 1
        print(f"  ✘ {label}　{detail}")


def main() -> int:
    workdir = tempfile.mkdtemp(prefix="audit_smoke_")
    db = DatabaseManager(os.path.join(workdir, "audit_system.db"))

    print("【1】資料庫初始化與 Schema")
    version = db.init_database()
    check("schema 版本為 3（含唯讀查詢）", version == 3 and db.get_schema_version() == 3)
    with db.transaction() as conn:
        tables = {r["name"] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
    expected = {"schema_meta", "system_config", "operators", "departments", "process_cycles",
                "risk_assessments", "annual_plans", "question_bank", "audit_tasks",
                "tracking_logs", "attachments", "audit_notices", "audit_reports",
                "project_schedules", "link_categories", "resource_links"}
    check("原有及新增資料表皆存在", expected <= tables, str(sorted(tables)))
    check("種子資料：受查單位 5 筆、作業循環 5 筆",
          len(RiskService(db).list_departments()) == 5 and len(RiskService(db).list_cycles()) == 5)

    print("\n【2】3x3 風險矩陣")
    all_ok = True
    for impact in ("高", "中", "低"):
        for likelihood in ("高", "中", "低"):
            _, level = db.calculate_risk(impact, likelihood)
            if level != RISK_MATRIX[(impact, likelihood)]:
                all_ok = False
    check("九種組合的等級與矩陣查表一致", all_ok)

    print("\n【3】風險評估（重複評估 → upsert）")
    risk = RiskService(db)
    for _ in range(2):
        risk.add_assessment(assess_year=2026, department="採購", cycle="PUR",
                            impact_level="高", likelihood_level="中",
                            remarks="供應商評鑑與三價比較", created_by="測試員A")
    rows = risk.list_assessments(assess_year=2026)
    check("同年度/單位/循環只有一筆", len(rows) == 1, f"實際 {len(rows)} 筆")
    check("高×中 → 分數 6、等級 高", rows[0]["risk_score"] == 6 and rows[0]["overall_risk"] == "高")

    print("\n【4】年度計畫與樂觀鎖")
    plans = PlanService(db)
    try:
        plans.create_plan_from_risk(rows[0]["id"], 2026, "2026-13", "稽核員A")
        check("無效月份 2026-13 應被阻止", False, "竟然成功")
    except ValidationError:
        check("無效月份 2026-13 → ValidationError", True)
    plan_id = plans.create_plan_from_risk(rows[0]["id"], 2026, "2026-05", "稽核員A")
    current = plans.list_plans(plan_year=2026)[0]
    check("計畫建立成功且狀態為未開始", current["status"] == "未開始")

    try:
        plans.update_plan(plan_id, expected_version=current["version"] + 5, operator="測試員B", status="進行中")
        check("舊 version 更新應被阻止", False, "竟然成功（樂觀鎖失效）")
    except ConflictError:
        check("舊 version 更新 → 拋 ConflictError（樂觀鎖生效）", True)

    updated = plans.update_plan(plan_id, expected_version=current["version"], operator="測試員B", status="進行中")
    check("以正確 version 更新成功且版本 +1",
          updated["status"] == "進行中" and updated["version"] == current["version"] + 1)

    print("\n【5】題庫 Excel 匯入／匯出")
    questions = QuestionService(db)
    xlsx_path = os.path.join(workdir, "question_bank.xlsx")
    wb = Workbook()
    ws = wb.active
    ws.append(["topic_code", "process_cycle", "topic_name", "control_objective",
              "audit_procedure", "sample_method", "common_finding_type", "is_active"])
    ws.append(["PUR-001", "採購循環", "請購核可", "權責分工與核可",
              "抽查 25 筆請購單是否依權核可", "隨機抽樣 n=25", "未依權核可", 1])
    ws.append(["PUR-002", "採購循環", "三價比較", "價格合理性",
              "檢視 30 筆採購是否有三價比較紀錄", "判斷抽樣", "缺三價比較", 1])
    ws.append(["IT-001", "資訊安全循環", "權限審查", "最小權限",
              "比對 40 位使用者權限與職務", "全查", "權限過大", 1])
    ws.append(["XXX-001", "不存在循環", "測試列", "", "應被略過", "", "", 1])
    wb.save(xlsx_path)

    result = questions.import_from_excel(xlsx_path)
    check("匯入新增 3 筆、警告 1 筆（無效作業循環）",
          result["created"] == 3 and len(result["errors"]) == 1, str(result))
    second = questions.import_from_excel(xlsx_path)
    check("再次匯入 → 更新而非重複", second["updated"] == 3 and second["created"] == 0, str(second))
    export_path = os.path.join(workdir, "export_bank.xlsx")
    questions.export_to_excel(export_path)
    check("題庫 Excel 匯出成功", os.path.exists(export_path))
    roundtrip = questions.import_from_excel(export_path)
    check("匯出的中文表頭 Excel 可直接再匯入",
          roundtrip["updated"] == 3 and not roundtrip["errors"], str(roundtrip))

    # 純數字題號與無條件 active_only 查詢測試
    num_xlsx = os.path.join(workdir, "numeric_code.xlsx")
    wb_num = Workbook()
    ws_num = wb_num.active
    ws_num.append(["topic_code", "process_cycle", "topic_name", "control_objective",
                   "audit_procedure", "sample_method", "common_finding_type", "is_active"])
    ws_num.append([9001, "PUR", "純數字題號測試", "", "抽查步驟", "", "", 1])
    wb_num.save(num_xlsx)
    num_res = questions.import_from_excel(num_xlsx)
    check("純數字題號 Excel 可安全匯入", num_res["created"] == 1 and not num_res["errors"], str(num_res))
    all_active = questions.search_questions(cycle="", keyword="", active_only=True)
    check("無條件 active_only=True 查詢正常", len(all_active) == 4, f"實際 {len(all_active)}")

    print("\n【6】選入查核主題（底稿清單）")
    tasks = TaskService(db)
    bank = questions.search_questions(cycle="採購循環", active_only=True)
    ids = [q["id"] for q in bank]
    added_first = tasks.add_topics_to_plan(plan_id, ids, "測試員A")
    added_second = tasks.add_topics_to_plan(plan_id, ids, "測試員B")
    check("首次選入 3 筆", added_first == 3)
    check("重複選入不產生重複底稿列", added_second == 0 and len(tasks.list_tasks(plan_id)) == 3)

    # 移除一筆測試底稿（驗證不觸發 FK 失敗），剩餘維持 PUR-001/PUR-002
    numeric_task = next(t for t in tasks.list_tasks(plan_id) if t["topic_code"] == "9001")
    tasks.remove_task(numeric_task["id"], "測試員A")
    check("移除底稿列成功且不觸發 FK 錯誤", len(tasks.list_tasks(plan_id)) == 2)

    print("\n【7】結果維護驗證與逾期追蹤")
    task = tasks.list_tasks(plan_id)[0]
    try:
        tasks.update_result(task["id"], task["version"], "測試員A", result_status="發現缺失",
                            finding_severity="重大", finding_detail="12 筆請購未依權核可")
        check("未填改善期限應被阻止", False, "竟然成功（驗證規則失效）")
    except ValidationError:
        check("「發現缺失」未填改善期限 → ValidationError（業務規則生效）", True)

    past_due = (datetime.date.today() - datetime.timedelta(days=10)).isoformat()
    updated_task = tasks.update_result(task["id"], task["version"], "測試員A",
                                       result_status="發現缺失", finding_severity="重大",
                                       finding_detail="12 筆請購未依權核可",
                                       recommendation="建立系統核可流程",
                                       mgmt_response="將於 12 月完成",
                                       due_date=past_due)
    check("更新成功且自動設為「追蹤中」", updated_task["close_status"] == "追蹤中")

    try:
        tasks.update_result(updated_task["id"], updated_task["version"] + 3, "測試員B", result_status="無異常")
        check("他人以舊 version 更新 → ConflictError", False, "竟然成功（樂觀鎖失效）")
    except ConflictError:
        check("他人以舊 version 更新 → ConflictError（樂觀鎖生效）", True)

    overdue = tasks.overdue_tasks()
    check("逾期改善項目偵測到 1 筆", len(overdue) == 1 and overdue[0]["topic_code"] == task["topic_code"])
    kw_history = tasks.history(keyword="未依權核可")
    check("歷史僅用關鍵字查詢正常（無年度／部門條件）", len(kw_history) == 1, f"實際 {len(kw_history)}")
    logs = tasks.tracking_logs(task["id"])
    check("追蹤紀錄寫入（選入 + 更新至少 2 筆）", len(logs) >= 2, f"實際 {len(logs)}")

    print("\n【8】Word 稽核通知單產生")
    reports = ReportService(db)
    docx_path = reports.generate_notice(plan_id=plan_id, recipient_name="王小明",
                                        recipient_dept="採購部", audit_period="2026-05-10 ~ 2026-05-14",
                                        prep_documents="請購單、契約、供應商評鑑紀錄",
                                        contact="稽核組", operator="測試員A")
    content = "\n".join(p.text for p in Document(docx_path).paragraphs)
    check("通知單檔案存在", os.path.exists(docx_path))
    check("通知單含專案名稱與查核期間", "採購循環稽核" in content and "2026-05-10" in content)
    check("通知單含查核主題清單（PUR-001 與 PUR-002）", "PUR-001" in content and "PUR-002" in content)

    print("\n【9】Excel 報表匯出")
    excel_out = reports.export_history_excel(os.path.join(workdir, "history.xlsx"), {"plan_year": 2026})
    wb2 = load_workbook(excel_out)
    check("報表包含「查核結果」與「逾期追蹤」工作表",
          "查核結果" in wb2.sheetnames and "逾期追蹤" in wb2.sheetnames)

    print("\n【10】備份機制")
    backup = db.backup_database()
    backup_ok = bool(backup) and os.path.exists(backup)
    if backup_ok:
        backup_db = DatabaseManager(backup)
        backup_ok = backup_db.ping() and backup_db.get_schema_version() == 3
    check("Online Backup 產生有效 .db 副本", backup_ok)

    print(f"\n結果：{PASS} 通過，{FAIL} 失敗")
    return 0 if FAIL == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
