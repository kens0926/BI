"""ui/result_frame.py — 模組 5：稽核結果維護（底稿逐題填寫，含樂觀鎖與追蹤紀錄）。"""

import customtkinter as ctk

from services.errors import ConflictError, ValidationError
from services.task_service import CLOSE_STATUSES, RESULT_STATUSES, SEVERITIES
from ui.widgets import make_scrollable_tree, refresh_tree, section_title, show_error, show_info, show_text_dialog


class ResultFrame(ctk.CTkFrame):
    def __init__(self, app):
        super().__init__(app.main_frame, fg_color="transparent")
        self.app = app
        self.plan_id = None
        self.plans = []
        self.tasks = []
        self.task_id = None
        self.version = 0

        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        section_title(self, "5. 稽核結果維護（Working Paper）").grid(row=0, column=0, padx=24, pady=(20, 6), sticky="w")

        bar = ctk.CTkFrame(self, fg_color="transparent")
        bar.grid(row=1, column=0, padx=24, pady=6, sticky="ew")
        bar.grid_columnconfigure(0, weight=1)
        self.plan_var = ctk.StringVar(value="請選擇稽核計畫")
        self.plan_combo = ctk.CTkComboBox(bar, variable=self.plan_var, values=["請選擇稽核計畫"], width=420)
        self.plan_combo.grid(row=0, column=0, sticky="w")
        ctk.CTkButton(bar, text="載入底稿", height=32, width=110, command=self._load_tasks).grid(row=0, column=1, padx=8, sticky="w")
        self.overdue_label = ctk.CTkLabel(bar, text="", font=ctk.CTkFont(size=12))
        self.overdue_label.grid(row=0, column=2, padx=10, sticky="w")

        self.tree_box, self.tree = make_scrollable_tree(
            self, ["code", "name", "status", "severity", "due", "close", "version"],
            ["編號", "查核主題", "查核結果", "缺失等級", "改善期限", "追蹤狀態", "版本"],
            {"code": 90, "name": 230, "status": 90, "severity": 80, "due": 100, "close": 90, "version": 60},
        )
        self.tree_box.grid(row=2, column=0, padx=24, pady=10, sticky="nsew")

        editor = ctk.CTkFrame(self)
        editor.grid(row=3, column=0, padx=24, pady=(6, 10), sticky="ew")
        editor.grid_columnconfigure((0, 1, 2, 3), weight=1)

        self.status_var = ctk.StringVar(value="待查核")
        self.severity_var = ctk.StringVar(value="")
        self.due_var = ctk.StringVar()
        self.close_var = ctk.StringVar(value="不適用")

        fields = [
            ("查核結果", self.status_var, 110, RESULT_STATUSES),
            ("缺失等級", self.severity_var, 90, [""] + list(SEVERITIES)),
            ("改善期限", self.due_var, 120, None),
            ("追蹤狀態", self.close_var, 100, list(CLOSE_STATUSES)),
        ]
        for col, (label, var, width, options) in enumerate(fields):
            ctk.CTkLabel(editor, text=label).grid(row=0, column=col, padx=6, pady=(8, 2), sticky="w")
            if options:
                ctk.CTkComboBox(editor, variable=var, values=options, width=width).grid(
                    row=1, column=col, padx=6, sticky="w")
            else:
                ctk.CTkEntry(editor, textvariable=var, width=width,
                             placeholder_text="YYYY-MM-DD").grid(row=1, column=col, padx=6, sticky="w")

        text_row = ctk.CTkFrame(editor, fg_color="transparent")
        text_row.grid(row=2, column=0, columnspan=4, pady=(8, 8), sticky="ew")
        text_row.grid_columnconfigure((0, 1, 2), weight=1)

        self.detail_box = ctk.CTkTextbox(text_row, height=72, wrap="word")
        self.reco_box = ctk.CTkTextbox(text_row, height=72, wrap="word")
        self.response_box = ctk.CTkTextbox(text_row, height=72, wrap="word")

        for col, (label, box) in enumerate([
            ("缺失事實描述", self.detail_box),
            ("稽核建議", self.reco_box),
            ("受查單位回應", self.response_box),
        ]):
            ctk.CTkLabel(text_row, text=label).grid(row=0, column=col, padx=6, pady=(0, 2), sticky="w")
            box.grid(row=1, column=col, padx=6, sticky="ew")

        ctk.CTkButton(editor, text="更新查核結果", height=34, width=140, command=self._update).grid(
            row=3, column=0, padx=6, pady=(0, 10), sticky="w")
        ctk.CTkButton(editor, text="查看追蹤紀錄", height=34, width=130, fg_color="#2FA572", command=self._show_logs).grid(
            row=3, column=1, padx=6, pady=(0, 10), sticky="w")

        self.tree.bind("<<TreeviewSelect>>", self._on_select)
        self._load_plans(preserve_selected=False)

    @staticmethod
    def _get_text(box: ctk.CTkTextbox) -> str:
        return box.get("1.0", "end-1c").strip()

    @staticmethod
    def _set_text(box: ctk.CTkTextbox, value: str) -> None:
        box.delete("1.0", "end")
        if value:
            box.insert("1.0", value)

    def _clear_editor(self) -> None:
        self.status_var.set("待查核")
        self.severity_var.set("")
        self.due_var.set("")
        self.close_var.set("不適用")
        self._set_text(self.detail_box, "")
        self._set_text(self.reco_box, "")
        self._set_text(self.response_box, "")

    def _load_plans(self, preserve_selected: bool = True):
        self.plans = self.app.plans.list_plans()
        values = [f"{p['id']}　{p['plan_year']}　{p['audit_title']}" for p in self.plans]
        self.plan_combo.configure(values=values or ["請選擇稽核計畫"])
        if not values:
            self.plan_id = None
            self.task_id = None
            self.version = 0
            self.tasks = []
            self.plan_var.set("請選擇稽核計畫")
            self._clear_editor()
            refresh_tree(self.tree, [])
            self.overdue_label.configure(
                text="尚無稽核計畫，請先於「2. 年度稽核計畫」建立案件。",
                text_color=("gray30", "gray70"),
            )
            return
        if preserve_selected and self.plan_id is not None:
            match = next((v for p, v in zip(self.plans, values) if p["id"] == self.plan_id), None)
            if match:
                self.plan_var.set(match)
                self._load_tasks()
                return
        if self.plan_var.get() not in values:
            self.plan_var.set(values[0])
        self._load_tasks()

    def on_show(self):
        self._load_plans(preserve_selected=True)

    def _load_tasks(self):
        try:
            self.plan_id = int(self.plan_var.get().split("　")[0])
        except (ValueError, IndexError):
            self.plan_id = None
            self.overdue_label.configure(text="請選擇一個有效的稽核計畫。", text_color=("gray30", "gray70"))
            return
        self.tasks = self.app.tasks.list_tasks(self.plan_id)
        current = next((t for t in self.tasks if t["id"] == self.task_id), None)
        if current:
            self.version = current["version"]
        else:
            self.task_id = None
            self.version = 0
            self._clear_editor()
        refresh_tree(
            self.tree,
            [(t["topic_code"], t["topic_name"], t["result_status"],
              t["finding_severity"] or "", t["due_date"] or "",
              t["close_status"], t["version"]) for t in self.tasks],
            iids=[t["id"] for t in self.tasks],
        )

        overdue = self.app.tasks.overdue_tasks()
        self.overdue_label.configure(
            text=f"全系統逾期改善項目：{len(overdue)} 筆",
            text_color="#E04F5F" if overdue else ("gray30", "gray70"))

    def _on_select(self, _event):
        sel = self.tree.selection()
        if not sel:
            return
        task_id = int(sel[0])
        task = next((t for t in self.tasks if t["id"] == task_id), None)
        if not task:
            return
        self.task_id = task["id"]
        self.version = task["version"]
        self.status_var.set(task["result_status"])
        self.severity_var.set(task["finding_severity"] or "")
        self._set_text(self.detail_box, task["finding_detail"] or "")
        self._set_text(self.reco_box, task["recommendation"] or "")
        self._set_text(self.response_box, task["mgmt_response"] or "")
        self.due_var.set(task["due_date"] or "")
        self.close_var.set(task["close_status"])

    def _update(self):
        if not self.task_id:
            show_error("未選取", "請先在底稿表格中選取一筆查核主題。")
            return
        try:
            updated = self.app.tasks.update_result(
                task_id=self.task_id,
                expected_version=self.version,
                operator=self.app.current_operator(),
                result_status=self.status_var.get().strip() or None,
                finding_severity=self.severity_var.get().strip() or "",
                finding_detail=self._get_text(self.detail_box) or None,
                recommendation=self._get_text(self.reco_box) or None,
                mgmt_response=self._get_text(self.response_box) or None,
                due_date=self.due_var.get().strip() or None,
                close_status=self.close_var.get().strip() or None,
            )
            self.version = updated["version"]
            show_info("已更新", f"查核結果已儲存（版本 v{updated['version']}，寫入追蹤紀錄）。")
            self._load_tasks()
        except ConflictError as exc:
            show_error("寫入衝突", str(exc))
            self._load_tasks()
        except ValidationError as exc:
            show_error("輸入錯誤", str(exc))

    def _show_logs(self):
        if not self.task_id:
            show_error("未選取", "請先在底稿表格中選取一筆查核主題。")
            return
        logs = self.app.tasks.tracking_logs(self.task_id)
        text = "\n".join(f"{l['log_date']}　{l['action']}　{l['note'] or ''}　({l['logged_by']})" for l in logs) or "尚無追蹤紀錄。"
        show_text_dialog(self.app, "改善追蹤紀錄", text)
