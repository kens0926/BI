"""整合儀表板：稽核專案 KPI、清單與年度概況。"""

import datetime

import customtkinter as ctk

from ui.widgets import make_scrollable_tree, refresh_tree, section_title


class DashboardFrame(ctk.CTkFrame):
    def __init__(self, app):
        super().__init__(app.main_frame, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        section_title(self, "稽核專案儀表板").grid(
            row=0, column=0, padx=24, pady=(20, 8), sticky="w"
        )

        self.kpi_frame = ctk.CTkFrame(self)
        self.kpi_frame.grid(row=1, column=0, padx=24, pady=8, sticky="ew")
        for i in range(4):
            self.kpi_frame.grid_columnconfigure(i, weight=1)
        self.kpi_labels = []
        for i, title in enumerate(("全部專案", "進行中", "已結案", "逾期")):
            card = ctk.CTkFrame(self.kpi_frame)
            card.grid(row=0, column=i, padx=8, pady=8, sticky="ew")
            ctk.CTkLabel(card, text=title, font=ctk.CTkFont(size=12)).pack(pady=(8, 2))
            value = ctk.CTkLabel(card, text="0", font=ctk.CTkFont(size=24, weight="bold"))
            value.pack(pady=(0, 8))
            self.kpi_labels.append(value)

        self.tree_box, self.tree = make_scrollable_tree(
            self,
            ["id", "title", "department", "month", "auditor", "status", "risk"],
            ["ID", "專案名稱", "受查單位", "預計月份", "稽核人員", "狀態", "風險"],
            {"id": 50, "title": 260, "department": 120, "month": 100,
             "auditor": 110, "status": 90, "risk": 70},
        )
        self.tree_box.grid(row=2, column=0, padx=24, pady=(8, 16), sticky="nsew")
        ctk.CTkButton(
            self, text="重新整理", width=120, command=self.reload
        ).grid(row=3, column=0, padx=24, pady=(0, 16), sticky="e")
        self.reload()

    def reload(self):
        plans = self.app.plans.list_plans()
        running = sum(p["status"] == "進行中" for p in plans)
        done = sum(p["status"] == "已結案" for p in plans)
        today = datetime.date.today().strftime("%Y-%m")
        overdue = sum(
            p["status"] not in ("已結案", "取消")
            and p["planned_month"] < today
            for p in plans
        )
        for value, number in zip(self.kpi_labels, (len(plans), running, done, overdue)):
            value.configure(text=str(number))
        refresh_tree(
            self.tree,
            [(p["id"], p["audit_title"], p["department"], p["planned_month"],
              p["lead_auditor"], p["status"], p["overall_risk"] or "-")
             for p in plans],
            iids=[p["id"] for p in plans],
        )

    def on_show(self):
        self.reload()
