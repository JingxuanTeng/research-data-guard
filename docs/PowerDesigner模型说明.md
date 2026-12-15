# 研数盾（research-data-guard）PowerDesigner 模型说明（CDM / PDM）

> **版本**：v1.0（95 分冲刺 / 增量同步）
> **统计时间**：2026-12-15 15:09（本机 MySQL `8.0.45` Community Server、库 `research_data_guard`、排序规则 `utf8mb4_0900_ai_ci`）
> **统计口径**：本文所有对象计数（表/视图/函数/过程/触发器/事件/索引/外键）均由 `information_schema` 实查得出，与 `docs/数据字典.md` 同源同时间；实体清单与字段明细以 `docs/数据字典.md` 为准，本文只做**概念—物理**两个层次的建模表达。
> **与既有文档的关系**：`docs/ER模型与3NF设计说明.md` + `docs/ER图_研数盾16表.svg/.png` 是**冲刺前基线**（16 张业务表 + 1 张冷表）。本次冲刺新增 3 张表（`quality_check_run` / `experiment_version` / `experiment_config`）、5 个列、3 个视图，**模型由 17 表扩展为 20 表**；既有基线文档与 ER 图保留不动，增量以本文为准。
> **工具**：SAP PowerDesigner 16.7（Model type：`Conceptual Data Model` 与 `Physical Data Model`，DBMS 目标 `MySQL 8.0`）。

---

## 1. 建模方案与三层结构

```
概念数据模型 CDM（Conceptual Data Model，与 DBMS 无关）
        │  实体 / 属性 / 关系（1:N、M:N、1:1）/ 域
        │
        ▼  Tools ▸ Generate Physical Data Model（CDM → PDM）
物理数据模型 PDM（Physical Data Model，DBMS = MySQL 8.0）
        │  表 / 列 / 主键 / 外键 / 唯一键 / 索引 / 视图
        │
        ▼  Database ▸ Generate Database（或按 01~13 脚本顺序执行）
物理库 research_data_guard（MySQL 8.0.45 / InnoDB / utf8mb4_0900_ai_ci）
```

三段式对应关系（答辩口径）：

| 层次 | 回答的问题 | 本项目的产物 | 落盘位置 |
|------|-----------|--------------|----------|
| CDM（概念） | 业务里有哪些「事物」、它们之间是什么关系 | 20 个实体、34 条关系（含 2 组 M:N 展开）、13 个域 | 本文 §2（Mermaid ER 图可渲染为答辩图） |
| PDM（物理） | 用哪张表、哪些列、哪些键与索引来承载 | 20 表 / 141 列（+ 13 视图 148 列）/ 61 索引 / 33 外键 / 9 唯一键 / 6 CHECK | `backend/sql/01_schema.sql`~`13_sprint_enhance.sql`，`docs/数据字典.md` |
| 数据库（存储） | 真正跑起来的对象（含程序对象） | 20 表（含 1 张按年分区表）+ 13 视图 + 3 函数 + 8 过程 + 23 触发器 + 1 事件 | 本机 `research_data_guard`（实查） |

> **为什么程序对象不进 PDM 主图**：PowerDesigner 的 PDM 原生只建模「表/列/键/索引/视图」，存储过程、函数、触发器、事件在 PDM 里没有一等公民对象，通常以 **View 的补充说明 + Extended Model Definition（EMM）附件** 或「独立 Word/备注文档」记录。本项目把程序对象的口径统一收敛到本文 §4.4 与 `docs/数据字典.md` §5，避免「模型图与库不一致」这一常见扣分点。

---

## 2. 概念数据模型（CDM）

### 2.1 实体分组（20 个实体，6 组）

| 组 | 实体（CDM 名 / 物理表名） | 数量 | 组内聚合根 |
|----|--------------------------|------|-----------|
| A. 主体与权限 | `SYS_USER` → `sys_user`、`PROJECT` → `project`、`PROJECT_MEMBER` → `project_member`、`AUDIT_LOG` → `audit_log`、`AUDIT_ARCHIVE` → `audit_log_archive` | 5 | `SYS_USER` / `PROJECT` |
| B. 数据集元数据 | `DATASET` → `dataset`、`DATASET_SCHEMA` → `dataset_schema`、`QUALITY_RULE` → `quality_rule` | 3 | `DATASET` |
| C. 导入与版本快照 | `IMPORT_BATCH` → `import_batch`、`IMPORT_FILE` → `import_file`、`DATASET_VERSION` → `dataset_version`、`SAMPLE_RECORD` → `sample_record` | 4 | `DATASET_VERSION`（不可变快照） |
| D. 质检与修复溯源 | `QUALITY_ISSUE` → `quality_issue`、`REPAIR_RECORD` → `repair_record`、`SAMPLE_CHANGE_HIST` → `sample_record_hist` | 3 | `QUALITY_ISSUE` |
| E. 实验与指标 | `EXPERIMENT` → `experiment`、`EXPERIMENT_METRIC` → `experiment_metric` | 2 | `EXPERIMENT` |
| F. **冲刺新增** | `QUALITY_CHECK_RUN` → `quality_check_run`、`EXPERIMENT_VERSION` → `experiment_version`、`EXPERIMENT_CONFIG` → `experiment_config` | 3 | `EXPERIMENT` / `DATASET_VERSION`（M:N 关联） |

### 2.2 CDM 实体—关系图（Mermaid `erDiagram`，含基数）

> 读图口径：`||--o{` 表示「一 对 零到多」（父表必须有 1 条，子表可有 0..n 条）；`||--o|` 表示「一 对 零或一」（1:1 可选）；`}o--o{` 表示 M:N（物理层已拆关联表）。

```mermaid
erDiagram
    SYS_USER ||--o{ PROJECT : "owner_id 负责"
    SYS_USER ||--o{ PROJECT_MEMBER : "以成员身份参与"
    PROJECT ||--o{ PROJECT_MEMBER : "包含成员"
    SYS_USER ||--o{ AUDIT_LOG : "operator_id 操作"
    SYS_USER ||--o{ IMPORT_BATCH : "operator_id 上传"
    SYS_USER ||--o{ DATASET_VERSION : "created_by 创建"
    SYS_USER ||--o{ REPAIR_RECORD : "operator_id 修复"
    SYS_USER ||--o{ EXPERIMENT : "created_by 创建"

    PROJECT ||--o{ DATASET : "拥有"
    DATASET ||--o{ DATASET_SCHEMA : "定义字段与标签字典"
    DATASET ||--o{ QUALITY_RULE : "配置规则"
    DATASET ||--o{ IMPORT_BATCH : "接收导入"
    IMPORT_BATCH ||--o{ IMPORT_FILE : "包含文件"
    DATASET ||--o{ DATASET_VERSION : "演进出版本"
    DATASET_VERSION ||--o{ DATASET_VERSION : "parent_version_id 派生"
    DATASET_VERSION ||--o{ SAMPLE_RECORD : "快照样本"
    DATASET_VERSION ||--o{ QUALITY_ISSUE : "检出异常"
    DATASET_VERSION ||--o{ QUALITY_ISSUE : "repaired_in_version_id 修复进"
    QUALITY_RULE ||--o{ QUALITY_ISSUE : "命中"
    QUALITY_ISSUE ||--o| REPAIR_RECORD : "被修复(uk_repair_issue)"
    DATASET_VERSION ||--o{ REPAIR_RECORD : "from_version_id 源版本"
    DATASET_VERSION ||--o{ REPAIR_RECORD : "to_version_id 新版本"
    SAMPLE_RECORD ||--o{ SAMPLE_CHANGE_HIST : "字段级前后像"
    DATASET_VERSION ||--o{ SAMPLE_CHANGE_HIST : "发生于"
    REPAIR_RECORD ||--o{ SAMPLE_CHANGE_HIST : "归属修复"

    PROJECT ||--o{ EXPERIMENT : "包含实验"
    DATASET_VERSION ||--o{ EXPERIMENT : "version_id 主版本(兼容列)"
    EXPERIMENT ||--o{ EXPERIMENT_METRIC : "记录指标(行式)"
    EXPERIMENT ||--o{ EXPERIMENT_VERSION : "绑定多个版本"
    DATASET_VERSION ||--o{ EXPERIMENT_VERSION : "被多个实验使用"
    EXPERIMENT ||--o| EXPERIMENT_CONFIG : "复现信息(1:1 可选)"
    DATASET_VERSION ||--o{ QUALITY_CHECK_RUN : "每次质检落一条"
    DATASET ||--o{ QUALITY_CHECK_RUN : "归属数据集"

    SYS_USER {
        bigint user_id PK "用户ID"
        varchar username UK "登录名"
        varchar display_name "显示名(脱敏视图用)"
        enum role "admin/member"
        datetime created_at "创建时间"
    }
    PROJECT {
        bigint project_id PK "项目ID"
        varchar name "项目名(联合唯一)"
        bigint owner_id FK "负责人"
        datetime created_at "创建时间"
    }
    PROJECT_MEMBER {
        bigint project_id PK, FK "项目ID"
        bigint user_id PK, FK "用户ID"
        enum role "owner/editor/reviewer/viewer"
        datetime joined_at "加入时间"
    }
    AUDIT_LOG {
        bigint audit_id PK "审计ID"
        bigint operator_id FK "操作人"
        varchar entity_type "实体类型"
        bigint entity_id "实体主键"
        varchar action "动作"
        datetime created_at "发生时间"
    }
    AUDIT_ARCHIVE {
        bigint audit_id PK "审计ID(非自增)"
        datetime created_at PK "原始发生时间(分区键)"
        datetime archived_at "归档时间"
    }
    DATASET {
        bigint dataset_id PK "数据集ID"
        bigint project_id FK "所属项目"
        varchar name "数据集名(联合唯一)"
    }
    DATASET_SCHEMA {
        bigint schema_id PK "字典ID"
        bigint dataset_id FK "所属数据集"
        varchar field_name "列名"
        enum field_type "string/number/json/label"
        tinyint required "是否必填"
        varchar allowed_values "合法值(逗号分隔)"
    }
    QUALITY_RULE {
        bigint rule_id PK "规则ID"
        bigint dataset_id FK "所属数据集"
        varchar rule_type "8类枚举"
        varchar field_name "作用列"
        varchar params "JSON 参数"
        tinyint enabled "启用开关"
        varchar threshold "阈值"
    }
    IMPORT_BATCH {
        bigint batch_id PK "批次ID"
        bigint dataset_id FK "所属数据集"
        enum status "pending/parsing/checked/failed/imported"
        int record_count "落库记录数"
        int issue_count "预检异常数"
    }
    IMPORT_FILE {
        bigint file_id PK "文件ID"
        bigint batch_id FK "所属批次"
        varchar checksum UK "SHA-256 幂等键"
        longtext rows_json "解析行数组"
    }
    DATASET_VERSION {
        bigint version_id PK "版本ID"
        bigint dataset_id FK "所属数据集"
        varchar version_no "V主.次"
        bigint parent_version_id FK "父版本(自引用)"
        enum status "draft/released/archived"
        int sample_count "样本数(受控冗余)"
        int issue_open_count "open异常数(受控冗余)"
        decimal quality_score "最近质检分(受控冗余)"
    }
    SAMPLE_RECORD {
        bigint sample_id PK "样本ID"
        bigint version_id FK "所属版本"
        varchar sample_no "样本编号(版本内唯一)"
        varchar label "标签"
        decimal numeric_value "通用数值"
        json bbox_json "标注框JSON"
    }
    QUALITY_ISSUE {
        bigint issue_id PK "异常ID"
        bigint version_id FK "所在版本"
        bigint rule_id FK "命中规则"
        varchar sample_no "样本编号"
        enum severity "high/medium/low"
        enum status "open/repaired/waived"
        bigint repaired_in_version_id FK "修复进版本"
    }
    REPAIR_RECORD {
        bigint repair_id PK "修复ID"
        bigint from_version_id FK "源版本"
        bigint to_version_id FK "新版本"
        bigint issue_id FK, UK "被修复异常"
        bigint operator_id FK "操作人"
    }
    SAMPLE_CHANGE_HIST {
        bigint hist_id PK "历史ID"
        bigint sample_id FK "样本"
        bigint version_id FK "版本"
        bigint repair_id FK "修复记录"
        varchar field_name "字段"
        text old_value "变更前"
        text new_value "变更后"
    }
    EXPERIMENT {
        bigint experiment_id PK "实验ID"
        bigint project_id FK "所属项目"
        bigint version_id FK "主版本(兼容列)"
        varchar name "实验名"
        enum status "running/completed/failed"
    }
    EXPERIMENT_METRIC {
        bigint experiment_id PK, FK "实验ID"
        varchar metric_name PK "指标名"
        enum split PK "train/val/test"
        decimal metric_value "指标值"
    }
    QUALITY_CHECK_RUN {
        bigint run_id PK "运行ID"
        bigint version_id FK "版本"
        bigint dataset_id FK "数据集"
        decimal score "得分0-100"
        int sample_total "样本总数"
        int distinct_issue_samples "去重异常样本数"
        json rule_breakdown "八类规则命中明细"
        varchar triggered_by "manual/auto"
        datetime run_at "运行时间"
    }
    EXPERIMENT_VERSION {
        bigint experiment_id PK, FK "实验ID"
        bigint version_id PK, FK "版本ID"
        enum purpose "train/val/test/baseline"
    }
    EXPERIMENT_CONFIG {
        bigint experiment_id PK, FK "实验ID(1:1)"
        json hyperparams "超参"
        int random_seed "随机种子"
        varchar environment "运行环境"
        varchar code_version "代码版本"
    }
```

### 2.3 实体清单（实体 / 标识符 / 主要属性 / 受控冗余属性）

| 组 | 实体（CDM） | 中文名 | 标识符（→ 物理主键） | 主要属性（→ 物理列） | 受控冗余 / 派生属性 |
|----|-------------|--------|----------------------|----------------------|---------------------|
| A | `SYS_USER` | 系统用户 | `user_id` | `username`, `password`, `display_name`, `role`, `created_at` | — |
| A | `PROJECT` | 科研项目 | `project_id` | `name`, `description`, `owner_id`, `created_at` | — |
| A | `PROJECT_MEMBER` | 项目成员 | `(project_id, user_id)` | `role`, `joined_at` | — |
| A | `AUDIT_LOG` | 操作审计（热） | `audit_id` | `operator_id`, `entity_type`, `entity_id`, `action`, `detail`, `created_at` | — |
| A | `AUDIT_ARCHIVE` | 操作审计（冷） | `(audit_id, created_at)` | `operator_id`, `entity_type`, `entity_id`, `action`, `detail`, `archived_at` | —（`created_at` 兼分区键） |
| B | `DATASET` | 数据集 | `dataset_id` | `project_id`, `name`, `description`, `created_at` | — |
| B | `DATASET_SCHEMA` | 字段与标签字典 | `schema_id` | `dataset_id`, `field_name`, `field_type`, `required`, `allowed_values` | — |
| B | `QUALITY_RULE` | 质检规则 | `rule_id` | `dataset_id`, `rule_name`, `rule_type`, `field_name`, `params`, `severity`, **`enabled`**, **`threshold`** | — |
| C | `IMPORT_BATCH` | 导入批次 | `batch_id` | `dataset_id`, `operator_id`, `status`, `file_count`, `record_count`, **`issue_count`**, `error_msg` | `file_count` / `record_count` / `issue_count` 为可重算的计数快照 |
| C | `IMPORT_FILE` | 原始导入文件 | `file_id` | `batch_id`, `filename`, `checksum`, `row_count`, `is_valid`, `content`, `rows_json` | — |
| C | `DATASET_VERSION` | 数据版本（不可变快照） | `version_id` | `dataset_id`, `version_no`, `parent_version_id`, `status`, `published_at`, `created_by`, `created_at` | `sample_count`、`issue_open_count`、**`quality_score`**（均由触发器回写） |
| C | `SAMPLE_RECORD` | 样本记录 | `sample_id` | `version_id`, `sample_no`, `image_path`, `label`, **`numeric_value`**, `bbox_json`, `is_valid` | — |
| D | `QUALITY_ISSUE` | 质量异常 | `issue_id` | `version_id`, `rule_id`, `sample_no`, `severity`, `status`, `detail`, `repaired_in_version_id`, `detected_at` | — |
| D | `REPAIR_RECORD` | 修复记录 | `repair_id` | `from_version_id`, `to_version_id`, `issue_id`, `operator_id`, `repair_detail`, `created_at` | — |
| D | `SAMPLE_CHANGE_HIST` | 样本变更前后像 | `hist_id` | `sample_id`, `version_id`, `repair_id`, `field_name`, `old_value`, `new_value`, `changed_at` | — |
| E | `EXPERIMENT` | 实验 | `experiment_id` | `project_id`, `version_id`, `name`, `description`, `status`, `created_by`, `created_at` | — |
| E | `EXPERIMENT_METRIC` | 实验指标 | `(experiment_id, metric_name, split)` | `metric_value` | — |
| F | `QUALITY_CHECK_RUN` | 质检运行记录（新增） | `run_id` | `version_id`, `dataset_id`, `score`, `sample_total`, `distinct_issue_samples`, `issue_count`, `rule_breakdown`, `triggered_by`, `run_at` | `sample_total` / `distinct_issue_samples` / `issue_count` 为**运行时刻的度量快照**（保留历史原值，不随数据变化） |
| F | `EXPERIMENT_VERSION` | 实验↔版本关联（新增） | `(experiment_id, version_id)` | `purpose` | — |
| F | `EXPERIMENT_CONFIG` | 实验复现信息（新增，1:1） | `experiment_id` | `hyperparams`, `random_seed`, `environment`, `code_version`, `created_at` | — |

### 2.4 关系清单（CDM 维度，含基数与物理落地方式）

| # | 关系（CDM） | 基数 | 参与可选性 | 物理落地 | 外键 / 约束 |
|---|------------|------|-----------|----------|-------------|
| 1 | `SYS_USER` — `PROJECT`（负责） | 1 : N | 子表必选 | 外键 | `fk_proj_owner` |
| 2 | `PROJECT` — `PROJECT_MEMBER` | 1 : N | 子表必选 | 复合主键表 | `fk_pm_project`（CASCADE） |
| 3 | `SYS_USER` — `PROJECT_MEMBER` | 1 : N | 子表必选 | 复合主键表 | `fk_pm_user`（CASCADE） |
| 4 | `SYS_USER` — `AUDIT_LOG` | 1 : N | 子表必选 | 外键 | `fk_audit_operator` |
| 5 | `PROJECT` — `DATASET` | 1 : N | 子表必选 | 外键 | `fk_ds_project`（CASCADE） |
| 6 | `DATASET` — `DATASET_SCHEMA` | 1 : N | 子表必选 | 外键 | `fk_schema_ds`（CASCADE） |
| 7 | `DATASET` — `QUALITY_RULE` | 1 : N | 子表必选 | 外键 | `fk_rule_ds`（CASCADE） |
| 8 | `DATASET` — `IMPORT_BATCH` | 1 : N | 子表必选 | 外键 | `fk_batch_ds` |
| 9 | `SYS_USER` — `IMPORT_BATCH`（操作人） | 1 : N | 子表必选 | 外键 | `fk_batch_user` |
| 10 | `IMPORT_BATCH` — `IMPORT_FILE` | 1 : N | 子表必选 | 外键 | `fk_file_batch`（CASCADE） |
| 11 | `DATASET` — `DATASET_VERSION` | 1 : N | 子表必选 | 外键 | `fk_ver_dataset` |
| 12 | `DATASET_VERSION` — `DATASET_VERSION`（派生） | 1 : N（自引用） | **子表可选** | 自引用外键 | `fk_ver_parent`（根版本 `NULL`） |
| 13 | `SYS_USER` — `DATASET_VERSION`（创建人） | 1 : N | 子表必选 | 外键 | `fk_ver_creator` |
| 14 | `DATASET_VERSION` — `SAMPLE_RECORD` | 1 : N | 子表必选 | 外键 | `fk_sample_ver`（CASCADE） |
| 15 | `DATASET_VERSION` — `QUALITY_ISSUE`（所在） | 1 : N | 子表必选 | 外键 | `fk_issue_ver`（CASCADE） |
| 16 | `QUALITY_RULE` — `QUALITY_ISSUE`（命中） | 1 : N | 子表必选 | 外键 | `fk_issue_rule` |
| 17 | `DATASET_VERSION` — `QUALITY_ISSUE`（修复进） | 1 : N | **子表可选** | 外键 | `fk_issue_fix` + `ck_issue_fix` |
| 18 | `QUALITY_ISSUE` — `REPAIR_RECORD` | **1 : 0..1** | 子表可选 | 外键 + 唯一键 | `fk_repair_issue` + `uk_repair_issue` |
| 19 | `DATASET_VERSION` — `REPAIR_RECORD`（源版本） | 1 : N | 子表必选 | 外键 | `fk_repair_from` |
| 20 | `DATASET_VERSION` — `REPAIR_RECORD`（新版本） | 1 : N | 子表必选 | 外键 | `fk_repair_to` |
| 21 | `SYS_USER` — `REPAIR_RECORD`（操作人） | 1 : N | 子表必选 | 外键 | `fk_repair_user` |
| 22 | `SAMPLE_RECORD` — `SAMPLE_CHANGE_HIST` | 1 : N | 子表必选 | 外键 | `fk_hist_sample` |
| 23 | `DATASET_VERSION` — `SAMPLE_CHANGE_HIST` | 1 : N | 子表必选 | 外键 | `fk_hist_version` |
| 24 | `REPAIR_RECORD` — `SAMPLE_CHANGE_HIST` | 1 : N | **子表可选** | 外键 | `fk_hist_repair` |
| 25 | `PROJECT` — `EXPERIMENT` | 1 : N | 子表必选 | 外键 | `fk_exp_project` |
| 26 | `SYS_USER` — `EXPERIMENT`（创建人） | 1 : N | 子表必选 | 外键 | `fk_exp_creator` |
| 27 | `DATASET_VERSION` — `EXPERIMENT`（主版本） | 1 : N | 子表必选 | 外键 | `fk_exp_version`（**兼容列**） |
| 28 | `EXPERIMENT` — `EXPERIMENT_METRIC` | 1 : N | 子表必选 | 复合主键表 | `fk_metric_exp`（CASCADE） |
| 29 | **`EXPERIMENT` — `DATASET_VERSION`（M:N，冲刺新增）** | **M : N** | — | **拆出关联实体 `EXPERIMENT_VERSION`** | `fk_ev_exp`（CASCADE）+ `fk_ev_ver` + `ck_ev_purpose` |
| 30 | **`EXPERIMENT` — `EXPERIMENT_CONFIG`（1:1，冲刺新增）** | **1 : 0..1** | 子表可选 | 主键兼外键 | `fk_ec_exp`（CASCADE） |
| 31 | **`DATASET_VERSION` — `QUALITY_CHECK_RUN`（冲刺新增）** | 1 : N | 子表必选 | 外键 | `fk_qcr_version`（CASCADE） |
| 32 | **`DATASET` — `QUALITY_CHECK_RUN`（冲刺新增）** | 1 : N | 子表必选 | 外键 | `fk_qcr_dataset`（CASCADE） |
| 33 | `AUDIT_LOG` ⋯ `AUDIT_ARCHIVE`（归档搬运） | 无 DB 关系 | — | **不建外键**（分区表限制） | 由 `sp_archive_audit` + `trg_audit_before_delete` 保证逻辑一致 |

> 关系可选的 4 处，正是 CDM 里「可选参与」的表达：`parent_version_id`（根版本）、`repaired_in_version_id`（仅 `repaired` 才填）、`repair_record`（异常可被豁免而永不修复）、`sample_record_hist.repair_id`、`experiment_config`（可不填复现信息）。

---

## 3. CDM → PDM 映射规则

| 概念模型构造 | 物理模型构造 | 本项目约定 |
|--------------|--------------|-----------|
| Entity（实体） | Table（表） | 名词小写下划线，单数：`dataset_version`、`quality_check_run` |
| Attribute（属性） | Column（列） | 外键列统一 `<客体单数>_id`：`dataset_id`、`version_id`；时间列 `*_at`；布尔列 `is_*` / `enabled` |
| Identifier（标识符） | Primary Key（主键） | 无业务含义的用 `BIGINT UNSIGNED AUTO_INCREMENT` 代理主键；关系实体用复合主键 |
| Alternate Identifier | Unique Constraint | `uk_<含义>`，如 `uk_ds_verno(dataset_id, version_no)` |
| Relationship 1:N | Foreign Key | `fk_<主体>_<客体>`；删除策略：明细/从属表 `CASCADE`，业务主数据 `NO ACTION`（RESTRICT） |
| Relationship M:N | **新增关联实体 → 关联表** | `EXPERIMENT_VERSION`（`experiment_id`, `version_id`, `purpose`） |
| Relationship 1:1 | 子表主键兼外键 | `EXPERIMENT_CONFIG(experiment_id PK, FK)` |
| Domain（域） | Data Type + 长度/精度 | 见 §3.2 |
| 值域约束 | `ENUM` + `CHECK` 双保险 | `rule_type`、`pm_role`、`purpose` |
| 用户定义约束 | `CHECK` | `ck_ver_no`（版本号正则）、`ck_ver_time`（发布时间）、`ck_issue_fix` |
| 派生/统计属性 | 受控冗余列 + 触发器同步 | `sample_count`、`issue_open_count`、`quality_score` |

### 3.1 命名与结构规范（PowerDesigner 里用 Model Options / Naming Convention 固化）

- 表名、列名全小写下划线；索引 `idx_`、唯一 `uk_`、外键 `fk_`、检查 `ck_`、触发器 `trg_<表>_<时机>_<事件>`、过程 `sp_`、函数 `fn_`、视图 `v_`、事件 `ev_`。
- 每张表的 `Comment`（Table Comment）与每列的 `Comment`（Column Comment）**必须填写**——它们会随 `COMMENT '...'` 落到库里，并成为 `information_schema` 与数据字典的同源输入（本冲刺所有新增列均带注释）。
- 存储引擎统一 `InnoDB`，字符集 `utf8mb4`、排序规则 `utf8mb4_0900_ai_ci`（在 PowerDesigner 的 `Table Property ▸ Physical Options` 或 DBMS 默认值里设一次）。
- 主键列不可为空、`created_at` 等审计列 `NOT NULL DEFAULT CURRENT_TIMESTAMP`。

### 3.2 域（Domain）定义

| 域（CDM Domain） | 物理类型 | 说明 | 出现的列示例 |
|------------------|----------|------|--------------|
| `ID` | `BIGINT UNSIGNED AUTO_INCREMENT` | 代理主键 | `dataset_id`, `version_id`, `run_id` |
| `FK_ID` | `BIGINT UNSIGNED` | 外键引用列（不自增） | `project_id`, `operator_id`, `rule_id` |
| `CODE_16` | `VARCHAR(16)` | 短编码 | `version_no`（`V1.0`）、`triggered_by` |
| `CODE_64` | `VARCHAR(64)` | 编号 / 名称 | `sample_no`、`username`、`metric_name`、`checksum` |
| `NAME_128` | `VARCHAR(128)` | 名称 / 显示名 | `name`、`display_name` |
| `MEMO_500` | `VARCHAR(500)` | 说明 / detail / 参数 | `detail`、`repair_detail`、`params`、`threshold`、`allowed_values` |
| `STATUS` | `ENUM(...)` | 状态机取值，配 `CHECK` | `status`、`role`、`severity`、`purpose`、`rule_type` |
| `FLAG` | `TINYINT(1)` | 布尔开关 | `is_valid`、`required`、`enabled` |
| `TS` | `DATETIME` | 时间戳（`DEFAULT CURRENT_TIMESTAMP`） | `created_at`、`detected_at`、`run_at`、`changed_at` |
| `AMOUNT` | `DECIMAL(6,2)` / `DECIMAL(12,4)` / `DECIMAL(10,4)` | 度量值 | `quality_score`、`numeric_value`、`metric_value` |
| `COUNT` | `INT UNSIGNED` | 计数 | `sample_count`、`record_count`、`issue_count` |
| `JSON_DOC` | `JSON` | 半结构化文档 | `bbox_json`、`hyperparams`、`rule_breakdown` |
| `JSON_TEXT` | `VARCHAR(500)` / `LONGTEXT` | 以文本存 JSON（历史兼容） | `quality_rule.params`、`import_file.rows_json` |
| `BIG_TEXT` | `MEDIUMTEXT` / `LONGTEXT` | 大文本 | `import_file.content`、`rows_json` |

> 注意两处「JSON 用文本存储」的历史选择：`quality_rule.params` 是 `VARCHAR(500)` 而非 `JSON`（基线已定，且过程内用 `JSON_EXTRACT`/`JSON_TABLE` 读取，语法上完全可用）；`import_file.rows_json` 是 `LONGTEXT`（因为要整体 `JSON_TABLE` 展开，不需要列级 JSON 校验）。这两处在 CDM 侧统一用 `JSON_TEXT` 域表达，与 `JSON_DOC` 区分。

### 3.3 实体 → 表 / 属性 → 列（逐实体映射表）

| 实体（CDM） | 表（PDM） | 属性数 | 主键 | 唯一键 | 外键数 | 索引数 | 实查行数 |
|-------------|-----------|--------|------|--------|--------|--------|----------|
| `SYS_USER` | `sys_user` | 6 | `user_id` | `uk_user_username` | 0 | 2 | 3 |
| `PROJECT` | `project` | 5 | `project_id` | `uk_proj_name` | 1 | 2 | 1 |
| `PROJECT_MEMBER` | `project_member` | 4 | `(project_id, user_id)` | — | 2 | 2 | 3 |
| `AUDIT_LOG` | `audit_log` | 7 | `audit_id` | — | 1 | 4 | 4 |
| `AUDIT_ARCHIVE` | `audit_log_archive` | 8 | `(audit_id, created_at)` | — | 0 | 2 | 0 |
| `DATASET` | `dataset` | 5 | `dataset_id` | `uk_ds_name` | 1 | 2 | 3 |
| `DATASET_SCHEMA` | `dataset_schema` | 6 | `schema_id` | `uk_schema_field` | 1 | 2 | 4 |
| `QUALITY_RULE` | `quality_rule` | 9 | `rule_id` | — | 1 | 2 | 7 |
| `IMPORT_BATCH` | `import_batch` | 9 | `batch_id` | — | 2 | 4 | 1 |
| `IMPORT_FILE` | `import_file` | 8 | `file_id` | `uk_file_checksum` | 1 | 3 | 1 |
| `DATASET_VERSION` | `dataset_version` | 11 | `version_id` | `uk_ds_verno` | 3 | 5 | 7 |
| `SAMPLE_RECORD` | `sample_record` | 8 | `sample_id` | `uk_sample_no` | 1 | 3 | 15 |
| `QUALITY_ISSUE` | `quality_issue` | 9 | `issue_id` | — | 3 | 6 | 4 |
| `REPAIR_RECORD` | `repair_record` | 7 | `repair_id` | `uk_repair_issue` | 4 | 5 | 2 |
| `SAMPLE_CHANGE_HIST` | `sample_record_hist` | 8 | `hist_id` | — | 3 | 4 | 1 |
| `EXPERIMENT` | `experiment` | 8 | `experiment_id` | `uk_exp_name` | 3 | 5 | 2 |
| `EXPERIMENT_METRIC` | `experiment_metric` | 4 | `(experiment_id, metric_name, split)` | — | 1 | 2 | 12 |
| `QUALITY_CHECK_RUN` | `quality_check_run` | 10 | `run_id` | — | 2 | 3 | 0 |
| `EXPERIMENT_VERSION` | `experiment_version` | 3 | `(experiment_id, version_id)` | — | 2 | 2 | 2 |
| `EXPERIMENT_CONFIG` | `experiment_config` | 6 | `experiment_id` | — | 1 | 1 | 0 |
| **合计** | **20 表** | **141 列**（另有 13 视图 148 列） | 20 个主键 | 9 个唯一键 | **33** | **61** | — |

（属性数/列数、索引数、外键数、行数均为 `information_schema` 与 `SELECT COUNT(*)` 实查值，与 `docs/数据字典.md` §1、§3、§6 一致。）

### 3.4 关系 → 外键 / 关联表

- **1:N**：33 个外键中，31 个来自 1:N 关系（详见 §2.4 关系清单第 5 列）。
- **M:N → 关联表**：`experiment` ⇄ `dataset_version` 拆为 `experiment_version`，复合主键 `(experiment_id, version_id)`、属性 `purpose`；既有 `experiment.version_id` 保留为「主版本」兼容列（存量数据已按 `purpose='train'` 回填到关联表）。
- **1:1 → 共享主键**：`experiment_config.experiment_id` 既是主键又是外键（`ON DELETE CASCADE`），物理上保证「一个实验最多一条复现信息」。
- **归档搬运（无外键）**：`audit_log` → `audit_log_archive` 是**时间维度的数据搬迁**，不是实体关系。物理上不建外键（InnoDB 分区表禁止外键，ERROR 1506），一致性由 `sp_archive_audit` 的「先插冷表、再按 `(audit_id, created_at)` 精确匹配删除热表」+ `trg_audit_before_delete` 的「未归档不许删」双保险保证。

---

## 4. 物理数据模型（PDM）

### 4.1 PDM 视图（Table 视图布局建议）

PowerDesigner 的 PDM 默认按表分散排列，建议按 §2.1 的 6 个组做 **Package / Diagram** 分层，答辩时一屏一组：

| Diagram（图） | 内含表 | 建议配色 |
|---------------|--------|----------|
| `PDM_01_主体与审计` | `sys_user`, `project`, `project_member`, `audit_log`, `audit_log_archive` | 灰（冷表虚线框） |
| `PDM_02_数据集与规则` | `dataset`, `dataset_schema`, `quality_rule` | 蓝 |
| `PDM_03_导入与版本` | `import_batch`, `import_file`, `dataset_version`, `sample_record` | 绿 |
| `PDM_04_质检与修复` | `quality_issue`, `repair_record`, `sample_record_hist`, `quality_check_run` | 橙（`quality_check_run` 为冲刺新增，加 ★ 标记） |
| `PDM_05_实验与指标` | `experiment`, `experiment_metric`, `experiment_version`, `experiment_config` | 紫（后两张 ★ 新增） |

### 4.2 冲刺增量在 PDM 中的同步清单（与 `13_sprint_enhance.sql` 一一对应）

| # | 增量对象 | 类型 | PDM 中如何建 | 库内实查 |
|---|----------|------|--------------|----------|
| 1 | `sample_record.numeric_value` | 列 | Table ▸ Columns，`DECIMAL(12,4) NULL`，Comment 必填 | ✔ 已存在 |
| 2 | `quality_rule.enabled` | 列 | 同上，`TINYINT(1) NOT NULL DEFAULT 1` | ✔ |
| 3 | `quality_rule.threshold` | 列 | 同上，`VARCHAR(200) NULL` | ✔ |
| 4 | `quality_rule.rule_type` 枚举扩 8 类 | 列（域） | Domain `STATUS` 取值 + `ck_rule_type` CHECK 同步改 | ✔ 8 类，CHECK 已重建 |
| 5 | `dataset_version.quality_score` | 列 | `DECIMAL(6,2) NULL` | ✔ |
| 6 | `import_batch.issue_count` | 列 | `INT UNSIGNED NOT NULL DEFAULT 0` | ✔ |
| 7 | `quality_check_run` | 表 | 新 Table，PK `run_id`，2 个 FK，1 索引 | ✔ |
| 8 | `experiment_version` | 表 | 新 Table，复合 PK，2 个 FK，1 索引，1 CHECK | ✔ |
| 9 | `experiment_config` | 表 | 新 Table，PK 兼 FK，1:1 | ✔ |
| 10 | `v_impact_sample` / `v_repair_overview` / `v_quality_score` | 视图 | PDM ▸ Views（用 `View ▸ Columns` 列出列，供审阅） | ✔ 3 张 |
| 11 | `v_lineage_edge`（重定义） | 视图 | 更新既有 View 的 SQL | ✔ |
| 12 | `idx_issue_sample` / `idx_batch_status_time` | 索引 | Table ▸ Indexes | ✔ 2 个 |
| 13 | `fn_quality_score` / `sp_restore_version` / `sp_run_quality_check` / `sp_create_version_from_batch` / `trg_qcr_after_insert` / `trg_version_before_update` | 程序对象 | **PDM 不建模**，记入本文 §4.4 与数据字典 §5，或挂 Extended Notes | ✔ 已实查 |

### 4.3 PDM 表属性规范（PowerDesigner 模板建议）

| 属性 | 建议值 |
|------|--------|
| `Table ▸ Physical Options` | `ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci` |
| `Table ▸ Comment` | 中文业务含义（必填，会生成 `COMMENT '...'`） |
| `Column ▸ Comment` | 中文列义（必填，新增列全部已填） |
| `Column ▸ Primary Identifier` | 勾选；`Identity` 勾选（对应 `AUTO_INCREMENT`） |
| `Key ▸ Constraint Name` | 显式命名（避免 MySQL 自动生成 `t_ibfk_1` 这类无名约束） |
| `Index ▸ Clustered/Unique` | 主键聚簇由 MySQL 自动决定，此处只标 `Unique` |

### 4.4 程序对象在模型中的承载方式（PDM 之外）

PowerDesigner 的 PDM 只覆盖「表 + 视图」；本项目把「数据库技术深度」的部分落在库层程序对象上，用如下方式纳入模型说明（保证答辩时能说清「模型 ≠ 只有表」）：

| 对象类型 | 实查数量 | 承载内容 | 与表的关系 |
|----------|----------|----------|-----------|
| 视图 | 13 | 脱敏/聚合/血缘/体检 | 均由基表派生，`v_impact_sample`（14 列）、`v_repair_overview`（16 列）、`v_quality_score`（14 列）为本冲刺新增 |
| 标量函数 | 3 | `fn_issue_rate`、`fn_version_root`、`fn_quality_score` | 输入均为 `version_id`，返回度量/根版本 |
| 存储过程 | 8 | 发布、对比、差异、归档、建版本、质检、恢复 | 对表做「单事务 + 行锁 + SIGNAL」编排 |
| 触发器 | 23（14 防篡改 BEFORE + 9 同步 AFTER） | 不可变快照、计数回写、评分回写、审计 | 挂在 `sample_record`(6)、`quality_issue`(6)、`dataset_version`(2)、`audit_log`(2)、`repair_record`(3)、`sample_record_hist`(2)、`experiment`(1)、`quality_check_run`(1) |
| 事件 | 1 | `ev_archive_audit`：每日 `CALL sp_archive_audit_job(90)` | 驱动 `audit_log → audit_log_archive` 冷热搬迁 |

---

## 5. 在 PowerDesigner 中的操作步骤

### 5.1 反向工程：现有库 → PDM（推荐，最快与库对齐）

**路径 A：直连数据库（需要 MySQL ODBC 5.3/8.x 驱动或 JDBC）**

1. `File ▸ New Model ▸ Model Types ▸ Physical Data Model ▸ Physical Diagram`；`DBMS` 选 `MySQL 8.0`；确定。
2. `Database ▸ Configure Data Connections…`（或 `Database ▸ Connect…`）→ `Add Data Source`（ODBC）。
   - Data source：选 MySQL ODBC Unicode 驱动，填写本机 `127.0.0.1`、`3306`、Schema `research_data_guard`、用户 `root`（需 `information_schema` 读权限）。
3. `Database ▸ Reverse Engineer Database…`（在 PDM 里，菜单名随版本为 `Reverse Engineer ▸ Database`）：
   - `Using a data source` → 下一步；
   - 勾选 `Tables`、`Views`、`Indexes`、`Keys`（Primary/Alternate）、`Foreign Keys`、`Check Constraints`、`Triggers`（可选）；
   - `Tables` 里可勾 `All` 或只勾本次增量 3 张表（增量同步时用「仅新表」更快）。
4. 生成后：`Model ▸ Model Properties ▸ Model Settings` 中确认 `Case sensitive`/`Character set = utf8mb4`、`Collation = utf8mb4_0900_ai_ci`。
5. 用 `Tools ▸ Check Model` 自检（通常只剩「列注释缺失/类型长度」类 warning，可逐条消解）。
6. `Tools ▸ Display Preferences` 里把 `Columns` 设为「显示数据类型与注释」，`Table Comment` 打开，然后 `File ▸ Export ▸ Image` 导出 PDM 图（PNG/SVG）贴入答辩 PPT。

> 反向工程的**注意事项（本库实际会遇到的 6 个点）**：
> 1. **`audit_log_archive` 的自增与主键**：反向后该表 PK 为复合 `(audit_id, created_at)`且 `audit_id` 非自增，PowerDesigner 能识别，但**分区定义不会被反向**（PowerDesigner 不会生成 `PARTITION BY RANGE COLUMNS`）；分区必须在 `Table Property ▸ Physical Options` 或注释里手工补，或在 Forward DDL 里手工追加（本项目的分区由 `09_partition_audit.sql` 明确实现）。
> 2. **`ENUM` 类型**：PowerDesigner 对 MySQL `ENUM` 的处理在各版本略有差异（可能生成为 `enum('a','b')` 或退化为 VARCHAR + 检查约束）。生成 DDL 时要人工核对 `rule_type`、`status`、`role`、`purpose`、`severity`、`field_type`、`split` 的枚举列表，**尤其本次从 5 类扩到 8 类的 `rule_type`**。
> 3. **`CHECK` 约束**：MySQL 8.0.16+ 才真正生效；PowerDesigner 会把 Check 存成 Constraint。反向时应勾选 `Check Constraints`，否则模型里会漏掉 `ck_ver_no`（正则）、`ck_ver_time`、`ck_pm_role`、`ck_issue_fix`、`ck_rule_type`、`ck_ev_purpose` 共 6 个。
> 4. **`JSON` 列**：反向后类型应为 `JSON`；若显示为 `LONGTEXT`，检查 DBMS 是否选成了 MySQL 5.x。
> 5. **`DEFINER` 与程序对象**：过程的 `DEFINER=root@localhost` 不会被建模；`DEFINER` 属于部署问题，不应进模型。
> 6. **视图可更新性**：反向后部分视图被标记 `Updatable`，属正常现象，不影响 DDL 生成。

**路径 B：用 DDL 文件反向（无 ODBC 驱动时）**

```bash
# 1) 从库导出纯结构（含索引/外键/CHECK，不含数据）
mysqldump -uroot -p --no-data --routines --triggers --events --skip-comments research_data_guard > schema_only.sql
# 或用项目脚本按序拼接（等价于「从零建库」）：
#   backend/sql/01_schema.sql ~ 13_sprint_enhance.sql
```

2. `File ▸ Reverse Engineer ▸ Database`（或 `File ▸ New Model` 后 `Database ▸ Reverse Engineer Database`）→ 选 `Using script files` → 添加 `schema_only.sql` → `DBMS` 选 `MySQL 8.0` → 勾选 `Tables/Views/Keys/Indexes/Foreign Keys/Check Constraints` → 确定。
3. 若脚本里含 `DELIMITER //` 的存储过程段落导致解析失败，先只保留 `CREATE TABLE / CREATE VIEW / ALTER TABLE` 部分（程序对象本就不进 PDM，见 §4.4）。

### 5.2 PDM → CDM（得到概念模型）

1. 打开（或反向得到的）PDM。
2. `Tools ▸ Generate Conceptual Data Model…`（旧版本为 `Tools ▸ Generate Conceptual Data Model`）。
3. 在 `Conceptual Data Model Generation Options` 里：
   - `Name`：`研数盾 CDM`；可选 `Auto reorganization` 一般不勾（保留表 → 实体的原样映射更可控）。
   - 勾选 `Check model` 前置校验。
4. 生成后做 3 处**人工精修**（这是 CDM 与 PDM 的关键差别，也是答辩「概念建模能力」的得分点）：
   - 把 `experiment_version` 从「实体」改为 **M:N Relationship**（`EXPERIMENT` }o--o{ `DATASET_VERSION`），关联属性 `purpose` 作为 Relationship Attribute；
   - 把 `experiment_config` 改为 `EXPERIMENT` 的 1:1 关系（或保留为独立实体并标注「1:1 弱实体」）；
   - 把 `project_member`、`experiment_metric` 同理识别为关联实体（前者可保留为「成员关系实体」，后者是「多值属性行式化」的结果，**保持实体形态更能体现 1NF 论证**）。
   - 删除 PDM 带来的实现细节（`AUTO_INCREMENT`、索引、`utf8mb4`、复合索引列顺序等）——CDM 只保留业务语义。
5. `Tools ▸ Check Model` 复核无 error（warning 可接受）。

### 5.3 CDM → PDM → 生成 DDL（正向，用于将来演进）

1. 在 CDM 里增删实体/属性（例如再加一张 `experiment_artifact` 表）。
2. `Tools ▸ Generate Physical Data Model…`：`DBMS = MySQL 8.0`，`Name = 研数盾 PDM`；在 `Detail` 选项卡里勾选 `Columns / Primary key / Foreign key / Indexes / Check constraints`；`Table prefix` 留空。
3. 目标 PDM 中核对：新增列的类型/可空性/默认值、是否进入主键、外键 `ON DELETE` 策略（本项目：明细 `CASCADE`，主数据 `NO ACTION`）。
4. `Database ▸ Generate Database…` → `Directory` 指到 `backend/sql/`；`File name` 按编号递增（本项目约定：**01~12 只增不改；新增一律 `13_` 起，程序对象用 `DROP IF EXISTS + CREATE` 重定义**）；`Options` 勾 `Check model`、`Header`、`Comment`、`Foreign Keys`、`Indexes`、`Trigger`（若在 PDM 里放过 trigger）。
5. 生成后**人工补两处 PowerDesigner 不会写的东西**（本项目实际约束）：
   - 幂等包裹（`SET @col_exists := (SELECT COUNT(*) FROM information_schema.COLUMNS …)` + 动态 `PREPARE/EXECUTE`）——PowerDesigner 生成的 `ALTER TABLE` 没有幂等保护；
   - `DELIMITER //` 过程/函数/触发器/事件段与 `PARTITION BY RANGE COLUMNS`。
6. 执行脚本 → 用 §8 的自检 SQL 与本文计数比对，确认模型与库一致。

### 5.4 报告输出（答辩用）

- `Tools ▸ Generate Report…` → 选 `RTF`/`HTML` 报告模板 → `Report Items` 勾 `Table List`、`Column List`、`Primary/Foreign Key List`、`Index List`、`View List`、`Check Constraints`、`Diagram Preview`，即可一键出一份「表清单 + 字段 + 键 + 索引」的报告；本项目对应的可提交版本是 `docs/数据字典.md`（数据同源，且带中文业务说明，比 PowerDesigner 自动报告更可读）。

---

## 6. 模型与库的一致性自检

| 校验项 | 模型口径（本文） | 库内实查 | 一致 |
|--------|------------------|----------|------|
| 基表数 | 20（17 基线 + 3 新增） | 20 | ✔ |
| 基表列数 | 141（视图列另计 148，全库列条目 289） | 141 / 148 / 289 | ✔ |
| 主键数 | 20（每表 1 个，含 3 个复合主键） | 20 | ✔ |
| 外键数 | 33 | 33 | ✔ |
| 唯一约束（不含 PK） | 9 | 9 | ✔ |
| CHECK 约束 | 6 | 6 | ✔ |
| 视图 | 13（10 基线 + 3 新增，1 重定义） | 13 | ✔ |
| 标量函数 | 3 | 3 | ✔ |
| 存储过程 | 8 | 8 | ✔ |
| 触发器 | 23（14 BEFORE 防篡改 + 9 AFTER 同步） | 23 | ✔ |
| 事件 | 1 | 1 | ✔ |
| 索引 | 61 | 61 | ✔ |
| 分区表 | 1（`audit_log_archive`，4 分区） | 1 表 / 4 分区 | ✔ |

自检 SQL（在 MySQL 客户端执行，一次取证）：

```sql
SELECT '表' AS obj, COUNT(*) AS cnt FROM information_schema.tables
 WHERE table_schema='research_data_guard' AND table_type='BASE TABLE'
UNION ALL SELECT '列', COUNT(*) FROM information_schema.columns WHERE table_schema='research_data_guard'
UNION ALL SELECT '主键', COUNT(*) FROM information_schema.table_constraints
 WHERE constraint_schema='research_data_guard' AND constraint_type='PRIMARY KEY'
UNION ALL SELECT '外键', COUNT(*) FROM information_schema.table_constraints
 WHERE constraint_schema='research_data_guard' AND constraint_type='FOREIGN KEY'
UNION ALL SELECT '唯一键', COUNT(*) FROM information_schema.table_constraints
 WHERE constraint_schema='research_data_guard' AND constraint_type='UNIQUE'
UNION ALL SELECT 'CHECK', COUNT(*) FROM information_schema.table_constraints
 WHERE constraint_schema='research_data_guard' AND constraint_type='CHECK'
UNION ALL SELECT '视图', COUNT(*) FROM information_schema.views WHERE table_schema='research_data_guard'
UNION ALL SELECT '函数', COUNT(*) FROM information_schema.routines
 WHERE routine_schema='research_data_guard' AND routine_type='FUNCTION'
UNION ALL SELECT '过程', COUNT(*) FROM information_schema.routines
 WHERE routine_schema='research_data_guard' AND routine_type='PROCEDURE'
UNION ALL SELECT '触发器', COUNT(*) FROM information_schema.triggers WHERE trigger_schema='research_data_guard'
UNION ALL SELECT '事件', COUNT(*) FROM information_schema.events WHERE event_schema='research_data_guard'
UNION ALL SELECT '索引', COUNT(DISTINCT table_name, index_name) FROM information_schema.statistics
 WHERE table_schema='research_data_guard';
```

---

## 7. 设计要点（答辩口径）

1. **为什么 20 张表而不是更少**：不是「表越多越好」，而是每条断裂的业务链都需要一个可追溯的事实表——「导入（batch/file）→ 快照（version/sample）→ 检出（issue）→ 修复（repair/hist）→ 实验（experiment/metric）→ 体检（check_run）」每一跳都有独立事实表与不可变约束，才能做到「任一样本可回溯到来源、任一分数可解释到规则」。
2. **为什么 `experiment_version` 要拆表**：基线 `experiment.version_id` 是单值列，一个实验只能绑一个版本；若要在同一实验里「用 V1.0 当 baseline、V1.1 当 train」，只能把同一实验重复登记多条，造成实验名/超参/指标的重复与不一致。拆成 M:N 关联表后，`experiment` 一行不变、绑定关系多行表达，且 `purpose` 让「哪个版本干什么用」成为一等属性（详见 `docs/3NF论证.md` §3）。
3. **为什么 `experiment_config` 要 1:1 拆出去**：复现信息（超参/种子/环境/代码版本）**经常为空**（仅做流程验证的实验不填），若作为 `experiment` 的 4 个可空列，主表长期出现大量 NULL 宽列且每次查询 `SELECT *` 都拖动 JSON 大字段；拆表后主表干净、复现信息可独立导出/对比，符合「消除 NULL 冗余、按访问频度分离」的建模原则。
4. **为什么 `quality_check_run` 要留历史**：`dataset_version.quality_score` 只保留「当前分」，而「治理前后对比」「分数趋势」需要时间序列。把每次运行完整落一条（含 `rule_breakdown` JSON），既能画趋势，又能在分数异常时解释「是哪一类规则变差」。代价是「当前分」与「历史表」存在受控冗余，项目用**触发器回写 + 可重建**（`fn_quality_score`）控制一致性风险，详见 `docs/3NF论证.md` §5。
5. **模型分层与库层约束的关系**：CDM 表达业务规则，PDM 表达实现；本项目把「不可变」「幂等」「最小权限」「并发串行化」这些**非结构性规则**下沉到视图/触发器/过程/账号（PDM 之外），因此「模型图」只是全部数据库设计的一部分——这也是本冲刺 K01 与 K09/K17/K19/K20 分开列项的原因。

---

## 8. 附：与既有 ER 图的关系

| 文件 | 覆盖范围 | 状态 |
|------|----------|------|
| `docs/ER模型与3NF设计说明.md` | 基线 16 表 + 1 冷表的概念模型论述、关系模式清单、3NF 论证、防篡改与性能摘要 | 保持不动（基线） |
| `docs/ER图_研数盾16表.svg` / `.png` | 基线 17 表的图形化 ER | 保持不动（基线） |
| **本文** | **20 表 CDM/PDM + 关系清单 + 逆/正向工程步骤** | 新增（本冲刺） |
| `docs/3NF论证.md` | 逐表 3NF 论证、冲刺新增设计的规范化取舍、受控冗余边界 | 新增（本冲刺） |
| `docs/数据字典.md` | 20 表 141 列（+ 13 视图 148 列）逐字段明细 + 全量程序对象 + 账号授权 | 新增（本冲刺） |

读图建议：答辩时用**本文 §2.2 的 ER 图**讲全量（含 3 张新表 ★），用 `docs/ER图_研数盾16表.png` 讲基线闭环，用 `docs/数据字典.md` 兜底回答「这个字段是干什么的」。
