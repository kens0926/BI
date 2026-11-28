"""ui/risk_frame.py — 模組 1：風險評估（3x3 矩陣）與「納入年度計畫」入口。"""

import datetime

import customtkinter as ctk

from services.errors import ValidationError
from ui.widgets import ask_yes_no, make_scrollable_tree, refresh_tree, section_title, show_error, show_info


class RiskFrame(ctk.CTkFrame):
    def __init__(self, app):
        super().__init__(app.main_frame, fg_color="transparent")
        self.app = app
        self.risks = []
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        section_title(self, "1. 風險評估（影響程度 × 發生機率 → 3x3 矩陣）").grid(row=0, column=0, padx=24, pady=(20, 6), sticky="w")

        # ---------- 新增／更新表單（兩列，避免寬度溢出） ----------
        form = ctk.CTkFrame(self)
        form.grid(row=1, column=0, padx=24, pady=8, sticky="ew")
        form.grid_columnconfigure((0, 1, 2, 3), weight=1)

        today = datetime.date.today()
        current_ym = today.strftime("%Y-%m")
        year_options = [str(y) for y in range(today.year - 5, today.year + 3)]
        last_month_options = [""] + [
            f"{y}-{m:02d}"
            for y in range(today.year, today.year - 4, -1)
            for m in range(12, 0, -1)
        ]
        plan_month_options = [
            f"{y}-{m:02d}"
            for y in range(today.year - 1, today.year + 3)
            for m in range(1, 13)
        ]

        self.year_var = ctk.StringVar(value=str(today.year))
        self.dept_var = ctk.StringVar()
        self.cycle_var = ctk.StringVar()
        self.impact_var = ctk.StringVar(value="中")
        self.likelihood_var = ctk.StringVar(value="中")
        self.last_month_var = ctk.StringVar(value=current_ym)
        self.plan_month_var = ctk.StringVar(value=current_ym)
        self.remark_var = ctk.StringVar()

        cycles = [c["name"] for c in self.app.risk.list_cycles()]
        row_one = [
            ("年度", self.year_var, 95, year_options, ""),
            ("受查單位", self.dept_var, 140, None, ""),
            ("作業循環", self.cycle_var, 150, cycles, ""),
            ("影響程度", self.impact_var, 80, ["高", "中", "低"], ""),
        ]
        row_two = [
            ("發生機率", self.likelihood_var, 80, ["高", "中", "低"], ""),
            ("上次稽核年月", self.last_month_var, 125, last_month_options, ""),
            ("計畫月份", self.plan_month_var, 125, plan_month_options, ""),
            ("備註", self.remark_var, 240, None, ""),
        ]

        self.cycle_combo = None
        for row_offset, fields in ((0, row_one), (2, row_two)):
            for col, (label, var, width, options, placeholder) in enumerate(fields):
                ctk.CTkLabel(form, text=label).grid(row=row_offset, column=col, padx=8, pady=(8, 2), sticky="w")
                if options:
                    combo = ctk.CTkComboBox(form, variable=var, values=options, width=width)
                    combo.grid(row=row_offset + 1, column=col, padx=8, sticky="w")
                    if label == "作業循環":
                        self.cycle_combo = combo
                else:
                    ctk.CTkEntry(form, textvariable=var, width=width,
                                 placeholder_text=placeholder).grid(
                        row=row_offset + 1, column=col, padx=8, sticky="w")

        ctk.CTkButton(form, text="計算並儲存風險評估", height=34, width=170,
                      command=self._save_assessment).grid(row=4, column=0, padx=8, pady=(6, 10), sticky="w")

        # ---------- 結果表格 ----------
        self.tree_box, self.tree = make_scrollable_tree(
            self,
            ["id", "year", "department", "cycle", "impact", "likelihood", "score", "level", "remarks"],
            ["ID", "年度", "受查單位", "作業循環", "影響", "機率", "分數", "風險等級", "備註"],
            {"id": 40, "year": 60, "department": 120, "cycle": 150, "impact": 60,
             "likelihood": 60, "score": 60, "level": 80, "remarks": 220},
        )
        self.tree_box.grid(row=2, column=0, padx=24, pady=10, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        filter_bar = ctk.CTkFrame(self, fg_color="transparent")
        filter_bar.grid(row=3, column=0, padx=24, pady=(0, 14), sticky="w")
        self.filter_year = ctk.StringVar(value=str(datetime.date.today().year))
        self.filter_level = ctk.StringVar(value="全部")
        ctk.CTkEntry(filter_bar, textvariable=self.filter_year, width=80).grid(row=0, column=0, sticky="w")
        ctk.CTkComboBox(filter_bar, variable=self.filter_level, values=["全部", "高", "中", "低"], width=90).grid(row=0, column=1, padx=6, sticky="w")
        ctk.CTkButton(filter_bar, text="重新整理", height=32, width=110, command=self.reload).grid(row=0, column=2, padx=6, sticky="w")
        ctk.CTkButton(filter_bar, text="選取這筆 → 納入年度計畫", height=32, fg_color="#2FA572",
                      command=self._send_to_plan).grid(row=0, column=3, padx=6, sticky="w")

        # 預設值來自參考表（受查單位／作業循環），避免自由文字造成統計不一致
        cycles = [c["name"] for c in self.app.risk.list_cycles()]
        depts = [d["name"] for d in self.app.risk.list_departments()]
        if cycles:
            self.cycle_var.set(cycles[0])
        if depts:
            self.dept_var.set(depts[0])

        self.reload()

    def _on_select(self, _event):
        sel = self.tree.selection()
        if not sel:
            return
        risk_id = int(sel[0])
        risk = next((r for r in self.risks if r["id"] == risk_id), None)
        if not risk:
            return
        self.year_var.set(str(risk["assess_year"]))
        self.dept_var.set(risk["department"])
        self.cycle_var.set(risk["cycle_name"])
        self.impact_var.set(risk["impact_level"])
        self.likelihood_var.set(risk["likelihood_level"])
        self.last_month_var.set(risk["last_audit_month"] or "")
        self.remark_var.set(risk["remarks"] or "")
        month = self.plan_month_var.get().strip()
        if len(month) == 7 and month[4] == "-":
            self.plan_month_var.set(f"{risk['assess_year']}-{month[5:]}")

    def _save_assessment(self):
        year_text = self.year_var.get().strip()
        if not year_text.isdigit():
            show_error("輸入錯誤", "年度必須為四位數西元年（例如 2026）。")
            return
        try:
            result = self.app.risk.add_assessment(
                assess_year=int(year_text),
                department=self.dept_var.get(),
                cycle=self.cycle_var.get(),
                impact_level=self.impact_var.get(),
                likelihood_level=self.likelihood_var.get(),
                remarks=self.remark_var.get(),
                last_audit_month=self.last_month_var.get().strip(),
                created_by=self.app.current_operator(),
            )
            show_info("風險評估已儲存",
                      f"分數 = {result['score']}　綜合風險等級 = {result['level']}")
            self.reload()
        except ValidationError as exc:
            show_error("輸入錯誤", str(exc))
        except Exception as exc:
            show_error("儲存失敗", str(exc))

    def reload(self):
        year = int(self.filter_year.get()) if self.filter_year.get().strip().isdigit() else None
        level = None if self.filter_level.get() == "全部" else self.filter_level.get()
        self.risks = self.app.risk.list_assessments(assess_year=year, risk_level=level)
        refresh_tree(
            self.tree,
            [
                (r["id"], r["assess_year"], r["department"], f"{r['cycle_code']} {r['cycle_name']}",
                 r["impact_level"], r["likelihood_level"], r["risk_score"], r["overall_risk"],
                 r["remarks"] or "")
                for r in self.risks
            ],
            iids=[r["id"] for r in self.risks],
        )

    def on_show(self):
        if self.cycle_combo is not None:
            cycles = [c["name"] for c in self.app.risk.list_cycles()]
            self.cycle_combo.configure(values=cycles)
            if cycles and self.cycle_var.get() not in cycles:
                self.cycle_var.set(cycles[0])
        self.reload()

    def _selected_risk_id(self):
        sel = self.tree.selection()
        if not sel:
            show_error("未選取", "請先在表格中選取一筆風險評估。")
            return None
        return int(sel[0])

    def _send_to_plan(self):
        risk_id = self._selected_risk_id()
        if risk_id is None:
            return
        selected_risk = next((r for r in self.risks if r["id"] == risk_id), None)
        if selected_risk:
            plan_year = int(selected_risk["assess_year"])
        else:
            year_text = self.year_var.get().strip()
            if not year_text.isdigit():
                show_error("輸入錯誤", "計畫年度必須為數字年份。")
                return
            plan_year = int(year_text)

        existing = [
            p for p in self.app.plans.list_plans(plan_year=plan_year)
            if p.get("risk_id") == risk_id and p["status"] != "取消"
        ]
        if existing:
            if not ask_yes_no(
                "重複納入確認",
                f"此風險評估在 {plan_year} 年度已有 {len(existing)} 筆有效稽核計畫（{existing[0]['audit_title']}）。\n確定仍要再新增一筆嗎？",
            ):
                return

        try:
            plan_id = self.app.plans.create_plan_from_risk(
                risk_id=risk_id,
                plan_year=plan_year,
                planned_month=self.plan_month_var.get().strip(),
                lead_auditor=self.app.current_operator() or "未指定",
            )
            show_info("已納入年度計畫", f"建立稽核計畫 ID = {plan_id}，請在「2. 年度稽核計畫」查看。")
        except ValidationError as exc:
            show_error("輸入錯誤", str(exc))
