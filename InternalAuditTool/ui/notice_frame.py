"""ui/notice_frame.py — 模組 4：查核主題選入（建立底稿清單）與 Word 稽核通知單產生。"""

import datetime

import customtkinter as ctk

from services.errors import ValidationError
from ui.widgets import make_scrollable_tree, refresh_tree, section_title, show_error, show_info


class NoticeFrame(ctk.CTkFrame):
    def __init__(self, app):
        super().__init__(app.main_frame, fg_color="transparent")
        self.app = app
        self.plan_id = None
        self.plans = []
        self.bank_questions = []
        self.plan_tasks = []
        self.grid_columnconfigure((0, 1), weight=1)
        self.grid_rowconfigure(2, weight=1)

        section_title(self, "4. 查核選題與稽核通知單").grid(row=0, column=0, columnspan=2, padx=24, pady=(20, 6), sticky="w")

        # ---------- 案件選擇 ----------
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=1, column=0, columnspan=2, padx=24, pady=6, sticky="ew")
        bar.grid_columnconfigure(0, weight=1)
        self.plan_var = ctk.StringVar()
        self.plan_combo = ctk.CTkComboBox(bar, variable=self.plan_var, values=["請選擇稽核計畫"], width=420)
        self.plan_combo.grid(row=0, column=0, sticky="w")
        ctk.CTkButton(bar, text="載入案件", height=32, width=110, command=self._load_plan).grid(row=0, column=1, padx=8, sticky="w")

        # ---------- 題庫 / 底稿 ----------
        left = ctk.CTkFrame(self)
        left.grid(row=2, column=0, padx=(24, 12), pady=8, sticky="nsew")
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(left, text="稽核題庫（可多選後選入案件）").grid(row=0, column=0, padx=10, pady=6, sticky="w")
        bank_box, self.bank_tree = make_scrollable_tree(
            left, ["code", "cycle", "name", "procedure"],
            ["編號", "作業循環", "查核主題", "查核步驟"],
            {"code": 80, "cycle": 100, "name": 160, "procedure": 150})
        bank_box.grid(row=1, column=0, padx=10, pady=6, sticky="nsew")
        ctk.CTkButton(left, text="選入此案件 →", height=34, width=150, command=self._add_topics).grid(
            row=2, column=0, padx=10, pady=8, sticky="w")

        right = ctk.CTkFrame(self)
        right.grid(row=2, column=1, padx=(0, 24), pady=8, sticky="nsew")
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(1, weight=1)

        ctk.CTkLabel(right, text="此案件的查核底稿清單").grid(row=0, column=0, padx=10, pady=6, sticky="w")
        task_box, self.task_tree = make_scrollable_tree(
            right, ["code", "name", "status", "severity", "due", "close"],
            ["編號", "查核主題", "結果", "缺失等級", "改善期限", "追蹤狀態"],
            {"code": 80, "name": 170, "status": 70, "severity": 70, "due": 90, "close": 70})
        task_box.grid(row=1, column=0, padx=10, pady=6, sticky="nsew")
        ctk.CTkButton(right, text="移除選取底稿列", height=34, fg_color="#E04F5F",
                      command=self._remove_topic).grid(row=2, column=0, padx=10, pady=8, sticky="w")

        # ---------- 通知單產生 ----------
        notice = ctk.CTkFrame(self)
        notice.grid(row=3, column=0, columnspan=2, padx=24, pady=(6, 16), sticky="ew")
        notice.grid_columnconfigure((0, 1, 2), weight=1)

        self.recipient_var = ctk.StringVar()
        self.recipient_dept_var = ctk.StringVar()
        self.period_var = ctk.StringVar(value=f"{datetime.date.today():%Y-%m-%d} ~ {datetime.date.today()+datetime.timedelta(days=5):%Y-%m-%d}")
        self.prep_var = ctk.StringVar()
        self.contact_var = ctk.StringVar()

        notice_fields = [
            ("受查人員", self.recipient_var, 140),
            ("受查單位窗口", self.recipient_dept_var, 160),
            ("查核期間 (起 ~ 迄)", self.period_var, 200),
            ("需提前準備之資料", self.prep_var, 240),
            ("聯絡人", self.contact_var, 140),
        ]
        for col, (label, var, width) in enumerate(notice_fields):
            row = 0 if col < 3 else 2
            cell_col = col if col < 3 else col - 3
            ctk.CTkLabel(notice, text=label).grid(row=row, column=cell_col, padx=8, pady=(8, 2), sticky="w")
            ctk.CTkEntry(notice, textvariable=var, width=width).grid(
                row=row + 1, column=cell_col, padx=8, sticky="w")

        ctk.CTkButton(notice, text="產生 Word 稽核通知單", height=36, width=200,
                      font=ctk.CTkFont(size=14, weight="bold"), command=self._generate).grid(
            row=4, column=0, padx=8, pady=(6, 10), sticky="w")
        self.notice_status = ctk.CTkLabel(notice, text="", font=ctk.CTkFont(size=12))
        self.notice_status.grid(row=5, column=0, columnspan=3, padx=8, sticky="w")

        self._load_plans()

    def _load_plans(self, preserve_selected: bool = True):
        self.plans = self.app.plans.list_plans()
        values = [f"{p['id']}　{p['plan_year']}　{p['audit_title']}" for p in self.plans]
        self.plan_combo.configure(values=values or ["請選擇稽核計畫"])
        if not values:
            self.plan_id = None
            self.plan_var.set("請選擇稽核計畫")
            self.bank_questions = []
            self.plan_tasks = []
            refresh_tree(self.bank_tree, [])
            refresh_tree(self.task_tree, [])
            return
        if preserve_selected and self.plan_id is not None:
            match = next((v for p, v in zip(self.plans, values) if p["id"] == self.plan_id), None)
            if match:
                self.plan_var.set(match)
                return
        if self.plan_var.get() not in values:
            self.plan_var.set(values[0])

    def _load_plan(self):
        try:
            self.plan_id = int(self.plan_var.get().split("　")[0])
        except (ValueError, IndexError):
            self.plan_id = None
            self.notice_status.configure(text="請先建立並選擇一個稽核計畫。", text_color=("gray30", "gray70"))
            return
        cycle = ""
        plan = next((p for p in self.plans if p["id"] == self.plan_id), None)
        if plan:
            cycle = plan["cycle_name"]
        self.bank_questions = self.app.questions.search_questions(cycle=cycle, active_only=True)
        refresh_tree(
            self.bank_tree,
            [(q["topic_code"], f"{q['cycle_code']} {q['cycle_name']}",
              q["topic_name"], (q["audit_procedure"] or "")[:120]) for q in self.bank_questions],
            iids=[q["id"] for q in self.bank_questions],
        )
        self._reload_tasks()

    def _reload_tasks(self):
        if not self.plan_id:
            self.plan_tasks = []
            refresh_tree(self.task_tree, [])
            return
        self.plan_tasks = self.app.tasks.list_tasks(self.plan_id)
        refresh_tree(
            self.task_tree,
            [(t["topic_code"], t["topic_name"], t["result_status"],
              t["finding_severity"] or "", t["due_date"] or "", t["close_status"]) for t in self.plan_tasks],
            iids=[t["id"] for t in self.plan_tasks],
        )

    def _add_topics(self):
        if not self.plan_id:
            show_error("未選取", "請先載入稽核計畫。")
            return
        question_ids = [int(sel) for sel in self.bank_tree.selection()]
        if not question_ids:
            show_error("未選取", "請在題庫中勾選（多選）要查核的主題。")
            return
        added = self.app.tasks.add_topics_to_plan(self.plan_id, question_ids, self.app.current_operator())
        show_info("選入完成", f"新增 {added} 筆查核主題到底稿清單。")
        self._reload_tasks()

    def _remove_topic(self):
        sel = self.task_tree.selection()
        if not sel:
            show_error("未選取", "請在底稿清單中選取要移除的列。")
            return
        task_id = int(sel[0])
        self.app.tasks.remove_task(task_id, self.app.current_operator())
        self._reload_tasks()

    def on_show(self):
        self._load_plans(preserve_selected=True)
        if self.plans:
            self._load_plan()

    def _generate(self):
        if not self.plan_id:
            show_error("未選取", "請先載入稽核計畫。")
            return
        try:
            path = self.app.reports.generate_notice(
                plan_id=self.plan_id,
                recipient_name=self.recipient_var.get().strip(),
                recipient_dept=self.recipient_dept_var.get().strip(),
                audit_period=self.period_var.get().strip(),
                prep_documents=self.prep_var.get().strip(),
                contact=self.contact_var.get().strip(),
                operator=self.app.current_operator(),
            )
            self.notice_status.configure(text=f"✔ 已產生：{path}", text_color="#2FA572")
            show_info("通知單已產生", path)
        except ValidationError as exc:
            show_error("無法產生", str(exc))
