"""
report_service.py — 模組 4/6：Word 稽核通知單產生器與 Excel 報表匯出。

- 範本：templates/notice_template.docx（不存在時自動建立標準範本）
- 占位符：{{company}} {{plan_title}} {{department}} {{audit_period}} {{lead_auditor}}
           {{topic_list}} {{prep_docs}} {{notice_date}} {{contact}}
"""

import datetime
import os

from db_manager import DatabaseManager, app_directory
from services.errors import ValidationError
from services.task_service import TaskService

PLACEHOLDERS = {
    "company": "公司名稱",
    "plan_title": "",
    "department": "",
    "audit_period": "",
    "lead_auditor": "",
    "topic_list": "",
    "prep_docs": "",
    "notice_date": "",
    "contact": "",
}


class ReportService:
    def __init__(self, db: DatabaseManager):
        self.db = db
        self.tasks = TaskService(db)

    # ---------- 範本 ----------
    def template_path(self) -> str:
        with self.db.transaction() as conn:
            row = conn.execute("SELECT value FROM system_config WHERE key = 'notice_template_path'").fetchone()
        if row and row["value"]:
            return row["value"]
        return os.path.join(app_directory(), "templates", "notice_template.docx")

    def ensure_template(self) -> str:
        from docx import Document

        path = self.template_path()
        if os.path.exists(path):
            return path

        os.makedirs(os.path.dirname(path), exist_ok=True)
        doc = Document()
        doc.add_heading("內部稽核通知單", level=1)
        doc.add_paragraph("受查單位：{{department}}")
        doc.add_paragraph("稽核專案：{{plan_title}}")
        doc.add_paragraph("主查人員：{{lead_auditor}}")
        doc.add_paragraph("查核期間：{{audit_period}}")
        doc.add_paragraph("發文日期：{{notice_date}}")
        doc.add_paragraph("聯絡人：{{contact}}")
        doc.add_heading("查核範圍（本次查核主題）", level=2)
        doc.add_paragraph("{{topic_list}}")
        doc.add_heading("請提前準備之資料", level=2)
        doc.add_paragraph("{{prep_docs}}")
        doc.save(path)
        return path

    # ---------- 產生通知單 ----------
    def generate_notice(self, plan_id: int, recipient_name: str, recipient_dept: str,
                        audit_period: str, prep_documents: str = "",
                        contact: str = "", company: str = "公司名稱",
                        operator: str = "") -> str:
        from docx import Document

        if not recipient_name or not audit_period:
            raise ValidationError("受查人員與查核期間為必填")

        with self.db.transaction() as conn:
            plan = conn.execute("""
                SELECT p.id, p.plan_year, p.audit_title, d.name AS department, p.lead_auditor
                FROM annual_plans p JOIN departments d ON d.id = p.department_id
                WHERE p.id = ?""", (plan_id,)).fetchone()
        if not plan:
            raise ValidationError("找不到稽核計畫")

        topics = self.tasks.list_tasks(plan_id)
        if not topics:
            raise ValidationError("此案件尚未選入任何查核主題，無法產生通知單。")

        topic_lines = "\n".join(
            f"{i}. {t['topic_code']}　{t['topic_name']}" for i, t in enumerate(topics, start=1))

        values = dict(PLACEHOLDERS)
        values.update({
            "company": company,
            "plan_title": plan["audit_title"],
            "department": recipient_dept or plan["department"],
            "audit_period": audit_period,
            "lead_auditor": plan["lead_auditor"],
            "topic_list": topic_lines,
            "prep_docs": prep_documents or "（請依查核主題準備相關資料）",
            "notice_date": datetime.date.today().isoformat(),
            "contact": contact or plan["lead_auditor"],
        })

        template = self.ensure_template()
        doc = Document(template)

        def replace_in_paragraph(paragraph):
            text = paragraph.text
            if "{{" not in text:
                return
            for key, value in values.items():
                text = text.replace(f"{{{{{key}}}}}", str(value))
            paragraph.text = text

        for paragraph in doc.paragraphs:
            replace_in_paragraph(paragraph)
        for table in doc.tables:
            for row in table.rows:
                for cell in row.cells:
                    for paragraph in cell.paragraphs:
                        replace_in_paragraph(paragraph)

        # topic_list 以多行呈現：把含換行的段落拆成多個段落
        for paragraph in list(doc.paragraphs):
            if "\n" in paragraph.text:
                lines = paragraph.text.split("\n")
                anchor = paragraph
                anchor.text = lines[0]
                prev_element = anchor._p
                for line in lines[1:]:
                    new_p = doc.add_paragraph(line)      # 先新增於文件結尾
                    prev_element.addnext(new_p._p)       # 再移動到上一段落之後，維持順序
                    prev_element = new_p._p

        notices_dir = os.path.join(os.path.dirname(self.db.db_path) or app_directory(), "notices")
        os.makedirs(notices_dir, exist_ok=True)
        safe_title = "".join(ch for ch in plan["audit_title"] if ch not in '\\/:*?"<>|')
        filename = f"稽核通知_{plan['plan_year']}_{safe_title}_{datetime.date.today():%Y%m%d}.docx"
        out_path = os.path.join(notices_dir, filename)
        doc.save(out_path)

        with self.db.transaction() as conn:
            cur = conn.cursor()
            cur.execute("""
                INSERT INTO audit_notices (plan_id, notice_date, recipient_name, recipient_dept,
                                          audit_period, prep_documents, template_version,
                                          export_file_path, created_by)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                        (plan_id, values["notice_date"], recipient_name, values["department"],
                         audit_period, values["prep_docs"], os.path.basename(template), out_path, operator))
            cur.execute("""
                INSERT INTO audit_reports (plan_id, report_date, report_type, file_path, created_by)
                VALUES (?, ?, '通知單', ?, ?)""", (plan_id, values["notice_date"], out_path, operator))

        return out_path

    # ---------- Excel 報表 ----------
    def export_history_excel(self, file_path: str, filters: dict = None) -> str:
        from openpyxl import Workbook
        from openpyxl.styles import Font, PatternFill

        rows = self.tasks.history(**(filters or {}))
        overdue = self.tasks.overdue_tasks()

        wb = Workbook()
        ws = wb.active
        ws.title = "查核結果"
        headers = ["年度", "受查單位", "作業循環", "稽核專案", "題目編號", "查核主題",
                   "查核結果", "缺失等級", "缺失描述", "改善建議", "受查單位回應",
                   "改善期限", "結案日期", "追蹤狀態", "逾期"]
        ws.append(headers)
        for cell in ws[1]:
            cell.font = Font(bold=True)
        red = PatternFill("solid", fgColor="FFD6D6")
        for r in rows:
            ws.append([r["plan_year"], r["department"], r["cycle_name"], r["audit_title"],
                       r["topic_code"], r["topic_name"], r["result_status"],
                       r["finding_severity"] or "", r["finding_detail"] or "",
                       r["recommendation"] or "", r["mgmt_response"] or "",
                       r["due_date"] or "", r["closed_date"] or "", r["close_status"], r["逾期"]])
            if r["逾期"] == "是":
                for cell in ws[ws.max_row]:
                    cell.fill = red

        widths = (8, 14, 16, 26, 12, 30, 12, 10, 40, 40, 30, 12, 12, 12, 8)
        for letter, width in zip("ABCDEFGHIJKLMNO", widths):
            ws.column_dimensions[letter].width = width

        ws2 = wb.create_sheet("逾期追蹤")
        ws2.append(["改善期限", "稽核專案", "題目編號", "查核主題", "缺失等級", "追蹤狀態", "最後更新者"])
        for cell in ws2[1]:
            cell.font = Font(bold=True)
        for r in overdue:
            ws2.append([r["due_date"], r["audit_title"], r["topic_code"], r["topic_name"],
                        r["finding_severity"] or "", r["close_status"], r["updated_by"] or ""])

        wb.save(file_path)
        return file_path
