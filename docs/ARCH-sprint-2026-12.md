# 研数盾（research-data-guard）95 分冲刺增量 — 系统架构设计与任务分解

> 版本：ARCH-sprint-2026-12 · 作者：架构师 高见远
> 输入：`docs/PRD-sprint-2026-12.md`（增量 PRD）
> 定位：**增量设计**，只描述相对现状的变更，是工程师落地的唯一实现依据（无需再通读 PRD 全文）
> 仓库：`D:/数据库开发大作业/research-data-guard`

---

## 0. 现状勘察结论（设计前提，勿臆测）

已通读 `backend/sql/01~12`、`backend/app/api/v1/*`（12 个 Router）、`backend/app/models/*`、`backend/app/schemas/*`、`backend/app/core/*`、`frontend/src/*`、`backend/tests/*`。关键事实：

1. **约束下沉已成熟**：16 表 + `audit_log_archive` 冷表，`project_member.role` ENUM+CHECK，`sample_record` 有 `uk_sample_no(version_id,sample_no)`，`import_file.uk_file_checksum` 幂等，`quality_rule.rule_type` 仅 5 类 + `ck_rule_type` CHECK。
2. **`sample_record` 无数值列** → `range` 规则在 `sp_run_quality_check` 中注释「暂不生成异常」，本次补 `numeric_value`。
3. **`sp_run_quality_check`（07 号）** 已集合式实现 required/enum/format/unique 四类 + 幂等（先 DELETE open 再 INSERT），自带 `START TRANSACTION/COMMIT`，返回 `issue_count`。
4. **触发器链**：`trg_issue_after_insert/update/delete` 维护 `issue_open_count`；`trg_repair_after_insert` 回写 issue 状态；11 号有 14 个防篡改 BEFORE 触发器（含 `trg_version_before_update` 保护 released/archived 元信息）。
5. **RBAC**：`core/permissions.py` 角色等级 viewer(1)<reviewer(2)<editor(3)<owner(4)，`admin` 全放行；越权 403 文案已含「需要 X 及以上，当前为 Y」（满足 R1 验收 2）。
6. **AI**：`ai.py` 已有 Text-to-SQL + `validate_readonly_sql` + `_is_sql_scoped_to_project` + `rdg_ai_ro` 只读账号 + 4 个脱敏视图；缺「图表 + 结论」与新分析视图。
7. **血缘**：`lineage.py` 用内联 `WITH RECURSIVE` + 视图 `v_lineage_edge`（非递归边表）做版本级追踪；缺样本级。
8. **实验**：`experiment.version_id` 单值 NOT NULL；缺多绑定与复现信息。
9. **前端**：8 项导航；ECharts 按需引入（`utils/echarts.js` 仅 Bar/Line/Graph）；`api/index.js` 统一错误体解析；CSV 导出均带 UTF-8 BOM。
10. **测试**：pytest 只读冒烟 + RBAC + 边界（96 项），`httpx==0.27.2`。

**设计主线**：数据库层（13 号脚本）→ 后端层（模型/Schema/Router/测试）→ 前端层（9 导航 + 4 重点页）→ 四组实验 → 文档。全部增量以 `13_sprint_enhance.sql` 为地基。

---

# Part A：系统设计

## 1. 实现方式与选型

| 挑战 | 方案 | 选型依据 |
|------|------|----------|
| 八类规则集合式检测 | 扩 `sp_run_quality_check`，JSON 参数/JSON_TABLE/窗口函数 | 复用现有「SQL 侧 JOIN 展开」范式，避免逐行循环；K07/K13/K14 |
| 质量评分唯一口径 | 新 `fn_quality_score`（标量函数）+ `quality_check_run` 表 + 评分回写触发器 | K08/K09；`dataset_version.quality_score` 存当前值，`quality_check_run` 存历史 |
| 自动复检 | 后端修复事务提交后立即 `CALL sp_run_quality_check(..., 'auto')` 并回读 | 避免触发器内调用会改同表导致「Can't update table」；幂等安全 |
| 多数据集绑定 | 新 `experiment_version` 多对多 + `experiment_config` 复现信息；`experiment.version_id` 保留为「主版本」兼容旧血缘 | K02/K03；`v_lineage_edge` 的 `used_by` 边改读 `experiment_version` |
| 样本级血缘 | 后端内联 `WITH RECURSIVE` 走版本链（depth≤6）+ 非递归事实视图 `v_impact_sample` | 复用 `lineage.py` 递归范式；MySQL 递归 CTE 不能放进视图 |
| AI 图表+结论 | 后端规则推断 `chart` 类型 + 复用 `_call_deepseek_json` 回喂结果生成结论 | 零新增依赖，K17/K19 |
| 四组实验 | 纯 SQL（01/03）+ Python（02/04，`scikit-learn`） | 可复现、可答辩 |
| 前端统一 | 9 导航重组 + 4 重点页；ECharts 补 `RadarChart` | 观感分，不引新框架 |

**架构模式**：沿用既有 **Router → ORM Model → 存储过程/视图/函数** 的分层（FastAPI 薄路由 + 数据库重逻辑），不引入 Service 层（避免破坏现状一致性）。

---

## 2. 文件清单（全量增量）

```
backend/sql/13_sprint_enhance.sql               # 新增：本冲刺全部 DDL+DML+程序对象+授权
backend/sql/13_sprint_verify.sql                # 新增：验收自测 SQL（information_schema 校验 + 场景断言）

backend/app/models/sample_record.py             # 改：+numeric_value
backend/app/models/quality_rule.py              # 改：rule_type 8 类、+enabled/threshold、+QualityCheckRun
backend/app/models/dataset_version.py           # 改：+quality_score
backend/app/models/import_batch.py              # 改：+issue_count
backend/app/models/experiment.py                # 改：+ExperimentVersion、+ExperimentConfig
backend/app/models/__init__.py                  # 改：导出新模型
backend/app/schemas/quality.py                  # 改：规则 update/out、QualityCheckRunOut、评分
backend/app/schemas/experiment.py               # 改：多版本绑定/复现/详情
backend/app/schemas/version.py                  # 改：RestoreRequest、VersionOut+quality_score
backend/app/schemas/ai.py                       # 改：TextToSql 响应含 chart/conclusion
backend/app/schemas/project.py                  # 改：PermissionMatrixOut
backend/app/core/permissions.py                 # 改：+PERMISSION_MATRIX 常量
backend/app/api/v1/projects.py                  # 改：+GET /projects/permissions-matrix
backend/app/api/v1/imports.py                   # 改：批次追踪/异常CSV/数值列/质检返回评分
backend/app/api/v1/datasets.py                  # 改：+PUT 规则更新（启用/停用/阈值）
backend/app/api/v1/repairs.py                   # 改：自动复检 + 修复前后对比
backend/app/api/v1/versions.py                  # 改：+POST restore、+GET quality-score
backend/app/api/v1/experiments.py               # 改：多数据集绑定+复现信息
backend/app/api/v1/lineage.py                   # 改：+GET /lineage/sample/{sample_no}
backend/app/api/v1/ai.py                        # 改：chart + conclusion + 新视图 SchemaContext
backend/app/api/v1/stats.py                     # 改：+quality-score、+workbench
backend/tests/test_sprint.py                    # 新增：冲刺场景测试

frontend/src/router/index.js                    # 改：9 导航路由（旧路由保留别名）
frontend/src/App.vue                            # 改：9 项菜单
frontend/src/utils/echarts.js                   # 改：注册 RadarChart/PieChart
frontend/src/views/Dashboard.vue                # 改：工作台（总分趋势/异常率排名/最近质检）
frontend/src/views/QualityReport.vue            # 新增：质量体检报告
frontend/src/views/PermissionMatrix.vue         # 新增：权限矩阵
frontend/src/views/BatchList.vue                # 新增：批次追踪
frontend/src/views/System.vue                   # 新增：系统管理（用户/实验记录/审计入口）
frontend/src/views/Datasets.vue                 # 改：规则 8 类 + enabled/threshold
frontend/src/views/Import.vue                   # 改：异常文件下载 + 批次追踪入口
frontend/src/views/VersionTimeline.vue          # 改：历史恢复按钮
frontend/src/views/Experiments.vue              # 改：多数据集绑定 + 复现信息
frontend/src/views/Lineage.vue                  # 改：样本级影响追踪
frontend/src/views/AiAnalysis.vue               # 改：图表 + AI 结论卡片
frontend/src/views/ProjectDetail.vue            # 改：权限矩阵入口

experiments/01_index_perf/01_setup.sql          # 新增
experiments/01_index_perf/02_benchmark.sql      # 新增
experiments/01_index_perf/结果记录.md            # 新增
experiments/02_quality_accuracy/run.py          # 新增
experiments/02_quality_accuracy/结果记录.md      # 新增
experiments/03_concurrency/01_scenarios.sql     # 新增
experiments/03_concurrency/结果记录.md            # 新增
experiments/04_ml_impact/run.py                 # 新增
experiments/04_ml_impact/结果记录.md              # 新增
experiments/requirements.txt                    # 新增（scikit-learn/pandas/numpy）

docs/PowerDesigner模型说明.md                    # 新增
docs/数据字典.md                                  # 新增
docs/3NF论证.md                                  # 新增
docs/技术验收表-K01-K20.md                       # 新增
docs/测试报告.md                                  # 新增
docs/答辩脚本.md                                  # 新增
```

---

## 3. 数据模型变更（完整可执行 DDL，落盘为 `backend/sql/13_sprint_enhance.sql`）

> 排序规则统一 `utf8mb4_0900_ai_ci`；遵循「程序对象 DROP IF EXISTS + CREATE 重定义」「新表 IF NOT EXISTS」幂等约定。此脚本是 T01 的核心交付物，工程师直接落盘。

### 3.1 加列（沿用「约束在库层」）

```sql
USE research_data_guard;

-- 1) sample_record：数值列（range 规则落地）
ALTER TABLE sample_record
  ADD COLUMN numeric_value DECIMAL(12,4) NULL
    COMMENT '通用数值（置信度/阈值），供 range 规则检测，业务含义由 dataset_schema 标注' AFTER label;

-- 2) quality_rule：8 类枚举 + 启用 + 阈值（同步删除并重建 CHECK）
ALTER TABLE quality_rule DROP CHECK ck_rule_type;
ALTER TABLE quality_rule
  MODIFY COLUMN rule_type ENUM(
    'required','unique','range','enum','format',
    'json_format','class_imbalance','referential_integrity'
  ) NOT NULL,
  ADD COLUMN enabled   TINYINT(1)    NOT NULL DEFAULT 1 COMMENT '1启用/0停用',
  ADD COLUMN threshold VARCHAR(200)  NULL COMMENT '阈值（如 class_imbalance 占比下限 %）';
ALTER TABLE quality_rule
  ADD CONSTRAINT ck_rule_type CHECK (
    rule_type IN ('required','unique','range','enum','format','json_format','class_imbalance','referential_integrity'));

-- 3) dataset_version：当前质量分（评分回写目标）
ALTER TABLE dataset_version
  ADD COLUMN quality_score DECIMAL(6,2) NULL COMMENT '最近一次质检得分' AFTER issue_open_count;

-- 4) import_batch：预检异常数（批次追踪展示）
ALTER TABLE import_batch
  ADD COLUMN issue_count INT UNSIGNED NOT NULL DEFAULT 0 COMMENT '预检异常数' AFTER record_count;
```

### 3.2 新表

```sql
-- 质检运行记录（体检报告历史）
CREATE TABLE IF NOT EXISTS quality_check_run (
  run_id                 BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  version_id             BIGINT UNSIGNED NOT NULL,
  dataset_id             BIGINT UNSIGNED NOT NULL,
  score                  DECIMAL(6,2)   NULL COMMENT '质量得分 0-100',
  sample_total           INT UNSIGNED   NOT NULL DEFAULT 0,
  distinct_issue_samples INT UNSIGNED   NOT NULL DEFAULT 0 COMMENT '存在异常的去重样本数',
  issue_count            INT UNSIGNED   NOT NULL DEFAULT 0 COMMENT 'open 异常条数',
  rule_breakdown         JSON           NULL COMMENT '八类规则命中明细 {rule_type:count}',
  triggered_by           VARCHAR(16)    NOT NULL DEFAULT 'manual' COMMENT 'manual/auto(复检)',
  run_at                 DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_qcr_version FOREIGN KEY (version_id) REFERENCES dataset_version(version_id) ON DELETE CASCADE,
  CONSTRAINT fk_qcr_dataset FOREIGN KEY (dataset_id) REFERENCES dataset(dataset_id) ON DELETE CASCADE,
  KEY idx_qcr_version_run (version_id, run_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='质检运行记录';

-- 实验↔版本 多对多（标注用途）
CREATE TABLE IF NOT EXISTS experiment_version (
  experiment_id BIGINT UNSIGNED NOT NULL,
  version_id    BIGINT UNSIGNED NOT NULL,
  purpose       ENUM('train','val','test','baseline') NOT NULL DEFAULT 'train',
  PRIMARY KEY (experiment_id, version_id),
  CONSTRAINT fk_ev_exp FOREIGN KEY (experiment_id) REFERENCES experiment(experiment_id) ON DELETE CASCADE,
  CONSTRAINT fk_ev_ver FOREIGN KEY (version_id)    REFERENCES dataset_version(version_id),
  CONSTRAINT ck_ev_purpose CHECK (purpose IN ('train','val','test','baseline')),
  KEY idx_ev_version (version_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='实验与数据集版本多对多关联';

-- 实验复现信息（1:1）
CREATE TABLE IF NOT EXISTS experiment_config (
  experiment_id BIGINT UNSIGNED PRIMARY KEY,
  hyperparams   JSON         NULL COMMENT '超参 JSON',
  random_seed   INT          NULL COMMENT '随机种子',
  environment   VARCHAR(500) NULL COMMENT '运行环境描述',
  code_version  VARCHAR(64)  NULL COMMENT '代码版本/commit',
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_ec_exp FOREIGN KEY (experiment_id) REFERENCES experiment(experiment_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='实验复现信息';

-- 既有实验回填到多绑定表（保证血缘连续性）
INSERT INTO experiment_version (experiment_id, version_id, purpose)
SELECT experiment_id, version_id, 'train' FROM experiment
ON DUPLICATE KEY UPDATE purpose = VALUES(purpose);
```

### 3.3 新视图

```sql
-- 样本级影响追踪事实视图（非递归；版本链由后端递归 CTE 走）
CREATE OR REPLACE VIEW v_impact_sample AS
SELECT d.project_id, d.dataset_id, d.name AS dataset_name,
       s.sample_no, v.version_id, v.version_no, v.status AS version_status,
       e.experiment_id, e.name AS experiment_name,
       qi.issue_id, qi.severity, qi.status AS issue_status,
       rr.repair_id, rr.to_version_id AS repaired_to_version_id
  FROM sample_record s
  JOIN dataset_version v ON v.version_id = s.version_id
  JOIN dataset d         ON d.dataset_id = v.dataset_id
  LEFT JOIN experiment_version ev ON ev.version_id = v.version_id
  LEFT JOIN experiment e          ON e.experiment_id = ev.experiment_id
  LEFT JOIN quality_issue qi      ON qi.version_id = v.version_id AND qi.sample_no = s.sample_no
  LEFT JOIN repair_record rr      ON rr.issue_id = qi.issue_id;

-- 修复记录 + 操作人脱敏名（「最近七天谁修复最多」）
CREATE OR REPLACE VIEW v_repair_overview AS
SELECT d.project_id, d.dataset_id, d.name AS dataset_name,
       r.repair_id, r.from_version_id, r.to_version_id,
       vf.version_no AS from_version_no, vt.version_no AS to_version_no,
       r.issue_id, qi.sample_no, qi.severity, qi.status AS issue_status,
       r.operator_id, u.display_name AS operator_name,
       r.repair_detail, r.created_at
  FROM repair_record r
  JOIN dataset_version vf ON vf.version_id = r.from_version_id
  JOIN dataset_version vt ON vt.version_id = r.to_version_id
  JOIN dataset d          ON d.dataset_id = vf.dataset_id
  JOIN quality_issue qi   ON qi.issue_id = r.issue_id
  JOIN sys_user u         ON u.user_id = r.operator_id;

-- 数据集×版本 质量分数趋势（当前值 + 历史）
CREATE OR REPLACE VIEW v_quality_score AS
SELECT d.dataset_id, d.name AS dataset_name,
       v.version_id, v.version_no, v.status AS version_status,
       COALESCE(v.quality_score, 100.00) AS current_score,
       q.run_id, q.score, q.sample_total, q.distinct_issue_samples, q.issue_count,
       q.rule_breakdown, q.triggered_by, q.run_at
  FROM dataset_version v
  JOIN dataset d ON d.dataset_id = v.dataset_id
  LEFT JOIN quality_check_run q ON q.version_id = v.version_id;

-- 血缘边视图重定义：used_by 边改读多绑定表（保持既有递归血缘可用）
CREATE OR REPLACE VIEW v_lineage_edge AS
SELECT CAST('version' AS CHAR(10)) AS from_type, parent_version_id AS from_id,
       CAST('version' AS CHAR(10)) AS to_type,   version_id AS to_id, CAST('evolve' AS CHAR(10)) AS relation
  FROM dataset_version WHERE parent_version_id IS NOT NULL
UNION ALL
SELECT CAST('issue' AS CHAR(10)), issue_id, CAST('version' AS CHAR(10)), repaired_in_version_id, CAST('fixed_in' AS CHAR(10))
  FROM quality_issue WHERE repaired_in_version_id IS NOT NULL
UNION ALL
SELECT CAST('version' AS CHAR(10)), version_id, CAST('experiment' AS CHAR(10)), experiment_id, CAST('used_by' AS CHAR(10))
  FROM experiment_version;
```

### 3.4 新函数（K08）

```sql
DROP FUNCTION IF EXISTS fn_quality_score;
DELIMITER //
CREATE FUNCTION fn_quality_score(p_version_id BIGINT UNSIGNED)
RETURNS DECIMAL(6,2)
READS SQL DATA
BEGIN
  DECLARE v_total INT DEFAULT 0;
  DECLARE v_distinct_issue INT DEFAULT 0;

  SELECT COUNT(*) INTO v_total FROM sample_record WHERE version_id = p_version_id;
  IF v_total = 0 THEN RETURN 100.00; END IF;

  -- 仅统计 open（豁免 waived 不计入），按 sample_no 去重
  SELECT COUNT(DISTINCT sample_no) INTO v_distinct_issue
    FROM quality_issue
   WHERE version_id = p_version_id AND status = 'open';

  RETURN ROUND((v_total - v_distinct_issue) * 100.0 / v_total, 2);
END //
DELIMITER ;
```

### 3.5 过程重定义/新增（K07/K10/K12）

**3.5.1 扩展 `sp_run_quality_check`（八类规则 + 评分回写，3 参）**

```sql
DROP PROCEDURE IF EXISTS sp_run_quality_check;
DELIMITER //
CREATE PROCEDURE sp_run_quality_check(
  IN p_version_id BIGINT UNSIGNED,
  IN p_dataset_id BIGINT UNSIGNED,
  IN p_triggered_by VARCHAR(16)
)
BEGIN
  DECLARE v_allowed VARCHAR(500) DEFAULT NULL;
  DECLARE v_issue_count INT DEFAULT 0;
  DECLARE v_total INT DEFAULT 0;
  DECLARE v_distinct INT DEFAULT 0;
  DECLARE v_score DECIMAL(6,2) DEFAULT NULL;
  DECLARE v_breakdown JSON DEFAULT NULL;

  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;

  START TRANSACTION;

  -- 幂等：清空本版本 open 异常（触发器同步 issue_open_count）
  DELETE FROM quality_issue WHERE version_id = p_version_id AND status = 'open';

  -- required: sample_no / label / image_path（enabled 过滤）
  INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
  SELECT p_version_id, r.rule_id, s.sample_no, r.severity, 'open', CONCAT(r.field_name,'必填但为空')
    FROM sample_record s
    JOIN quality_rule r ON r.dataset_id = p_dataset_id AND r.rule_type='required' AND r.enabled=1
   WHERE s.version_id = p_version_id
     AND ((r.field_name='sample_no'   AND (s.sample_no IS NULL OR s.sample_no=''))
       OR (r.field_name='label'       AND (s.label IS NULL OR s.label=''))
       OR (r.field_name='image_path'  AND (s.image_path IS NULL OR s.image_path='')));

  -- enum: label（合法值取字典）
  SELECT allowed_values INTO v_allowed FROM dataset_schema
   WHERE dataset_id = p_dataset_id AND field_name='label' LIMIT 1;
  IF v_allowed IS NOT NULL AND v_allowed <> '' THEN
    INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
    SELECT p_version_id, r.rule_id, s.sample_no, r.severity, 'open', CONCAT('label=',s.label,'不在合法值列表')
      FROM sample_record s
      JOIN quality_rule r ON r.dataset_id=p_dataset_id AND r.rule_type='enum' AND r.field_name='label' AND r.enabled=1
     WHERE s.version_id=p_version_id AND s.label IS NOT NULL AND s.label<>''
       AND FIND_IN_SET(s.label, v_allowed)=0;
  END IF;

  -- format: image_path 图片后缀
  INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
  SELECT p_version_id, r.rule_id, s.sample_no, r.severity, 'open', CONCAT('image_path=',s.image_path,' 不是合法图片路径')
    FROM sample_record s
    JOIN quality_rule r ON r.dataset_id=p_dataset_id AND r.rule_type='format' AND r.field_name='image_path' AND r.enabled=1
   WHERE s.version_id=p_version_id AND s.image_path IS NOT NULL AND s.image_path<>''
     AND s.image_path NOT REGEXP '\\.(jpg|jpeg|png|bmp|gif|webp)$';

  -- unique: sample_no 重复
  INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
  SELECT p_version_id, r.rule_id, d.sample_no, r.severity, 'open', CONCAT('sample_no=',d.sample_no,'重复(',d.cnt,'次)')
    FROM (SELECT sample_no, COUNT(*) cnt FROM sample_record
           WHERE version_id=p_version_id AND sample_no IS NOT NULL AND sample_no<>''
           GROUP BY sample_no HAVING COUNT(*)>1) d
    JOIN quality_rule r ON r.dataset_id=p_dataset_id AND r.rule_type='unique' AND r.field_name='sample_no' AND r.enabled=1;

  -- range: numeric_value 越界（params: {"min":0,"max":1}）
  INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
  SELECT p_version_id, r.rule_id, s.sample_no, r.severity, 'open',
         CONCAT(r.field_name,'=',s.numeric_value,' 超出阈值 ',r.params)
    FROM sample_record s
    JOIN quality_rule r ON r.dataset_id=p_dataset_id AND r.rule_type='range' AND r.enabled=1
   WHERE s.version_id=p_version_id AND s.numeric_value IS NOT NULL
     AND (s.numeric_value < CAST(JSON_UNQUOTE(JSON_EXTRACT(r.params,'$.min')) AS DECIMAL(12,4))
       OR s.numeric_value > CAST(JSON_UNQUOTE(JSON_EXTRACT(r.params,'$.max')) AS DECIMAL(12,4)));

  -- json_format: bbox_json 缺必填键（params: ["x","y","w","h"]，JSON_TABLE 展开）
  INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
  SELECT DISTINCT p_version_id, r.rule_id, s.sample_no, r.severity, 'open',
         CONCAT('bbox_json 缺少字段 $.', kt.k)
    FROM sample_record s
    JOIN quality_rule r ON r.dataset_id=p_dataset_id AND r.rule_type='json_format' AND r.enabled=1
    JOIN JSON_TABLE(r.params, '$[*]' COLUMNS (k VARCHAR(64) PATH '$')) kt
   WHERE s.version_id=p_version_id AND s.bbox_json IS NOT NULL
     AND NOT JSON_CONTAINS_PATH(s.bbox_json, 'one', CONCAT('$.', kt.k));

  -- class_imbalance: 某 label 占比低于阈值（默认 5%，窗口函数）
  INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
  SELECT p_version_id, r.rule_id, s.sample_no, r.severity, 'open',
         CONCAT('label=',s.label,' 占比 ',ROUND(c.pct,2),'% 低于阈值 ',CAST(COALESCE(NULLIF(r.threshold,''),'5') AS DECIMAL(10,2)),'%')
    FROM sample_record s
    JOIN quality_rule r ON r.dataset_id=p_dataset_id AND r.rule_type='class_imbalance' AND r.enabled=1
    JOIN (SELECT label, COUNT(*)*100.0/SUM(COUNT(*)) OVER () AS pct
            FROM sample_record WHERE version_id=p_version_id AND label IS NOT NULL AND label<>''
           GROUP BY label) c ON c.label = s.label
   WHERE s.version_id=p_version_id
     AND c.pct < CAST(COALESCE(NULLIF(r.threshold,''),'5') AS DECIMAL(10,2));

  -- referential_integrity: label 必须在标签字典 dataset_schema.allowed_values 中（外键存在性 LEFT JOIN）
  INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
  SELECT p_version_id, r.rule_id, s.sample_no, r.severity, 'open',
         CONCAT('label=',s.label,' 在标签字典中不存在（引用完整性）')
    FROM sample_record s
    JOIN quality_rule r ON r.dataset_id=p_dataset_id AND r.rule_type='referential_integrity' AND r.enabled=1
    LEFT JOIN dataset_schema ds
      ON ds.dataset_id=p_dataset_id AND ds.field_name='label'
     AND FIND_IN_SET(s.label, ds.allowed_values)>0
   WHERE s.version_id=p_version_id AND s.label IS NOT NULL AND s.label<>''
     AND ds.schema_id IS NULL;

  -- 评分 + 规则明细 + 运行记录（fn_quality_score 单一口径）
  SELECT COUNT(*) INTO v_total FROM sample_record WHERE version_id = p_version_id;
  SELECT COUNT(DISTINCT sample_no) INTO v_distinct
    FROM quality_issue WHERE version_id=p_version_id AND status='open';
  SET v_score = fn_quality_score(p_version_id);
  SELECT JSON_OBJECTAGG(rt.rule_type, rt.cnt) INTO v_breakdown
    FROM (SELECT r.rule_type, COUNT(*) cnt
            FROM quality_issue qi JOIN quality_rule r ON qi.rule_id=r.rule_id
           WHERE qi.version_id=p_version_id AND qi.status='open'
           GROUP BY r.rule_type) rt;
  SELECT COUNT(*) INTO v_issue_count FROM quality_issue WHERE version_id=p_version_id AND status='open';

  INSERT INTO quality_check_run
    (version_id, dataset_id, score, sample_total, distinct_issue_samples, issue_count, rule_breakdown, triggered_by)
  VALUES
    (p_version_id, p_dataset_id, v_score, v_total, v_distinct, v_issue_count,
     COALESCE(v_breakdown, JSON_OBJECT()), p_triggered_by);

  COMMIT;

  SELECT v_issue_count AS issue_count, v_score AS score,
         (SELECT run_id FROM quality_check_run WHERE version_id=p_version_id ORDER BY run_id DESC LIMIT 1) AS run_id;
END //
DELIMITER ;
```

**3.5.2 新增 `sp_restore_version`（历史恢复为 draft，K10/K11/K12 环保护）**

```sql
DROP PROCEDURE IF EXISTS sp_restore_version;
DELIMITER //
CREATE PROCEDURE sp_restore_version(
  IN p_source_version_id BIGINT UNSIGNED,
  IN p_new_version_no   VARCHAR(16),
  IN p_operator_id      BIGINT UNSIGNED
)
BEGIN
  DECLARE v_dataset_id BIGINT UNSIGNED;
  DECLARE v_exists INT DEFAULT 0;
  DECLARE v_new_id BIGINT UNSIGNED;

  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;

  START TRANSACTION;

  SELECT dataset_id INTO v_dataset_id
    FROM dataset_version WHERE version_id = p_source_version_id FOR UPDATE;
  IF v_dataset_id IS NULL THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '源版本不存在';
  END IF;

  SELECT COUNT(*) INTO v_exists FROM dataset_version
   WHERE dataset_id = v_dataset_id AND version_no = p_new_version_no;
  IF v_exists > 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '新版本号已存在';
  END IF;

  INSERT INTO dataset_version (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, created_by)
  VALUES (v_dataset_id, p_new_version_no, p_source_version_id, 'draft', 0, 0, p_operator_id);
  SET v_new_id = LAST_INSERT_ID();

  INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json, numeric_value, is_valid)
  SELECT v_new_id, sample_no, image_path, label, bbox_json, numeric_value, is_valid
    FROM sample_record WHERE version_id = p_source_version_id;

  INSERT INTO audit_log (operator_id, entity_type, entity_id, action, detail)
  VALUES (p_operator_id, 'version', v_new_id, 'restore',
          CONCAT('从版本', p_source_version_id, '恢复为', p_new_version_no));

  COMMIT;

  SELECT v_new_id AS version_id, p_new_version_no AS version_no,
         (SELECT sample_count FROM dataset_version WHERE version_id = v_new_id) AS sample_count;
END //
DELIMITER ;
```

**3.5.3 重定义 `sp_create_version_from_batch`（解析 numeric_value）**

```sql
DROP PROCEDURE IF EXISTS sp_create_version_from_batch;
DELIMITER //
CREATE PROCEDURE sp_create_version_from_batch(
  IN p_batch_id BIGINT UNSIGNED, IN p_version_no VARCHAR(16), IN p_operator_id BIGINT UNSIGNED
)
BEGIN
  DECLARE v_dataset_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_batch_status VARCHAR(10) DEFAULT NULL;
  DECLARE v_rows LONGTEXT DEFAULT NULL;
  DECLARE v_exists INT DEFAULT 0;
  DECLARE v_version_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
  START TRANSACTION;
  SELECT dataset_id, status INTO v_dataset_id, v_batch_status FROM import_batch WHERE batch_id=p_batch_id FOR UPDATE;
  IF v_dataset_id IS NULL THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='导入批次不存在'; END IF;
  IF v_batch_status='imported' THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='该批次已导入过，不能重复创建版本'; END IF;
  SELECT COUNT(*) INTO v_exists FROM dataset_version WHERE dataset_id=v_dataset_id AND version_no=p_version_no;
  IF v_exists>0 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='该数据集下版本号已存在'; END IF;
  SELECT rows_json INTO v_rows FROM import_file WHERE batch_id=p_batch_id ORDER BY file_id LIMIT 1;
  IF v_rows IS NULL OR JSON_LENGTH(v_rows)=0 THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='该批次没有可解析的内容行'; END IF;

  INSERT INTO dataset_version (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, created_by)
  VALUES (v_dataset_id, p_version_no, NULL, 'draft', 0, 0, p_operator_id);
  SET v_version_id = LAST_INSERT_ID();

  INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json, numeric_value)
  SELECT v_version_id, t.sample_no, NULLIF(t.image_path,''), NULLIF(t.label,''),
         CASE WHEN t.bbox_json IS NOT NULL AND JSON_VALID(t.bbox_json) THEN t.bbox_json ELSE NULL END,
         CASE WHEN t.numeric_value IS NOT NULL AND t.numeric_value<>'' THEN CAST(t.numeric_value AS DECIMAL(12,4)) ELSE NULL END
    FROM (SELECT jt.*, ROW_NUMBER() OVER (PARTITION BY jt.sample_no ORDER BY jt.ord) rn
            FROM JSON_TABLE(v_rows, '$[*]' COLUMNS (
              ord FOR ORDINALITY,
              sample_no VARCHAR(64) PATH '$.sample_no',
              image_path VARCHAR(255) PATH '$.image_path',
              label VARCHAR(32) PATH '$.label',
              bbox_json VARCHAR(2000) PATH '$.bbox_json',
              numeric_value VARCHAR(40) PATH '$.numeric_value'
            )) jt) t
   WHERE t.rn=1 AND t.sample_no IS NOT NULL AND t.sample_no<>'';

  UPDATE import_batch SET status='imported', record_count=(SELECT COUNT(*) FROM sample_record WHERE version_id=v_version_id)
   WHERE batch_id=p_batch_id;
  INSERT INTO audit_log (operator_id, entity_type, entity_id, action, detail)
  VALUES (p_operator_id,'version',v_version_id,'create',CONCAT('从批次建版本 batch_id=',p_batch_id,', version_no=',p_version_no));
  COMMIT;
  SELECT v_version_id AS version_id, p_version_no AS version_no,
         (SELECT sample_count FROM dataset_version WHERE version_id=v_version_id) AS sample_count;
END //
DELIMITER ;
```

### 3.6 触发器（K09/K19）

```sql
-- 评分回写：质检运行记录插入后，回写当前分到版本
DROP TRIGGER IF EXISTS trg_qcr_after_insert;
DELIMITER //
CREATE TRIGGER trg_qcr_after_insert
AFTER INSERT ON quality_check_run
FOR EACH ROW
BEGIN
  UPDATE dataset_version SET quality_score = NEW.score WHERE version_id = NEW.version_id;
END //
DELIMITER ;

-- 防篡改：released/archived 版本的 quality_score 一并纳入保护（重定义，保留原逻辑）
DROP TRIGGER IF EXISTS trg_version_before_update;
DELIMITER //
CREATE TRIGGER trg_version_before_update
BEFORE UPDATE ON dataset_version
FOR EACH ROW
BEGIN
  IF OLD.status IN ('released','archived') THEN
    IF NEW.dataset_id != OLD.dataset_id
       OR NEW.version_no != OLD.version_no
       OR NOT (NEW.parent_version_id <=> OLD.parent_version_id)
       OR NEW.sample_count != OLD.sample_count
       OR NEW.issue_open_count != OLD.issue_open_count
       OR NOT (NEW.quality_score <=> OLD.quality_score)
       OR NOT (NEW.published_at <=> OLD.published_at)
       OR NEW.created_by != OLD.created_by
       OR NEW.status = 'draft'
       OR (OLD.status='archived' AND NEW.status!='archived') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '已发布或已归档版本的关键元信息不可篡改';
    END IF;
  END IF;
END //
DELIMITER ;
```

### 3.7 索引（K04）

```sql
CREATE INDEX idx_issue_sample ON quality_issue(sample_no);
CREATE INDEX idx_batch_status_time ON import_batch(status, created_at);
```

### 3.8 最小权限账号扩权（K17）

```sql
GRANT SELECT ON research_data_guard.v_impact_sample    TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.v_repair_overview  TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.v_quality_score    TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.experiment_version TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.experiment_config  TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.quality_check_run  TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
FLUSH PRIVILEGES;
```

---

## 4. 后端 API 增量设计

> 统一响应 `{code, message, data}`（失败时 `code`=HTTP 状态码，另附 `detail` 兼容别名）。权限列中的「角色」指项目内 `project_member.role`（admin 全放行）。

| # | 方法 | 路径 | 请求体/参数 | 响应 data | 权限 | 对应 DB 对象 | 需求 |
|---|------|------|------------|-----------|------|-------------|------|
| 1 | GET | `/projects/permissions-matrix` | — | `{roles[], actions[], matrix{}}` | 登录即可 | 代码常量 `PERMISSION_MATRIX` | R1 |
| 2 | GET | `/imports/{dataset_id}/batches` | `?status=` | `[{batch_id,status,record_count,issue_count,operator_name,created_at}]` | viewer | `import_batch` | R2 |
| 3 | GET | `/imports/{dataset_id}/batches/{batch_id}/issues-export` | — | CSV（BOM，行号/字段/原因/原始值） | viewer | `import_file.rows_json` 重算 | R2 |
| 4 | PUT | `/datasets/{dataset_id}/rules/{rule_id}` | `{rule_name,rule_type,field_name,params,severity,enabled,threshold}` | `QualityRuleOut` | editor | `quality_rule` | R3/R9 |
| 5 | POST | `/imports/{dataset_id}/quality-check/{version_id}` | — | `{score,run_id,issues[]}` | editor | `sp_run_quality_check`+`quality_check_run` | R3/R9 |
| 6 | GET | `/stats/quality-score` | `?dataset_id=&version_id=` | `[{dataset_name,version_no,current_score,run_id,rule_breakdown,run_at}]` | viewer | `v_quality_score` | R9 |
| 7 | GET | `/versions/{version_id}/quality-score` | — | `{version_no,score,distinct_issue_samples,sample_total,issue_count}` | viewer | `fn_quality_score`+`quality_check_run` | R9 |
| 8 | GET | `/stats/workbench` | — | `{anomaly_ranking[],score_trend[],recent_runs[]}` | viewer | `v_quality_dashboard`/`v_quality_score`/`quality_check_run` | R15 |
| 9 | POST | `/repairs` | 现 RepairRequest | `{new_version,repair_id,hist_id,recheck:{score,resolved,open_issues[]}}` | editor | 现有 + `sp_run_quality_check` | R4 |
| 10 | POST | `/repairs/batch` | 现 BatchRepairRequest | `{new_version,repaired_count,items[],recheck}` | editor | 同上 | R4 |
| 11 | GET | `/repairs/version/{version_id}/before-after` | — | `[{repair_id,sample_no,field_name,old_value,new_value,issue_status}]` | viewer | `v_repair_overview`+`sample_record_hist` | R4 |
| 12 | POST | `/versions/{version_id}/restore` | `{new_version_no}` | `{version_id,version_no,sample_count}` | editor | `sp_restore_version` | R5 |
| 13 | POST | `/experiments` | `{project_id,name,description,versions:[{version_id,purpose}],config:{hyperparams,random_seed,environment,code_version}}` | `ExperimentOut`（含 versions/config） | editor | `experiment`+`experiment_version`+`experiment_config` | R6 |
| 14 | GET | `/experiments/{experiment_id}` | — | `{...experiment,versions[],config}` | viewer | 同上 | R6 |
| 15 | GET | `/lineage/sample/{sample_no}` | `?filter=all|resolved|open` | `{sample:{...},versions[],impact_rows[]}` | viewer | 递归 CTE + `v_impact_sample` | R7/R8 |
| 16 | POST | `/ai/text-to-sql` | 现 TextToSqlRequest | `{...现字段,chart:{type,x,y},conclusion:{summary,suggestions[]}}` | viewer | `rdg_ai_ro` + 新视图 | R10 |

### 4.1 关键后端逻辑说明

- **权限矩阵（R1）**：`core/permissions.py` 新增常量 `PERMISSION_MATRIX`（action → min_role），`projects.py` 加 `GET /projects/permissions-matrix` 返回；前端矩阵页数据单一来源该接口。越权 403 文案复用现有 `_require`（已满足「需要 reviewer 及以上，当前为 editor」）。
- **异常文件下载（R2）**：`imports.py` 在 `upload_csv` 中把预检异常数写入 `import_batch.issue_count`；新增 `issues-export` 端点按 `rows_json` 重算预检异常并生成带 BOM 的 CSV（含行号/字段/原因/原始值）。批次追踪端点 JOIN `sys_user` 返回 `operator_name`。
- **数值列导入（R3）**：`EXPECTED_HEADERS` 扩展为可选 `numeric_value`；`upload_csv` 解析并写入 `rows_json`，由 `sp_create_version_from_batch` 落 `sample_record.numeric_value`。
- **自动复检（R4）**：`repairs.py` 两个修复端点在其 `db.commit()` 后调用 `sp_run_quality_check(new_version_id, dataset_id, 'auto')`，回读 `{score, open_issues}`，计算 `resolved = 原 issue.sample_no 不再存在 open 异常`；返回 `recheck` 块，标注「修复未完全解决」当 `resolved=False`。
- **样本级影响追踪（R7/R8）**：`lineage.py` 新增 `GET /lineage/sample/{sample_no}`，先内联递归 CTE 求样本出现版本沿 `parent_version_id` 上下行的版本链（depth≤6），再 JOIN `v_impact_sample` 取实验/异常/修复事实，CASE 推导 `risk`（open 高→高；open 中低→中；已修复→低）与 `suggestion`（修复并发布新版本/复检确认/豁免/无需处理）。
- **AI 图表+结论（R10）**：`ai.py` 在 text-to-sql 返回前，规则推断 `chart`（1 类别列+1 数值列→bar；含时间列→line；1 类别+占比→pie），并复用 `_call_deepseek_json` 将结果 JSON 回喂生成 2-4 句 `conclusion`；`SCHEMA_CONTEXT` 与 `PROJECT_SCOPED_VIEWS` 增补新视图，fallback 增加「最近七天谁修复最多」「哪些数据集长期未质检」两个分支。

---

## 5. 前端页面增量设计

### 5.1 9 导航（R15）

```
研数盾 · 科研数据治理平台
├── 工作台      /dashboard            （Dashboard.vue 增强）
├── 项目管理    /projects             （Projects/ProjectDetail + PermissionMatrix）
├── 数据资产    /datasets             （Datasets/Import/BatchList）
├── 质量治理    /quality              （QualityReport.vue 新增；异常明细复用 /versions/:id/issues）
├── 版本管理    /versions             （VersionTimeline 复用 + 历史恢复）
├── 实验管理    /experiments          （Experiments + ExperimentCompare）
├── 数据血缘    /lineage              （Lineage 增强：版本级+样本级）
├── AI智能助手  /ai                   （AiAnalysis 增强：表格+图表+结论）
└── 系统管理    /system               （System.vue 新增：用户/四组实验记录/审计入口）
```

路由改造：`router/index.js` 新增 `/quality`、`/system`、`/datasets/:id/batches`、`/projects/:id/permissions`；旧路由 `/versions/:id/issues`、`/versions/:id/publish`、`/audit`、`/dashboard`、`/experiments/compare` 全部保留，作为别名/子入口避免断链。

### 5.2 重点页面

| 页面 | 组件/模块 | 对接后端 |
|------|-----------|----------|
| Dashboard（工作台） | 治理总分趋势（折线）、异常率排名（柱）、最近质检（表） | `/stats/workbench`、`/stats/quality-dashboard` |
| QualityReport（体检） | 总分仪表盘 + 八规则雷达图 + 治理前后对比 + 异常明细 + AI 建议 | `/versions/{id}/quality-score`、`/stats/quality-score`、`/ai/quality-report` |
| VersionTimeline（版本） | 差异三栏（现有）+ 历史恢复按钮 | `/versions/diff`、`POST /versions/{id}/restore` |
| Lineage（血缘） | 版本血缘图 + 样本级影响追踪结果表（风险色标）+ 导出 | `/lineage/impact`、`/lineage/sample/{sample_no}` |
| AiAnalysis（AI） | 问题 chips + SQL/表格/图表三栏 + 结论卡片 | `/ai/text-to-sql`（含 chart/conclusion） |
| PermissionMatrix（矩阵） | 动作×角色 允许/拒绝表格 | `/projects/permissions-matrix` |
| Experiments（实验） | 多版本绑定（train/val/test）+ 复现信息卡 | `POST/GET /experiments` |

`utils/echarts.js` 需补注册 `RadarChart`、`PieChart`（质量雷达图/AI 饼图），否则运行时「Component not imported」。

---

## 6. 数据模型类图

见 `docs/class-diagram.mermaid`（同步落盘），核心关系如下：

```mermaid
classDiagram
    class Dataset { +int dataset_id; +int project_id; +str name }
    class DatasetVersion { +int version_id; +int dataset_id; +str version_no; +int parent_version_id; +str status; +int sample_count; +int issue_open_count; +Decimal quality_score }
    class SampleRecord { +int sample_id; +int version_id; +str sample_no; +str image_path; +str label; +JSON bbox_json; +Decimal numeric_value; +int is_valid }
    class QualityRule { +int rule_id; +int dataset_id; +str rule_type; +str field_name; +str params; +str severity; +bool enabled; +str threshold }
    class QualityIssue { +int issue_id; +int version_id; +int rule_id; +str sample_no; +str severity; +str status; +str detail; +int repaired_in_version_id }
    class QualityCheckRun { +int run_id; +int version_id; +int dataset_id; +Decimal score; +int sample_total; +int distinct_issue_samples; +int issue_count; +JSON rule_breakdown; +str triggered_by }
    class Experiment { +int experiment_id; +int project_id; +int version_id; +str name; +str status }
    class ExperimentVersion { +int experiment_id; +int version_id; +str purpose }
    class ExperimentConfig { +int experiment_id; +JSON hyperparams; +int random_seed; +str environment; +str code_version }
    class ImportBatch { +int batch_id; +int dataset_id; +int record_count; +int issue_count; +str status }

    Dataset "1" --> "*" DatasetVersion
    DatasetVersion "1" --> "*" SampleRecord
    DatasetVersion "1" --> "*" QualityIssue
    DatasetVersion "1" --> "*" QualityCheckRun
    Dataset "1" --> "*" QualityRule
    QualityRule "1" --> "*" QualityIssue
    Experiment "1" --> "*" ExperimentVersion
    DatasetVersion "1" --> "*" ExperimentVersion
    Experiment "1" --> "1" ExperimentConfig
    Dataset "1" --> "*" ImportBatch
```

---

## 7. 关键调用流

见 `docs/sequence-diagram.mermaid`（同步落盘），覆盖 CRUD 与关键对象初始化：

```mermaid
sequenceDiagram
    participant FE as 前端
    participant IM as imports.py
    participant DB as MySQL
    FE->>IM: POST /imports/{ds}/upload (CSV)
    IM->>DB: INSERT import_batch(issue_count)/import_file(rows_json)
    IM-->>FE: {batch, precheck}
    FE->>IM: POST /imports/{ds}/create-version
    IM->>DB: CALL sp_create_version_from_batch(batch,version_no,op)
    DB-->>IM: {version_id, sample_count}
    FE->>IM: POST /imports/{ds}/quality-check/{vid}
    IM->>DB: CALL sp_run_quality_check(vid,ds,'manual')
    DB->>DB: 幂等清空→8类规则→fn_quality_score→INSERT quality_check_run→trg回写quality_score
    DB-->>IM: {issue_count, score, run_id}
    IM-->>FE: {score, issues}
```

```mermaid
sequenceDiagram
    participant FE as 前端
    participant RP as repairs.py
    participant DB as MySQL
    FE->>RP: POST /repairs {issue_id,...}
    RP->>DB: 校验+权限
    RP->>DB: 新版本+全量快照+应用修复+hist+repair(单事务commit)
    RP->>DB: CALL sp_run_quality_check(new_vid,ds,'auto')
    DB-->>RP: {score, open_issues}
    RP->>RP: resolved = 原样本是否仍有 open 异常
    RP-->>FE: {new_version, recheck:{score,resolved}}
```

```mermaid
sequenceDiagram
    participant FE as 前端
    participant LN as lineage.py
    participant DB as MySQL
    FE->>LN: GET /lineage/sample/{sample_no}
    LN->>DB: WITH RECURSIVE 版本链(depth<=6)
    LN->>DB: JOIN v_impact_sample(实验/异常/修复事实)
    DB-->>LN: 影响行
    LN->>LN: CASE 推导 risk/suggestion
    LN-->>FE: 影响分析结果表 + 版本链
```

```mermaid
sequenceDiagram
    participant FE as 前端
    participant AI as ai.py
    participant DB as MySQL(rdg_ai_ro)
    FE->>AI: POST /ai/text-to-sql {question}
    AI->>AI: DeepSeek 生成 SQL 或 fallback
    AI->>AI: validate_readonly_sql + project scope
    AI->>DB: 只读查询
    DB-->>AI: columns+rows
    AI->>AI: 推断 chart 类型 + 回喂 DeepSeek 生成 conclusion
    AI-->>FE: {sql, rows, chart, conclusion}
```

---

# Part B：任务分解

## 8. 依赖包

```
# 后端主应用：无新增（沿用 fastapi/sqlalchemy/pymysql 等，见 backend/requirements.txt）
# 实验（四组）新增 experiments/requirements.txt：
scikit-learn>=1.4        # 实验四：随机森林/决策树 + accuracy/F1
pandas>=2.0              # 实验二/四：构造数据、混淆矩阵、结果表
numpy>=1.26              # 实验四：固定随机种子下的数值计算
# 前端：无新增（ECharts/Element Plus/Pinia 已有；仅需在 utils/echarts.js 注册 RadarChart/PieChart）
```

## 9. 任务列表（按实现顺序，硬性 5 个任务）

| 任务 | 标题 | 涉及文件（相对路径） | 依赖 | 优先级 |
|------|------|----------------------|------|--------|
| T01 | 阶段A 数据库层 | `backend/sql/13_sprint_enhance.sql`、`backend/sql/13_sprint_verify.sql` | — | P0 |
| T02 | 阶段B 后端层 | 见 §9.2 全部文件 | T01 | P0 |
| T03 | 阶段C 前端层 | 见 §9.3 全部文件 | T02 | P0/P1 |
| T04 | 阶段D 四组实验 | `experiments/01~04/*` + `experiments/requirements.txt` | T01 | P1 |
| T05 | 阶段E 文档 | `docs/*`（6 份） | T01~T04 | P2 |

### 9.1 T01 阶段A 数据库层（13 号 SQL）

- **交付**：落盘 §3 全部 DDL/DML/程序对象/授权为 `backend/sql/13_sprint_enhance.sql`，并补 `13_sprint_verify.sql`（information_schema 校验对象数量 + 注入越界样本/8 类规则示例 + 断言查询）。
- **依赖**：无（前置 01~12 已存在）。
- **验收要点**：
  1. 在干净库（01~12 已跑）上重复执行 13 脚本不报错（幂等）。
  2. `sample_record` 含 `numeric_value`；`quality_rule` 的 `rule_type` 为 8 类、含 `enabled/threshold`；`dataset_version` 含 `quality_score`；`import_batch` 含 `issue_count`。
  3. `fn_quality_score(v)` 对 100 样本（3 个样本有 open 异常，其中 1 个命中 2 条）返回 97.00；异常条数口径 96.00。
  4. 注入越界 `numeric_value` 后 `sp_run_quality_check` 检出 `range` 异常且 detail 含字段/实际值/阈值；停用规则（enabled=0）后不产生该规则异常。
  5. `sp_restore_version` 从 V1.0 克隆出 draft，样本与 V1.0 一致、`parent_version_id` 指向 V1.0。
  6. `quality_check_run` 每次质检写一行，`trg_qcr_after_insert` 回写 `dataset_version.quality_score`；`trg_version_before_update` 保护 released/archived 的 `quality_score`。
  7. `rdg_ai_ro` 可 SELECT 三个新视图 + `experiment_version/experiment_config/quality_check_run`；`v_lineage_edge` 的 used_by 边来自 `experiment_version`。
- **对应 PRD/知识点**：R3/R4/R5/R6/R7/R8/R9/R10（数据侧）；K02/K03/K04/K06/K07/K08/K09/K10/K11/K12/K13/K14/K17/K19/K20。

### 9.2 T02 阶段B 后端层

- **交付文件**：
  - 模型：`app/models/{sample_record,quality_rule,dataset_version,import_batch,experiment}.py`、`app/models/__init__.py`
  - Schema：`app/schemas/{quality,experiment,version,ai,project}.py`
  - 核心/路由：`app/core/permissions.py`、`app/api/v1/{projects,imports,datasets,repairs,versions,experiments,lineage,ai,stats}.py`
  - 测试：`backend/tests/test_sprint.py`
- **依赖**：T01。
- **验收要点**：
  1. `GET /projects/permissions-matrix` 返回四角色×9 动作矩阵；`alice(editor)` 发布返回 403 且 message 含「需要 reviewer 及以上，当前为 editor」；`admin` 全放行。
  2. 上传含 5 条异常的 CSV 后可下载只含 5 条的异常 CSV（UTF-8 BOM）；批次页展示 `status/record_count/issue_count/operator_name/created_at` 并可过滤；重复 checksum 上传返回 409 并指向原 batch_id。
  3. `PUT /datasets/{ds}/rules/{id}` 可改 `enabled/threshold/params`；质检返回 `{score, run_id, issues}`，得分 97.00 场景正确。
  4. `POST /repairs` 后自动复检，返回 `recheck{score,resolved}`；修复后仍异常时 `resolved=false` 且标注「修复未完全解决」；`GET /repairs/version/{id}/before-after` 能展示 old→new 与 issue 状态变化。
  5. `POST /versions/{id}/restore` 生成 draft，parent 指向源版本；`GET /versions/{id}/quality-score` 返回当前分。
  6. `POST /experiments` 支持多版本绑定（purpose）与复现信息；`GET /experiments/{id}` 返回 versions/config；血缘能遍历实验关联所有版本。
  7. `GET /lineage/sample/{sample_no}` 返回该样本出现的版本链、关联实验、各版本异常状态与修复去向，depth≥6 无环，可按 resolved/open 过滤。
  8. `POST /ai/text-to-sql` 返回 `chart` + `conclusion`；可回答「最近七天谁修复最多」「哪些数据集长期未质检」。
  9. `pytest tests` 全量通过（≥ 96 + 新增冲刺场景），`httpx==0.27.2` 不变。
- **对应 PRD/知识点**：R1~R10、R15（后端）；K06/K07/K08/K10/K12/K13/K17/K19/K20。

### 9.3 T03 阶段C 前端层

- **交付文件**：
  - `router/index.js`、`App.vue`、`utils/echarts.js`
  - 新增：`views/{QualityReport,PermissionMatrix,BatchList,System}.vue`
  - 修改：`views/{Dashboard,Datasets,Import,VersionTimeline,Experiments,Lineage,AiAnalysis,ProjectDetail}.vue`
- **依赖**：T02（接口契约）。
- **验收要点**：
  1. 侧边栏为 9 项导航，旧路由均可访问（别名/子入口不 404）。
  2. 权限矩阵页展示「浏览/上传/建版本/质检/修复/发布/豁免/归档/成员管理」× 四角色，数据来自单一接口。
  3. 质量报告页含总分仪表盘 + 八规则雷达图 + 治理前后对比 + 异常明细 + AI 建议。
  4. 版本时间线可一键「恢复为历史版本」，恢复后跳转新 draft。
  5. 样本级影响追踪页输入 `S003` 展示版本链 + 影响分析结果表（风险色标），可导出 CSV。
  6. AI 问数页三栏展示 SQL/表格/图表，底部有 AI 结论卡片；图表按类型自动选柱/线/饼。
  7. 实验创建页支持多版本绑定（train/val/test）与复现信息（超参/种子/环境/代码版本）。
  8. 工作台展示异常率排名、治理总分趋势、最近质检；ECharts 雷达/饼图正常渲染（无「Component not imported」）。
- **对应 PRD/知识点**：R1/R2/R4/R5/R6/R7/R8/R9/R10/R15（前端）。

### 9.4 T04 阶段D 四组实验

- **交付文件**：
  - `experiments/01_index_perf/{01_setup.sql,02_benchmark.sql,结果记录.md}`
  - `experiments/02_quality_accuracy/{run.py,结果记录.md}`
  - `experiments/03_concurrency/{01_scenarios.sql,结果记录.md}`
  - `experiments/04_ml_impact/{run.py,结果记录.md}`
  - `experiments/requirements.txt`
- **依赖**：T01（01/03 依赖 8 类规则与新表；02/04 可部分并行）。
- **验收要点**：
  1. 实验一：1w/10w/50w/100w 四档 × 全表扫描/复合索引/覆盖索引，输出 `EXPLAIN ANALYZE` 对比（执行时间/扫描行数/type/key/Using filesort/temporary），100w 用批量 `INSERT...SELECT` 生成 <3min。
  2. 实验二：1000 样本注入已知异常，输出八类规则各自的召回率/误报率/准确率 + 混淆矩阵 + 单次耗时。
  3. 实验三：5 场景（并发发布同一版本仅一个成功、中途异常回滚、批量修复部分失败全回滚、改 released 样本被 SIGNAL 拦截、越权 403）。
  4. 实验四：V1.0 原始/V1.1 清理/V1.2 修复标签三版本 × RF/DT，固定超参+种子，输出 Accuracy/F1(macro)/耗时对比 + 结论（治理对 F1 的提升幅度）。
  5. 每组实验产出可复现脚本 + 结果记录 Markdown。
- **对应 PRD/知识点**：R11~R14；K04/K05/K07/K10/K11/K17/K19/K20。

### 9.5 T05 阶段E 文档

- **交付文件**：`docs/{PowerDesigner模型说明,数据字典,3NF论证,技术验收表-K01-K20,测试报告,答辩脚本}.md`
- **依赖**：T01~T04。
- **验收要点**：
  1. PowerDesigner 模型说明含 CDM/PDM（新增 4 表 + 3 视图同步），16→20 表 ER 完整。
  2. 数据字典覆盖全量表/字段/类型/约束/说明（含新增对象）。
  3. 3NF 论证：消除部分/传递依赖（重点 `experiment_version` 多对多拆表、`experiment_config` 1:1 拆分）。
  4. 技术验收表逐项标注 K01~K20 的落地代码位置 + 演示 SQL + 预期结果。
  5. 测试报告汇总 pytest 全量结果（≥96 + 新增）。
  6. 答辩脚本 8 分钟串讲（闭环 → 三大创新 → 四组实验 → 验收表）。
- **对应 PRD/知识点**：R16/R17/R18；K01~K20 全覆盖。

---

## 10. 共享知识（跨文件约定，工程师必须遵守）

```
- 统一响应：成功 {code:0, message:"ok", data}；失败 {code:HTTP码, message, data, detail}（detail 恒等于 message，旧前端依赖它）。
- 错误码：0=成功；401/403/404/409/422/500 为业务码；422 message 为「参数校验失败：字段 原因」拼接。
- 权限装饰：无装饰器，用函数 require_project_role / require_dataset_role / require_version_role / require_owner；
  角色等级 viewer(1)<reviewer(2)<editor(3)<owner(4)，admin 全放行；越权 403 文案格式「权限不足：需要 X 及以上，当前为 Y」。
- SQL 编号：01~12 只增不改；本冲刺新增 13_sprint_enhance.sql / 13_sprint_verify.sql；程序对象一律 DROP IF EXISTS + CREATE 重定义。
- 排序规则：全库 utf8mb4_0900_ai_ci。
- 存储过程 SIGNAL 异常：pymysql 报 (1644|45000, 'message')，用 imports._signal_message 提取 message 返回。
- 质检幂等：sp_run_quality_check 先 DELETE open 再重算；issue_open_count 由 trg_issue_after_* 维护。
- 自动复检：应用层在修复 commit 后调用 sp_run_quality_check(...,'auto')（不可在触发器内调用会改同表的写过程）。
- 评分口径：fn_quality_score = (样本总数 - open 异常去重样本数)/样本总数*100%，豁免 waived 不计入，空版本=100.00。
- 只读隔离：AI 只读 SQL 必须过 validate_readonly_sql + _is_sql_scoped_to_project；rdg_ai_ro 物理屏蔽 sys_user/project_member。
- 前端 API：统一 import api from '../api'（baseURL /api/v1）；错误文案用 errorMessage(e) 或 e.response.data.detail。
- CSV 下载：一律 UTF-8 BOM（\ufeff）开头，Response media_type text/csv。
- ECharts：按需引入，新增图表类型必须在 utils/echarts.js echarts.use([...]) 注册（本冲刺补 RadarChart/PieChart）。
- 测试：httpx==0.27.2 固定；pytest 冒烟测试保持只读优先，写接口仅测权限拦截（403 在写库前拒绝）。
- 版本防篡改：released/archived 快照与 hist 只增不改；新增列 quality_score 已纳入 trg_version_before_update 保护。
```

---

## 11. 任务依赖图

```mermaid
graph TD
    T01["T01 阶段A 数据库层 (13号SQL)"] --> T02["T02 阶段B 后端层"]
    T01 --> T04["T04 阶段D 四组实验"]
    T02 --> T03["T03 阶段C 前端层"]
    T01 --> T05["T05 阶段E 文档"]
    T02 --> T05
    T03 --> T05
    T04 --> T05
```

---

## 12. 待明确事项（勘察后发现 + PRD 待确认）

| # | 事项 | 我的处理/建议 | 状态 |
|---|------|--------------|------|
| Q1 | `numeric_value` 通用 vs 业务命名 | 采用通用 `numeric_value DECIMAL(12,4)` + `dataset_schema` 标注业务含义（PRD 建议） | 已定 |
| Q2 | `class_imbalance` 默认阈值 | 5%（`threshold` 可配，默认 '5'） | 已定 |
| Q3 | 豁免是否计入异常样本 | 不计入，仅 `status='open'` 计（PRD 建议） | 已定 |
| Q4 | 多数据集绑定的血缘/评分聚合 | 按实验关联所有版本取并集 | 已定 |
| Q5 | archived 版本可否恢复 | 允许（恢复为 draft，需重新发布） | 已定 |
| Q6 | AI 是否需要本地模型兜底 | 保留现有 fallback 规则，不新增模型 | 已定 |
| Q7 | 100w 数据可承受性 | 批量 `INSERT...SELECT` 生成，控制 <3min | 已定 |
| A1 | `referential_integrity` 无独立外部 id 列 | 落地为「label 引用标签字典 `dataset_schema.allowed_values` 的存在性 LEFT JOIN」；与 `enum` 区分：enum 用规则内联 params，ri 用字典表外键存在性（体现 K03/K14）。若需更严格可后续给 sample_record 加外部引用列 | 需确认可接受 |
| A2 | 修复+复检的严格原子性 | `sp_run_quality_check` 自带事务，本冲刺采用「修复事务提交后立即复检」的应用层编排；若要求强单事务可新增 `sp_repair_and_recheck` 折叠 | 需确认 |
| A3 | 预检异常不落 `quality_issue` | 因 `version_id` 非空约束，预检异常数存 `import_batch.issue_count` 冗余列，异常 CSV 下载时由 `rows_json` 重算 | 已定 |
| A4 | `experiment.version_id` 语义 | 保留为「主版本」（兼容旧血缘/指标），`experiment_version` 为完整多绑定；`v_lineage_edge` used_by 边改读 `experiment_version` | 已定 |
| A5 | 空版本/空 sample_no 评分边界 | 空版本=100.00；`sample_no` 为 NULL 的异常不计入去重样本 | 已定 |
| A6 | 「系统管理」「质量治理」为新顶级导航 | 旧路由保留别名；`System.vue` 通过本地 `experiments/*.md` 展示四组实验记录 | 已定 |
