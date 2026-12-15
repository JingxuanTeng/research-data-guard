# 研数盾（research-data-guard）第三范式（3NF）论证

> **版本**：v1.0（95 分冲刺 / 含 3 张新表）
> **统计时间**：2026-12-15 15:09（本机 MySQL `8.0.45` / 库 `research_data_guard` / `utf8mb4_0900_ai_ci`）
> **论证对象**：`information_schema` 实查的 **20 张基表 / 141 列**（基线 17 表 + 冲刺新增 3 表），字段明细见 `docs/数据字典.md`，模型见 `docs/PowerDesigner模型说明.md`。
> **与既有文档的关系**：`docs/ER模型与3NF设计说明.md` §3 是**基线 16 表的 3NF 摘要**；本文是**逐表、逐函数依赖的完整论证**，并重点补上冲刺新增设计（`experiment_version` 多对多拆表、`experiment_config` 1:1 拆分、`quality_check_run` 历史表、受控冗余回写、`rule_breakdown` JSON 边界）的规范化取舍。基线文档保留不动。

---

## 1. 判据与记号

**函数依赖记号**：`X → Y` 表示 X 函数决定 Y；`X →→ Y` 表示多值依赖。`K` 为候选键，`PK` 为主键（本库除 3 张关系表外均取代理主键）。

| 范式 | 判据（本项目采用的定义） |
|------|--------------------------|
| **1NF** | 每个属性取值都是**同域的原子值**（不可再分的单一值、无重复组、无「一列多值」）；每一行可被主键唯一标识。 |
| **2NF** | 满足 1NF，且**每个非主属性都完全函数依赖于每个候选键**（不存在仅依赖复合键一部分的「部分依赖」）。 |
| **3NF** | 满足 2NF，且**不存在非主属性对候选键的传递依赖**（即对任意 `X → Y` 且 `Y → Z`，若 `Z` 非主属性，则 `Y` 必须是候选键；等价表述：每个非主属性都直接依赖于候选键）。 |
| **BCNF**（补充） | 每个决定因素都是候选键（消除「主属性对键的部分/传递依赖」）。 |
| **4NF**（补充） | 消除非平凡多值依赖（同一实体上多个相互独立的「多值事实」不得挤在一张表里）。 |

**本项目对「受控冗余」的判定门槛**（同时满足才允许，详见 §5）：

1. 冗余列可由**库内对象确定性重建**（有唯一口径的 `fn_*` 或聚合 SQL）；
2. 冗余列的写入由**库层对象（触发器/过程）**保证，而不是靠应用层「记得同步」；
3. 冗余列的**读频次远高于写频次**，且避免的是大表 `COUNT(*)` 或跨表 JSON 聚合；
4. 冗余列有**明确的不可篡改保护或明确的可刷新时机**（谁在什么状态下能改它）。

---

## 2. 总体结论（20 表一览）

| # | 关系模式 | 主键 PK | 非主属性 | 部分依赖 | 传递依赖 | 1NF | 2NF | 3NF | 受控冗余 / 备注 |
|---|----------|---------|----------|----------|----------|-----|-----|-----|-----------------|
| 1 | `sys_user` | `user_id` | 5 | 无 | 无 | ✔ | ✔ | ✔ | — |
| 2 | `project` | `project_id` | 4 | 无 | 无 | ✔ | ✔ | ✔ | — |
| 3 | `project_member` | `(project_id, user_id)` | 2 | 无 | 无 | ✔ | ✔ | ✔ | 复合主键，`role`/`joined_at` 完全依赖整键 |
| 4 | `audit_log` | `audit_id` | 6 | 无 | 无 | ✔ | ✔ | ✔ | — |
| 5 | `audit_log_archive` | `(audit_id, created_at)` | 6 | **形式上有子集键**，但 `audit_id` 本身是候选键 → 不构成部分依赖 | 无 | ✔ | ✔ | ✔ | 复合键含分区键，见 §3.1 说明 |
| 6 | `dataset` | `dataset_id` | 4 | 无 | 无 | ✔ | ✔ | ✔ | — |
| 7 | `dataset_schema` | `schema_id` | 5 | 无 | 无 | ✔ | ✔ | ✔ | — |
| 8 | `quality_rule` | `rule_id` | 8 | 无 | 无 | ✔ | ✔ | ✔ | `params` 为 JSON 文本，见 §6 |
| 9 | `import_batch` | `batch_id` | 8 | 无 | 无 | ✔ | ✔ | ✔ | `file_count`/`record_count`/`issue_count` 为可重算计数 |
| 10 | `import_file` | `file_id` | 7 | 无 | 无 | ✔ | ✔ | ✔ | `content`/`rows_json` 为原始证据 + 暂存区 |
| 11 | `dataset_version` | `version_id` | 10 | 无 | 无 | ✔ | ✔ | ✔ | `sample_count`/`issue_open_count`/`quality_score` 受控冗余（§5） |
| 12 | `sample_record` | `sample_id` | 7 | 无 | 无 | ✔ | ✔ | ✔ | `bbox_json` 为 JSON 原子域（§6） |
| 13 | `quality_issue` | `issue_id` | 8 | 无 | 无 | ✔ | ✔ | ✔ | `detail` 为纯文本描述，不承载可查询维度 |
| 14 | `repair_record` | `repair_id` | 6 | 无 | 无 | ✔ | ✔ | ✔ | — |
| 15 | `sample_record_hist` | `hist_id` | 7 | 无 | 无 | ✔ | ✔ | ✔ | 行式 EAV 变体：`field_name`+`old_value`+`new_value`（§6.4） |
| 16 | `experiment` | `experiment_id` | 7 | 无 | 无 | ✔ | ✔ | ✔ | `version_id` 为「主版本」语义列（§4.1 讨论） |
| 17 | `experiment_metric` | `(experiment_id, metric_name, split)` | 1 | 无 | 无 | ✔ | ✔ | ✔ | 行式指标，1NF 的典型示范 |
| 18 | **`quality_check_run`**（新增） | `run_id` | 9 | 无 | 无 | ✔ | ✔ | ✔ | 度量快照列（运行时刻值），§4.3 |
| 19 | **`experiment_version`**（新增） | `(experiment_id, version_id)` | 1 | 无 | 无 | ✔ | ✔ | ✔ | M:N 拆表，消除多版本重复，§4.1 |
| 20 | **`experiment_config`**（新增） | `experiment_id` | 5 | 无 | 无 | ✔ | ✔ | ✔ | 1:1 垂直拆分，消除宽表 NULL，§4.2 |

---

## 3. 逐表论证

### 3.1 主体与权限组（5 表）

#### ① `sys_user(user_id, username, password, display_name, role, created_at)`
- **FD**：`user_id → username, password, display_name, role, created_at`；另有 `username → user_id`（`uk_user_username`）。
- **1NF**：全部标量；`role` 是单值枚举而非「逗号分隔的角色串」（对比：若写成 `roles VARCHAR` 存 `admin,member` 就违反 1NF，也无法被 `ck_pm_role`/索引利用）。
- **2NF**：单列主键，不存在部分依赖。
- **3NF**：`role` 是**用户自身属性**（全局 `admin`/`member`），不依赖 `display_name` 等任何其他非主属性，无传递依赖。
- **设计取舍**：`password` 存 bcrypt 散列（`varchar(128)`）而非明文——这是安全要求，与范式无关；`username` 不用于脱敏视图，视图统一输出 `display_name`，避免把登录名暴露给 AI 通道。

#### ② `project(project_id, name, description, owner_id, created_at)`
- **FD**：`project_id → name, description, owner_id, created_at`；`(owner_id, name) → project_id`（`uk_proj_name`）。
- **3NF 检查**：`owner_id → owner_name` **不存在**——项目表不存负责人姓名，姓名只在 `sys_user` 一处维护（这是 3NF 最典型的「消除传递依赖：不冗余存别人表里的属性」）。展示时用 `v_project_overview` 联表取名。

#### ③ `project_member(project_id, user_id, role, joined_at)`
- **FD**：`(project_id, user_id) → role, joined_at`（整键决定，缺任一端都不能确定 role）。
- **2NF 关键点**：`role` **不能**只依赖 `user_id`（同一用户在不同项目角色不同）、也**不能**只依赖 `project_id`（一个项目有多个不同角色的成员），所以它与 `joined_at` 都**完全依赖整键** → 2NF 成立。
- **3NF**：无 `role → 其它` 的依赖；`owner` 角色与 `project.owner_id` 的语义重叠由应用层创建项目时同步写入（`project.owner_id` 是「责任人」业务字段，`project_member.role='owner'` 是可授权的成员角色，两者语义不同，不做合并）。

#### ④ `audit_log(audit_id, operator_id, entity_type, entity_id, action, detail, created_at)`
- **FD**：`audit_id → 其余全部`。
- **3NF 关键点**：**故意不存 `operator_name`、不存 `entity_type` 对应的实体快照**。虽然这样查询要联表，但审计记录的原则是「只记录事实本身，不复制易变属性」——若把操作人姓名写进日志，用户改名后历史日志就与主数据冲突（这就是「快照冗余」与「受控冗余」的区别：审计不需要重建，需要的是**当时的不可变事实**，而操作人改名属于主数据变更，`operator_id` 外键已足够定位）。
- `detail` 是文本描述（如 `'从版本1恢复为V1.2'`），不作为查询维度，不进索引（索引在 `action`、`entity_type+entity_id+created_at` 上）。

#### ⑤ `audit_log_archive(audit_id, operator_id, entity_type, entity_id, action, detail, created_at, archived_at)`
- **FD**：`audit_id → operator_id, entity_type, entity_id, action, detail, created_at, archived_at`；`(audit_id, created_at) → 全部`。
- **为什么主键是 `(audit_id, created_at)`**：MySQL 的 `PARTITION BY RANGE COLUMNS(created_at)` **要求分区键出现在每个唯一键/主键中**。把一个非候选键属性塞进主键，形式上会让 `audit_id` 成为「主键的真子集」，看起来像部分依赖——**但 `audit_id` 本身是候选键**（与热表 `audit_log` 一一对应、来源唯一），而 2NF 的表述是「非主属性对**候选键**不存在部分依赖」：非主属性依赖的是候选键 `audit_id`（单属性，无真子集），因此**不违反 2NF，也不违反 3NF**。
- **答辩提示（易被追问）**：如果换一种写法——让归档表新增 `archive_id` 代理主键、再把 `audit_id` 降为普通列——就不能按 `created_at` 分区（分区键必须进主键），或者要为 `(audit_id, created_at)` 单独建唯一键（同样要求分区键在内），代价更大。**用「复合主键包含分区键」换取「按年整分区 DROP、清理不产生大事务」，是分区场景下的标准做法**，且不牺牲范式。
- **为什么归档表去掉了外键**：InnoDB 分区表不支持外键（ERROR 1506）。这是一个**跨表完整性 vs 分区能力**的取舍，本项目选择保住热表外键、只分区无外键的冷表；冷表的引用完整性由「只从热表搬迁、不手工写入」+ `trg_audit_before_delete` 保证。

### 3.2 数据集元数据组（3 表）

#### ⑥ `dataset(dataset_id, project_id, name, description, created_at)`
- **FD**：`dataset_id → 其余`；`(project_id, name) → dataset_id`（`uk_ds_name`）。
- **3NF**：不存 `project_name`、不存 `version_count` / `issue_count` 之类派生统计（这些由 `v_project_overview` / 聚合查询算出）。**若把「数据集下版本数」写进 `dataset.version_count`，就从「单列冗余」升级为「跨表聚合冗余」，一致性成本成倍上升**——本项目只在 `dataset_version` 上保留 3 个**单表内可重算**的受控冗余列（§5），刻意不引入第二层聚合冗余。

#### ⑦ `dataset_schema(schema_id, dataset_id, field_name, field_type, required, allowed_values)`
- **FD**：`schema_id → 其余`；`(dataset_id, field_name) → 其余`（`uk_schema_field`）。
- **3NF 关键点**：`allowed_values` 是**逗号分隔的字符串**（如 `car,pedestrian,bicycle,traffic_light,none`）。严格地说，「一个字段有多个合法值」是多值事实，如果单独建表 `field_allowed_value(dataset_id, field_name, value)` 才更「纯粹」。这里保留分隔串的理由是：
  1. 它是**受控字典**（数量 ≤ 20，只整体读写、不单独增删一个枚举值）；
  2. 它的消费方式是 `FIND_IN_SET(label, allowed_values)`（`enum` 与 `referential_integrity` 规则都这么用），不需要与外部表 JOIN；
  3. 拆表会让每次质检多一层 JOIN（8000+ 样本 × 规则 × 值列表），而收益为零。
- **诚实评估**：这是**本库唯一一处「非原子取值」**，属于「受控字典串」的工程折中。如果答辩要求严格 1NF，可给出的等价拆分方案是 `field_allowed_value` 表 + 应用层物化成串；但不建议现场改（会牵动 `enum`/`referential_integrity` 两条规则与 2 个过程分支）。
- `field_type` 用 `ENUM('string','number','json','label')` 而非自由文本，使「字段类型」成为受约束的原子值。

#### ⑧ `quality_rule(rule_id, dataset_id, rule_name, rule_type, field_name, params, severity, enabled, threshold)`
- **FD**：`rule_id → 其余`。
- **3NF 检查（重点）**：`params`（JSON 文本）与 `threshold`（文本）**是否构成冗余**？
  - `threshold` 看似与 `params` 语义重叠（例如 `class_imbalance` 的占比下限既可在 `params` 里给，也可在 `threshold` 给）。设计上做了**职责切分**：`params` 承载「结构性参数」（`range` 的 `{min,max}`、`json_format` 的必填键数组、`enum` 的取值列表），`threshold` 承载「单一数值阈值」（`class_imbalance` 的占比 %，空值时过程内 `COALESCE(NULLIF(threshold,''),'5')` 兜底 5%）。两者**不是同一事实的两次存储**（一个是 JSON 结构、一个是带兜底默认的标量），因此不构成 3NF 意义上的冗余。
  - `enabled` 与 `severity` 都是规则的**自身属性**（同一规则类型在不同数据集可以有不同严重度），不存在 `rule_type → severity` 的依赖。
- **为什么 `rule_type` 从 5 类扩到 8 类仍然是一列而不是「规则类型表 + 外键」**：8 个取值是**封闭集合**（每个取值对应 `sp_run_quality_check` 里的一段固定 SQL 分支），不是业务可扩张的数据；如果用维表，新增类型仍需改过程——那就成了「假灵活性」。用 `ENUM` + `ck_rule_type` 双保险，既保证合法性又避免 JOIN。

### 3.3 导入与版本快照组（4 表）

#### ⑨ `import_batch(batch_id, dataset_id, operator_id, status, file_count, record_count, issue_count, error_msg, created_at)`
- **FD**：`batch_id → 其余`。
- **3NF 关键点**：`file_count`、`record_count`、`issue_count` 是**聚合值的缓存**（`file_count = COUNT(import_file)`、`record_count = COUNT(sample_record)`、`issue_count` = 预检异常条数）。严格按 3NF，它们不该存在（可由聚合算出）。保留理由见 §5.2：这三个数字是**批次列表页的筛选/排序与状态机判定依据**（`checked` → `imported` 的门禁），每次列表查询都 `COUNT(*)` 两个表不可接受，且它们的值域是**瞬时态**（批次是一次性生命周期对象，不追求跨批次长期一致）。
- 注意：`issue_count` 这里的语义是「预检异常数」，与 `quality_issue` 的正式异常（质检产出）**不是同一事实**，不构成冗余；两者在页面上分别展示为「预检问题数」与「质检异常数」。

#### ⑩ `import_file(file_id, batch_id, filename, checksum, row_count, is_valid, content, rows_json)`
- **FD**：`file_id → 其余`；`checksum → file_id`（`uk_file_checksum`）。
- **1NF 讨论（重要）**：`content`（原始 CSV 全文 `MEDIUMTEXT`）与 `rows_json`（解析行数组 `LONGTEXT`）在经典 1NF 下是「非原子大文本」。本项目的定位是：**它们不是业务属性，而是「原始证据 + 解析暂存区」**：
  - `checksum` 是业务维度（幂等键、唯一索引），`rows_json` 只在 `sp_create_version_from_batch` 里被 `JSON_TABLE` 展开一次，展开后即弃（样本落到 `sample_record` 的标准列上）；
  - `content` 保留原始文本用于「异常文件下载」「审计取证」，只读、不参与任何连接与条件过滤；
  - 真正需要查询的维度（`sample_no`/`label`/`bbox_json`/`numeric_value`）**全部列化**在 `sample_record` 上。
  → 结论：**业务关系模式（`sample_record`）是 1NF 的**；`import_file` 的两个大文本列是「文档型附属产物」，属于受控的非规范化存储，边界清晰（不参与 JOIN / 不做维度）。
- **3NF**：`row_count` 是 `json_length(rows_json)` 的缓存值，理由同 ⑨（批次列表要展示行数）。

#### ⑪ `dataset_version(version_id, dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, quality_score, published_at, created_by, created_at)`
- **FD**：`version_id → 其余`；`(dataset_id, version_no) → version_id`（`uk_ds_verno`）。
- **3NF 分析**：
  - `parent_version_id` 是自引用外键（版本演进树），不是「冗余存父版本的 version_no」——若要展示父版本号，联表或 `v_version_overview` 解决，**不冗余存储**。
  - `status`/`published_at` 的关系由 `ck_ver_time` 约束（`released ⇔ published_at IS NOT NULL`，`archived` 例外），这是**列间一致性约束**而非函数依赖冗余（`published_at` 不是由 `status` 推导出来的值，它记录的是「何时发布」这一事实）。
  - `sample_count`、`issue_open_count`、`quality_score` 三列是受控冗余 → §5.1。
- **3NF 与「快照」的关系**：`dataset_version` 本身**不含样本属性**，样本内容是 `sample_record` 的 1:N 快照行；版本表只存「版本级元数据」，所以「版本不可变」不等于「版本表要复制样本信息」。

#### ⑫ `sample_record(sample_id, version_id, sample_no, image_path, label, numeric_value, bbox_json, is_valid)`
- **FD**：`sample_id → 其余`；`(version_id, sample_no) → sample_id`（`uk_sample_no`）。
- **3NF 关键点 1**：不存 `dataset_id`！虽然「样本属于哪条数据集」可以通过 `version_id → dataset_id` 推导（`version_id → dataset_id` 在 `dataset_version` 上成立），但本表**故意不冗余 `dataset_id`**——这正是 3NF「消除传递依赖」：`sample_record.version_id → dataset_version.dataset_id` 是一条传递链，若在 `sample_record` 再存一份 `dataset_id`，就产生了「非主属性经 `version_id` 传递依赖」的冗余。所有需要 `dataset_id` 的地方（视图、过程、AI 问数）都通过 JOIN 拿到。
- **3NF 关键点 2**：`numeric_value`（冲刺新增）是**单值标量**（`DECIMAL(12,4)`），把「数值型字段」建模为通用列而不是为一堆业务数值（confidence、score、area…）各加一列，避免「宽表 + 大量 NULL」；业务语义放在 `dataset_schema` 的字典里（唯一一处描述），符合 3NF「同一事实只存一处」。
- **1NF 关键点**：`bbox_json` 是 `JSON` 类型，MySQL 保证其为合法 JSON 文档（结构不合法时无法入库），且只整体读写、不参与 `WHERE/JOIN`（`json_format` 规则通过 `JSON_CONTAINS_PATH`/`JSON_TABLE` 在库内校验其键完整性）——见 §6.1 的边界论证。

#### ⑬ `quality_issue(issue_id, version_id, rule_id, sample_no, severity, status, detail, repaired_in_version_id, detected_at)`
- **FD**：`issue_id → 其余`。
- **3NF 关键点（很值得讲）**：本表**不存 `label`/`numeric_value` 等样本取值**，也不存 `rule_name`/`rule_type`。异常只记录「哪条规则在哪个版本的哪个样本上命中，命中时怎么描述」，样本与规则的属性通过 `sample_no`（+`version_id`）与 `rule_id` 联表获取。**若为了列表展示方便把 `rule_name`/`rule_type` 抄进 `quality_issue`**，那么规则改名/换类型后历史异常就与规则表不一致（且 `rule_breakdown` 的统计口径会出现两份来源）。现状：`v_quality_summary` 用 JOIN 做聚合，`rule_breakdown` 用 `JOIN quality_rule` 生成，**唯一来源仍是 `quality_rule`**。
- `severity` 在这里是**异常实例的严重度**（来自规则，但允许后续人工调整场景），并非纯粹冗余：它是「命中时的严重度快照」，与 `quality_rule.severity` 的关系类似「历史快照 vs 当前配置」。→ §5.3 列为**受控冗余（快照型）**。
- `ck_issue_fix` 保证 `(status='repaired') = (repaired_in_version_id IS NOT NULL)`：这是把「两列之间的等价关系」下沉为库层 CHECK，**用约束代替冗余标记位**（不用再加一个 `is_repaired` 布尔列）。

#### ⑭ `repair_record(repair_id, from_version_id, to_version_id, issue_id, operator_id, repair_detail, created_at)`
- **FD**：`repair_id → 其余`；`issue_id → repair_id`（`uk_repair_issue`，一条异常只修一次）。
- **3NF**：`from_version_id` 与 `to_version_id` 都是**两个不同的角色**（源/目标），不是同一事实的重复；不存在「源版本号」冗余（版本号查 `dataset_version`）。

#### ⑮ `sample_record_hist(hist_id, sample_id, version_id, repair_id, field_name, old_value, new_value, changed_at)`
- **FD**：`hist_id → 其余`。
- **3NF / 1NF 讨论**：这是一个「行式变更日志」（`field_name` + `old_value` + `new_value`），本质是 EAV 的**窄变体**。它**故意不是宽表**（不是 `label_before, label_after, numeric_before, numeric_after...`）——因为变更字段集合是可扩张的，宽表会导致大量 NULL 且每加字段改 DDL。
  - `old_value`/`new_value` 存 `TEXT`（文本化）：不同字段（`label` 是 `varchar(32)`、`numeric_value` 是 `decimal(12,4)`、`bbox_json` 是 `json`）混在一列，类型上必然文本化。这是「日志表」的常规取舍，代价是无法做数值比较——如果需要按数值型变更做统计，就从 `repair_record` + `sample_record` 的当前值推导，而不是解析 `old_value`。
  - `version_id` 与 `sample_id` 同时存在：`sample_id → version_id` 是可推导的（样本属于哪个版本），但这里 `version_id` 是**查询维度**（`idx_hist_version(version_id, repair_id)`），保留它是为了「按版本查变更历史」走索引而不必 JOIN `sample_record`。→ 属**受控冗余（索引维度冗余）**，见 §5.4。

### 3.4 质检与修复溯源组已在 ⑬⑭⑮ 覆盖（`quality_issue` / `repair_record` / `sample_record_hist`）

### 3.5 实验与指标组（2 表 + 新增 2 表）

#### ⑯ `experiment(experiment_id, project_id, version_id, name, description, status, created_by, created_at)`
- **FD**：`experiment_id → 其余`；`(project_id, name) → experiment_id`（`uk_exp_name`）。
- **3NF 关键点**：不存 `dataset_name`/`version_no`/`project_name`/`created_by_name`（全靠外键 + 视图 `v_experiment_overview` 联表）。**这条在冲刺后更重要**：因为冲刺引入了 `experiment_version`（多版本绑定），如果此刻再想把「版本号」冗余进实验表，就会立刻出现「一个实验对应多行版本号」的不可能表达。
- `version_id` 保留为「主版本（兼容列）」的取舍 → §4.1.3。

#### ⑰ `experiment_metric(experiment_id, metric_name, split, metric_value)`
- **FD**：`(experiment_id, metric_name, split) → metric_value`。
- **2NF / 1NF 双料示范**：这是「把一列一个指标」的宽表（`accuracy DECIMAL, f1 DECIMAL, map50 DECIMAL, ...`）改成**行式**（1NF 要求的「同域原子化 + 无重复组」的工程实现）。`metric_value` 完全依赖三列组合：缺 `split` 会把 train/val/test 三个值挤在一次写入里（多值 → 违反 1NF），缺 `metric_name` 会退化成宽表。加新指标（如 `mAP50_95`）= `INSERT` 一行，**无需 DDL**。

#### ⑱ `quality_check_run(run_id, version_id, dataset_id, score, sample_total, distinct_issue_samples, issue_count, rule_breakdown, triggered_by, run_at)`（**冲刺新增**）
- **FD**：`run_id → 其余`。
- **3NF 分析**：为什么 `dataset_id` 也在表里？`version_id → dataset_id` 是可推导的（`dataset_version.dataset_id`）。保留 `dataset_id` 的理由：① 质检运行记录是**按数据集维度**看趋势/看「哪些数据集长期未质检」（`quality_check_run.dataset_id` + `run_at`），AI 问数 `` LEFT JOIN quality_check_run q ON q.dataset_id = d.dataset_id `` 直接用；② `fk_qcr_dataset`（CASCADE）保证数据集删除时运行记录随之清理。→ 属**受控冗余（查询维度冗余）**，见 §5.4。
- **关键区分**：`score` / `sample_total` / `distinct_issue_samples` / `issue_count` 是**运行时刻的度量快照**，不是「可随时重算的缓存」——它们记录的是**那次运行的事实**（哪怕后来样本被修复、异常被豁免，历史运行的数字不应改变）。这与 `dataset_version.quality_score`（始终代表「当前」）语义不同，两者的分工正是 §4.3 的主题。
- `rule_breakdown` 是 JSON（`{rule_type: count}`）→ §4.4 论证其边界。

#### ⑲ `experiment_version(experiment_id, version_id, purpose)`（**冲刺新增**）
- **FD**：`(experiment_id, version_id) → purpose`。
- **2NF**：`purpose` 依赖**整键**——同一个 `version_id` 在实验 A 里可能是 `train`、在实验 B 里可能是 `val`（所以不依赖 `version_id`）；同一个实验里不同版本用途不同（所以不依赖 `experiment_id`）。**完全函数依赖成立**。
- **3NF**：无传递依赖（`purpose` 是 `ENUM` 封闭集合，不指向另一张表）。
- 详细取舍 → §4.1。

#### ⑳ `experiment_config(experiment_id, hyperparams, random_seed, environment, code_version, created_at)`（**冲刺新增**）
- **FD**：`experiment_id → 其余`（1:1，`experiment_id` 既是主键又是外键）。
- **3NF**：所有属性直接依赖主键；`hyperparams` 为 JSON 文档（内部键如 `lr`/`epochs`/`batch_size` 属「实验自描述参数」，不参与关系连接）→ §6.1。
- 详细取舍 → §4.2。

---

## 4. 冲刺新增设计的四项规范化取舍（重点）

### 4.1 `experiment_version`：M:N 拆表，消除「多版本重复」

#### 4.1.1 问题是什么

基线 `experiment` 只有 `version_id` 一列（单值）。PRD R6 要求「一个实验可以绑定多个数据集版本并标注用途（train/val/test/baseline）」。若不拆表，只有三种走法，各自都有硬伤：

| 方案 | 做法 | 问题（用范式语言说） |
|------|------|----------------------|
| A. 加列 | `experiment` 加 `train_version_id` / `val_version_id` / `test_version_id` | ① **违反 1NF**：同一个「版本」概念被拆成 3 个同域列（重复组）；② 只能绑定每类 1 个版本，多 train 版本无法表达；③ 每增一个用途要改 DDL |
| B. 版本串存一列 | `experiment.version_ids VARCHAR(200)` 存 `'1,2,3'` | ① **违反 1NF**（一列多值）；② 无法建外键（`fk` 只能指向单列，`1,2,3` 里填错一个查不出来）；③ 无法按版本反查实验（`WHERE version_ids LIKE '%2%'` 会误命中 `12`/`20`）；④ 无法标注每个版本的 `purpose` |
| C. 重复实验行 | 同一实验按版本插多行 `experiment` | ① **违反 2NF/3NF**：`experiment.name` 只依赖「实验」本身，却被 `version_id` 重复携带 → 同一实验 `name`/`description`/`status` 多份拷贝，改名要改 N 行（**更新异常**）；② `uk_exp_name(project_id,name)` 直接冲突（同名无法多行）；③ `experiment_metric` 会按行打散，指标无法汇总 |

#### 4.1.2 正确解法：把 M:N 关系物化成独立关系模式

```
experiment(experiment_id, project_id, name, description, status, created_by, created_at)
dataset_version(version_id, dataset_id, version_no, ...)
experiment_version(experiment_id, version_id, purpose)     ← 关系模式，PK 为两端组合
```

- **函数依赖**：`(experiment_id, version_id) → purpose`，`purpose` 完全依赖于整键（§3.5 ⑲）。
- **消除的冗余**：实验的名称/描述/状态/指标只存**一份**（在 `experiment`），无论绑定几个版本；`experiment_metric` 的指标天然按实验聚合，不再被版本切碎。
- **范式收益换算**：原来 C 方案的「一个实验 N 个版本 → N 行 `experiment`」的冗余度是 `N 倍`；拆表后是「1 行实验 + N 行关联」，冗余度 1（关联表只多存一个 `purpose` 属性，而它本身是这次关系的事实）。
- **多值依赖（4NF）视角**：冲刺后实验同时有两个「独立的多个」——多个版本（`experiment_version`）与多个指标（`experiment_metric`）。若把它们放一张表（`experiment_version_metric`），就会出现 `experiment_id →→ version_id` 与 `experiment_id →→ metric_name` 两个独立多值依赖 → **违反 4NF**，行数会爆炸成 `|版本| × |指标|`。拆成两张关联表后两者正交，这才是「版本 × 指标」不产生笛卡尔积的正确建模。（这也是答辩容易被问到的点：**为什么指标不复用到 `experiment_version` 上**——因为指标是「实验 × 指标 × split」的事实，与版本绑定是两件事。）

#### 4.1.3 `experiment.version_id` 为什么保留（兼容列的定位与风险）

保留它，但不是把它当「绑定关系的唯一真相」，而是定义成**「主版本」业务语义**：

1. **语义独立**：每个实验**必须有**一个主版本（`PRD` 的「实验由单版本扩展为多版本」，但「主版本」这个概念仍然要存在，用于血缘主链、默认对比基线）；
2. **物理保证**：`fk_exp_version` 保证主版本一定是个真实存在的版本；创建实验的接口在同一事务里先写 `experiment.version_id = bindings[0].version_id`，再写全部 `experiment_version` 行（`backend/app/api/v1/experiments.py::create_experiment`，L57–L112），**主版本必然是绑定集合的第一个元素**；
3. **兼容既有读路径**：`v_experiment_overview`、`v_lineage_edge` 等既有对象依赖 `experiment.version_id`；`v_lineage_edge` 的 `used_by` 边本冲刺已改读 `experiment_version`（`13_sprint_enhance.sql` L225–L234），即**血缘已以关联表为准**，`experiment.version_id` 不再充当血缘来源；
4. **风险与边界（如实记录）**：`experiment.version_id` 与 `experiment_version` 之间存在「应该始终包含」的一致性条件，目前由「创建时同事务写入 + 无删除/修改绑定的接口」保证；若将来开放「解绑」操作，必须同时约束「不许解绑主版本」，否则会出现「主版本指向未绑定版本」的悬挂语义。这是一处**受控冗余（关系冗余）**，不是全冗余——它是 §5 的受控冗余清单成员。

### 4.2 `experiment_config`：1:1 垂直拆分，避免主表宽表 NULL

#### 4.2.1 为什么不把 4 个复现信息列直接加进 `experiment`

| 维度 | 方案 A：`experiment` 加 4 列 | 方案 B：拆 `experiment_config`（采用） |
|------|-----------------------------|----------------------------------------|
| NULL 密度 | `experiment` 现有 2 条数据全部无复现信息 → 4 列全 NULL（**宽表 + 稀疏**） | 没有 config 的实验就**没有那一行**，物理成本为 0 |
| 语义归属 | 复现信息是「实验的可选补充」，`experiment` 的 `NOT NULL` 列不多，但 `SELECT *` 会把 JSON 大字段拖出来 | 主表保持「一行一实验」的轻量元数据；`hyperparams` 只在实际需要时 JOIN |
| 事实分离 | 属于「运行环境」事实，与「实验登记」事实混在一起 | 1:1 关系，独立事实表；将来若支持「同一实验多次重跑不同超参」，可平滑扩展为 1:N（把主键改成 `(experiment_id, run_seq)`），**不影响实验主表** |
| 幂等/审计 | 混合 | 「有没有填复现信息」= 「有没有这一行」，判断无需检查 4 个 NULL 组合 |

#### 4.2.2 范式视角

- 拆表后 `experiment_config` 的 FD 是 `experiment_id → hyperparams, random_seed, environment, code_version, created_at`：1:1 关系用「子表主键兼外键」表达（`fk_ec_exp`，`ON DELETE CASCADE`），满足 2NF/3NF。
- **这属于「垂直分区（vertical partitioning）」，不属于反规范化**：垂直拆分不复制任何列、不引入冗余，只是把「访问频度不同 / 可空性不同」的属性族分开。范式层面它是中性的（既不改善也不破坏 3NF），但显著改善**NULL 密度与 I/O**。
- **代价**：查「实验 + 复现信息」需要 JOIN（1:1，走主键，代价可忽略）；「没有 config」的判断要多一张表的存在性检查。这些代价远小于宽表 NULL 的存储与 `SELECT *` 的拖累，因此采用拆表。

### 4.3 `quality_check_run`（历史）与 `dataset_version.quality_score`（当前值）：一对「历史 vs 现状」的受控冗余

#### 4.3.1 两张表各自解决什么

- `quality_check_run`：**每次质检的运行事实**（一次一条），含 `score/sample_total/distinct_issue_samples/issue_count/rule_breakdown/triggered_by/run_at`。
- `dataset_version.quality_score`：**当前最新得分**（一个版本一个数），供列表/门禁/趋势图直接读，不用 `ORDER BY run_id DESC LIMIT 1` 子查询。

#### 4.3.2 为什么允许这处冗余（四条门槛全部满足）

| 门槛 | 本项目的满足方式 |
|------|------------------|
| ① 可确定性重建 | `fn_quality_score(version_id)` 是**唯一口径**：`(样本总数 − open 异常去重样本数) / 样本总数 × 100`，空版本返回 `100.00`，`waived` 不计入。冗余列可随时 `UPDATE dataset_version SET quality_score = fn_quality_score(version_id)` 重建。 |
| ② 库层保证写入 | 触发器 `trg_qcr_after_insert`（`AFTER INSERT ON quality_check_run`）→ `UPDATE dataset_version SET quality_score = NEW.score`。**不是应用层「记得同步」**，因此任何写 `quality_check_run` 的路径（手动质检、修复后自动复检）都会自动回写。 |
| ③ 读频优势 | 版本列表、发布门禁、仪表盘、AI 问数都要「当前分」；若每次走子查询/窗口函数，成本随 `quality_check_run` 增长而增长（趋势图要扫全表）。 |
| ④ 明确的不可篡改边界 | `trg_version_before_update`（本冲刺重定义）把 `quality_score` 纳入保护：`OLD.status IN ('released','archived')` 时不可变。→ 已发布版本的分数**不能被静默改写**，这正是评分可信的前提。 |

#### 4.3.3 冗余的代价与已知边界（如实记录）

- **代价 1（一致性窗口）**：`quality_score` 与 `quality_check_run` 的最新一条在**同一事务**内更新（触发器和 `INSERT` 同属 `sp_run_quality_check` 的 `START TRANSACTION … COMMIT`），因此不存在「写了一半」的中间态。若直接 `DELETE FROM quality_check_run`（未经过程），回写不会反向发生 → 这是**必须通过过程/接口改分数**的原因；`quality_check_run` 只有应用账号的 DML 权限、没有对外接口。
- **代价 2（防篡改与回写的张力）**：`released`/`archived` 版本既要保护 `quality_score`（不被篡改），又要在复检时刷新分数——两个目标在同一列上冲突。当前实现在**触发器层面优先防篡改**：因此 `sp_run_quality_check` 只能对 **`draft` 版本**成功执行（对已发布版本会在 `DELETE quality_issue`/`INSERT quality_issue`/回写 `quality_score` 任一处被 `trg_issue_before_*`、`trg_version_before_update` 以 `SQLSTATE '45000'` 拦截，过程因 `EXIT HANDLER … ROLLBACK; RESIGNAL` 整体回滚，接口返回 409）。**这与业务闭环是一致的**：质检应在发布前完成，发布后要改数据必须走「修复 → 生成新 draft 版本 → 复检 → 重新发布」的链路（`repair_record` 的 `from/to_version_id` 正是为此设计）。*（该结论由触发器条件与过程写路径静态推导得出，建议 QA 在实验三场景 4 的并发脚本中补一条实测证据。）*
- **代价 3（快照列 vs 当前列的语义混淆风险）**：`quality_check_run.distinct_issue_samples` 是**运行时刻**的值，`dataset_version.issue_open_count` 是**当前**值（由 `trg_issue_after_*` 实时维护），二者在「异常被豁免/被修复但未重跑质检」时会不同。文档与接口必须显式区分：趋势用 `quality_check_run`，当前门禁用 `fn_quality_score` / `dataset_version.quality_score` / `issue_open_count`。

#### 4.3.4 反例对比（如果不允许这处冗余会怎样）

- 只保留 `quality_check_run`：列表页 `SELECT v.*, (SELECT score FROM quality_check_run q WHERE q.version_id=v.version_id ORDER BY run_id DESC LIMIT 1)` —— 相关子查询，每行一次索引下探 + 排序；1000 个版本即 1000 次排序，且「没有质检记录的版本」要 `LEFT JOIN` 兜底（现用 `COALESCE(score,100.00)`）。→ 读放大。
- 只保留 `dataset_version.quality_score`：没有任何历史，无法做「治理前后对比」「分数趋势」（PRD R9 的核心验收）、`v_quality_score` 视图、AI 问数「哪个版本分数提升最多」全部无法实现。→ 功能缺失。
- 两者并存但用应用层同步：并发/异常路径可能忘记写 → 出现「分数与明细不一致」；本项目用触发器把它变成**结构保证**。

### 4.4 `rule_breakdown` JSON 的适用边界

`quality_check_run.rule_breakdown` 存 `{rule_type: count}`（由 `sp_run_quality_check` 用 `JSON_OBJECTAGG(rt.rule_type, rt.cnt)` 生成），例如 `{"required":5,"unique":2,"class_imbalance":18}`。

**允许用 JSON 的判据（必须全部满足）**：

1. **键集合封闭且枚举化**（8 类 `rule_type`，不自由增长）；
2. **只整体读写**：写入整文档、读取整文档展示（体检报告雷达图）；
3. **不参与 `WHERE / JOIN / ORDER BY` 的维度过滤**——如果要对某类规则过滤/排序/求平均，就应当拆列或走 `quality_issue JOIN quality_rule`（现状正是如此：`v_quality_summary` 从 `quality_issue JOIN quality_rule GROUP BY rule_type` 出发，**不解析 JSON**）；
4. **允许轻微的数据冗余以换取读取便利**（它其实是 `quality_issue` 按 `rule_type` 的聚合快照；可重建：`SELECT r.rule_type, COUNT(*) FROM quality_issue qi JOIN quality_rule r … GROUP BY r.rule_type`）。

**边界上的反例（为什么不把其它维度也塞进 JSON）**：

| 若这样做 | 后果 |
|----------|------|
| 把 `rule_breakdown` 用于 `WHERE` 过滤「某版本 class_imbalance 是否 > 10」 | 必须 `JSON_EXTRACT(rule_breakdown,'$.class_imbalance')`（不能走索引，且 `ONLY_FULL_GROUP_BY`/函数索引缺失时全表扫）；**正确做法**：加 `quality_issue` 索引查询，或新增 `rule_type` 列做物化 |
| 把 `quality_rule.threshold`（数值）塞进 `params` JSON | 阈值需被过程直接比较、需有默认兜底（5%）与可读性 → 单独成列更合适（`threshold` 已单列） |
| 把 `experiment_config.random_seed` 塞进 `hyperparams` | 随机种子是「复现三要素」之一，需要被检索/对比（「哪些实验用了种子 42」）→ 单独成列 `random_seed INT` |
| 把 `experiment_version.purpose` 塞进 JSON 数组 | 需要 `WHERE purpose='test'` 过滤与 `CHECK` 约束 → 必须列化（`ENUM` + `ck_ev_purpose`） |

**结论**：本库对 JSON 的使用是「**只用于自描述的、整体读写的、不参与关系运算的附属文档**」——`bbox_json`（标注框）、`quality_rule.params`（规则结构参数）、`rule_breakdown`（规则命中分布）、`hyperparams`（超参）。凡是**要过滤、要排序、要约束、要被外键引用**的属性，一律列化。这条边界也让 §6 的「1NF 是否被破坏」有了明确答案。

---

## 5. 受控冗余清单与一致性保障

### 5.1 计数型冗余（单表内可重算）

| 冗余列 | 唯一口径（可重建） | 写入保障 | 不可篡改保护 |
|--------|-------------------|----------|--------------|
| `dataset_version.sample_count` | `SELECT COUNT(*) FROM sample_record WHERE version_id=…` | `trg_sample_after_insert/update/delete` 三个 AFTER 触发器实时重算 | `trg_version_before_update`（released/archived 不可变） |
| `dataset_version.issue_open_count` | `SELECT COUNT(*) FROM quality_issue WHERE version_id=… AND status='open'` | `trg_issue_after_insert/update/delete` ±1 增量维护 | 同上（`issue_open_count` 在保护列表内） |
| `dataset_version.quality_score` | `fn_quality_score(version_id)` | `trg_qcr_after_insert` 回写 `NEW.score` | 同上（**本冲刺新增纳入保护**） |
| `import_batch.file_count` / `record_count` | `COUNT(import_file)` / `COUNT(sample_record)` | 上传与建版本接口/过程内同步写入 | 批次为一次性生命周期对象（无常驻不可变要求） |
| `import_batch.issue_count` | 上传预检（`rows_json`）重算 | 上传接口写入 | 同上 |
| `import_file.row_count` | `JSON_LENGTH(rows_json)` | 上传接口写入 | — |

### 5.2 快照型冗余（历史事实，不可重算，也不应重算）

| 冗余列 | 为什么不可重算 | 备注 |
|--------|----------------|------|
| `quality_issue.severity` | 规则严重度后来可能被调整，但历史异常应按「当时判定的严重度」记录 | 属「命中时快照」 |
| `quality_check_run.score/sample_total/distinct_issue_samples/issue_count/rule_breakdown` | 记录的是「那次运行」的度量；后续数据变化不应改变历史 | 与 `dataset_version.quality_score` 的「当前值」分工明确（§4.3.3 代价 3） |
| `experiment_metric.metric_value` | 指标是「训练产出的事实」，永远不可由库内其它数据推导 | 不是冗余，是唯一来源 |
| `repair_record.from_version_id/to_version_id` | 修复的「从哪到哪」是事实，不可由父链唯一推导 | — |

### 5.3 查询维度冗余（为索引/避免 JOIN 而保留的可推导列）

| 列 | 本可由 | 保留理由 |
|----|--------|----------|
| `quality_check_run.dataset_id` | `dataset_version.dataset_id` | 「哪些数据集长期未质检」按 `dataset_id` 分组 + `run_at` 过滤，走 `fk_qcr_dataset`；`ON DELETE CASCADE` 参与级联 |
| `sample_record_hist.version_id` | `sample_record.version_id` | `idx_hist_version(version_id, repair_id)` 直接按版本查变更历史；`fk_hist_version` 参与级联/引用 |
| `experiment.version_id`（主版本） | `experiment_version` 的第一行 | 「主版本」是一等业务语义；既有视图/接口兼容；创建时同事务写入（§4.1.3） |

> 这三列的共性：**它们都是「外键级的可推导列」**（不是派生计算值），冗余度极低（每行一个 ID），但为查询路径省掉了 JOIN。这类冗余在 3NF 讨论中通常称为「关系冗余」，其风险是「悬挂引用」，由外键 + 唯一约束 + 单向写入路径控制。

### 5.4 受控冗余的总账

| 类型 | 列数 | 一致性机制 |
|------|------|-----------|
| 计数型 | 7 列（`dataset_version.sample_count`/`issue_open_count`/`quality_score`、`import_batch.file_count`/`record_count`/`issue_count`、`import_file.row_count`） | 触发器实时维护 / 过程内同步写 / 上传接口写 |
| 快照型 | 5 组（`quality_issue.severity`、`quality_check_run` 的 5 个度量列、`experiment_metric.metric_value`） | 只写一次，不可变（`repair_record`/`sample_record_hist` 由 BEFORE 触发器封死改删） |
| 查询维度 | 3 列（`quality_check_run.dataset_id`、`sample_record_hist.version_id`、`experiment.version_id`） | 外键 + 单向写入 |
| 聚合快照 | 1 列（`quality_check_run.rule_breakdown`） | 由 `quality_issue JOIN quality_rule` 可重建，仅整体读写 |

**一句话总结**：本库的「非 3NF 之处」全部**登记在案、口径唯一、库层维护、可被重建或按语义不可变**，没有一处是「随手多存一列」。这就是受控冗余与脏冗余的区别。

---

## 6. 常见质疑与回答（防答辩被问倒）

### 6.1 「JSON 列是不是违反 1NF？」

- **严格经典 1NF**：一个属性不可再分。JSON 文档内部有键值结构，形式上「可分」。
- **本项目的口径**：把 **JSON 列视为「复合域（composite domain）的原子值」**——与 `DATE`（含年/月/日）、`DECIMAL`（含整数位/小数位）在概念上没有区别：它们在物理上由多个部分构成，但数据库把它们当作一个不可再拆的取值单元，可以比较、可以存取。MySQL 的 `JSON` 类型保证文档始终合法（`JSON_VALID`），并且库内函数（`JSON_CONTAINS_PATH`、`JSON_TABLE`、`JSON_EXTRACT`）可以在**库内**而不是应用层对其校验与展开——这正是「让数据留在数据库」的价值。
- **守住边界的证据**：凡是需要关系运算的属性都已列化（`severity`、`status`、`purpose`、`rule_type`、`metric_name`、`split` 全是列）；JSON 只出现在「自描述文档」位置（`bbox_json`、`params`、`rule_breakdown`、`hyperparams`），`json_format` 规则用 `JSON_TABLE(r.params,'$[*]')` + `JSON_CONTAINS_PATH` 在库内校验 `bbox_json` 的必填键——**校验下沉到库，而不是丢给应用层**。
- **明确的例外声明**：`dataset_schema.allowed_values`（逗号分隔串）是本库**唯一一处非原子取值**，理由是受控字典 + `FIND_IN_SET` 消费（§3.2 ⑦），已在文档中标注为「工程折中」。

### 6.2 「`dataset_version` 既有 `issue_open_count` 又有 `quality_score`，会不会三个分数口径打架？」

本库有 **3 个口径**，彼此有明确定义并已在文档/接口区分：

| 口径 | 定义 | 用途 | 载体 |
|------|------|------|------|
| 质量得分（主口径） | `(样本总数 − open 去重异常样本数) / 样本总数 × 100` | 体检报告总分、发布门禁、趋势 | `fn_quality_score()` / `dataset_version.quality_score` / `quality_check_run.score` |
| 异常条数率（明细口径） | `open 异常条数 / 样本总数 × 100` | 明细展示、异常分级统计 | `fn_issue_rate()` / `v_quality_dashboard.issue_rate_pct` |
| 异常条数 | `COUNT(*) WHERE status='open'` | 门禁阈值、列表角标 | `dataset_version.issue_open_count` |

三者**不会互相推导**：一个样本命中 2 条规则时，去重口径少算 1 次（得分更高），条数口径多算 1 次——PRD 的验收例子（100 样本 / 3 个异常样本 / 其中 1 个命中 2 条规则 → 得分 97.00%、条数率 96.00%）正是用来证明两个口径**不可混用**。**唯一主口径写在函数里（`fn_quality_score`），不允许在前端/SQL 各处重算**——这是「消除多口径冗余」的库层手段。

### 6.3 「为什么 `quality_issue` 要 `sample_no` 而不是 `sample_id`？」

- `sample_no` 是**业务编号**（版本内唯一，`uk_sample_no(version_id, sample_no)`），`sample_id` 是物理主键。异常表记录业务编号的价值：① 跨版本比对（同一 `sample_no` 在 V1.0 与 V1.1 是两行 `sample_record`，但「同一个样本」的语义连续）；② `sp_run_quality_check` 的检测是**集合式 `INSERT … SELECT`**，直接产出 `sample_no`，不需要回查 `sample_id`；③ 样本级影响追踪以 `sample_no` 为锚点（`v_impact_sample`，`idx_issue_sample`）。
- **代价**：`quality_issue.sample_no` 不是外键（不能指向 `sample_record` 的复合唯一键 `(version_id, sample_no)`… 实际上 MySQL 可以建，但会引入额外的索引与写入开销）。这就是「用业务键换取跨版本语义 + 集合式写入效率」的取舍，属于**受控的业务键引用**（有 `idx_issue_sample` 支撑反查）。
- 若严格从 3NF 看：`sample_no` 与 `version_id` 一起能定位 `sample_record` 一行，是**复合候选键的引用**（不是单列外键），属于「用复合业务键替代代理键」的常规做法，不产生冗余列。

### 6.4 「`sample_record_hist` 是 EAV，算不算违反 1NF？」

EAV（Entity-Attribute-Value）违反 3NF 的典型问题是「一个属性一个行」导致的**类型混杂 + 无法约束**。本表的定位是**变更日志（append-only log）**，不是「实体的属性存储」：
- 实体真身仍是 `sample_record`（强类型列：`label varchar(32)`、`numeric_value decimal(12,4)`、`bbox_json json`）；
- 日志表只记录「哪个字段、从什么值变成什么值、谁在什么时候、因为哪次修复」，属于**事件流**，天然是「字段名 + 前后值」三列结构；
- 强类型约束并未丢失：值从 `sample_record` 写入时来自强类型列，且日志不可改不可删（`trg_hist_before_update/delete`）。
→ 结论：**日志表的「行式」不是 EAV 反模式，而是事件建模**；若真要做「按字段统计变更次数」，`GROUP BY field_name` 完全可用（且 `field_name` 只有 5 个可能值）。

### 6.5 「为什么不把 `v_*` 视图做成物化表？物化表不也破坏范式？」

视图是「派生关系的定义」，其本身不占存储、不产生冗余，只是**查询口径的封装**（`v_quality_score`、`v_impact_sample` 等 13 个视图都是基表的投影/聚合）。若将来要做物化（MySQL 侧用汇总表 + 触发器），就会引入新的受控冗余，必须重新过一遍 §5 的四条门槛。**现状：13 个视图全部是普通视图，零物化，零冗余**（除 `quality_check_run` 的 `rule_breakdown` 这一类「运行快照」外）。

---

## 7. 候选键汇总（3NF 判定用的完整键信息）

| 表 | 候选键 | 主键（选定） |
|----|--------|--------------|
| `sys_user` | `{user_id}`、`{username}` | `user_id` |
| `project` | `{project_id}`、`{owner_id, name}` | `project_id` |
| `project_member` | `{project_id, user_id}` | 同 |
| `audit_log` | `{audit_id}` | `audit_id` |
| `audit_log_archive` | `{audit_id}`、`{audit_id, created_at}` | `(audit_id, created_at)`（含分区键） |
| `dataset` | `{dataset_id}`、`{project_id, name}` | `dataset_id` |
| `dataset_schema` | `{schema_id}`、`{dataset_id, field_name}` | `schema_id` |
| `quality_rule` | `{rule_id}` | `rule_id` |
| `import_batch` | `{batch_id}` | `batch_id` |
| `import_file` | `{file_id}`、`{checksum}` | `file_id` |
| `dataset_version` | `{version_id}`、`{dataset_id, version_no}` | `version_id` |
| `sample_record` | `{sample_id}`、`{version_id, sample_no}` | `sample_id` |
| `quality_issue` | `{issue_id}` | `issue_id` |
| `repair_record` | `{repair_id}`、`{issue_id}` | `repair_id` |
| `sample_record_hist` | `{hist_id}` | `hist_id` |
| `experiment` | `{experiment_id}`、`{project_id, name}` | `experiment_id` |
| `experiment_metric` | `{experiment_id, metric_name, split}` | 同 |
| `quality_check_run` | `{run_id}` | `run_id` |
| `experiment_version` | `{experiment_id, version_id}` | 同 |
| `experiment_config` | `{experiment_id}` | 同 |

**BCNF 检查**：全部 20 表的每个决定因素都是候选键（唯一键与主键都是候选键，`audit_log_archive` 的 `audit_id` 亦为候选键），**因此全库满足 BCNF**（3NF 的严格加强版）。
**4NF 检查**：唯一潜在的多值依赖冲突点是「实验 ↔ 多版本 × 多指标」，已通过拆成 `experiment_version` 与 `experiment_metric` 两张独立关联表消除（§4.1.2）。**其余表不含相互独立的多值依赖**。

---

## 8. 反例总表（若不做规范化会怎样）

| 若不规范 | 具体错误做法 | 违反 | 后果（可观察的 bug） |
|----------|--------------|------|---------------------|
| 实验多版本 | `experiment.version_ids='1,2,3'` | 1NF | 无法建外键；`LIKE '%2%'` 误命中 `12`；无法标注 `purpose` |
| 实验多版本 | `train_version_id/val_version_id/test_version_id` | 1NF（重复组） | 每类只能绑 1 个；加用途改表 |
| 实验多版本 | 同一实验按版本插多行 | 2NF/3NF | 实验名/描述多份拷贝，改名改 N 行；`uk_exp_name` 冲突 |
| 指标宽表 | `experiment(accuracy, f1, map50…)` | 1NF | 加指标改 DDL；稀疏 NULL；`split` 无法表达 |
| 复现信息 | `experiment` 加 4 个可空列 | 非范式错误，但**宽表稀疏** | `SELECT *` 拖 JSON；「是否填过复现信息」判断复杂 |
| 冗余姓名 | `experiment.created_by_name` | 3NF（传递依赖） | 用户改名后历史不一致 |
| 冗余规则名 | `quality_issue.rule_name/rule_type` | 3NF | 规则改名后历史异常统计与规则表打架；`rule_breakdown` 出现两个来源 |
| 冗余 `dataset_id` | `sample_record.dataset_id` | 3NF（传递依赖：`version_id → dataset_id`） | 样本与版本的数据集可能不一致，无人能发现 |
| 无唯一约束 | 无 `uk_ds_verno` | —（键约束） | 同一数据集下出现两个 `V1.0`，版本树断裂；「最新版本」查询结果不稳定 |
| 无 CHECK | 无 `ck_issue_fix` | —（完整性） | 出现 `status='open'` 但 `repaired_in_version_id` 有值 → 修复页显示错乱 |
| 无触发器 | `sample_count` 靠应用层维护 | —（一致性） | 并发导入后计数漂移，发布门禁（`sample_count>0`）误判 |
| 打分不自锁 | `quality_score` 不在 `trg_version_before_update` 保护内 | —（可信性） | 已发布版本分数可被静默改写，体检结论不可信 |

---

## 9. 结论

1. **全库 20 张基表满足 1NF、2NF、3NF（并满足 BCNF）**；3 张复合主键关系表（`project_member`、`experiment_metric`、`experiment_version`）中所有非主属性均完全函数依赖于整键，无部分依赖。
2. **冲刺新增的三张表都把「规范化」当成设计目标而不是事后补救**：
   - `experiment_version` 用 M:N 关系模式消除 `experiment` 的多版本重复，并同时避开 4NF 的「版本 × 指标」多值依赖爆炸；
   - `experiment_config` 用 1:1 共享主键做垂直拆分，避免主表宽表 NULL（垂直拆分不引入冗余，范式中性）；
   - `quality_check_run` 用「运行历史表 + 当前值列」的组合把「历史 vs 现状」两类事实分开，并让当前值成为**由触发器回写、由函数定义唯一口径、可重建**的受控冗余。
3. **受控冗余共 4 类、全部登记在案**（§5.4），每条都满足「可重建 / 库层保证 / 读频优势 / 明确不可篡改边界」四条门槛；冗余列全部带注释，数据字典中逐列标注口径。
4. **JSON 有明确边界**（§4.4、§6.1）：只放自描述的、整体读写的附属文档（`bbox_json`、`params`、`rule_breakdown`、`hyperparams`）；凡是需要 `WHERE/JOIN/ORDER BY/约束/外键` 的属性一律列化。唯一一处非原子串是 `dataset_schema.allowed_values`，已标注为受控工程折中。
5. **已知代价已如实记录**：`experiment.version_id` 与 `experiment_version` 的一致性靠「单向写入 + 无解绑接口」维持；`dataset_version.quality_score` 在 `released`/`archived` 状态下被防篡改触发器锁定，因此**质检只能在 `draft` 阶段执行**（发布后要改数据必须走修复 → 新版本 → 复检 → 重新发布），这一点已与业务闭环（PRD R4/R5）对齐，并在 `docs/技术验收表-K01-K20.md` 的 K09/K19 两行中标注。
