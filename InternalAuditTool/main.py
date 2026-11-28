"""
main.py — 企業內部稽核工作管理系統：主程式框架與模組導覽。

執行方式（於 InternalAuditTool 目錄）：
    python main.py
"""

import logging
import logging.handlers
import os
from tkinter import messagebox

import customtkinter as ctk

from db_manager import ConfigManager, DatabaseManager, SCHEMA_VERSION, app_directory
from services.plan_service import PlanService
from services.question_service import QuestionService
from services.report_service import ReportService
from services.risk_service import RiskService
from services.task_service import TaskService
from ui.bank_frame import BankFrame
from ui.history_frame import HistoryFrame
from ui.notice_frame import NoticeFrame
from ui.plan_frame import PlanFrame
from ui.result_frame import ResultFrame
from ui.risk_frame import RiskFrame
from ui.settings_frame import SettingsFrame
from ui.dashboard_frame import DashboardFrame
from ui.schedule_frame import ScheduleFrame
from ui.link_frame import LinkFrame
from services.schedule_service import ScheduleService
from services.link_service import LinkService

APP_TITLE = "企業內部稽核工作管理系統"
APP_VERSION = "v1.0 (schema v%s)" % SCHEMA_VERSION
LOG_PATH = os.path.join(app_directory(), "logs", "internal_audit.log")


def configure_logging() -> logging.Logger:
    """建立可供 exe 與一般執行模式使用的輪替檔案記錄。"""
    os.makedirs(os.path.dirname(LOG_PATH), exist_ok=True)
    logger = logging.getLogger("internal_audit")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.handlers.RotatingFileHandler(
            LOG_PATH, maxBytes=2 * 1024 * 1024, backupCount=5, encoding="utf-8"
        )
        handler.setFormatter(logging.Formatter(
            "%(asctime)s %(levelname)s %(name)s: %(message)s"
        ))
        logger.addHandler(handler)
    return logger


LOGGER = configure_logging()

NAV_ITEMS = [
    ("0. 稽核專案儀表板", "dashboard"),
    ("1. 風險評估", "risk"),
    ("2. 年度稽核計畫", "plan"),
    ("2.1 專案細部時程", "schedule"),
    ("3. 稽核題庫管理", "bank"),
    ("4. 查核選題與通知", "notice"),
    ("5. 稽核結果維護", "result"),
    ("6. 歷史結果查詢", "history"),
    ("🔗 NAS／URL 連結看板", "links"),
    ("⚙ 共用資料庫設定", "settings"),
]


class AuditApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        ctk.set_appearance_mode("System")
        ctk.set_default_color_theme("blue")

        self.title(APP_TITLE)
        self.geometry("1350x820")
        self.minsize(1050, 640)

        # ---------- 地基：設定檔 + 資料庫引擎 ----------
        self.config_mgr = ConfigManager()
        self.db = DatabaseManager(self.config_mgr.get_db_path())
        self._startup_ready = False
        self._startup_message = ""
        try:
            self.db.init_database()
            op = self.config_mgr.get_operator_name()
            if op:
                self.db.ensure_operator(op)
            backup = self.db.backup_database_if_due()
            self._startup_ready = True
            self._startup_message = (
                f"連線正常，已自動備份：{backup}"
                if backup else "連線正常（今日已完成自動備份）"
            )
            LOGGER.info("Database initialized: path=%s backup=%s", self.db.db_path, backup)
        except Exception as exc:
            LOGGER.exception("Database initialization failed: path=%s", self.db.db_path)
            self._startup_message = f"資料庫連線失敗：{exc}"
            messagebox.showwarning(
                "資料庫連線提醒",
                f"無法連線至目前設定的共用資料庫：\n{self.db.db_path}\n\n錯誤訊息：{exc}\n"
                "請在「⚙ 共用資料庫設定」中確認網路共用路徑。",
            )

        self.rebind_services()

        # ---------- 版面 ----------
        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(1, weight=1)

        self._create_header()
        self._create_sidebar()
        self._create_main_container()

        initial_page = (
            "dashboard"
            if self._startup_ready and self.config_mgr.get_operator_name()
            else "settings"
        )
        self._update_navigation_state()
        self.show_frame(initial_page)

    def rebind_services(self):
        """建立/重建服務層，使其指向目前的資料庫引擎。"""
        self.risk = RiskService(self.db)
        self.plans = PlanService(self.db)
        self.questions = QuestionService(self.db)
        self.tasks = TaskService(self.db)
        self.reports = ReportService(self.db)
        self.schedules = ScheduleService(self.db)
        self.links = LinkService(self.db)

    def current_operator(self) -> str:
        return self.config_mgr.get_operator_name() or "未設定操作人"

    # ---------------- 版面元件 ----------------
    def _create_header(self):
        header = ctk.CTkFrame(self, height=46, corner_radius=8)
        header.grid(row=0, column=0, columnspan=2, padx=12, pady=(10, 4), sticky="ew")
        header.grid_columnconfigure(1, weight=1)

        ctk.CTkLabel(header, text=f"{APP_TITLE}　{APP_VERSION}",
                     font=ctk.CTkFont(size=15, weight="bold")).grid(row=0, column=0, padx=14)

        status_color = "#2FA572" if self._startup_ready and self.db.ping() else "#E04F5F"
        self.status_label = ctk.CTkLabel(
            header, text=self._startup_message or "準備完成",
            font=ctk.CTkFont(size=12), text_color=status_color,
        )
        self.status_label.grid(row=0, column=1, padx=10, sticky="w")
        self.operator_label = ctk.CTkLabel(
            header, text=f"操作人：{self.current_operator()}",
            font=ctk.CTkFont(size=12),
        )
        self.operator_label.grid(row=0, column=2, padx=14)

    def _create_sidebar(self):
        self.sidebar = ctk.CTkFrame(self, width=215, corner_radius=8)
        self.sidebar.grid(row=1, column=0, sticky="nsew")
        self.sidebar.grid_rowconfigure(len(NAV_ITEMS), weight=1)

        ctk.CTkLabel(self.sidebar, text="內部稽核工作管理",
                     font=ctk.CTkFont(size=17, weight="bold")).grid(row=0, column=0, padx=20, pady=(22, 14))

        self.nav_buttons = {}
        for idx, (text, key) in enumerate(NAV_ITEMS, start=1):
            btn = ctk.CTkButton(
                self.sidebar, text=text, anchor="w", height=36,
                fg_color="transparent", text_color=("gray10", "gray90"),
                hover_color=("gray75", "gray25"),
                command=lambda k=key: self.show_frame(k),
            )
            btn.grid(row=idx, column=0, padx=14, pady=4, sticky="ew")
            self.nav_buttons[key] = btn

        self.sidebar_db_label = ctk.CTkLabel(
            self.sidebar,
            text=f"共用 DB：{self.db.db_path}",
            font=ctk.CTkFont(size=10), text_color=("gray40", "gray65"),
            wraplength=185, justify="left",
        )
        self.sidebar_db_label.grid(row=len(NAV_ITEMS) + 1, column=0, padx=14, pady=(10, 12), sticky="w")

    def _create_main_container(self):
        self.main_frame = ctk.CTkFrame(self, corner_radius=10)
        self.main_frame.grid(row=1, column=1, padx=12, pady=8, sticky="nsew")
        self.main_frame.grid_columnconfigure(0, weight=1)
        self.main_frame.grid_rowconfigure(0, weight=1)

        self._create_frames()

    def _create_frames(self):
        """只在資料庫可用時建立會查詢資料的頁面。"""
        for frame in getattr(self, "frames", {}).values():
            frame.destroy()

        if not self._startup_ready:
            self.frames = {"settings": SettingsFrame(self)}
            return

        # 各模組畫面（階段一~四全部實作完成）
        self.frames = {
            "dashboard": DashboardFrame(self),
            "risk": RiskFrame(self),
            "plan": PlanFrame(self),
            "schedule": ScheduleFrame(self),
            "bank": BankFrame(self),
            "notice": NoticeFrame(self),
            "result": ResultFrame(self),
            "history": HistoryFrame(self),
            "links": LinkFrame(self),
            "settings": SettingsFrame(self),
        }

    def _update_navigation_state(self):
        """資料庫未就緒時鎖定除設定頁以外的導覽。"""
        if not hasattr(self, "nav_buttons"):
            return
        for key, button in self.nav_buttons.items():
            button.configure(state="normal" if self._startup_ready or key == "settings" else "disabled")

    def activate_database(self):
        """設定頁成功切換資料庫後，重新建立完整 UI。"""
        self._startup_ready = True
        self.rebind_services()
        self._create_frames()
        self._update_navigation_state()
        self.refresh_chrome("資料庫已連線，系統已解除安全模式")
        self.show_frame("dashboard" if self.config_mgr.get_operator_name() else "settings")

    def refresh_chrome(self, status_message: str = "") -> None:
        """同步更新頂部狀態列、操作人與側邊欄資料庫路徑顯示。"""
        ok = self._startup_ready and self.db.ping()
        status_color = "#2FA572" if ok else "#E04F5F"
        msg = status_message or ("連線正常" if ok else f"無法連線：{self.db.db_path}")
        self.status_label.configure(text=msg, text_color=status_color)
        self.operator_label.configure(text=f"操作人：{self.current_operator()}")
        self.sidebar_db_label.configure(text=f"共用 DB：{self.db.db_path}")

    def show_frame(self, page_key: str):
        if page_key not in self.frames:
            LOGGER.warning("Ignored unavailable page navigation: %s", page_key)
            return
        for frame in self.frames.values():
            frame.grid_forget()
        target = self.frames[page_key]
        target.grid(row=0, column=0, sticky="nsew")

        for key, btn in self.nav_buttons.items():
            btn.configure(fg_color=("gray75", "gray25") if key == page_key else "transparent")

        if hasattr(target, "on_show"):
            try:
                target.on_show()
            except Exception as exc:
                LOGGER.exception("Page refresh failed: page=%s", page_key)
                messagebox.showerror("載入頁面失敗", f"重新整理畫面時發生錯誤：\n{exc}")


if __name__ == "__main__":
    app = AuditApp()
    app.mainloop()
