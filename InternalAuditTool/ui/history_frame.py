"""ui/history_frame.py — 模組 6：歷史稽核結果複合查詢、逾期追蹤與 Excel 匯出。"""

import datetime
import os
from tkinter import filedialog

import customtkinter as ctk

from services.task_service import RESULT_STATUSES, SEVERITIES
from ui.widgets import make_scrollable_tree, refresh_tree, section_title, show_error, show_info


class HistoryFrame(ctk.CTkFrame):
    def __init__(self, app):
        super().__init__(app.main_frame, fg_color="transparent")
        self.app = app
        self.rows = []

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        section_title(self, "6. 歷史結果與改善追蹤").grid(row=0, column=0, padx=24, pady=(20, 6), sticky="w")

        filters = ctk.CTkFrame(self)
        filters.grid(row=1, column=0, padx=24, pady=8, sticky="ew")
        filters.grid_columnconfigure((0, 1, 2), weight=1)

        self.year_var = ctk.StringVar()
        self.dept_var = ctk.StringVar(value="全部")
        self.cycle_var = ctk.StringVar(value="全部")
        self.severity_var = ctk.StringVar(value="全部")
        self.status_var = ctk.StringVar(value="全部")
        self.keyword_var = ctk.StringVar()

        depts = [d["name"] for d in self.app.risk.list_departments()]
        cycles = [c["name"] for c in self.app.risk.list_cycles()]

        # 兩列三欄，避免單列寬度溢出被裁切
        row_one = [
            ("年度", self.year_var, 80, None),
            ("受查單位", self.dept_var, 140, ["全部"] + depts),
            ("作業循環", self.cycle_var, 160, ["全部"] + cycles),
        ]
        row_two = [
            ("缺失等級", self.severity_var, 120, ["全部"] + list(SEVERITIES)),
            ("查核結果", self.status_var, 130, ["全部"] + list(RESULT_STATUSES)),
            ("關鍵字", self.keyword_var, 220, None),
        ]
        self.dept_combo = None
        self.cycle_combo = None
        for row_offset, specs in ((0, row_one), (2, row_two)):
            for col, (label, var, width, options) in enumerate(specs):
                ctk.CTkLabel(filters, text=label).grid(row=row_offset, column=col, padx=8, pady=(8, 2), sticky="w")
                if options:
                    combo = ctk.CTkComboBox(filters, variable=var, values=options, width=width)
                    combo.grid(row=row_offset + 1, column=col, padx=8, sticky="w")
                    if label == "受查單位":
                        self.dept_combo = combo
                    elif label == "作業循環":
                        self.cycle_combo = combo
                else:
                    ctk.CTkEntry(filters, textvariable=var, width=width).grid(
                        row=row_offset + 1, column=col, padx=8, sticky="w")

        ctk.CTkButton(filters, text="查詢", height=34, width=120, command=self._search).grid(
            row=4, column=0, padx=8, pady=(6, 8), sticky="w")
        ctk.CTkButton(filters, text="匯出 Excel 報表", height=34, width=170, fg_color="#2FA572",
                      command=self._export).grid(row=4, column=1, padx=8, pady=(6, 8), sticky="w")

        self.tree_box, self.tree = make_scrollable_tree(
            self, ["year", "dept", "cycle", "title", "code", "topic", "status", "severity",
                   "due", "close", "overdue"],
            ["年度", "受查單位", "作業循環", "稽核專案", "編號", "查核主題", "結果",
             "缺失等級", "改善期限", "追蹤狀態", "逾期"],
            {"year": 55, "dept": 100, "cycle": 120, "title": 160, "code": 80, "topic": 180,
             "status": 80, "severity": 70, "due": 90, "close": 80, "overdue": 50},
        )
        self.tree_box.grid(row=2, column=0, padx=24, pady=10, sticky="nsew")

        self.summary = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=12))
        self.summary.grid(row=3, column=0, padx=24, pady=(0, 12), sticky="w")

        self._search()

    def on_show(self):
        if self.dept_combo is not None:
            depts = ["全部"] + [d["name"] for d in self.app.risk.list_departments()]
            self.dept_combo.configure(values=depts)
            if self.dept_var.get() not in depts:
                self.dept_var.set("全部")
        if self.cycle_combo is not None:
            cycles = ["全部"] + [c["name"] for c in self.app.risk.list_cycles()]
            self.cycle_combo.configure(values=cycles)
            if self.cycle_var.get() not in cycles:
                self.cycle_var.set("全部")
        self._search()

    def _filters(self) -> dict:
        return {
            "plan_year": int(self.year_var.get()) if self.year_var.get().strip().isdigit() else None,
            "department": "" if self.dept_var.get() == "全部" else self.dept_var.get(),
            "cycle": "" if self.cycle_var.get() == "全部" else self.cycle_var.get(),
            "severity": "" if self.severity_var.get() == "全部" else self.severity_var.get(),
            "status": "" if self.status_var.get() == "全部" else self.status_var.get(),
            "keyword": self.keyword_var.get().strip(),
        }

    def _search(self):
        self.rows = self.app.tasks.history(**self._filters())
        refresh_tree(self.tree, [(r["plan_year"], r["department"], r["cycle_name"], r["audit_title"],
                                 r["topic_code"], r["topic_name"], r["result_status"],
                                 r["finding_severity"] or "", r["due_date"] or "",
                                 r["close_status"], r["逾期"]) for r in self.rows])
        overdue = sum(1 for r in self.rows if r["逾期"] == "是")
        self.summary.configure(
            text=f"共 {len(self.rows)} 筆查核紀錄　其中逾期改善項目 {overdue} 筆",
            text_color="#E04F5F" if overdue else ("gray30", "gray70"))

    def _export(self):
        default_name = f"稽核結果報表_{datetime.date.today():%Y%m%d}.xlsx"
        path = filedialog.asksaveasfilename(title="匯出稽核報表", defaultextension=".xlsx",
                                           filetypes=[("Excel", "*.xlsx")], initialfile=default_name)
        if not path:
            return
        try:
            self.app.reports.export_history_excel(os.path.normpath(path), self._filters())
            show_info("匯出完成", f"報表已儲存：{path}")
        except Exception as exc:
            show_error("匯出失敗", str(exc))
