-- ============================================================
-- 研数盾 冲刺增量脚本（第 4 阶段 / 95 分冲刺）
-- 前置：01~12 已执行（本脚本只增不改，程序对象一律 DROP IF EXISTS + 重定义）
-- 内容：
--   1. 加列：sample_record.numeric_value / quality_rule.enabled,threshold /
--            dataset_version.quality_score / import_batch.issue_count
--   2. rule_type 枚举 5 类 → 8 类（补 json_format / class_imbalance / referential_integrity）
--   3. 新表 3 张：quality_check_run / experiment_version / experiment_config
--   4. 新视图 3 张：v_impact_sample / v_repair_overview / v_quality_score
--      并重定义 v_lineage_edge（used_by 边改读 experiment_version 多绑定）
--   5. 新函数 1 个：fn_quality_score（去重样本维度评分）
--   6. 过程 3 个：sp_run_quality_check(重定义,八类规则+评分回写) /
--               sp_restore_version(新,历史版本克隆为 draft) /
--               sp_create_version_from_batch(重定义,解析 numeric_value)
--   7. 触发器 2 个：trg_qcr_after_insert(新,评分回写) /
--                 trg_version_before_update(重定义,保护 quality_score)
--   8. 索引 2 个：idx_issue_sample / idx_batch_status_time
--   9. 最小权限账号 rdg_ai_ro 对新视图/新表扩权
-- 幂等：加列/索引/CHECK 用 information_schema 条件判断；程序对象 DROP IF EXISTS 重定义
-- 排序规则统一 utf8mb4_0900_ai_ci（与全库一致）；存储过程局部变量继承库排序规则
-- MySQL 8.0+ / InnoDB / utf8mb4
-- ============================================================

SET NAMES utf8mb4;
USE research_data_guard;

-- ============================================================
-- 1. 加列（幂等：information_schema 判断，存在则跳过）
-- ============================================================

-- 1.1 sample_record.numeric_value：通用数值列，供 range 规则检测
SET @col_exists := (
  SELECT COUNT(*) FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = 'research_data_guard'
     AND TABLE_NAME = 'sample_record'
     AND COLUMN_NAME = 'numeric_value'
);
SET @ddl := IF(@col_exists = 0,
  'ALTER TABLE sample_record ADD COLUMN numeric_value DECIMAL(12,4) NULL COMMENT ''通用数值（置信度/阈值），供 range 规则检测，业务含义由 dataset_schema 标注'' AFTER label',
  'SELECT ''[skip] sample_record.numeric_value 已存在'' AS note');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 1.2 quality_rule：8 类枚举 + enabled + threshold
-- 1.2.1 先删除旧 CHECK（若存在），避免 MODIFY 枚举时受旧约束影响
SET @ck_exists := (
  SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
   WHERE CONSTRAINT_SCHEMA = 'research_data_guard'
     AND TABLE_NAME = 'quality_rule'
     AND CONSTRAINT_NAME = 'ck_rule_type'
     AND CONSTRAINT_TYPE = 'CHECK'
);
SET @ddl := IF(@ck_exists = 1,
  'ALTER TABLE quality_rule DROP CHECK ck_rule_type',
  'SELECT ''[skip] quality_rule.ck_rule_type 不存在'' AS note');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 1.2.2 扩展 rule_type 为 8 类（若尚未扩展）
SET @ct := (
  SELECT COLUMN_TYPE FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = 'research_data_guard'
     AND TABLE_NAME = 'quality_rule'
     AND COLUMN_NAME = 'rule_type'
);
SET @ddl := IF(LOCATE('json_format', @ct) = 0,
  'ALTER TABLE quality_rule MODIFY COLUMN rule_type ENUM(''required'',''unique'',''range'',''enum'',''format'',''json_format'',''class_imbalance'',''referential_integrity'') NOT NULL',
  'SELECT ''[skip] quality_rule.rule_type 已为 8 类'' AS note');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 1.2.3 启用开关
SET @col_exists := (
  SELECT COUNT(*) FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = 'research_data_guard'
     AND TABLE_NAME = 'quality_rule'
     AND COLUMN_NAME = 'enabled'
);
SET @ddl := IF(@col_exists = 0,
  'ALTER TABLE quality_rule ADD COLUMN enabled TINYINT(1) NOT NULL DEFAULT 1 COMMENT ''1启用/0停用''',
  'SELECT ''[skip] quality_rule.enabled 已存在'' AS note');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 1.2.4 阈值（如 class_imbalance 占比下限 %）
SET @col_exists := (
  SELECT COUNT(*) FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = 'research_data_guard'
     AND TABLE_NAME = 'quality_rule'
     AND COLUMN_NAME = 'threshold'
);
SET @ddl := IF(@col_exists = 0,
  'ALTER TABLE quality_rule ADD COLUMN threshold VARCHAR(200) NULL COMMENT ''阈值（如 class_imbalance 占比下限 %）''',
  'SELECT ''[skip] quality_rule.threshold 已存在'' AS note');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 1.2.5 重建 8 类 CHECK 约束（若不存在）
SET @ck_exists := (
  SELECT COUNT(*) FROM information_schema.TABLE_CONSTRAINTS
   WHERE CONSTRAINT_SCHEMA = 'research_data_guard'
     AND TABLE_NAME = 'quality_rule'
     AND CONSTRAINT_NAME = 'ck_rule_type'
     AND CONSTRAINT_TYPE = 'CHECK'
);
SET @ddl := IF(@ck_exists = 0,
  'ALTER TABLE quality_rule ADD CONSTRAINT ck_rule_type CHECK (rule_type IN (''required'',''unique'',''range'',''enum'',''format'',''json_format'',''class_imbalance'',''referential_integrity''))',
  'SELECT ''[skip] quality_rule.ck_rule_type 已存在'' AS note');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 1.3 dataset_version.quality_score：当前质量分（评分回写目标）
SET @col_exists := (
  SELECT COUNT(*) FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = 'research_data_guard'
     AND TABLE_NAME = 'dataset_version'
     AND COLUMN_NAME = 'quality_score'
);
SET @ddl := IF(@col_exists = 0,
  'ALTER TABLE dataset_version ADD COLUMN quality_score DECIMAL(6,2) NULL COMMENT ''最近一次质检得分'' AFTER issue_open_count',
  'SELECT ''[skip] dataset_version.quality_score 已存在'' AS note');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 1.4 import_batch.issue_count：预检异常数（批次追踪展示）
SET @col_exists := (
  SELECT COUNT(*) FROM information_schema.COLUMNS
   WHERE TABLE_SCHEMA = 'research_data_guard'
     AND TABLE_NAME = 'import_batch'
     AND COLUMN_NAME = 'issue_count'
);
SET @ddl := IF(@col_exists = 0,
  'ALTER TABLE import_batch ADD COLUMN issue_count INT UNSIGNED NOT NULL DEFAULT 0 COMMENT ''预检异常数'' AFTER record_count',
  'SELECT ''[skip] import_batch.issue_count 已存在'' AS note');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- ============================================================
-- 2. 新表 3 张（IF NOT EXISTS，幂等）
-- ============================================================

-- 2.1 质检运行记录（体检报告历史）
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

-- 2.2 实验↔版本 多对多（标注用途）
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

-- 2.3 实验复现信息（1:1）
CREATE TABLE IF NOT EXISTS experiment_config (
  experiment_id BIGINT UNSIGNED PRIMARY KEY,
  hyperparams   JSON         NULL COMMENT '超参 JSON',
  random_seed   INT          NULL COMMENT '随机种子',
  environment   VARCHAR(500) NULL COMMENT '运行环境描述',
  code_version  VARCHAR(64)  NULL COMMENT '代码版本/commit',
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_ec_exp FOREIGN KEY (experiment_id) REFERENCES experiment(experiment_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='实验复现信息';

-- 既有实验回填到多绑定表（保证血缘连续性；幂等：ON DUPLICATE KEY 不报错）
INSERT INTO experiment_version (experiment_id, version_id, purpose)
SELECT experiment_id, version_id, 'train' FROM experiment
ON DUPLICATE KEY UPDATE purpose = VALUES(purpose);

-- ============================================================
-- 3. 新视图 3 张 + 重定义 v_lineage_edge（CREATE OR REPLACE，幂等）
-- ============================================================

-- 3.1 样本级影响追踪事实视图（非递归；版本链由后端递归 CTE 走）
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

-- 3.2 修复记录 + 操作人脱敏名（「最近七天谁修复最多」）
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

-- 3.3 数据集×版本 质量分数趋势（当前值 + 历史）
CREATE OR REPLACE VIEW v_quality_score AS
SELECT d.dataset_id, d.name AS dataset_name,
       v.version_id, v.version_no, v.status AS version_status,
       COALESCE(v.quality_score, 100.00) AS current_score,
       q.run_id, q.score, q.sample_total, q.distinct_issue_samples, q.issue_count,
       q.rule_breakdown, q.triggered_by, q.run_at
  FROM dataset_version v
  JOIN dataset d ON d.dataset_id = v.dataset_id
  LEFT JOIN quality_check_run q ON q.version_id = v.version_id;

-- 3.4 血缘边视图重定义：used_by 边改读多绑定表（保持既有递归血缘可用）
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

-- ============================================================
-- 4. 新函数 fn_quality_score（去重样本维度评分，单一口径）
-- ============================================================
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

-- ============================================================
-- 5. 存储过程（重定义 2 个 + 新增 1 个）
-- ============================================================
DROP PROCEDURE IF EXISTS sp_run_quality_check;
DROP PROCEDURE IF EXISTS sp_restore_version;
DROP PROCEDURE IF EXISTS sp_create_version_from_batch;
DELIMITER //

-- 5.1 sp_run_quality_check：八类规则集合式检测 + 评分回写（3 参）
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

-- 5.2 sp_restore_version：历史版本克隆为 draft（行锁防并发 + 版本号唯一校验）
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

-- 5.3 sp_create_version_from_batch：从批次建版本（解析 numeric_value）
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

-- ============================================================
-- 6. 触发器（新增 1 个 + 重定义 1 个）
-- ============================================================
DROP TRIGGER IF EXISTS trg_qcr_after_insert;
DROP TRIGGER IF EXISTS trg_version_before_update;
DELIMITER //

-- 6.1 评分回写：质检运行记录插入后，回写当前分到版本（只改 dataset_version，不触发质检本身）
CREATE TRIGGER trg_qcr_after_insert
AFTER INSERT ON quality_check_run
FOR EACH ROW
BEGIN
  UPDATE dataset_version SET quality_score = NEW.score WHERE version_id = NEW.version_id;
END //

-- 6.2 防篡改：released/archived 版本的 quality_score 一并纳入保护（重定义，保留原逻辑）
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

-- ============================================================
-- 7. 索引 2 个（幂等：information_schema 判断，存在则跳过）
-- ============================================================

-- 7.1 样本级影响追踪：按 sample_no 反查
SET @idx_exists := (
  SELECT COUNT(*) FROM information_schema.STATISTICS
   WHERE TABLE_SCHEMA = 'research_data_guard'
     AND TABLE_NAME = 'quality_issue'
     AND INDEX_NAME = 'idx_issue_sample'
);
SET @ddl := IF(@idx_exists = 0,
  'CREATE INDEX idx_issue_sample ON quality_issue(sample_no)',
  'SELECT ''[skip] idx_issue_sample 已存在'' AS note');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- 7.2 批次追踪：按状态 + 时间过滤
SET @idx_exists := (
  SELECT COUNT(*) FROM information_schema.STATISTICS
   WHERE TABLE_SCHEMA = 'research_data_guard'
     AND TABLE_NAME = 'import_batch'
     AND INDEX_NAME = 'idx_batch_status_time'
);
SET @ddl := IF(@idx_exists = 0,
  'CREATE INDEX idx_batch_status_time ON import_batch(status, created_at)',
  'SELECT ''[skip] idx_batch_status_time 已存在'' AS note');
PREPARE stmt FROM @ddl; EXECUTE stmt; DEALLOCATE PREPARE stmt;

-- ============================================================
-- 8. 最小权限账号扩权（rdg_ai_ro，幂等 GRANT）
-- ============================================================
GRANT SELECT ON research_data_guard.v_impact_sample    TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.v_repair_overview  TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.v_quality_score    TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.experiment_version TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.experiment_config  TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.quality_check_run  TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
FLUSH PRIVILEGES;

-- ============================================================
-- 9. 幂等自检（信息只读，可安全重复执行）
-- ============================================================
SELECT '新表(3)' AS obj, COUNT(*) AS cnt
  FROM information_schema.tables
 WHERE table_schema = 'research_data_guard'
   AND table_name IN ('quality_check_run','experiment_version','experiment_config')
UNION ALL
SELECT '新视图(3)', COUNT(*)
  FROM information_schema.views
 WHERE table_schema = 'research_data_guard'
   AND table_name IN ('v_impact_sample','v_repair_overview','v_quality_score')
UNION ALL
SELECT '新函数(1)', COUNT(*)
  FROM information_schema.routines
 WHERE routine_schema = 'research_data_guard' AND routine_type = 'FUNCTION'
   AND routine_name = 'fn_quality_score'
UNION ALL
SELECT '过程(3)', COUNT(*)
  FROM information_schema.routines
 WHERE routine_schema = 'research_data_guard' AND routine_type = 'PROCEDURE'
   AND routine_name IN ('sp_run_quality_check','sp_restore_version','sp_create_version_from_batch')
UNION ALL
SELECT '触发器(2)', COUNT(*)
  FROM information_schema.triggers
 WHERE trigger_schema = 'research_data_guard'
   AND trigger_name IN ('trg_qcr_after_insert','trg_version_before_update');
