-- ============================================================
-- 研数盾 数据库增强脚本（第 2 阶段）
-- 前置：01_schema.sql ~ 06_seed.sql 已执行
-- 内容：
--   1. 导入文件内容持久化列（解决 create-version 空版本）
--   2. 样本数自动维护触发器（sample_count 与明细永远一致）
--   3. 存储过程 4 个：建版本 / 质检入库 / 版本差异 / 归档审计
--   4. 函数 2 个：异常率 / 版本链根节点
--   5. 视图 3 个：质检看板 / 指标趋势 / 项目概览
--   6. 索引补齐 + 审计归档表
-- MySQL 8.0+ / InnoDB / utf8mb4
-- ============================================================

USE research_data_guard;

-- ============================================================
-- 1. 导入文件内容持久化
--    原始 CSV 文本 + 解析后的行 JSON 一并入库，
--    使「上传 → 建版本」可以完全在数据库侧完成，不再依赖本地文件路径
-- ============================================================
ALTER TABLE import_file
  ADD COLUMN content   MEDIUMTEXT NULL COMMENT '原始CSV文本（utf-8）',
  ADD COLUMN rows_json LONGTEXT   NULL COMMENT '解析后的行数组JSON，供 JSON_TABLE 展开';

-- 审计归档表（冷数据），供 sp_archive_audit 使用
CREATE TABLE IF NOT EXISTS audit_log_archive (
  audit_id    BIGINT UNSIGNED NOT NULL,
  operator_id BIGINT UNSIGNED NOT NULL,
  entity_type VARCHAR(32)  NOT NULL,
  entity_id   BIGINT UNSIGNED NOT NULL,
  action      VARCHAR(32)  NOT NULL,
  detail      VARCHAR(500) NULL,
  created_at  DATETIME     NOT NULL,
  archived_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (audit_id),
  KEY idx_archive_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='审计日志归档（冷数据）';

-- ============================================================
-- 2. sample_count 由触发器维护
--    原先 sample_count 只由应用层赋值，与 sample_record 实际行数容易不一致；
--    这里改为每次增删样本后按 COUNT(*) 重算，保证强一致且幂等
-- ============================================================
DROP TRIGGER IF EXISTS trg_sample_after_insert;
DROP TRIGGER IF EXISTS trg_sample_after_delete;
DROP TRIGGER IF EXISTS trg_sample_after_update;
DELIMITER //

CREATE TRIGGER trg_sample_after_insert
AFTER INSERT ON sample_record
FOR EACH ROW
BEGIN
  UPDATE dataset_version
     SET sample_count = (SELECT COUNT(*) FROM sample_record WHERE version_id = NEW.version_id)
   WHERE version_id = NEW.version_id;
END //

CREATE TRIGGER trg_sample_after_delete
AFTER DELETE ON sample_record
FOR EACH ROW
BEGIN
  UPDATE dataset_version
     SET sample_count = (SELECT COUNT(*) FROM sample_record WHERE version_id = OLD.version_id)
   WHERE version_id = OLD.version_id;
END //

CREATE TRIGGER trg_sample_after_update
AFTER UPDATE ON sample_record
FOR EACH ROW
BEGIN
  IF OLD.version_id <> NEW.version_id THEN
    UPDATE dataset_version
       SET sample_count = (SELECT COUNT(*) FROM sample_record WHERE version_id = OLD.version_id)
     WHERE version_id = OLD.version_id;
  END IF;
  UPDATE dataset_version
     SET sample_count = (SELECT COUNT(*) FROM sample_record WHERE version_id = NEW.version_id)
   WHERE version_id = NEW.version_id;
END //

-- ============================================================
-- 3. 存储过程
-- ============================================================

-- 3.1 sp_create_version_from_batch
--     从导入批次建 draft 版本：JSON_TABLE 展开 rows_json → sample_record
--     全程单事务；重复版本号 / 批次已导入 / 内容为空 用 SIGNAL 中断
--     返回结果集：version_id, version_no, sample_count
DROP PROCEDURE IF EXISTS sp_create_version_from_batch //
CREATE PROCEDURE sp_create_version_from_batch(
  IN p_batch_id     BIGINT UNSIGNED,
  IN p_version_no   VARCHAR(16),
  IN p_operator_id  BIGINT UNSIGNED
)
BEGIN
  DECLARE v_dataset_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_batch_status VARCHAR(10) DEFAULT NULL;
  DECLARE v_rows LONGTEXT DEFAULT NULL;
  DECLARE v_exists INT DEFAULT 0;
  DECLARE v_version_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_cnt INT DEFAULT 0;

  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  START TRANSACTION;

  -- 批次行锁，避免并发重复导入同一批次
  SELECT dataset_id, status INTO v_dataset_id, v_batch_status
    FROM import_batch WHERE batch_id = p_batch_id FOR UPDATE;

  IF v_dataset_id IS NULL THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '导入批次不存在';
  END IF;
  IF v_batch_status = 'imported' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '该批次已导入过，不能重复创建版本';
  END IF;

  SELECT COUNT(*) INTO v_exists
    FROM dataset_version
   WHERE dataset_id = v_dataset_id AND version_no = p_version_no;
  IF v_exists > 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '该数据集下版本号已存在';
  END IF;

  SELECT rows_json INTO v_rows
    FROM import_file WHERE batch_id = p_batch_id ORDER BY file_id LIMIT 1;
  IF v_rows IS NULL OR JSON_LENGTH(v_rows) = 0 THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '该批次没有可解析的内容行';
  END IF;

  -- 建版本（sample_count 由触发器重算，这里先置 0）
  INSERT INTO dataset_version
    (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, created_by)
  VALUES (v_dataset_id, p_version_no, NULL, 'draft', 0, 0, p_operator_id);
  SET v_version_id = LAST_INSERT_ID();

  -- JSON_TABLE 展开数组，按 sample_no 去重（保留首次出现），空编号不入库
  INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json)
  SELECT v_version_id,
         t.sample_no,
         NULLIF(t.image_path, ''),
         NULLIF(t.label, ''),
         CASE WHEN t.bbox_json IS NOT NULL AND JSON_VALID(t.bbox_json) THEN t.bbox_json ELSE NULL END
    FROM (
      SELECT jt.*,
             ROW_NUMBER() OVER (PARTITION BY jt.sample_no ORDER BY jt.ord) AS rn
        FROM JSON_TABLE(
               v_rows, '$[*]' COLUMNS (
                 ord        FOR ORDINALITY,
                 sample_no  VARCHAR(64)  PATH '$.sample_no',
                 image_path VARCHAR(255) PATH '$.image_path',
                 label      VARCHAR(32)  PATH '$.label',
                 bbox_json  VARCHAR(2000) PATH '$.bbox_json'
               )
             ) AS jt
    ) AS t
   WHERE t.rn = 1
     AND t.sample_no IS NOT NULL
     AND t.sample_no <> '';

  UPDATE import_batch SET status = 'imported', record_count = (SELECT COUNT(*) FROM sample_record WHERE version_id = v_version_id)
   WHERE batch_id = p_batch_id;

  INSERT INTO audit_log (operator_id, entity_type, entity_id, action, detail)
  VALUES (p_operator_id, 'version', v_version_id, 'create',
          CONCAT('从批次建版本 batch_id=', p_batch_id, ', version_no=', p_version_no));

  COMMIT;

  SELECT v_version_id AS version_id, p_version_no AS version_no,
         (SELECT sample_count FROM dataset_version WHERE version_id = v_version_id) AS sample_count;
END //

-- 3.2 sp_run_quality_check
--     集合式质检：规则在 SQL 侧 JOIN 展开，不再逐行 Python 循环
--     幂等：先清掉该版本此前产生的 open 异常，再按规则重算
--     返回结果集：issue_count
DROP PROCEDURE IF EXISTS sp_run_quality_check //
CREATE PROCEDURE sp_run_quality_check(
  IN p_version_id BIGINT UNSIGNED,
  IN p_dataset_id BIGINT UNSIGNED
)
BEGIN
  DECLARE v_allowed VARCHAR(500) DEFAULT NULL;
  DECLARE v_issue_count INT DEFAULT 0;

  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  START TRANSACTION;

  -- 幂等：清空本版本 open 异常（触发器会同步 issue_open_count）
  DELETE FROM quality_issue WHERE version_id = p_version_id AND status = 'open';

  -- required: sample_no
  INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
  SELECT p_version_id, r.rule_id, s.sample_no, r.severity, 'open',
         CONCAT(r.field_name, '必填但为空')
    FROM sample_record s
    JOIN quality_rule r
      ON r.dataset_id = p_dataset_id AND r.rule_type = 'required' AND r.field_name = 'sample_no'
   WHERE s.version_id = p_version_id AND (s.sample_no IS NULL OR s.sample_no = '');

  -- required: label
  INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
  SELECT p_version_id, r.rule_id, s.sample_no, r.severity, 'open',
         CONCAT(r.field_name, '必填但为空')
    FROM sample_record s
    JOIN quality_rule r
      ON r.dataset_id = p_dataset_id AND r.rule_type = 'required' AND r.field_name = 'label'
   WHERE s.version_id = p_version_id AND (s.label IS NULL OR s.label = '');

  -- required: image_path
  INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
  SELECT p_version_id, r.rule_id, s.sample_no, r.severity, 'open',
         CONCAT(r.field_name, '必填但为空')
    FROM sample_record s
    JOIN quality_rule r
      ON r.dataset_id = p_dataset_id AND r.rule_type = 'required' AND r.field_name = 'image_path'
   WHERE s.version_id = p_version_id AND (s.image_path IS NULL OR s.image_path = '');

  -- enum: label（合法值取 dataset_schema.allowed_values，FIND_IN_SET 判断）
  SELECT allowed_values INTO v_allowed
    FROM dataset_schema
   WHERE dataset_id = p_dataset_id AND field_name = 'label'
   LIMIT 1;

  IF v_allowed IS NOT NULL AND v_allowed <> '' THEN
    INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
    SELECT p_version_id, r.rule_id, s.sample_no, r.severity, 'open',
           CONCAT('label=', s.label, '不在合法值列表')
      FROM sample_record s
      JOIN quality_rule r
        ON r.dataset_id = p_dataset_id AND r.rule_type = 'enum' AND r.field_name = 'label'
     WHERE s.version_id = p_version_id
       AND s.label IS NOT NULL AND s.label <> ''
       AND FIND_IN_SET(s.label, v_allowed) = 0;
  END IF;

  -- format: image_path 必须是常见图片后缀（配合 UI 里可配置的 format 规则生效）
  INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
  SELECT p_version_id, r.rule_id, s.sample_no, r.severity, 'open',
         CONCAT('image_path=', s.image_path, ' 不是合法图片路径')
    FROM sample_record s
    JOIN quality_rule r
      ON r.dataset_id = p_dataset_id AND r.rule_type = 'format' AND r.field_name = 'image_path'
   WHERE s.version_id = p_version_id
     AND s.image_path IS NOT NULL AND s.image_path <> ''
     AND s.image_path NOT REGEXP '\\.(jpg|jpeg|png|bmp|gif|webp)$';

  -- unique: sample_no（每个重复编号报一条，注明重复次数）
  INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail)
  SELECT p_version_id, r.rule_id, d.sample_no, r.severity, 'open',
         CONCAT('sample_no=', d.sample_no, '重复(', d.cnt, '次)')
    FROM (
      SELECT sample_no, COUNT(*) AS cnt
        FROM sample_record
       WHERE version_id = p_version_id AND sample_no IS NOT NULL AND sample_no <> ''
       GROUP BY sample_no
      HAVING COUNT(*) > 1
    ) d
    JOIN quality_rule r
      ON r.dataset_id = p_dataset_id AND r.rule_type = 'unique' AND r.field_name = 'sample_no';

  -- range 规则：当前数据模型没有数值列，暂不生成异常
  -- （bbox_json 为 JSON 类型，入库即校验合法性，format 规则改为校验 image_path 后缀）

  SELECT COUNT(*) INTO v_issue_count
    FROM quality_issue WHERE version_id = p_version_id AND status = 'open';

  COMMIT;

  SELECT v_issue_count AS issue_count;
END //

-- 3.3 sp_version_diff
--     两版本样本集合差异：新增 / 删除 / 变更
DROP PROCEDURE IF EXISTS sp_version_diff //
CREATE PROCEDURE sp_version_diff(
  IN p_a_version_id BIGINT UNSIGNED,
  IN p_b_version_id BIGINT UNSIGNED
)
BEGIN
  SELECT 'added' AS diff_type, b.sample_no,
         NULL AS label_a, b.label AS label_b,
         NULL AS bbox_a, CAST(b.bbox_json AS CHAR) AS bbox_b
    FROM sample_record b
    LEFT JOIN sample_record a
      ON a.version_id = p_a_version_id AND a.sample_no = b.sample_no
   WHERE b.version_id = p_b_version_id AND a.sample_id IS NULL

  UNION ALL

  SELECT 'removed', a.sample_no,
         a.label, NULL,
         CAST(a.bbox_json AS CHAR), NULL
    FROM sample_record a
    LEFT JOIN sample_record b
      ON b.version_id = p_b_version_id AND b.sample_no = a.sample_no
   WHERE a.version_id = p_a_version_id AND b.sample_id IS NULL

  UNION ALL

  SELECT 'changed', a.sample_no,
         a.label, b.label,
         CAST(a.bbox_json AS CHAR), CAST(b.bbox_json AS CHAR)
    FROM sample_record a
    JOIN sample_record b
      ON b.version_id = p_b_version_id AND b.sample_no = a.sample_no
   WHERE a.version_id = p_a_version_id
     AND (NOT (a.label <=> b.label)
       OR NOT (CAST(a.bbox_json AS CHAR) <=> CAST(b.bbox_json AS CHAR))
       OR NOT (a.image_path <=> b.image_path))

  ORDER BY diff_type, sample_no;
END //

-- 3.4 sp_archive_audit
--     把 N 天前的审计日志搬到归档表后删除，控制主表体量
DROP PROCEDURE IF EXISTS sp_archive_audit //
CREATE PROCEDURE sp_archive_audit(IN p_keep_days INT)
BEGIN
  DECLARE v_moved INT DEFAULT 0;
  DECLARE v_cutoff DATETIME;

  DECLARE EXIT HANDLER FOR SQLEXCEPTION
  BEGIN
    ROLLBACK;
    RESIGNAL;
  END;

  SET v_cutoff = DATE_SUB(NOW(), INTERVAL p_keep_days DAY);

  START TRANSACTION;

  INSERT INTO audit_log_archive
    (audit_id, operator_id, entity_type, entity_id, action, detail, created_at)
  SELECT audit_id, operator_id, entity_type, entity_id, action, detail, created_at
    FROM audit_log
   WHERE created_at < v_cutoff;

  SET v_moved = ROW_COUNT();

  DELETE FROM audit_log WHERE created_at < v_cutoff;

  COMMIT;

  SELECT v_moved AS archived_rows, v_cutoff AS cutoff;
END //

DELIMITER ;

-- ============================================================
-- 4. 函数
-- ============================================================
DROP FUNCTION IF EXISTS fn_issue_rate;
DROP FUNCTION IF EXISTS fn_version_root;
DELIMITER //

-- 4.1 fn_issue_rate：版本异常率（open 异常数 / 样本数 * 100）
CREATE FUNCTION fn_issue_rate(p_version_id BIGINT UNSIGNED)
RETURNS DECIMAL(6,2)
READS SQL DATA
BEGIN
  DECLARE v_total INT DEFAULT 0;
  DECLARE v_open INT DEFAULT 0;

  SELECT COUNT(*) INTO v_total FROM sample_record WHERE version_id = p_version_id;
  SELECT COUNT(*) INTO v_open  FROM quality_issue WHERE version_id = p_version_id AND status = 'open';

  IF v_total = 0 THEN
    RETURN 0.00;
  END IF;
  RETURN ROUND(v_open * 100.0 / v_total, 2);
END //

-- 4.2 fn_version_root：沿 parent_version_id 回溯到版本链根节点（带环保护）
CREATE FUNCTION fn_version_root(p_version_id BIGINT UNSIGNED)
RETURNS BIGINT UNSIGNED
READS SQL DATA
BEGIN
  DECLARE v_cur BIGINT UNSIGNED DEFAULT p_version_id;
  DECLARE v_parent BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_guard INT DEFAULT 0;

  my_loop: LOOP
    SET v_parent = (SELECT parent_version_id FROM dataset_version WHERE version_id = v_cur);
    IF v_parent IS NULL OR v_guard >= 64 THEN
      LEAVE my_loop;
    END IF;
    SET v_cur = v_parent;
    SET v_guard = v_guard + 1;
  END LOOP;

  RETURN v_cur;
END //

DELIMITER ;

-- ============================================================
-- 5. 视图
-- ============================================================

-- 5.1 质检看板：数据集 × 版本 的异常分布与异常率
CREATE OR REPLACE VIEW v_quality_dashboard AS
SELECT d.dataset_id,
       d.name AS dataset_name,
       v.version_id,
       v.version_no,
       v.status AS version_status,
       v.sample_count,
       COALESCE(SUM(CASE WHEN qi.status = 'open' AND qi.severity = 'high'   THEN 1 ELSE 0 END), 0) AS open_high,
       COALESCE(SUM(CASE WHEN qi.status = 'open' AND qi.severity = 'medium' THEN 1 ELSE 0 END), 0) AS open_medium,
       COALESCE(SUM(CASE WHEN qi.status = 'open' AND qi.severity = 'low'    THEN 1 ELSE 0 END), 0) AS open_low,
       COALESCE(SUM(CASE WHEN qi.status = 'repaired' THEN 1 ELSE 0 END), 0) AS repaired_count,
       COALESCE(SUM(CASE WHEN qi.status = 'waived'   THEN 1 ELSE 0 END), 0) AS waived_count,
       COUNT(qi.issue_id) AS total_issues,
       ROUND(COALESCE(SUM(CASE WHEN qi.status = 'open' THEN 1 ELSE 0 END), 0) * 100.0
             / NULLIF(v.sample_count, 0), 2) AS issue_rate_pct
  FROM dataset_version v
  JOIN dataset d ON d.dataset_id = v.dataset_id
  LEFT JOIN quality_issue qi ON qi.version_id = v.version_id
 GROUP BY d.dataset_id, d.name, v.version_id, v.version_no, v.status, v.sample_count;

-- 5.2 指标趋势：同名指标按实验时间排序，用窗口函数取上一值算增量
CREATE OR REPLACE VIEW v_version_metric_trend AS
SELECT em.metric_name,
       em.split,
       e.experiment_id,
       e.name AS experiment_name,
       e.version_id,
       dv.version_no,
       e.created_at,
       em.metric_value,
       LAG(em.metric_value) OVER (
         PARTITION BY em.metric_name, em.split
         ORDER BY e.created_at, e.experiment_id
       ) AS prev_value,
       ROUND(em.metric_value - LAG(em.metric_value) OVER (
         PARTITION BY em.metric_name, em.split
         ORDER BY e.created_at, e.experiment_id
       ), 4) AS delta
  FROM experiment_metric em
  JOIN experiment e   ON e.experiment_id = em.experiment_id
  JOIN dataset_version dv ON dv.version_id = e.version_id;

-- 5.3 项目概览：项目级数据集/版本/实验/异常汇总（用标量子查询避免多表 JOIN 的笛卡尔放大）
CREATE OR REPLACE VIEW v_project_overview AS
SELECT p.project_id,
       p.name AS project_name,
       p.owner_id,
       u.display_name AS owner_name,
       (SELECT COUNT(*) FROM dataset d
         WHERE d.project_id = p.project_id) AS dataset_count,
       (SELECT COUNT(*) FROM dataset_version v
          JOIN dataset d ON d.dataset_id = v.dataset_id
         WHERE d.project_id = p.project_id) AS version_count,
       (SELECT COUNT(*) FROM dataset_version v
          JOIN dataset d ON d.dataset_id = v.dataset_id
         WHERE d.project_id = p.project_id AND v.status = 'released') AS released_version_count,
       (SELECT COUNT(*) FROM experiment e
         WHERE e.project_id = p.project_id) AS experiment_count,
       (SELECT COUNT(*) FROM quality_issue qi
          JOIN dataset_version v ON v.version_id = qi.version_id
          JOIN dataset d ON d.dataset_id = v.dataset_id
         WHERE d.project_id = p.project_id AND qi.status = 'open') AS open_issue_count
  FROM project p
  JOIN sys_user u ON u.user_id = p.owner_id;

-- ============================================================
-- 6. 索引补齐
-- ============================================================
-- 质检列表：list_issues 的过滤 + 排序是 (version_id, [status], severity DESC, detected_at DESC)，
-- 原 idx_issue_dashboard(version_id,status,severity) 缺 detected_at，排序仍需 filesort
CREATE INDEX idx_issue_list ON quality_issue(version_id, status, severity, detected_at);

-- 指标排名/趋势：按指标名取各实验值
CREATE INDEX idx_metric_name ON experiment_metric(metric_name, split, metric_value);

-- 版本链回溯：fn_version_root / 血缘递归
CREATE INDEX idx_ver_parent ON dataset_version(parent_version_id);
