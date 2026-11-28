# 企業內部稽核工作管理系統（InternalAuditTool）— 系統規劃與開發藍圖 v2

> **文件定位**：本專案的「單一事實來源」規格文件。原始 v1 是對話式規劃＋階段一程式碼；v2 整理成可執行、可驗收的工程規格，並修正 v1 的不一致與缺口。
> **實際程式碼**只存在於 `InternalAuditTool/` 目錄，本文件不重複貼完整程式碼，避免两份真相。

---

## 0. 現況盤點（v2 審查與實作結果）

| 項目 | 現況 | 結論 |
| --- | --- | --- |
| `db_manager.py` | 已補強：config.ini、13 張表、schema 版本與遷移、busy_timeout 30 秒、重試裝飾器、自動備份、種子資料 | ✅ 完成（階段一） |
| `services/` | 風險、計畫、題庫、底稿、報表五個服務層，含樂觀鎖與業務規則驗證 | ✅ 完成（階段二~四） |
| `ui/` | 儀表板、細部時程、NAS／URL 看板及既有稽核流程畫面 | ✅ 已整合 |
| 測試 | `tests/smoke_test.py`（24 項全部通過）、`tests/concurrency_test.py`（兩程式同時寫入＋樂觀鎖競態，皆通過） | ✅ 通过 |
| 環境 | Python 3.15；已安裝 `customtkinter 6.0.0`、`python-docx 1.2.0`、`openpyxl 3.1.5` | ⚠️ 同事電腦仍需依 requirements.txt 安裝（或改用打包 exe） |

### v1 規劃中已發現的 14 個缺口／風險（v2 已修正並實作）

| # | 問題 | 影響 | v2 对策（已實作） |
| --- | --- | --- | --- |
| 1 | 第一段說「啟用 WAL」，程式碼卻用 `TRUNCATE`；兩者矛盾 | 網路共用磁碟機上 WAL **跨主機不可用**（需要同主機共享內存），可能資料毀損 | 明定：共用路徑一律使用 rollback journal（`DELETE`/`TRUNCATE`），禁止 WAL。見 §3.1 |
| 2 | 文件內嵌完整程式碼，與 `.py` 檔重複 | 改代码後文檔过期、维护成本翻倍 | 文件只寫規格與關键片段，程式碼在 `InternalAuditTool/` |
| 3 | Schema 表格欄位名（`impact_score`）與實際 DDL（`impact_level`）不一致 | 後续開發串接错误 | §4 以單一 DDL 為準 |
| 4 | 只有 5 張表，缺使用者身份、追蹤紀錄、附件證據、報告、参考表、schema 版本 | 稽核工具的核心「可追溯性」不足 | §4 擴為 13 張表 |
| 5 | `audit_tasks` 沒有 `UNIQUE(plan_id, question_id)` | 同一 Topic 可能被重复选入同一案件 → 底稿重复、統計错乱 | 已加唯一约束 + UPSERT（測試【6】驗证） |
| 6 | 没有乐观鎖／版本欄 | 两人同时编辑同一笔查核结果，後者静默覆盖前者（稽核资料最危險的情境） | `version` 欄 + `UPDATE ... WHERE id=? AND version=?`；衝突時提示「他人已更新」（測試【4】【7】與并發測試【2】驗证） |
| 7 | 風險等級用算术阈值（总分 ≥6 高、≥3 中） | 「高×低=3」與「中×中=4」都判為中，算术容易误導 | 以**矩阵查表**定义等級（§5.2），分數只用于排序 |
| 8 | `config.ini` 採相对路径；打包成 `.exe` 後工作目錄不確定 | 同事的 exe 可能在本機建立「私有」DB，误以為已共用 | 启动时画面明確显示「目前實際 DB 路径 + 连线狀態」；設定页提供「測試连线」與「立即備份」 |
| 9 | 无備份／回滚機制 | 網路檔案损坏 = 全部稽核资料消失 | §10.3 每次启动自动備份到 `backups/`，保留 30 份（測試【10】驗证） |
| 10 | 无「谁改了什麼」的审計轨迹 | 不符合內部稽核的可追溯要求 | `operators` + `tracking_logs` 表（§4） |
| 11 | Excel 匯入/匯出未定义格式、错误處理 | 题庫匯入失败时资料脏掉 | §6.3 定义栏位、校驗、事务與回报（測試【5】驗证） |
| 12 | Word 通知單範本未定义（占位符、存放位置、版本） | 「一键产生」无法實现 | §6.4 定义範本占位符清單與 `template_version` 記錄（測試【8】驗证） |
| 13 | 日期格式/时区未標準化 | 排序、逾期計算错误 | 一律使用 ISO `YYYY-MM-DD` / `YYYY-MM`，寫入时由程式格式化 |
| 14 | 階段劃分没有驗收標準 | 无法判断「完成」 | §8 每階段都有驗收条件與測試 |

---

## 1. 需求、範圍與假設

### 1.1 已確認的決策（依预設值进行）
- **介面**：方案 A — `CustomTkinter` 桌面程式，可打包成單一 `.exe`。
- **储存**：SQLite 單一 `.db`，放在公司網路共用路徑（例：`Z:\Audit_System\audit_system.db`）。
- **使用者規模**：2~3 位稽核同仁同时使用 → 需防鎖死與衝突處理，不需服务器端資料庫。
- **風險评估逻辑**：3×3 矩阵（影響程度 × 發生機率，高/中/低），等級以查表為準。
- **受查單位／作业循环种子资料**：採購、資訊、庫存、財務、人資；循環：采购／资讯安全／庫存／财务／人资。
- **缺失分級**：重大／一般／轻微（可改名不改逻辑）。
- **逾期提醒**：v2 先做画面警示與 Excel「逾期追踪」工作表；電子郵件提醒列為 v3。

### 1.2 需求追溯表（需求 → 模块 → 资料表）

| 需求 | 功能模块 | 主要资料表 | 优先級 | 狀態 |
| --- | --- | --- | --- | --- |
| R1 風險评估與年度計畫 | M1 風險评估 / M2 年度計畫 | `risk_assessments`, `annual_plans` | P0 | ✅ |
| R2 稽核题庫（查核程式）標準化 | M3 题庫管理 | `question_bank`, `process_cycles` | P0 | ✅ |
| R3 从题庫挑选 Topic 建立底稿清單 | M4 选题與通知 | `audit_tasks` | P0 | ✅ |
| R4 自动产生 Word 稽核通知單 | M4 选题與通知 | `audit_notices`, `annual_plans` | P1 | ✅ |
| R5 查核结果维护（缺失/建议/改善期限） | M5 结果维护 | `audit_tasks`, `tracking_logs`, `attachments` | P0 | ✅ |
| R6 历史查询與追踪（含逾期提醒） | M6 历史與追踪 | 全部表 + 索引 | P1 | ✅ |
| R7 多人共用同一份资料、防鎖死 | 系統层 | §3 并發設計 | P0 | ✅（測試通过） |

### 1.3 目前不做（Out of scope，v2 階段內）
- 帳號／密码與权限分級（以「操作人姓名」代替；若需正式登錄，列為 v3）。
- 云端同步、Web 版、移动端。
- 與 ERP／GRC 系統串接。

### 1.4 關键假設（若與實際不符请告知）
- 共用磁碟機為 SMB／Windows 網路资料夹，同仁皆有**讀寫权限**。
- 稽核同仁电脑可執行打包後的 `.exe`；无需 Python 环境。
- 「受查單位」與「作业循环」數量有限（各 <50），可由系統內参考表维护。

---

## 2. 技术架构

### 2.1 架构总览

```text
┌────────────── PC A (稽核同仁) ──────────────┐      ┌──────── PC B/C ────────┐
│ InternalAuditTool.exe                       │      │ InternalAuditTool.exe   │
│  ├ UI 层 (ui/*.py, customtkinter frames)    │      │  ...                    │
│  ├ Service 层 (services/*.py 业务逻辑/校驗) │      │                         │
│  └ DB 层 (db_manager.py 连线/重试/迁移/備份)│      │                         │
└───────────────┬─────────────────────────────┘      └──────────┬──────────────┘
                │  config.ini（本機：DB 路径、操作人）           │
                ▼                                               ▼
        Z:\Audit_System\audit_system.db   ◀──── 共用 SQLite（rollback journal）
                ├── templates\notice_template.docx
                ├── notices\          (产生的通知單)
                ├── evidence\<plan_id>\...      (查核證據檔案)
                └── backups\audit_system_YYYYMMDD_HHMM.db
```

### 2.2 技术选型

| 层 | 选择 | 理由 |
| --- | --- | --- |
| 语言 | Python 3.10+（本機為 3.15） | 团队熟悉、可打包 exe |
| GUI | CustomTkinter | 现代感、无服务器、易打包；符合稽核人员桌面操作习惯 |
| DB | SQLite（標準庫 `sqlite3`） | 零架設、單一檔案，2~3 人規模足够 |
| Word 产出 | `python-docx` | 範本套版、可含表格／页眉 |
| Excel 汇出／匯入 | `openpyxl` | 题庫批次匯入、报表匯出 |
| 打包 | PyInstaller `--onefile` | 分發單一 exe |

### 2.3 套件安装（階段一前必執行）

```bash
python -m pip install -r requirements.txt
```

---

## 3. 共用資料庫的并發與可靠性設計（最關键的技术点）

### 3.1 连线层規则（硬性規定）

| 项目 | 設定 | 说明 |
| --- | --- | --- |
| Journal mode | `TRUNCATE`（rollback journal） | **禁止 WAL**：SQLite 官方明確「WAL does not work over a network filesystem」，因為 WAL 需要同主機共享內存的 wal-index。见 [sqlite.org/wal.html](https://www.sqlite.org/wal.html)、[sqlite.org/useovernet.html](https://sqlite.org/useovernet.html) |
| `busy_timeout` | 30,000 ms（`timeout=30.0` + PRAGMA） | A 同仁寫入时 B 同仁等待而非报错 |
| 重试策略 | 最多 3 次、退避 0.5／1.0／1.5 秒（`retry_on_locked`） | 處理網路 I/O 抖动；只针对 `locked`／`busy`，不掩盖其他错误 |
| 连线生命周期 | 每次操作「用完即關」（`transaction()` 上下文管理器） | 降低鎖持有时间；2~3 人規模开销可忽略 |
| 事务粒度 | 單一逻辑动作 = 一个事务（选题、寫结果、产生通知） | 避免半笔资料，失败自动 rollback |
| `synchronous` | 保持默認 `FULL` | 網路磁碟機 durability 优先于速度；若效能不足再评估 `NORMAL` |

**明確禁止事项**：程式執行中用 Excel／其他工具打开 `.db`；把 DB 放在有「即时同步」的網盘目錄（如 OneDrive 同步区）；同时运行两个不同版本的程式。

### 3.2 寫衝突處理（乐观鎖，v2 新增）
- `annual_plans.version`、`audit_tasks.version` 每次更新 +1。
- 更新语句：`UPDATE audit_tasks SET ..., version = version + 1, updated_by = ? WHERE id = ? AND version = ?`
- 若 `rowcount == 0` → 代表他人已修改，UI 提示「这笔资料已被 ○○ 同仁更新，请重新整理後再编辑」，并自动重新讀取。

### 3.3 并發測試程式（階段一驗收，已實作）
```bash
python tests/concurrency_test.py
```
實测结果：两程式各寫 20 笔 → 45 笔总數正確、**0 次鎖定错误**；两程式同时编辑同一笔 → 其中一个被乐观鎖阻止。

---

## 4. 资料模型（正式 DDL，已實作于 `db_manager.py`）

### 4.1 關係圖（文字版）

```text
operators ─┐
           ├─ risk_assessments ─┐
departments┘                    │
process_cycles ─────────────────┤
                                ▼
                            annual_plans ──┬── audit_tasks ── question_bank
                                │          │      ├── tracking_logs
                                │          │      └── attachments
                                ├── audit_notices
                                └── audit_reports
```

### 4.2 表清單（13 張）

| 表 | 用途 | 關键設計 |
| --- | --- | --- |
| `schema_meta` | Schema 版本記錄 | 啟動時寫入 `SCHEMA_VERSION = 3` |
| `system_config` | 共用系統設定（通知單範本路径等） | 存於 DB，所有同仁看到相同設定 |
| `operators` | 操作人（可追溯性） | `name` UNIQUE |
| `departments` / `process_cycles` | 受查單位／作业循环参考表 | 避免自由文字導致統計不一致；首次启动种子资料 |
| `risk_assessments` | 風險评估主檔（3×3） | CHECK 高/中/低；`UNIQUE(assess_year, department_id, process_cycle_id)` → 重复评估為 upsert |
| `annual_plans` | 年度稽核計畫 | status CHECK；`version` 乐观鎖；`updated_by` |
| `question_bank` | 稽核题庫（查核程式） | `topic_code` UNIQUE；含控制目標、抽样方法、常见缺失类型 |
| `audit_tasks` | 专案查核明细與结果（底稿） | `UNIQUE(plan_id, question_id)`；result_status／severity／close_status CHECK；`version` 乐观鎖 |
| `tracking_logs` | 改善追踪紀錄（谁、何时、做了什么） | FK → audit_tasks，CASCADE |
| `attachments` | 證據檔案路径（檔案本身在共用资料夹） | FK → audit_tasks |
| `audit_notices` | 稽核通知纪錄 + 範本版本 + 输出路径 | FK → annual_plans |
| `audit_reports` | 報告产出纪錄（通知單／查核報告／追踪報告） | report_type CHECK |

**索引**：風險年度＋等級、計畫年度＋狀態、底稿专案＋结果、改善期限＋追踪狀態、题庫循环＋启用、追踪紀錄。

### 4.3 Schema 演进策略（已實作）
- `schema_meta.version` 記錄当前版本。
- `_migrate_if_needed()`：以 `PRAGMA table_info(...)` 检查栏位，缺则以 `ALTER TABLE ... ADD COLUMN` 补齐。
- **禁止**只靠 `CREATE TABLE IF NOT EXISTS`（它不会更新既有表结构）。

---

## 5. 业务流程與狀態機

### 5.1 端到端流程

```text
風險评估(3x3) → 纳入年度計畫 → 排定月份／主查人
      │                              │
      └→ 高風險优先入选              ▼
                          从题庫挑选 Topic（建立底稿清單）
                                   │
                                   ▼
                          产生 Word 稽核通知單 → 受查單位準備资料
                                   │
                                   ▼
                          實地查核 → 逐 Topic 填寫结果／缺失／建议
                                   │
                                   ▼
                          受查單位回应 + 改善期限 → 追踪紀錄 → 结案
                                   │
                                   ▼
                          历史查询 / 逾期提醒 / Excel 报表 / 稽核報告
```

### 5.2 風險等級判定（以矩阵查表為準，分數仅用于排序）

| 影響程度 ＼ 發生機率 | 高(3) | 中(2) | 低(1) |
| --- | --- | --- | --- |
| **高(3)** | 9 → **高** | 6 → **高** | 3 → **中** |
| **中(2)** | 6 → **高** | 4 → **中** | 2 → **低** |
| **低(1)** | 3 → **中** | 2 → **低** | 1 → **低** |

> 若日後要纳入「距上次稽核月數」「系統变动程度」等加权因子，只需将 `RISK_MATRIX` 替换為可配置权重公式（栏位 `last_audit_month` 已预留）。

### 5.3 狀態定义與流转規则（已實作于 `task_service.py`）
- **計畫狀態**：未开始 → 进行中 → 已结案；任何狀態可转「取消」。
- **查核结果**：待查核 → 无异常／發现缺失／建议事项。
  - 「无异常」→ `close_status = 不适用`（自动）
  - 「發现缺失」或「建议事项」→ **必须**填寫 `due_date`，否则程式阻止储存；并自动設為「追踪中」
- **结案条件**：改善完成日已確認 → `close_status = 已结案`、寫入 `closed_date`。
- **逾期提醒**：`due_date < today AND close_status = '追踪中'` → M6 报表红色標示＋計數；M5 画面显示全系統逾期笔數。

---

## 6. 功能模块規格（画面／栏位／校驗／产出）

### 6.1 M0 系統設定（`ui/settings_frame.py`）
- DB 路径输入 + 「选择资料夹」+ 储存并測試连线；**连线狀態灯号**與目前實際路径。
- 操作人姓名（寫入所有 `created_by`／`updated_by`／`logged_by`）。
- 通知單 Word 範本路径（存於 `system_config`）。
- 「立即備份資料庫」按钮。

### 6.2 M1 風險评估 / M2 年度計畫（`ui/risk_frame.py`, `ui/plan_frame.py`)
- 風險评估：年度、受查單位、作业循环、影響／機率（高／中／低）、上次稽核月份、備注；自动計算分數與等級。
- 「选这笔 → 纳入年度計畫」一键建立案件，標题格式為「○○循环稽核（受查單位）」。
- 計畫页：依年度／狀態筛选，可编辑月份、主查人、狀態（乐观鎖保护），可删除。

### 6.3 M3 题庫管理（`ui/bank_frame.py`)
- CRUD + 启用／停用；依作业循环與關键字筛选。
- **Excel 批次匯入**固定栏位：`topic_code, process_cycle, topic_name, control_objective, audit_procedure, sample_method, common_finding_type, is_active`
  - 單一事务完成整批；重复 `topic_code` → 更新而非新增；无效列回传清單但不中断整批。
- 「汇出题庫 Excel」：含表头、栏宽，便于同仁离线维护。

### 6.4 M4 选题與通知單产生器（`ui/notice_frame.py`)
- 左：题庫（可多选）→「选入此案件」（UPSERT，不重复）。
- 右：底稿清單 → 可移除。
- 通知單表單：受查人员、受查單位窗口、查核期间、需提前準備资料、联絡人。
- 範本占位符（python-docx 替换）：`{{company}} {{plan_title}} {{department}} {{audit_period}} {{lead_auditor}} {{topic_list}} {{prep_docs}} {{notice_date}} {{contact}}`
- 输出檔案：`稽核通知_{plan_year}_{audit_title}_{YYYYMMDD}.docx`，存於共用资料夹 `notices/`，路径寫入 `audit_notices.export_file_path`。

### 6.5 M5 结果维护（`ui/result_frame.py`)
- 逐 Topic 填寫：结果狀態、缺失等級、缺失描述、建议、受查單位回应、改善期限、追踪狀態。
- 每次修改寫 `tracking_logs`；衝突时提示重新整理并自动刷新表格。
- 「查看追踪纪錄」按钮显示该底稿的完整历史。

### 6.6 M6 历史查询與报表（`ui/history_frame.py`)
- 复合筛选：年度、受查單位、作业循环、缺失等級、结果狀態、關键字。
- 汇出 Excel：「查核结果」工作表（逾期列红色標示）＋「逾期追踪」工作表。

---

## 7. 程式码架构（目前實作）

```text
InternalAuditTool/
├── config.ini                 # 本機：DB 路径 + 操作人（首次启动自动产生）
├── main.py                    # 入口 + 導航框架 + 连线狀態显示
├── db_manager.py              # 连线、重试、建表、迁移、備份、風險計算
├── requirements.txt
├── services/                  # 业务逻辑，不含 UI
│   ├── errors.py              # ValidationError / ConflictError
│   ├── risk_service.py        # 風險评估 + 参考资料
│   ├── plan_service.py        # 年度計畫（含乐观鎖）
│   ├── question_service.py    # 题庫 CRUD + Excel 汇入／汇出
│   ├── task_service.py        # 选题、结果维护、逾期與追踪
│   └── report_service.py      # Word 通知單、Excel 报表
├── ui/                        # 每个模块一个画面
│   ├── widgets.py             # 表格／讯息盒共用工具
│   ├── settings_frame.py
│   ├── risk_frame.py
│   ├── plan_frame.py
│   ├── bank_frame.py
│   ├── notice_frame.py
│   ├── result_frame.py
│   └── history_frame.py
├── templates/notice_template.docx     # 首次執行自动产生標準範本
└── tests/
    ├── smoke_test.py          # 端到端 24 项驗证（不需 GUI）
    └── concurrency_test.py    # 两程式并發寫＋乐观鎖竞態測試
```

**分层原则**：UI 只调用 service；service 只调用 db_manager。日後若换成 Postgres 或 Web 介面，只需替换 DB 层。

---

## 8. 里程碑與驗收標準（目前进度）

| 階段 | 交付项目 | 驗收標準 | 狀態 |
| --- | --- | --- | --- |
| **階段一：地基** | config.ini、13 张表、迁移機制、连线狀態 UI、自动備份 | 首次启动自动产生 config.ini 與资料表；指向網路路径成功并显示狀態；两进程同时寫入不报错；`schema_meta.version` 正確 | ✅ |
| **階段二：基础资料** | M1／M2／M3 完整 CRUD + Excel 题庫匯入 | 風險等級依矩阵自动計算可驗证；重复评估被阻止；匯入错误列回传清單且不脏化资料 | ✅ |
| **階段三：核心作业** | M4 选题 + Word 通知單 + M5 结果维护 | 同一案件同一 Topic 不重复；通知單占位符全部填入并可开启；「發现缺失」未填期限被阻止；两人同时编辑出现衝突提示 | ✅ |
| **階段四：报表與分發** | M6 复合查询 + Excel 汇出 + PyInstaller 打包 | 逾期清單正確計數；汇出檔案可开启且含筛选；exe 在同事电脑（无 Python）可运行并指向同一共用 DB | ⏳ 报表完成，打包需實際分發測試 |

---

## 9. 測試計畫（已實作部分）

| 层級 | 內容 | 執行方式 |
| --- | --- | --- |
| 單元／整合 | `tests/smoke_test.py`：風險矩阵九种组合、upsert、乐观鎖、Excel 汇入／汇出、通知單产生、逾期追踪、備份 | `python tests/smoke_test.py`（24 项通过） |
| **并發** | `tests/concurrency_test.py`：两程式同时寫入 + 同一笔竞態更新 | `python tests/concurrency_test.py`（通过，0 次鎖定错误） |
| 灾难 | 共用路径不可达／檔案被鎖定的错误讯息與降級行為 | 待 UAT 时實地測試 |
| UAT | 稽核同仁實際操作：新增评估 → 产生通知單 → 填寫结果 → 汇出报表 | 需贵司真實共用资料夹 |

---

## 10. 部署、備份與升級

### 10.1 共用资料夹结构（建议由 IT 建立并给权限）
```text
Z:\Audit_System\
├── audit_system.db
├── templates\notice_template.docx
├── notices\          (产生的通知單)
├── evidence\         (查核證據，依 plan_id 子资料夹)
└── backups\          (自动備份，保留 30 份)
```

### 10.2 打包與分發
```bash
pyinstaller --onefile main.py --name InternalAuditTool
```
- 分發时附带：`templates/notice_template.docx`、`requirements.txt`（若只给 exe 则只需前者）。
- `config.ini` 與 exe 同目錄；每台 PC 各自一份，但都指向同一共用 DB。
- 每次启动画面显示「版本号 + DB 路径 + 连线狀態」，避免同事误用本機 DB。

### 10.3 備份策略
- 程式启动时：若 DB 存在 → 复制到 `backups\audit_system_YYYYMMDD_HHMM.db`；超过 30 份则删除最旧。
- 建议 IT 端另有每日磁碟機快照（双保險）。

---

## 11. 風險與缓解措施

| 風險 | 可能性 | 影響 | 缓解 |
| --- | --- | --- | --- |
| 網路檔案系統鎖死语义不一致導致寫入失败或资料毀損 | 中 | 高 | rollback journal + busy_timeout + 重试 + 自动備份；若超过 5 人同时使用则评估 PostgreSQL |
| 同事的 exe 指向本機路径，产生「平行 DB」 | 高（常见） | 高 | 启动时强制显示實際路径與连线狀態；設定页提供測試连线；IT 統一分發 config |
| 两人同时编辑同一笔资料互相覆盖 | 中 | 高 | 乐观鎖 `version` + 衝突提示 + 追踪紀錄可回溯 |
| Word／Excel 範本版本不一致 | 中 | 中 | 範本存於共用资料夹，路径来自 `system_config`；記錄 `template_version` |
| 檔案被防毒／同步软件鎖定 | 中 | 中 | DB 放非即时同步目錄；错误讯息提示「请關闭其他开启该檔案的程式」 |

---

## 12. 待確認问题（已依预設值實作，後续可微调）

| # | 问题 | 目前實作的预設值 |
| --- | --- | --- |
| Q1 | 風險评估是否加入「距上次稽核月數」「系統变动程度」等加权因子？ | 维持 3×3 矩阵；`last_audit_month` 栏位已预留，日後可改為权重公式 |
| Q2 | 受查單位與作业循环的正式名称清單 | 种子资料：採購／資訊／庫存／財務／人資；循環：PUR／IT／INV／FIN／HR（可自行新增） |
| Q3 | 是否有公司既有 Word 通知單範本？ | 若无，程式自动产生標準範本；若有，設定页指定路径即可套用 |
| Q4 | 缺失等級是否為「重大／一般／轻微」？ | 是（可改名不改逻辑） |
| Q5 | 逾期改善是否需電子郵件提醒？ | v2 先做画面警示與 Excel 逾期工作表；電子郵件列為 v3 |

---

## 13. 快速开始（给使用者的最小步骤）

```bash
# 1) 安装套件（開發機）
python -m pip install -r requirements.txt

# 2) 執行程式
cd InternalAuditTool
python main.py

# 3) 首次启动後：进入「⚙ 共用資料庫設定」
#    - 选择公司共用资料夹 → 储存設定并測試连线
#    - 输入操作人姓名（所有稽核記錄都会追溯到此名称）

# 4) 自我測試（不需 GUI，可驗证資料庫與业务規则）
python tests/smoke_test.py
python tests/concurrency_test.py
```

---

## 14. 部署與 UAT 驗收清單

1. **環境一致性**：使用 `python -m pip install -r requirements.txt` 安裝套件；目前 requirements 已限制 major version，避免開發機與 exe 建置機使用不相容的新版套件。
2. **本機驗證**：執行 `python -m compileall -q .`、`python tests/smoke_test.py` 與 `python tests/concurrency_test.py`。若 Windows 主控台無法輸出 Unicode，先設定 `PYTHONIOENCODING=utf-8`，這不代表資料庫測試失敗。
3. **真實共用路徑 UAT**：把 DB 指向公司網路資料夾，在兩台電腦同時新增與修改資料，確認無 lock 錯誤、樂觀鎖衝突提示及重新整理後資料一致。
4. **故障復原 UAT**：以無權限或不存在的 DB 路徑啟動，確認程式只開放「共用資料庫設定」；修正路徑並儲存後，其他頁面才解除鎖定。
5. **備份 UAT**：確認程式每天最多建立一次自動備份；設定頁的「立即備份」仍可隨時建立備份，並確認 `backups/` 只保留最近 30 份。
6. **錯誤診斷**：發生啟動或頁面錯誤時檢查 `logs/internal_audit.log`；log 會輪替保留 5 份，每份上限 2 MB。
7. **範本正式化**：將貴司既有「稽核通知單」Word 檔案放入 `templates/`，設定頁指定路徑即可套用（占位符需符合 §6.4）。

---

### 变更記錄
- **v2（2026-11-22）**：审查 v1；修正 WAL／TRUNCATE 矛盾；资料表由 5 张擴為 13 张并加入索引／CHECK／唯一约束；新增乐观鎖、审計轨迹、附件與報告表、備份策略、驗收標準、測試計畫、打包與風險表；移除內嵌完整程式码，改以 `InternalAuditTool/` 檔案為準；**階段一~三已實作并通过 24 项整合測試與并發測試**。
- **v1**：对话式規劃＋階段一（config.ini + db_manager.py + main.py）實作说明。
