"""ui/bank_frame.py — 模組 3：稽核題庫（查核程式）管理，含 Excel 批次匯入／匯出。"""

import os
from tkinter import filedialog

import customtkinter as ctk

from services.errors import ValidationError
from ui.widgets import make_scrollable_tree, refresh_tree, section_title, ask_yes_no, show_error, show_info


class BankFrame(ctk.CTkFrame):
    def __init__(self, app):
        super().__init__(app.main_frame, fg_color="transparent")
        self.app = app
        self.questions = []

        # 版面：0 標題 / 1 篩選 / 2-3 表單 / 4 動作按鈕 / 5 表格 / 6 Excel
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(5, weight=1)

        section_title(self, "3. 稽核題庫（查核程式 / Audit Program）").grid(row=0, column=0, padx=24, pady=(20, 6), sticky="w")

        # ---------- 篩選 ----------
        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=1, column=0, padx=24, pady=6, sticky="ew")
        bar.grid_columnconfigure(1, weight=1)
        cycles = [c["name"] for c in self.app.risk.list_cycles()]
        self.cycle_filter = ctk.StringVar(value="全部")
        self.keyword_var = ctk.StringVar()
        self.active_only = ctk.BooleanVar(value=True)

        self.filter_cycle_combo = ctk.CTkComboBox(bar, variable=self.cycle_filter, values=["全部"] + cycles, width=150)
        self.filter_cycle_combo.grid(row=0, column=0, sticky="w")
        ctk.CTkEntry(bar, textvariable=self.keyword_var, width=240, placeholder_text="關鍵字：主題／步驟").grid(row=0, column=1, padx=6, sticky="w")
        ctk.CTkCheckBox(bar, text="只顯示啟用", variable=self.active_only).grid(row=0, column=2, padx=6, sticky="w")
        ctk.CTkButton(bar, text="重新整理", height=32, width=110, command=self.reload).grid(row=0, column=3, padx=6, sticky="w")

        # ---------- 新增／更新表單（兩列，避免寬度溢出） ----------
        form = ctk.CTkFrame(self)
        form.grid(row=2, column=0, rowspan=2, padx=24, pady=8, sticky="ew")
        form.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self.code_var = ctk.StringVar()
        self.cycle_var = ctk.StringVar(value=cycles[0] if cycles else "")
        self.name_var = ctk.StringVar()
        self.procedure_var = ctk.StringVar()
        self.objective_var = ctk.StringVar()
        self.sample_var = ctk.StringVar()
        self.finding_var = ctk.StringVar()
        self.active_var = ctk.BooleanVar(value=True)

        row_one = [
            ("題目編號", self.code_var, 110, None),
            ("作業循環", self.cycle_var, 140, cycles),
            ("查核主題 (Topic)", self.name_var, 220, None),
            ("查核步驟與抽樣方法", self.procedure_var, 260, None),
        ]
        row_two = [
            ("控制目標", self.objective_var, 180, None),
            ("抽樣方法建議", self.sample_var, 150, None),
            ("常見缺失類型", self.finding_var, 170, None),
        ]

        self.form_cycle_combo = None
        for row_offset, fields in ((0, row_one), (2, row_two)):
            for col, (label, var, width, options) in enumerate(fields):
                ctk.CTkLabel(form, text=label).grid(row=row_offset, column=col, padx=8, pady=(8, 2), sticky="w")
                if options:
                    combo = ctk.CTkComboBox(form, variable=var, values=options, width=width)
                    combo.grid(row=row_offset + 1, column=col, padx=8, sticky="w")
                    if label == "作業循環":
                        self.form_cycle_combo = combo
                else:
                    ctk.CTkEntry(form, textvariable=var, width=width).grid(
                        row=row_offset + 1, column=col, padx=8, sticky="w")

        # 「啟用」放在第二列最後一格，與表單同寬
        ctk.CTkCheckBox(form, text="啟用此題目", variable=self.active_var).grid(row=3, column=3, padx=8, sticky="w")

        # ---------- 動作按鈕（獨立全寬列，不被父框架裁切） ----------
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.grid(row=4, column=0, padx=24, pady=(0, 10), sticky="ew")
        actions.grid_columnconfigure(3, weight=1)

        ctk.CTkButton(actions, text="新增／更新題目", height=34, width=160, command=self._save).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(actions, text="停用／啟用選取列", height=34, width=170, command=self._toggle).grid(row=0, column=1, padx=8, sticky="w")
        ctk.CTkButton(actions, text="刪除選取列", height=34, width=130, fg_color="#E04F5F", command=self._delete).grid(row=0, column=2, padx=8, sticky="w")

        # ---------- 表格 ----------
        self.tree_box, self.tree = make_scrollable_tree(
            self,
            ["code", "cycle", "name", "objective", "procedure", "sample", "finding", "active"],
            ["編號", "作業循環", "查核主題", "控制目標", "查核步驟", "抽樣方法", "常見缺失", "啟用"],
            {"code": 80, "cycle": 110, "name": 170, "objective": 130, "procedure": 210,
             "sample": 110, "finding": 110, "active": 50},
        )
        self.tree_box.grid(row=5, column=0, padx=24, pady=10, sticky="nsew")
        self.tree.bind("<<TreeviewSelect>>", self._on_select)

        # ---------- Excel 匯入／匯出 ----------
        excel_bar = ctk.CTkFrame(self, fg_color="transparent")
        excel_bar.grid(row=6, column=0, padx=24, pady=(0, 14), sticky="w")
        ctk.CTkButton(excel_bar, text="批次匯入題庫 (Excel)", height=34, width=180, command=self._import_excel).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(excel_bar, text="匯出題庫 (Excel)", height=34, width=160, fg_color="#2FA572", command=self._export_excel).grid(row=0, column=1, padx=8, sticky="w")

        self.reload()

    def _save(self):
        try:
            self.app.questions.add_question(
                process_cycle=self.cycle_var.get(),
                topic_code=self.code_var.get(),
                topic_name=self.name_var.get(),
                audit_procedure=self.procedure_var.get(),
                control_objective=self.objective_var.get(),
                sample_method=self.sample_var.get(),
                common_finding_type=self.finding_var.get(),
                is_active=1 if self.active_var.get() else 0,
            )
            show_info("已儲存", "題目已新增或更新（依題目編號自動 upsert）。")
            self.reload()
        except ValidationError as exc:
            show_error("輸入錯誤", str(exc))

    def _on_select(self, _event):
        sel = self.tree.selection()
        if not sel:
            return
        qid = int(sel[0])
        q = next((item for item in self.questions if item["id"] == qid), None)
        if not q:
            return
        self.code_var.set(q["topic_code"])
        self.cycle_var.set(q["cycle_name"])
        self.name_var.set(q["topic_name"])
        self.procedure_var.set(q["audit_procedure"] or "")
        self.objective_var.set(q["control_objective"] or "")
        self.sample_var.set(q["sample_method"] or "")
        self.finding_var.set(q["common_finding_type"] or "")
        self.active_var.set(bool(q["is_active"]))

    def _selected_id(self):
        sel = self.tree.selection()
        if not sel:
            show_error("未選取", "請先在表格中選取一筆題目。")
            return None
        return int(sel[0])

    def _toggle(self):
        qid = self._selected_id()
        if qid is None:
            return
        current = next(q["is_active"] for q in self.questions if q["id"] == qid)
        self.app.questions.toggle_active(qid, not bool(current))
        self.reload()

    def _delete(self):
        qid = self._selected_id()
        if qid is None:
            return
        if ask_yes_no("確認刪除", "刪除題目會連帶移除已選入案件的底稿列，確定嗎？"):
            self.app.questions.delete_question(qid)
            self.reload()

    def _import_excel(self):
        path = filedialog.askopenfilename(title="選擇題庫 Excel 檔案",
                                         filetypes=[("Excel", "*.xlsx *.xls")])
        if not path:
            return
        try:
            result = self.app.questions.import_from_excel(path)
            detail = "\n".join(result["errors"][:20]) if result["errors"] else "（無錯誤列）"
            show_info("匯入完成",
                      f"新增 {result['created']} 筆、更新 {result['updated']} 筆。\n"
                      f"略過／警告：\n{detail}")
            self.reload()
        except Exception as exc:
            show_error("匯入失敗", str(exc))

    def _export_excel(self):
        path = filedialog.asksaveasfilename(title="匯出題庫", defaultextension=".xlsx",
                                           filetypes=[("Excel", "*.xlsx")],
                                           initialfile="稽核題庫.xlsx")
        if not path:
            return
        try:
            self.app.questions.export_to_excel(os.path.normpath(path))
            show_info("匯出完成", f"已匯出：{path}")
        except Exception as exc:
            show_error("匯出失敗", str(exc))

    def reload(self):
        cycle = None if self.cycle_filter.get() == "全部" else self.cycle_filter.get()
        self.questions = self.app.questions.search_questions(
            cycle=cycle or "", keyword=self.keyword_var.get().strip(),
            active_only=bool(self.active_only.get()))
        refresh_tree(
            self.tree,
            [
                (q["topic_code"], f"{q['cycle_code']} {q['cycle_name']}", q["topic_name"],
                 q["control_objective"] or "", (q["audit_procedure"] or "")[:120],
                 q["sample_method"] or "", q["common_finding_type"] or "",
                 "是" if q["is_active"] else "否")
                for q in self.questions
            ],
            iids=[q["id"] for q in self.questions],
        )

    def on_show(self):
        cycles = [c["name"] for c in self.app.risk.list_cycles()]
        self.filter_cycle_combo.configure(values=["全部"] + cycles)
        if self.form_cycle_combo is not None:
            self.form_cycle_combo.configure(values=cycles)
            if cycles and self.cycle_var.get() not in cycles:
                self.cycle_var.set(cycles[0])
        self.reload()
