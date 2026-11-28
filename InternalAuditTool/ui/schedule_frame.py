"""稽核專案細部時程維護畫面。"""

import csv
from tkinter import filedialog

import customtkinter as ctk

from services.errors import ValidationError
from ui.widgets import make_scrollable_tree, refresh_tree, section_title, show_error, show_info, ask_yes_no


class ScheduleFrame(ctk.CTkFrame):
    def __init__(self, app):
        super().__init__(app.main_frame, fg_color="transparent")
        self.app = app
        self.selected_id = None
        self.selected_edit_id = None
        self.grid_columnconfigure(0, weight=1)
        self.grid_rowconfigure(2, weight=1)

        section_title(self, "稽核專案細部時程").grid(
            row=0, column=0, padx=24, pady=(20, 8), sticky="w"
        )

        top = ctk.CTkFrame(self)
        top.grid(row=1, column=0, padx=24, pady=6, sticky="ew")
        ctk.CTkLabel(top, text="稽核專案").grid(row=0, column=0, padx=10, pady=8, sticky="w")
        self.project_var = ctk.StringVar()
        self.project_combo = ctk.CTkComboBox(top, variable=self.project_var, width=420)
        self.project_combo.grid(row=0, column=1, padx=6, pady=8, sticky="w")
        ctk.CTkButton(top, text="匯出 CSV", width=110, command=self.export_csv).grid(
            row=0, column=2, padx=6, pady=8
        )
        ctk.CTkButton(top, text="匯入 CSV", width=110, command=self.import_csv).grid(
            row=0, column=3, padx=6, pady=8
        )

        self.tree_box, self.tree = make_scrollable_tree(
            self,
            ["id", "name", "owner", "start", "end", "progress", "status"],
            ["ID", "工作項目", "負責人", "開始日期", "結束日期", "進度", "狀態"],
            {"id": 50, "name": 220, "owner": 100, "start": 100, "end": 100, "progress": 70, "status": 90},
        )
        self.tree_box.grid(row=2, column=0, padx=24, pady=8, sticky="nsew")

        editor = ctk.CTkFrame(self)
        editor.grid(row=3, column=0, padx=24, pady=(6, 16), sticky="ew")
        self.name_var, self.owner_var = ctk.StringVar(), ctk.StringVar()
        self.start_var, self.end_var = ctk.StringVar(), ctk.StringVar()
        self.progress_var = ctk.StringVar(value="0")
        fields = (
            ("工作項目", self.name_var, 220),
            ("負責人", self.owner_var, 100),
            ("開始日期", self.start_var, 110),
            ("結束日期", self.end_var, 110),
            ("進度", self.progress_var, 70),
        )
        for col, (label, var, width) in enumerate(fields):
            ctk.CTkLabel(editor, text=label).grid(row=0, column=col, padx=6, pady=(8, 2), sticky="w")
            ctk.CTkEntry(editor, textvariable=var, width=width).grid(
                row=1, column=col, padx=6, pady=(0, 8)
            )
        ctk.CTkButton(editor, text="新增／儲存", command=self.save).grid(
            row=1, column=5, padx=6, pady=(0, 8)
        )
        ctk.CTkButton(editor, text="刪除", fg_color="#E04F5F", command=self.delete).grid(
            row=1, column=6, padx=6, pady=(0, 8)
        )
        ctk.CTkButton(editor, text="清除", fg_color="#64748B", command=self.clear).grid(
            row=1, column=7, padx=6, pady=(0, 8)
        )
        self.project_combo.configure(command=self._project_changed)
        self.tree.bind("<<TreeviewSelect>>", self._select)
        self.reload()

    def reload(self):
        self.plans = self.app.plans.list_plans()
        labels = [f"{p['id']} - {p['audit_title']}" for p in self.plans]
        self.project_combo.configure(values=labels)
        if labels:
            if not self.project_var.get() or self.project_var.get() not in labels:
                self.project_var.set(labels[0])
            self.selected_id = int(self.project_var.get().split(" - ", 1)[0])
        else:
            self.project_var.set("")
            self.selected_id = None
        self._render()

    def _project_changed(self, _value):
        if self.project_var.get():
            self.selected_id = int(self.project_var.get().split(" - ", 1)[0])
        self.clear()
        self._render()

    def _render(self):
        rows = self.app.schedules.list_schedules(self.selected_id) if self.selected_id else []
        refresh_tree(
            self.tree,
            [(r["id"], r["task_name"], r["owner"] or "-", r["start_date"], r["end_date"],
              f"{r['progress']}%", "已完成" if r["progress"] >= 100 else "進行中" if r["progress"] > 0 else "未開始")
             for r in rows],
            iids=[r["id"] for r in rows],
        )
        self.rows = rows

    def _select(self, _event):
        if not self.tree.selection():
            return
        schedule_id = int(self.tree.selection()[0])
        row = next((r for r in self.rows if r["id"] == schedule_id), None)
        if row:
            self.selected_edit_id = schedule_id
            self.name_var.set(row["task_name"])
            self.owner_var.set(row["owner"] or "")
            self.start_var.set(row["start_date"])
            self.end_var.set(row["end_date"])
            self.progress_var.set(str(row["progress"]))

    def clear(self):
        self.selected_edit_id = None
        self.name_var.set("")
        self.owner_var.set("")
        self.start_var.set("")
        self.end_var.set("")
        self.progress_var.set("0")

    def save(self):
        if not self.selected_id:
            show_error("未選取專案", "請先選擇稽核專案。")
            return
        try:
            progress = int(self.progress_var.get().strip() or 0)
            if self.selected_edit_id:
                self.app.schedules.update_schedule(
                    self.selected_edit_id, self.name_var.get().strip(), self.owner_var.get().strip(),
                    self.start_var.get().strip(), self.end_var.get().strip(), progress,
                    self.app.current_operator())
            else:
                self.app.schedules.create_schedule(
                    self.selected_id, self.name_var.get().strip(), self.owner_var.get().strip(),
                    self.start_var.get().strip(), self.end_var.get().strip(), progress,
                    self.app.current_operator())
            self.clear()
            self._render()
        except (ValidationError, ValueError) as exc:
            show_error("輸入錯誤", str(exc))

    def delete(self):
        if not self.selected_edit_id:
            show_error("未選取項目", "請先選取一筆工作時程。")
            return
        if ask_yes_no("確認刪除", "確定刪除這筆工作時程？"):
            self.app.schedules.delete_schedule(self.selected_edit_id)
            self.clear()
            self._render()

    def export_csv(self):
        if not self.selected_id:
            show_error("未選取專案", "請先選擇稽核專案。")
            return
        path = filedialog.asksaveasfilename(
            title="匯出時程 CSV", defaultextension=".csv",
            filetypes=[("CSV", "*.csv")])
        if not path:
            return
        rows = self.app.schedules.list_schedules(self.selected_id)
        with open(path, "w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.writer(fh)
            writer.writerow(["工作項目", "負責人員", "開始日期", "結束日期", "進度"])
            for row in rows:
                writer.writerow([row["task_name"], row["owner"] or "", row["start_date"],
                                 row["end_date"], row["progress"]])
        show_info("匯出完成", f"已匯出至：{path}")

    def import_csv(self):
        if not self.selected_id:
            show_error("未選取專案", "請先選擇稽核專案。")
            return
        path = filedialog.askopenfilename(
            title="匯入時程 CSV", filetypes=[("CSV", "*.csv")])
        if not path:
            return
        added, errors = 0, []
        try:
            with open(path, "r", newline="", encoding="utf-8-sig") as fh:
                reader = csv.DictReader(fh)
                for index, row in enumerate(reader, start=2):
                    try:
                        self.app.schedules.create_schedule(
                            self.selected_id, row["工作項目"], row["負責人員"],
                            row["開始日期"], row["結束日期"], int(row["進度"]),
                            self.app.current_operator())
                        added += 1
                    except (KeyError, ValidationError, ValueError) as exc:
                        errors.append(f"第 {index} 列：{exc}")
        except Exception as exc:
            show_error("匯入失敗", str(exc))
            return
        self._render()
        show_info("匯入結果", f"成功 {added} 筆；失敗 {len(errors)} 筆"
                  + (("\n" + "\n".join(errors)) if errors else ""))

    def on_show(self):
        self.reload()
