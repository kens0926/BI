"""
db_manager.py — 內部稽核工作管理系統的「資料庫連線與初始化引擎」

設計重點（對應 InternalAuditTool.md §3、§4）：
1. 網路共用路徑防鎖死：rollback journal (TRUNCATE) + busy_timeout 30 秒 + 自動重試。
   ※ 禁止 WAL：SQLite 官方明確指出 WAL 無法跨主機/網路檔案系統使用。
2. Schema 版本與遷移：schema_meta.version + 缺欄位時 ALTER TABLE 補齊。
3. 樂觀鎖：annual_plans.version / audit_tasks.version，避免多人同時編輯互相覆蓋。
4. 自動備份：每次啟動複製一份 .db 到 backups/，保留 30 份。
5. 可追溯性：operators、tracking_logs 記錄「谁在何時做了什麼」。
"""

import configparser
import datetime
import os
import sqlite3
import sys
import time
from contextlib import contextmanager
from functools import wraps
from typing import Optional

# ---------------------------------------------------------------------------
# 常數與版本
# ---------------------------------------------------------------------------
SCHEMA_VERSION = 3
CONFIG_FILE = "config.ini"
DEFAULT_DB_FILENAME = "audit_system.db"
BUSY_TIMEOUT_MS = 30000          # 30 秒：等待他人寫入釋放鎖
BACKUP_KEEP_COUNT = 30
AUTO_BACKUP_INTERVAL_SECONDS = 24 * 60 * 60

RISK_LEVELS = ("高", "中", "低")
LEVEL_SCORE = {"高": 3, "中": 2, "低": 1}

# 3x3 風險矩陣查表（分數僅供排序，等級以查表為準）
RISK_MATRIX = {
    ("高", "高"): "高", ("高", "中"): "高", ("高", "低"): "中",
    ("中", "高"): "高", ("中", "中"): "中", ("中", "低"): "低",
    ("低", "高"): "中", ("低", "中"): "低", ("低", "低"): "低",
}

SEED_DEPARTMENTS = ["採購", "資訊", "庫存", "財務", "人資"]
SEED_CYCLES = [
    ("PUR", "採購循環", "請購、核可、訂購、收貨、付款"),
    ("IT", "資訊安全循環", "權限、備份、變更、紀錄"),
    ("INV", "庫存循環", "入庫、出庫、盤點、呆滯料"),
    ("FIN", "財務循環", "應收、應付、憑證、結帳"),
    ("HR", "人資循環", "考勤、薪資、招募、訓練"),
]


def app_directory() -> str:
    """回傳程式（脚本或打包後的 exe）所在目錄，config.ini 與範本都放這裡。"""
    if getattr(sys, "frozen", False):          # PyInstaller 打包後
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def retry_on_locked(max_retries: int = 3, delay: float = 0.5):
    """當網路共用磁碟機的 SQLite 發生短暫鎖定時，自動退避重試（只針對 locked/busy）。"""
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except sqlite3.OperationalError as exc:
                    msg = str(exc).lower()
                    if ("locked" in msg or "busy" in msg) and attempt < max_retries - 1:
                        time.sleep(delay * (attempt + 1))
                        continue
                    raise
        return wrapper
    return decorator


class ConfigManager:
    """管理本機 config.ini（每台 PC 各自指向同一共用 DB 路徑）。"""

    def __init__(self, config_path: Optional[str] = None):
        self.config_path = config_path or os.path.join(app_directory(), CONFIG_FILE)
        self.config = configparser.ConfigParser()
        if not os.path.exists(self.config_path):
            default_db = os.path.join(app_directory(), DEFAULT_DB_FILENAME)
            self.save_values(db_path=default_db, operator_name="")
        else:
            self.config.read(self.config_path, encoding="utf-8")

    def _ensure_section(self, section: str) -> None:
        if section not in self.config:
            self.config[section] = {}

    def get_db_path(self) -> str:
        self.config.read(self.config_path, encoding="utf-8")
        return self.config.get("DATABASE", "db_path",
                               fallback=os.path.join(app_directory(), DEFAULT_DB_FILENAME))

    def get_operator_name(self) -> str:
        self.config.read(self.config_path, encoding="utf-8")
        return self.config.get("USER", "operator_name", fallback="").strip()

    def save_values(self, db_path: Optional[str] = None, operator_name: Optional[str] = None) -> None:
        self._ensure_section("DATABASE")
        self._ensure_section("USER")
        if db_path:
            self.config["DATABASE"]["db_path"] = os.path.normpath(db_path)
        if operator_name is not None:
            self.config["USER"]["operator_name"] = operator_name.strip()
        with open(self.config_path, "w", encoding="utf-8") as fh:
            fh.write(f"# 內部稽核工作管理系統設定檔（每台 PC 各自一份）\n")
            self.config.write(fh)


class DatabaseManager:
    """SQLite 連線、建表、遷移與備份的核心引擎。"""

    def __init__(self, db_path: Optional[str] = None):
        if db_path:
            self.db_path = os.path.normpath(db_path)
        else:
            self.db_path = ConfigManager().get_db_path()

    # ---------------- 連線層 ----------------
    @retry_on_locked()
    def get_connection(self) -> sqlite3.Connection:
        db_dir = os.path.dirname(self.db_path)
        if db_dir and not os.path.exists(db_dir):
            os.makedirs(db_dir, exist_ok=True)

        conn = sqlite3.connect(self.db_path, timeout=BUSY_TIMEOUT_MS / 1000.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute(f"PRAGMA busy_timeout = {BUSY_TIMEOUT_MS};")
        # 網路共用磁碟機：使用 rollback journal（TRUNCATE），不使用 WAL；
        # 僅在目前模式不是 truncate 時才切換，避免每次連線都觸發寫入鎖。
        cur_mode = conn.execute("PRAGMA journal_mode;").fetchone()[0]
        if str(cur_mode).lower() != "truncate":
            conn.execute("PRAGMA journal_mode = TRUNCATE;")
        return conn

    @contextmanager
    def transaction(self):
        """單一邏輯動作 = 一個事務；失敗自動 rollback。"""
        conn = self.get_connection()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def ping(self) -> bool:
        try:
            with self.transaction() as conn:
                conn.execute("SELECT 1;")
            return True
        except sqlite3.Error:
            return False

    # ---------------- Schema 建立與遷移 ----------------
    @retry_on_locked()
    def init_database(self) -> int:
        with self.transaction() as conn:
            cur = conn.cursor()

            cur.execute("""
                CREATE TABLE IF NOT EXISTS schema_meta (
                    version INTEGER PRIMARY KEY,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS system_config (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_by TEXT,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS operators (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    title TEXT,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS departments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS process_cycles (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    code TEXT NOT NULL UNIQUE,
                    name TEXT NOT NULL UNIQUE,
                    description TEXT
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS risk_assessments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    assess_year INTEGER NOT NULL,
                    department_id INTEGER NOT NULL REFERENCES departments(id),
                    process_cycle_id INTEGER NOT NULL REFERENCES process_cycles(id),
                    impact_level TEXT NOT NULL CHECK (impact_level IN ('高','中','低')),
                    likelihood_level TEXT NOT NULL CHECK (likelihood_level IN ('高','中','低')),
                    risk_score INTEGER NOT NULL,
                    overall_risk TEXT NOT NULL CHECK (overall_risk IN ('高','中','低')),
                    last_audit_month TEXT,
                    remarks TEXT,
                    created_by TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (assess_year, department_id, process_cycle_id)
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS annual_plans (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    risk_id INTEGER REFERENCES risk_assessments(id) ON DELETE SET NULL,
                    plan_year INTEGER NOT NULL,
                    audit_title TEXT NOT NULL,
                    department_id INTEGER NOT NULL REFERENCES departments(id),
                    process_cycle_id INTEGER NOT NULL REFERENCES process_cycles(id),
                    planned_month TEXT NOT NULL CHECK (length(planned_month) = 7),
                    lead_auditor TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT '未開始'
                        CHECK (status IN ('未開始','進行中','已結案','取消')),
                    version INTEGER NOT NULL DEFAULT 1,
                    updated_by TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS question_bank (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    process_cycle_id INTEGER NOT NULL REFERENCES process_cycles(id),
                    topic_code TEXT NOT NULL UNIQUE,
                    topic_name TEXT NOT NULL,
                    control_objective TEXT,
                    audit_procedure TEXT NOT NULL,
                    sample_method TEXT,
                    common_finding_type TEXT,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS audit_tasks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id INTEGER NOT NULL REFERENCES annual_plans(id) ON DELETE CASCADE,
                    question_id INTEGER NOT NULL REFERENCES question_bank(id),
                    assigned_to TEXT,
                    result_status TEXT NOT NULL DEFAULT '待查核'
                        CHECK (result_status IN ('待查核','無異常','發現缺失','建議事項')),
                    finding_severity TEXT
                        CHECK (finding_severity IS NULL OR finding_severity IN ('重大','一般','輕微')),
                    finding_detail TEXT,
                    recommendation TEXT,
                    mgmt_response TEXT,
                    due_date TEXT,
                    closed_date TEXT,
                    close_status TEXT NOT NULL DEFAULT '不適用'
                        CHECK (close_status IN ('不適用','追蹤中','已結案')),
                    evidence_path TEXT,
                    version INTEGER NOT NULL DEFAULT 1,
                    updated_by TEXT,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (plan_id, question_id)
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS tracking_logs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id INTEGER NOT NULL REFERENCES audit_tasks(id) ON DELETE CASCADE,
                    log_date TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    action TEXT NOT NULL,
                    note TEXT,
                    logged_by TEXT NOT NULL
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS attachments (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id INTEGER NOT NULL REFERENCES audit_tasks(id) ON DELETE CASCADE,
                    file_path TEXT NOT NULL,
                    description TEXT,
                    uploaded_by TEXT,
                    uploaded_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS audit_notices (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id INTEGER NOT NULL REFERENCES annual_plans(id) ON DELETE CASCADE,
                    notice_date TEXT NOT NULL,
                    recipient_name TEXT NOT NULL,
                    recipient_dept TEXT NOT NULL,
                    audit_period TEXT NOT NULL,
                    prep_documents TEXT,
                    template_version TEXT,
                    export_file_path TEXT,
                    created_by TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS audit_reports (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id INTEGER NOT NULL REFERENCES annual_plans(id) ON DELETE CASCADE,
                    report_date TEXT NOT NULL,
                    report_type TEXT NOT NULL CHECK (report_type IN ('通知單','查核報告','改善追蹤報告')),
                    file_path TEXT NOT NULL,
                    created_by TEXT,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS project_schedules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    plan_id INTEGER NOT NULL REFERENCES annual_plans(id) ON DELETE CASCADE,
                    task_name TEXT NOT NULL,
                    owner TEXT,
                    start_date TEXT NOT NULL,
                    end_date TEXT NOT NULL,
                    progress INTEGER NOT NULL DEFAULT 0
                        CHECK (progress BETWEEN 0 AND 100),
                    updated_by TEXT,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (plan_id, task_name, start_date, end_date)
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS link_categories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL UNIQUE
                )
            """)

            cur.execute("""
                CREATE TABLE IF NOT EXISTS resource_links (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    link_type TEXT NOT NULL CHECK (link_type IN ('nas','url')),
                    address TEXT NOT NULL,
                    category_id INTEGER NOT NULL REFERENCES link_categories(id),
                    note TEXT,
                    updated_by TEXT,
                    updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
            """)

            for idx_sql in (
                "CREATE INDEX IF NOT EXISTS idx_risk_year ON risk_assessments(assess_year, overall_risk)",
                "CREATE INDEX IF NOT EXISTS idx_plan_year ON annual_plans(plan_year, status)",
                "CREATE INDEX IF NOT EXISTS idx_task_plan ON audit_tasks(plan_id, result_status)",
                "CREATE INDEX IF NOT EXISTS idx_task_due ON audit_tasks(due_date, close_status)",
                "CREATE INDEX IF NOT EXISTS idx_bank_cycle ON question_bank(process_cycle_id, is_active)",
                "CREATE INDEX IF NOT EXISTS idx_log_task ON tracking_logs(task_id, log_date)",
                "CREATE INDEX IF NOT EXISTS idx_schedule_plan ON project_schedules(plan_id, start_date)",
                "CREATE INDEX IF NOT EXISTS idx_resource_category ON resource_links(category_id)",
            ):
                cur.execute(idx_sql)

            self._migrate_if_needed(cur)
            self._seed_reference_data(cur)

            current = cur.execute("SELECT MAX(version) FROM schema_meta").fetchone()[0]
            if current != SCHEMA_VERSION:
                cur.execute("DELETE FROM schema_meta")
                cur.execute("INSERT INTO schema_meta (version) VALUES (?)", (SCHEMA_VERSION,))

        return SCHEMA_VERSION

    def get_schema_version(self) -> int:
        """唯讀取得目前資料庫 schema 版本，不觸發寫入鎖。"""
        with self.transaction() as conn:
            row = conn.execute("SELECT MAX(version) FROM schema_meta").fetchone()
            return int(row[0]) if row and row[0] is not None else 0

    def _migrate_if_needed(self, cur: sqlite3.Cursor) -> None:
        """既有資料庫補齊新增欄位（CREATE TABLE IF NOT EXISTS 不會更新舊表）。"""
        migrations = [
            ("annual_plans", "version", "INTEGER NOT NULL DEFAULT 1"),
            ("annual_plans", "updated_by", "TEXT"),
            ("audit_tasks", "finding_severity", "TEXT"),
            ("audit_tasks", "closed_date", "TEXT"),
            ("audit_tasks", "evidence_path", "TEXT"),
            ("audit_tasks", "version", "INTEGER NOT NULL DEFAULT 1"),
            ("audit_tasks", "updated_by", "TEXT"),
            ("risk_assessments", "last_audit_month", "TEXT"),
            ("risk_assessments", "created_by", "TEXT"),
        ]
        for table, column, definition in migrations:
            existing = {row["name"] for row in cur.execute(f"PRAGMA table_info({table})").fetchall()}
            if column not in existing:
                cur.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    @staticmethod
    def _seed_reference_data(cur: sqlite3.Cursor) -> None:
        if cur.execute("SELECT COUNT(*) FROM departments").fetchone()[0] == 0:
            cur.executemany("INSERT INTO departments (name) VALUES (?)",
                            [(name,) for name in SEED_DEPARTMENTS])
        if cur.execute("SELECT COUNT(*) FROM process_cycles").fetchone()[0] == 0:
            cur.executemany(
                "INSERT INTO process_cycles (code, name, description) VALUES (?, ?, ?)",
                SEED_CYCLES,
            )
        cur.executemany(
            "INSERT OR IGNORE INTO link_categories (name) VALUES (?)",
            [("部門資料",), ("內部系統",), ("常用網站",)],
        )

    # ---------------- 備份與狀態 ----------------
    @retry_on_locked()
    def backup_database(self) -> Optional[str]:
        """使用 SQLite Online Backup API 產生一致性備份，保留最近 BACKUP_KEEP_COUNT 份。"""
        if not os.path.exists(self.db_path):
            return None
        backup_dir = os.path.join(os.path.dirname(self.db_path) or app_directory(), "backups")
        os.makedirs(backup_dir, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        target = os.path.join(backup_dir, f"audit_system_{stamp}.db")
        suffix = 1
        while os.path.exists(target):
            target = os.path.join(backup_dir, f"audit_system_{stamp}_{suffix}.db")
            suffix += 1

        src_conn = self.get_connection()
        dst_conn = sqlite3.connect(target)
        try:
            src_conn.backup(dst_conn)
        finally:
            dst_conn.close()
            src_conn.close()

        backups = sorted(
            (
                os.path.join(backup_dir, f)
                for f in os.listdir(backup_dir)
                if f.startswith("audit_system_") and f.endswith(".db")
            ),
            key=lambda p: os.path.getmtime(p),
        )
        for old in backups[:-BACKUP_KEEP_COUNT]:
            try:
                os.remove(old)
            except OSError:
                pass
        return target

    def backup_database_if_due(self) -> Optional[str]:
        """每日最多建立一次自動備份；手動備份仍使用 backup_database。"""
        backup_dir = os.path.join(os.path.dirname(self.db_path) or app_directory(), "backups")
        if os.path.isdir(backup_dir):
            latest = max(
                (
                    os.path.join(backup_dir, name)
                    for name in os.listdir(backup_dir)
                    if name.startswith("audit_system_") and name.endswith(".db")
                ),
                key=os.path.getmtime,
                default=None,
            )
            if latest and (datetime.datetime.now().timestamp() - os.path.getmtime(latest)) < AUTO_BACKUP_INTERVAL_SECONDS:
                return None
        return self.backup_database()

    def table_counts(self) -> dict:
        tables = ("risk_assessments", "annual_plans", "question_bank",
                  "audit_tasks", "audit_notices", "tracking_logs",
                  "project_schedules", "resource_links")
        with self.transaction() as conn:
            return {t: conn.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in tables}

    # ---------------- 風險計算（3x3 矩陣查表） ----------------
    @staticmethod
    def calculate_risk(impact: str, likelihood: str) -> tuple[int, str]:
        """回傳 (分數, 綜合等級)。分數僅供排序，等級以 RISK_MATRIX 查表為準。"""
        if impact not in LEVEL_SCORE or likelihood not in LEVEL_SCORE:
            raise ValueError(f"影響程度與發生機率必須為 '高'、'中'、'低'（收到：{impact}/{likelihood}）")
        score = LEVEL_SCORE[impact] * LEVEL_SCORE[likelihood]
        return score, RISK_MATRIX[(impact, likelihood)]

    def ensure_operator(self, name: str) -> None:
        if not name:
            return
        with self.transaction() as conn:
            conn.execute("INSERT OR IGNORE INTO operators (name) VALUES (?)", (name,))


if __name__ == "__main__":
    # 快速自我測試：python db_manager.py
    mgr = DatabaseManager()
    version = mgr.init_database()
    print(f"資料庫初始化完成（schema v{version}）：{mgr.db_path}")
    print("連線狀態：", "OK" if mgr.ping() else "失敗")
    print("各表筆數：", mgr.table_counts())
