"""ui/plan_frame.py — 模組 2：年度稽核計畫（排程、主查人、狀態，含樂觀鎖更新）。"""

import datetime

import customtkinter as ctk

from services.errors import ConflictError, ValidationError
from services.plan_service import PLAN_STATUSES
from ui.widgets import make_scrollable_tree, refresh_tree, section_title, ask_yes_no, show_error, show_info


class PlanFrame(ctk.CTkFrame):
    def __init__(self, app):
        super().__init__(app.main_frame, fg_color="transparent")
        self.app = app
        self.plans = []
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        section_title(self, "2. 年度稽核計畫").grid(row=0, column=0, padx=24, pady=(20, 6), sticky="w")

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=1, column=0, padx=24, pady=6, sticky="ew")
        self.year_filter = ctk.StringVar(value=str(datetime.date.today().year))
        self.status_filter = ctk.StringVar(value="全部")
        ctk.CTkEntry(bar, textvariable=self.year_filter, width=80).grid(row=0, column=0, sticky="w")
        ctk.CTkComboBox(bar, variable=self.status_filter, values=["全部"] + list(PLAN_STATUSES), width=110).grid(row=0, column=1, padx=6, sticky="w")
        ctk.CTkButton(bar, text="重新整理", height=32, width=110, command=self.reload).grid(row=0, column=2, padx=6, sticky="w")

        self.tree_box, self.tree = make_scrollable_tree(
            self,
            ["id", "year", "title", "department", "cycle", "month", "auditor", "status", "risk", "version"],
            ["ID", "年度", "稽核專案", "受查單位", "作業循環", "預計月份", "主查人", "狀態", "風險", "版本"],
            {"id": 40, "year": 60, "title": 210, "department": 110, "cycle": 130,
             "month": 90, "auditor": 100, "status": 80, "risk": 70, "version": 60},
        )
        self.tree_box.grid(row=2, column=0, padx=24, pady=10, sticky="nsew")

        # ---------- 編輯區 ----------
        editor = ctk.CTkFrame(self)
        editor.grid(row=3, column=0, padx=24, pady=(6, 16), sticky="ew")
        editor.grid_columnconfigure(4, weight=1)

        self.title_var = ctk.StringVar()
        self.month_var = ctk.StringVar()
        self.auditor_var = ctk.StringVar()
        self.status_var = ctk.StringVar(value="未開始")

        for col, (label, var, width) in enumerate([
            ("稽核專案", self.title_var, 220),
            ("預計月份", self.month_var, 100),
            ("主查人員", self.auditor_var, 130),
            ("狀態", self.status_var, 110),
        ]):
            ctk.CTkLabel(editor, text=label).grid(row=0, column=col, padx=6, pady=(8, 2), sticky="w")
            widget = ctk.CTkComboBox(editor, variable=var, values=list(PLAN_STATUSES), width=width) \
                if label == "狀態" else ctk.CTkEntry(editor, textvariable=var, width=width)
            widget.grid(row=1, column=col, padx=6, pady=(0, 8), sticky="w")

        self.selected_plan_id = None
        self.selected_version = 0

        ctk.CTkButton(editor, text="更新計畫", height=34, width=130, command=self._update).grid(row=2, column=0, padx=6, pady=(0, 10), sticky="w")
        ctk.CTkButton(editor, text="刪除計畫", height=34, width=120, fg_color="#E04F5F", command=self._delete).grid(row=2, column=1, padx=6, pady=(0, 10), sticky="w")

        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self.reload()

    def _on_select(self, _event):
        sel = self.tree.selection()
        if not sel:
            return
        self.selected_plan_id = int(sel[0])
        plan = next((p for p in self.plans if p["id"] == self.selected_plan_id), None)
        if plan:
            self.selected_version = int(plan["version"])
            self.title_var.set(plan["audit_title"])
            self.month_var.set(plan["planned_month"])
            self.auditor_var.set(plan["lead_auditor"])
            self.status_var.set(plan["status"])

    def _update(self):
        if not self.selected_plan_id:
            show_error("未選取", "請先在表格中選取一筆稽核計畫。")
            return
        try:
            updated = self.app.plans.update_plan(
                plan_id=self.selected_plan_id,
                expected_version=self.selected_version,
                operator=self.app.current_operator(),
                audit_title=self.title_var.get().strip() or None,
                planned_month=self.month_var.get().strip() or None,
                lead_auditor=self.auditor_var.get().strip() or None,
                status=self.status_var.get().strip() or None,
            )
            show_info("已更新", f"計畫 ID {updated['id']} 目前版本 v{updated['version']}")
            self.reload()
        except ConflictError as exc:
            show_error("寫入衝突", str(exc))
            self.reload()
        except ValidationError as exc:
            show_error("輸入錯誤", str(exc))

    def _delete(self):
        if not self.selected_plan_id:
            show_error("未選取", "請先在表格中選取一筆稽核計畫。")
            return
        if ask_yes_no("確認刪除", "刪除計畫會連帶刪除其查核底稿與通知紀錄，確定嗎？"):
            self.app.plans.delete_plan(self.selected_plan_id)
            self.selected_plan_id = None
            self.reload()

    def reload(self):
        year = int(self.year_filter.get()) if self.year_filter.get().strip().isdigit() else None
        status = None if self.status_filter.get() == "全部" else self.status_filter.get()
        self.plans = self.app.plans.list_plans(plan_year=year, status=status)
        if not any(p["id"] == self.selected_plan_id for p in self.plans):
            self.selected_plan_id = None
            self.selected_version = 0
        refresh_tree(
            self.tree,
            [
                (p["id"], p["plan_year"], p["audit_title"], p["department"], p["cycle_name"],
                 p["planned_month"], p["lead_auditor"], p["status"], p["overall_risk"] or "-", p["version"])
                for p in self.plans
            ],
            iids=[p["id"] for p in self.plans],
        )

    def on_show(self):
        self.reload()
