"""ui/settings_frame.py — 模組 0：共用資料庫路徑、操作人與範本設定。"""

import logging
import os
from tkinter import filedialog

import customtkinter as ctk

from db_manager import DEFAULT_DB_FILENAME, DatabaseManager
from ui.widgets import section_title, show_error, show_info


class SettingsFrame(ctk.CTkFrame):
    def __init__(self, app):
        super().__init__(app.main_frame, fg_color="transparent")
        self.app = app
        self.grid_columnconfigure(0, weight=1)

        section_title(self, "共用資料庫與系統設定").grid(row=0, column=0, padx=24, pady=(22, 8), sticky="w")

        hint = ("每台 PC 的 config.ini 只需指向「同一個」網路共用 .db 檔案，即可即時共享稽核資料。\n"
                "注意：共用路徑使用 rollback journal（TRUNCATE），不啟用 WAL；寫入衝突由 busy_timeout + 重試 + 樂觀鎖處理。")
        ctk.CTkLabel(self, text=hint, justify="left",
                     text_color=("gray30", "gray70")).grid(row=1, column=0, padx=24, pady=(0, 16), sticky="w")

        # --- 資料庫路徑 ---
        path_box = ctk.CTkFrame(self)
        path_box.grid(row=2, column=0, padx=24, pady=8, sticky="ew")
        path_box.grid_columnconfigure(0, weight=1)

        self.db_path_var = ctk.StringVar(value=self.app.config_mgr.get_db_path())
        entry = ctk.CTkEntry(path_box, textvariable=self.db_path_var, height=36)
        entry.grid(row=0, column=0, padx=(14, 8), pady=12, sticky="ew")

        ctk.CTkButton(path_box, text="選擇資料夾…", width=120, height=36,
                      command=self._browse_folder).grid(row=0, column=1, padx=(0, 14), pady=12, sticky="e")

        # --- 操作人與範本 ---
        row3 = ctk.CTkFrame(self)
        row3.grid(row=3, column=0, padx=24, pady=8, sticky="ew")
        row3.grid_columnconfigure((0, 1), weight=1)

        ctk.CTkLabel(row3, text="操作人姓名（寫入所有稽核記錄的追溯欄）").grid(row=0, column=0, padx=12, pady=6, sticky="w")
        self.operator_var = ctk.StringVar(value=self.app.config_mgr.get_operator_name())
        ctk.CTkEntry(row3, textvariable=self.operator_var, height=32, width=200).grid(
            row=0, column=1, padx=12, pady=6, sticky="w")

        ctk.CTkLabel(row3, text="稽核通知單 Word 範本路徑").grid(row=1, column=0, padx=12, pady=6, sticky="w")
        self.template_var = ctk.StringVar(value=self.app.reports.template_path())
        ctk.CTkEntry(row3, textvariable=self.template_var, height=32, width=300).grid(
            row=1, column=1, padx=12, pady=6, sticky="w")

        # --- 動作按鈕 ---
        actions = ctk.CTkFrame(self, fg_color="transparent")
        actions.grid(row=4, column=0, padx=24, pady=10, sticky="w")
        ctk.CTkButton(actions, text="儲存設定並測試連線", height=38,
                      font=ctk.CTkFont(size=14, weight="bold"), width=190,
                      command=self._save_and_test).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(actions, text="立即備份資料庫", height=38, width=150, fg_color="#2FA572",
                      command=self._backup_now).grid(row=0, column=1, padx=10, sticky="w")

        self.status_label = ctk.CTkLabel(self, text="", font=ctk.CTkFont(size=13))
        self.status_label.grid(row=5, column=0, padx=24, pady=6, sticky="w")
        self._refresh_status()

    def _browse_folder(self):
        folder = filedialog.askdirectory(title="選擇公司共用資料夾")
        if folder:
            self.db_path_var.set(os.path.normpath(os.path.join(folder, DEFAULT_DB_FILENAME)))

    def _save_and_test(self):
        path = self.db_path_var.get().strip()
        operator = self.operator_var.get().strip()
        template = self.template_var.get().strip()

        if not path:
            show_error("格式錯誤", "資料庫路徑不可為空。")
            return
        if not path.lower().endswith(".db"):
            show_error("格式錯誤", "資料庫檔名必須以 .db 結尾（例如 audit_system.db）。")
            return

        try:
            self.app.config_mgr.save_values(db_path=path, operator_name=operator)
            self.app.db = DatabaseManager(path)               # 重新建立引擎，指向新路徑
            self.app.db.init_database()
            if operator:
                self.app.db.ensure_operator(operator)
            if template:
                with self.app.db.transaction() as conn:
                    conn.execute(
                        "INSERT INTO system_config (key, value, updated_by) VALUES (?, ?, ?) "
                        "ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = CURRENT_TIMESTAMP",
                        ("notice_template_path", os.path.normpath(template), operator))
            self.app.activate_database()
            self.app.refresh_chrome(f"連線正常：{path}")
            show_info("成功", f"共用資料庫已就緒：{path}")
            return
        except Exception as exc:
            self.app.rebind_services()
            self.app.refresh_chrome(f"資料庫連線失敗：{exc}")
            show_error("連線失敗", f"無法建立或讀取資料庫：\n{exc}")
        self._refresh_status()

    def _backup_now(self):
        try:
            target = self.app.db.backup_database()
            show_info("備份完成", f"已備份至：\n{target}" if target else "目前沒有資料庫檔案可備份。")
        except Exception as exc:
            show_error("備份失敗", str(exc))

    def _refresh_status(self):
        try:
            ok = self.app._startup_ready and self.app.db.ping()
            if ok:
                counts = self.app.db.table_counts()
                version = self.app.db.get_schema_version()
                summary = "  |  ".join(f"{k}: {v}" for k, v in counts.items())
                self.status_label.configure(
                    text=f"✔ 連線正常　schema v{version}　目前路徑：{self.app.db.db_path}\n{summary}",
                    text_color="#2FA572")
            else:
                self.status_label.configure(
                    text=f"✘ 無法連線：{self.app.db.db_path}（請確認網路共用路徑與讀寫權限）",
                    text_color="#E04F5F")
        except Exception as exc:
            logging.getLogger("internal_audit").exception("Settings status refresh failed")
            self.status_label.configure(
                text=f"資料庫尚未就緒：{exc}", text_color="#E04F5F")

    def on_show(self):
        self.db_path_var.set(self.app.config_mgr.get_db_path())
        self.operator_var.set(self.app.config_mgr.get_operator_name())
        if self.app.db.ping():
            self.template_var.set(self.app.reports.template_path())
        self._refresh_status()
