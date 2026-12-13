# 《研数盾》概念模型（E-R 图）与 3NF 关系模式设计说明

![研数盾16表概念模型ER图](./ER图_研数盾16表.png)

> 配套矢量原图：`ER图_研数盾16表.svg`（可直接嵌入 Word/PPT 无损缩放）。

---

## 1. 实体分组与关系梳理（16 张核心业务表 + 1 张审计归档冷表）

围绕“科研项目 → 固定结构标注数据集 → 导入批次 → 不可变版本快照 → 规则质检与修复派生 → 模型实验与指标对比 → 血缘与审计追溯”闭环，系统共设计 16 张业务表（及 1 张冷数据按年分区表 `audit_log_archive`），按职责分为 5 组：

1. **主体与权限组（4 张）**：`sys_user`、`project`、`project_member`、`audit_log`
   - `sys_user` 与 `project` 通过 `project_member` 形成多对多关联，由复合主键 `(project_id, user_id)` 承载项目内 RBAC 角色（`owner` / `editor` / `reviewer` / `viewer`）。
   - `audit_log` 记录版本发布、修复派生、异常豁免、实验创建等关键行为；冷数据按年归档至 `audit_log_archive`（按 `created_at` 做 `RANGE COLUMNS` 分区）。
2. **数据集元数据组（3 张）**：`dataset`、`dataset_schema`、`quality_rule`
   - 每个 `project` 可管理多个 `dataset`，由 `(project_id, name)` 保证项目内数据集名唯一。
   - `dataset_schema` 定义固定 4 列（`sample_no`, `image_path`, `label`, `bbox_json`）的类型、必填项与枚举范围；`quality_rule` 声明 `required` / `unique` / `enum` / `range` / `format` 质检规则。
3. **导入与版本快照组（4 张）**：`import_batch`、`import_file`、`dataset_version`、`sample_record`
   - `import_batch` 与 `import_file` 记录每次 CSV 上传来源与 SHA-256 校验和。
   - `dataset_version` 通过自引用外键 `parent_version_id` 构建版本演进树（如 `V1.0 -> V1.1`），并设正则约束 `^V[0-9]+\.[0-9]+$` 与状态发布时间检查约束。
   - `sample_record` 保存版本级全量样本快照，通过 `(version_id, sample_no)` 保证单版本内样本编号唯一。
4. **质检与修复溯源组（3 张）**：`quality_issue`、`repair_record`、`sample_record_hist`
   - `quality_issue` 关联版本、规则与样本编号，维护 `open` / `repaired` / `waived` 三态，并通过 `CHECK` 约束保证仅当 `status='repaired'` 时填写 `repaired_in_version_id`。
   - `repair_record` 连接源版本、目标新版本与被修复异常；`sample_record_hist` 记录字段级修复前后值，支撑细粒度回溯。
5. **实验与指标组（2 张）**：`experiment`、`experiment_metric`
   - `experiment` 通过 `version_id` 强外键绑定所引用的数据集版本。
   - `experiment_metric` 采用行式结构 `(experiment_id, metric_name, split)` 联合唯一，便于扩展 `precision` / `recall` / `mAP50` 等多维度指标及 `train` / `val` / `test` 划分对比。

---

## 2. 关系模式清单

- `sys_user(user_id [PK], username [UQ], password, display_name, role, created_at)`
- `project(project_id [PK], name, description, owner_id [FK->sys_user], created_at)`
- `project_member(project_id [PK,FK->project], user_id [PK,FK->sys_user], role, joined_at)`
- `audit_log(audit_id [PK], operator_id [FK->sys_user], entity_type, entity_id, action, detail, created_at)`
- `dataset(dataset_id [PK], project_id [FK->project], name, description, created_at)` — `UNIQUE(project_id, name)`
- `dataset_schema(schema_id [PK], dataset_id [FK->dataset], field_name, field_type, required, allowed_values)` — `UNIQUE(dataset_id, field_name)`
- `quality_rule(rule_id [PK], dataset_id [FK->dataset], rule_name, rule_type, field_name, params, severity, enabled)`
- `import_batch(batch_id [PK], dataset_id [FK->dataset], operator_id [FK->sys_user], status, file_count, record_count, created_at)`
- `import_file(file_id [PK], batch_id [FK->import_batch], filename, checksum, row_count, is_valid, error_msg, rows_json)`
- `dataset_version(version_id [PK], dataset_id [FK->dataset], version_no, parent_version_id [FK->dataset_version], status, sample_count, issue_open_count, published_at, created_by [FK->sys_user], created_at)` — `UNIQUE(dataset_id, version_no)`
- `sample_record(sample_id [PK], version_id [FK->dataset_version], sample_no, image_path, label, bbox_json, is_valid)` — `UNIQUE(version_id, sample_no)`
- `quality_issue(issue_id [PK], version_id [FK->dataset_version], rule_id [FK->quality_rule], sample_no, severity, status, detail, repaired_in_version_id [FK->dataset_version], detected_at)`
- `repair_record(repair_id [PK], from_version_id [FK->dataset_version], to_version_id [FK->dataset_version], issue_id [FK->quality_issue], operator_id [FK->sys_user], repair_detail, created_at)`
- `sample_record_hist(hist_id [PK], sample_id [FK->sample_record], version_id [FK->dataset_version], repair_id [FK->repair_record], field_name, old_value, new_value, changed_at)`
- `experiment(experiment_id [PK], project_id [FK->project], version_id [FK->dataset_version], name, description, status, created_by [FK->sys_user], created_at)`
- `experiment_metric(metric_id [PK], experiment_id [FK->experiment], metric_name, split, metric_value)` — `UNIQUE(experiment_id, metric_name, split)`

---

## 3. 第三范式（3NF）规范化论证

1. **满足 1NF（原子性）**：业务表字段均为结构化标量值；指标拆分到 `experiment_metric` 行式表，避免宽表重复列；`bbox_json` 仅作为检测框坐标对象原子存储并通过 `JSON` 类型与规则校验约束其内部键 `{x,y,w,h}`。
2. **满足 2NF（消除部分函数依赖）**：仅 `project_member` 使用复合主键 `(project_id, user_id)`，其非主属性 `role` 与 `joined_at` 均完全函数依赖于 `(project_id, user_id)`；其余 15 张表均采用单一代理主键，不存在部分依赖。
3. **满足 3NF（消除传递函数依赖）**：所有非主属性仅直接依赖于主键。例如 `experiment` 仅存 `version_id` 而不冗余存储 `dataset_name` 或 `version_no`；用户显示名统一由 `sys_user` 维护并通过脱敏视图 `v_experiment_overview` 关联展示。
4. **受控冗余说明**：`dataset_version.sample_count` 与 `dataset_version.issue_open_count` 为高频发布门禁与列表展示设计的受控计数冗余，由数据库触发器实时同步维护，避免大表频繁 `COUNT(*)`，在性能与一致性之间取得平衡。

---

## 4. 数据库防篡改、安全隔离与性能验证摘要

1. **引擎层不可变快照与审计防篡改（`11_immutability_and_ai_readonly.sql` 补充 14 个 `BEFORE` 触发器）**：
   - `trg_sample_before_insert/update/delete`：当关联版本为 `released` 或 `archived` 时，封死 `sample_record` 新增、修改（含跨版本转移）与删除入口（`SQLSTATE '45000'`）。
   - `trg_issue_before_insert/update/delete`：禁止对已发布或已归档版本追加、篡改或删除质量异常记录。
   - `trg_version_before_update/delete`：禁止删除或篡改已发布版本的关键元信息，仅允许 `released -> archived` 归档流转。
   - `trg_audit_before_update/delete`、`trg_repair_before_update/delete`、`trg_hist_before_update/delete`：强制审计日志、修复记录与行级变更历史不可篡改；`audit_log` 删除触发器仅放行已写入 `audit_log_archive` 的冷数据归档清理。
2. **AI 专用脱敏视图与最小权限隔离**：
   - `11_immutability_and_ai_readonly.sql` 提供 `v_sample_overview`、`v_quality_summary`、`v_version_overview`、`v_experiment_overview` 四个脱敏视图（均含 `project_id` 且不含 `password`），并创建专用只读账号 `rdg_ai_ro`，物理屏蔽 `sys_user`、`project_member` 及所有写操作。
   - 应用层 `ai.py` 结合项目成员 RBAC 校验、只读 SQL 白名单解析与项目作用域约束，支持 DeepSeek API 与本地规则双通道容错。
3. **转储备份与索引性能验证**：
   - `backup_db.ps1` 基于 `mysqldump --single-transaction --set-gtid-purged=OFF --routines --triggers --events` 实现全库逻辑备份。
   - `12_verify_perf.sql` 在临时草稿版本 `V99.0` 灌入 3,000 条样本 / 1,200 条异常，通过 MySQL `EXPLAIN ANALYZE` 实测 `quality_issue` 复合索引与 `sample_record(label, is_valid)` 建索引前后的扫描行数与查询成本差异。
