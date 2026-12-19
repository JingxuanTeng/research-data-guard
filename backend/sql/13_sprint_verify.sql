-- ============================================================
-- 研数盾 冲刺增量验收脚本（13 号增强的可执行断言）
-- 前置：01~12 + 13_sprint_enhance.sql 已应用到 research_data_guard
-- 用法：mysql -uroot -p123 research_data_guard < backend/sql/13_sprint_verify.sql
--
-- 内容：
--   Part A  对象存在性校验（information_schema）：新列 / 八类枚举 / CHECK /
--           新表 3 张 / 新视图 3 张 + v_lineage_edge / 新函数 1 / 过程 3 /
--           触发器 2 / 索引 2 / rdg_ai_ro 授权 6 对象 / 血缘 used_by 来自 experiment_version
--   Part B  场景断言（全部使用脚本自建的临时数据集 VERIFY_SPRINT_TMP_DS，末尾自清理）：
--           B1  100 样本临时版本 sample_count=100
--           B2  fn_quality_score：100 样本、3 个异常样本（其中 1 个 2 条异常）→ 97.00
--           B3  open 异常去重样本数 = 3（口径按 sample_no 去重）
--           B4/B5  越界 numeric_value=1.5 触发 range 异常，detail 含字段/实际值/阈值
--           B6-B8  sp_run_quality_check 评分 99.00 + quality_check_run 写行 +
--                  trg_qcr_after_insert 回写 dataset_version.quality_score
--           B9/B10 enabled=0 停用规则后不再产生 range 异常，评分回到 100.00
--           B11-B13 sp_restore_version 克隆为 draft：parent 指向源版本、样本逐条一致
--           B14 重复版本号被 SIGNAL 拦截（新版本号已存在）
--           B15 v_lineage_edge 的 used_by 边与 experiment_version 行数一致
--           B16 released/archived 版本的 quality_score 被 trg_version_before_update 拦截
--
-- 数据污染控制：
--   临时数据集（dataset / dataset_version / sample_record / quality_issue /
--   quality_check_run / quality_rule / dataset_schema）在结尾全部删除；
--   sp_restore_version / sp_publish_version 按设计写入的审计日志行，若指向
--   已删除的临时版本，则走冷归档路径（audit_log_archive → audit_log）归档后删除，
--   演示/实验数据集自身的审计记录与版本数据不受影响。
-- ============================================================

SET NAMES utf8mb4;
USE research_data_guard;

DROP TEMPORARY TABLE IF EXISTS tmp_verify;
CREATE TEMPORARY TABLE tmp_verify (
  seq      INT AUTO_INCREMENT PRIMARY KEY,
  item     VARCHAR(160) NOT NULL,
  expected VARCHAR(160) NOT NULL,
  actual   VARCHAR(255) NOT NULL,
  pass     TINYINT NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- ============================================================
-- Part A：information_schema 对象数量/定义校验
-- ============================================================

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A01 列 sample_record.numeric_value',
       '1', CAST(c AS CHAR), c = 1
  FROM (SELECT COUNT(*) c FROM information_schema.COLUMNS
         WHERE TABLE_SCHEMA='research_data_guard' AND TABLE_NAME='sample_record'
           AND COLUMN_NAME='numeric_value') t;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A02 列 quality_rule.enabled',
       '1', CAST(c AS CHAR), c = 1
  FROM (SELECT COUNT(*) c FROM information_schema.COLUMNS
         WHERE TABLE_SCHEMA='research_data_guard' AND TABLE_NAME='quality_rule'
           AND COLUMN_NAME='enabled') t;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A03 列 quality_rule.threshold',
       '1', CAST(c AS CHAR), c = 1
  FROM (SELECT COUNT(*) c FROM information_schema.COLUMNS
         WHERE TABLE_SCHEMA='research_data_guard' AND TABLE_NAME='quality_rule'
           AND COLUMN_NAME='threshold') t;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A04 列 dataset_version.quality_score',
       '1', CAST(c AS CHAR), c = 1
  FROM (SELECT COUNT(*) c FROM information_schema.COLUMNS
         WHERE TABLE_SCHEMA='research_data_guard' AND TABLE_NAME='dataset_version'
           AND COLUMN_NAME='quality_score') t;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A05 列 import_batch.issue_count',
       '1', CAST(c AS CHAR), c = 1
  FROM (SELECT COUNT(*) c FROM information_schema.COLUMNS
         WHERE TABLE_SCHEMA='research_data_guard' AND TABLE_NAME='import_batch'
           AND COLUMN_NAME='issue_count') t;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A06 quality_rule.rule_type 八类枚举齐全',
       '8类 keyword 均命中',
       (SELECT COLUMN_TYPE FROM information_schema.COLUMNS
         WHERE TABLE_SCHEMA='research_data_guard' AND TABLE_NAME='quality_rule'
           AND COLUMN_NAME='rule_type'),
       (SELECT (COLUMN_TYPE LIKE '%required%') + (COLUMN_TYPE LIKE '%unique%')
             + (COLUMN_TYPE LIKE '%range%') + (COLUMN_TYPE LIKE '%enum%')
             + (COLUMN_TYPE LIKE '%format%') + (COLUMN_TYPE LIKE '%json_format%')
             + (COLUMN_TYPE LIKE '%class_imbalance%') + (COLUMN_TYPE LIKE '%referential_integrity%')
          FROM information_schema.COLUMNS
         WHERE TABLE_SCHEMA='research_data_guard' AND TABLE_NAME='quality_rule'
           AND COLUMN_NAME='rule_type') = 8;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A07 CHECK 约束 ck_rule_type 存在',
       '1', CAST(c AS CHAR), c = 1
  FROM (SELECT COUNT(*) c FROM information_schema.TABLE_CONSTRAINTS
         WHERE CONSTRAINT_SCHEMA='research_data_guard' AND TABLE_NAME='quality_rule'
           AND CONSTRAINT_NAME='ck_rule_type' AND CONSTRAINT_TYPE='CHECK') t;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A08 新表 3 张（quality_check_run/experiment_version/experiment_config）',
       '3', CAST(c AS CHAR), c = 3
  FROM (SELECT COUNT(*) c FROM information_schema.TABLES
         WHERE TABLE_SCHEMA='research_data_guard'
           AND TABLE_NAME IN ('quality_check_run','experiment_version','experiment_config')) t;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A09 新视图 3 张（v_impact_sample/v_repair_overview/v_quality_score）',
       '3', CAST(c AS CHAR), c = 3
  FROM (SELECT COUNT(*) c FROM information_schema.VIEWS
         WHERE TABLE_SCHEMA='research_data_guard'
           AND TABLE_NAME IN ('v_impact_sample','v_repair_overview','v_quality_score')) t;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A10 v_lineage_edge 定义读取 experiment_version（used_by）',
       '1', CAST(c AS CHAR), c = 1
  FROM (SELECT COUNT(*) c FROM information_schema.VIEWS
         WHERE TABLE_SCHEMA='research_data_guard' AND TABLE_NAME='v_lineage_edge'
           AND VIEW_DEFINITION LIKE '%experiment_version%') t;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A11 新函数 fn_quality_score 存在',
       '1', CAST(c AS CHAR), c = 1
  FROM (SELECT COUNT(*) c FROM information_schema.ROUTINES
         WHERE ROUTINE_SCHEMA='research_data_guard' AND ROUTINE_TYPE='FUNCTION'
           AND ROUTINE_NAME='fn_quality_score') t;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A12 存储过程 3 个（sp_run_quality_check/sp_restore_version/sp_create_version_from_batch）',
       '3', CAST(c AS CHAR), c = 3
  FROM (SELECT COUNT(*) c FROM information_schema.ROUTINES
         WHERE ROUTINE_SCHEMA='research_data_guard' AND ROUTINE_TYPE='PROCEDURE'
           AND ROUTINE_NAME IN ('sp_run_quality_check','sp_restore_version','sp_create_version_from_batch')) t;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A13 触发器 2 个（trg_qcr_after_insert/trg_version_before_update）',
       '2', CAST(c AS CHAR), c = 2
  FROM (SELECT COUNT(*) c FROM information_schema.TRIGGERS
         WHERE TRIGGER_SCHEMA='research_data_guard'
           AND TRIGGER_NAME IN ('trg_qcr_after_insert','trg_version_before_update')) t;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A14 新索引 2 个（idx_issue_sample/idx_batch_status_time）',
       '2', CAST(c AS CHAR), c = 2
  FROM (SELECT COUNT(DISTINCT TABLE_NAME, INDEX_NAME) c FROM information_schema.STATISTICS
         WHERE TABLE_SCHEMA='research_data_guard'
           AND INDEX_NAME IN ('idx_issue_sample','idx_batch_status_time')) t;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'A15 rdg_ai_ro 对 6 个新对象有 SELECT 授权',
       '6', CAST(c AS CHAR), c = 6
  FROM (SELECT COUNT(DISTINCT TABLE_NAME) c FROM information_schema.TABLE_PRIVILEGES
         WHERE TABLE_SCHEMA='research_data_guard' AND PRIVILEGE_TYPE='SELECT'
           AND GRANTEE LIKE '''rdg_ai_ro''@%'
           AND TABLE_NAME IN ('v_impact_sample','v_repair_overview','v_quality_score',
                              'experiment_version','experiment_config','quality_check_run')) t;

-- ============================================================
-- Part B：场景断言（临时数据集，自建自清理）
-- ============================================================

-- ---------- 辅助过程：清理临时数据集（先删子表，避免 released 保护误伤） ----------
DROP PROCEDURE IF EXISTS sp_verify_cleanup;
DROP PROCEDURE IF EXISTS sp_verify_expect_dup_restore;
DROP PROCEDURE IF EXISTS sp_verify_released_guard;
DELIMITER //

CREATE PROCEDURE sp_verify_cleanup(IN p_name VARCHAR(128))
BEGIN
  DECLARE v_ds BIGINT UNSIGNED DEFAULT NULL;
  SELECT dataset_id INTO v_ds FROM dataset WHERE name = p_name ORDER BY dataset_id LIMIT 1;
  IF v_ds IS NOT NULL THEN
    -- 先把版本 id 落到临时表再删子表：避免「删除语句引用 dataset_version，
    -- 同时 AFTER 触发器又更新 dataset_version」触发 MySQL 1442 限制
    DROP TEMPORARY TABLE IF EXISTS tmp_verify_versions;
    CREATE TEMPORARY TABLE tmp_verify_versions (
      version_id BIGINT UNSIGNED PRIMARY KEY
    ) ENGINE=InnoDB;
    INSERT INTO tmp_verify_versions (version_id)
    SELECT version_id FROM dataset_version WHERE dataset_id = v_ds;

    DELETE FROM quality_issue WHERE version_id IN (SELECT version_id FROM tmp_verify_versions);
    DELETE FROM quality_check_run WHERE dataset_id = v_ds;
    DELETE FROM experiment_version WHERE version_id IN (SELECT version_id FROM tmp_verify_versions);
    DELETE FROM sample_record WHERE version_id IN (SELECT version_id FROM tmp_verify_versions);
    -- 解除版本自引用（fk_ver_parent）后再删版本行
    UPDATE dataset_version SET parent_version_id = NULL WHERE dataset_id = v_ds;
    DELETE FROM dataset_version WHERE dataset_id = v_ds;
    DELETE FROM quality_rule WHERE dataset_id = v_ds;
    DELETE FROM dataset_schema WHERE dataset_id = v_ds;
    DELETE FROM dataset WHERE dataset_id = v_ds;

    -- 清理指向已删版本的审计日志（sp_restore_version / sp_publish_version 写入）：
    -- 走 11 号设计的冷归档路径（先写 audit_log_archive 再删，满足
    -- trg_audit_before_delete 的「已归档方允许删」校验），只针对版本实体已不存在的行，
    -- 不影响演示/实验数据集的审计记录。
    INSERT INTO audit_log_archive (audit_id, operator_id, entity_type, entity_id, action, detail, created_at)
    SELECT a.audit_id, a.operator_id, a.entity_type, a.entity_id, a.action, a.detail, a.created_at
      FROM audit_log a
     WHERE a.entity_type = 'version'
       AND a.action IN ('publish', 'restore')
       AND a.entity_id NOT IN (SELECT version_id FROM dataset_version)
       AND NOT EXISTS (
         SELECT 1 FROM audit_log_archive x
          WHERE x.audit_id = a.audit_id AND x.created_at = a.created_at
       );

    DELETE FROM audit_log
     WHERE entity_type = 'version'
       AND action IN ('publish', 'restore')
       AND entity_id NOT IN (SELECT version_id FROM dataset_version)
       AND EXISTS (
         SELECT 1 FROM audit_log_archive x
          WHERE x.audit_id = audit_log.audit_id AND x.created_at = audit_log.created_at
       );

    DROP TEMPORARY TABLE IF EXISTS tmp_verify_versions;
  END IF;
END //

-- 尝试用已存在的版本号恢复：期望被 sp_restore_version SIGNAL 拦截
CREATE PROCEDURE sp_verify_expect_dup_restore(
  IN p_src BIGINT UNSIGNED, IN p_uid BIGINT UNSIGNED,
  OUT p_caught TINYINT, OUT p_msg VARCHAR(255)
)
BEGIN
  DECLARE v_msg VARCHAR(255);
  DECLARE CONTINUE HANDLER FOR SQLEXCEPTION
  BEGIN
    GET DIAGNOSTICS CONDITION 1 v_msg = MESSAGE_TEXT;
    SET p_caught := 1;
    SET p_msg := v_msg;
  END;
  SET p_caught := 0;
  SET p_msg := NULL;
  CALL sp_restore_version(p_src, 'V1.9', p_uid);
END //

-- 尝试修改 released/archived 版本的 quality_score：期望被 BEFORE 触发器拦截；
-- 若未被拦截则在事务内回滚，保证演示数据不被污染
CREATE PROCEDURE sp_verify_released_guard(
  IN p_vid BIGINT UNSIGNED,
  OUT p_caught TINYINT, OUT p_msg VARCHAR(255)
)
BEGIN
  DECLARE v_msg VARCHAR(255);
  DECLARE CONTINUE HANDLER FOR SQLEXCEPTION
  BEGIN
    GET DIAGNOSTICS CONDITION 1 v_msg = MESSAGE_TEXT;
    SET p_caught := 1;
    SET p_msg := v_msg;
  END;
  SET p_caught := 0;
  SET p_msg := NULL;
  START TRANSACTION;
  UPDATE dataset_version
     SET quality_score = IFNULL(quality_score, 0) + 1
   WHERE version_id = p_vid;
  ROLLBACK;
END //

DELIMITER ;

-- ---------- 准备：临时数据集 + range 规则 + 100 样本 draft 版本 ----------
SET @ds_name := 'VERIFY_SPRINT_TMP_DS';
CALL sp_verify_cleanup(@ds_name);

SET @pid := (SELECT MIN(project_id) FROM project);
SET @uid := (SELECT MIN(user_id) FROM sys_user);

INSERT INTO dataset (project_id, name, description)
VALUES (@pid, @ds_name, '13_sprint_verify 临时校验数据集（脚本末尾自动清理）');
SET @ds_id := LAST_INSERT_ID();

INSERT INTO quality_rule (dataset_id, rule_name, rule_type, field_name, params, severity, enabled, threshold)
VALUES (@ds_id, 'verify-range', 'range', 'numeric_value', '{"min":0,"max":1}', 'high', 1, NULL);
SET @rule_range := LAST_INSERT_ID();

INSERT INTO dataset_version (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, created_by)
VALUES (@ds_id, 'V1.0', NULL, 'draft', 0, 0, @uid);
SET @ver_src := LAST_INSERT_ID();

INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json, numeric_value)
WITH RECURSIVE seq(n) AS (
  SELECT 1 UNION ALL SELECT n + 1 FROM seq WHERE n < 100
)
SELECT @ver_src,
       CONCAT('S', LPAD(n, 3, '0')),
       CONCAT('/img/verify_', n, '.jpg'),
       'cat',
       JSON_OBJECT('x', 1, 'y', 2, 'w', 3, 'h', 4),
       0.5000
  FROM seq;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B01 临时版本 100 样本，sample_count 由触发器维护',
       '100', CAST(c AS CHAR), c = 100
  FROM (SELECT sample_count c FROM dataset_version WHERE version_id = @ver_src) t;

-- ---------- B2/B3：fn_quality_score 口径（100 样本 / 3 个异常样本 / 4 条 open 异常） ----------
INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail) VALUES
  (@ver_src, @rule_range, 'S001', 'high',   'open', 'verify-score-1'),
  (@ver_src, @rule_range, 'S002', 'medium', 'open', 'verify-score-2'),
  (@ver_src, @rule_range, 'S003', 'medium', 'open', 'verify-score-3a'),
  (@ver_src, @rule_range, 'S003', 'high',   'open', 'verify-score-3b');

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B02 fn_quality_score(100样本, 3异常样本其中1个2条异常) = 97.00',
       '97.00', CAST(fn_quality_score(@ver_src) AS CHAR), fn_quality_score(@ver_src) = 97.00;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B03 open 异常按 sample_no 去重样本数 = 3（条数 4）',
       '3', CAST(c AS CHAR), c = 3
  FROM (SELECT COUNT(DISTINCT sample_no) c FROM quality_issue
         WHERE version_id = @ver_src AND status = 'open') t;

-- ---------- B4/B5：越界 numeric_value=1.5 触发 range ----------
UPDATE sample_record SET numeric_value = 1.5000
 WHERE version_id = @ver_src AND sample_no = 'S050';

CALL sp_run_quality_check(@ver_src, @ds_id, 'verify');

SET @range_cnt := (SELECT COUNT(*) FROM quality_issue
                    WHERE version_id = @ver_src AND rule_id = @rule_range
                      AND sample_no = 'S050' AND status = 'open');
SET @range_detail := (SELECT detail FROM quality_issue
                       WHERE version_id = @ver_src AND rule_id = @rule_range
                       ORDER BY issue_id DESC LIMIT 1);

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B04 越界 numeric_value 检出 range 异常 1 条（S050）',
       '1', CAST(@range_cnt AS CHAR), @range_cnt = 1;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B05 range 异常 detail 含字段/实际值 1.5000/阈值',
       'numeric_value=1.5000 ... 超出阈值 {"min":0,"max":1}',
       IFNULL(@range_detail, 'NULL'),
       @range_detail LIKE 'numeric_value=1.5000%超出阈值%';

-- ---------- B6/B7/B8：评分 99.00 + 运行记录 + 触发器回写 ----------
SET @last_run_score := (SELECT score FROM quality_check_run
                         WHERE version_id = @ver_src ORDER BY run_id DESC LIMIT 1);
SET @last_run_by := (SELECT triggered_by FROM quality_check_run
                      WHERE version_id = @ver_src ORDER BY run_id DESC LIMIT 1);
SET @ver_score := (SELECT quality_score FROM dataset_version WHERE version_id = @ver_src);

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B06 质检后评分 = 99.00（1 个越界样本 / 100）',
       '99.00', CAST(fn_quality_score(@ver_src) AS CHAR), fn_quality_score(@ver_src) = 99.00;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B07 quality_check_run 写行（score=99.00, triggered_by=verify）',
       '99.00/verify', CONCAT(IFNULL(@last_run_score, 'NULL'), '/', IFNULL(@last_run_by, 'NULL')),
       (@last_run_score = 99.00 AND @last_run_by = 'verify');

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B08 trg_qcr_after_insert 回写 dataset_version.quality_score = 99.00',
       '99.00', IFNULL(CAST(@ver_score AS CHAR), 'NULL'), @ver_score = 99.00;

-- ---------- B9/B10：enabled=0 的规则不产生异常 ----------
UPDATE quality_rule SET enabled = 0 WHERE rule_id = @rule_range;

CALL sp_run_quality_check(@ver_src, @ds_id, 'verify');

SET @open_after_disable := (SELECT COUNT(*) FROM quality_issue
                             WHERE version_id = @ver_src AND status = 'open');

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B09 enabled=0 停用 range 规则后不产生异常（open=0）',
       '0', CAST(@open_after_disable AS CHAR), @open_after_disable = 0;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B10 停用规则后质量评分回到 100.00',
       '100.00', CAST(fn_quality_score(@ver_src) AS CHAR), fn_quality_score(@ver_src) = 100.00;

UPDATE quality_rule SET enabled = 1 WHERE rule_id = @rule_range;

-- ---------- B11-B14：sp_restore_version 克隆一致性 + 版本号唯一 ----------
CALL sp_restore_version(@ver_src, 'V1.9', @uid);
SET @ver_new := (SELECT version_id FROM dataset_version
                  WHERE dataset_id = @ds_id AND version_no = 'V1.9');

SET @clone_mismatch := (
  SELECT COUNT(*)
    FROM sample_record a
    LEFT JOIN sample_record b
      ON b.version_id = @ver_new AND b.sample_no = a.sample_no
   WHERE a.version_id = @ver_src
     AND (b.sample_id IS NULL
          OR NOT (a.image_path <=> b.image_path)
          OR NOT (a.label <=> b.label)
          OR NOT (a.bbox_json <=> b.bbox_json)
          OR NOT (a.numeric_value <=> b.numeric_value)
          OR NOT (a.is_valid <=> b.is_valid))
);

CALL sp_verify_expect_dup_restore(@ver_src, @uid, @dup_caught, @dup_msg);

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B11 恢复版本 parent_version_id 指向源版本',
       CAST(@ver_src AS CHAR),
       CAST((SELECT parent_version_id FROM dataset_version WHERE version_id = @ver_new) AS CHAR),
       (SELECT parent_version_id FROM dataset_version WHERE version_id = @ver_new) = @ver_src;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B12 恢复版本为 draft 且样本数 = 100',
       'draft/100',
       CONCAT((SELECT status FROM dataset_version WHERE version_id = @ver_new), '/',
              (SELECT sample_count FROM dataset_version WHERE version_id = @ver_new)),
       (SELECT status FROM dataset_version WHERE version_id = @ver_new) = 'draft'
       AND (SELECT sample_count FROM dataset_version WHERE version_id = @ver_new) = 100;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B13 克隆样本与源版本逐字段一致（含 numeric_value，差异 0 条）',
       '0', CAST(@clone_mismatch AS CHAR), @clone_mismatch = 0;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B14 重复版本号恢复被 SIGNAL 拦截',
       '新版本号已存在', IFNULL(@dup_msg, 'NULL'),
       (@dup_caught = 1 AND @dup_msg LIKE '%新版本号已存在%');

-- ---------- B15：v_lineage_edge used_by 边来自 experiment_version ----------
INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B15 v_lineage_edge used_by 边数 = experiment_version 行数',
       CAST((SELECT COUNT(*) FROM experiment_version) AS CHAR),
       CAST((SELECT COUNT(*) FROM v_lineage_edge WHERE relation = 'used_by') AS CHAR),
       (SELECT COUNT(*) FROM v_lineage_edge WHERE relation = 'used_by')
         = (SELECT COUNT(*) FROM experiment_version);

-- ---------- B16：released/archived 版本 quality_score 防篡改 ----------
SET @released_vid := IFNULL((SELECT version_id FROM dataset_version
                              WHERE status IN ('released', 'archived')
                              ORDER BY version_id LIMIT 1), 0);
SET @guard_caught := 0;
SET @guard_msg := NULL;
CALL sp_verify_released_guard(@released_vid, @guard_caught, @guard_msg);

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'B16 released/archived 版本 quality_score 被 trg_version_before_update 拦截',
       '已发布或已归档版本的关键元信息不可篡改',
       IFNULL(@guard_msg, '未拦截'),
       (@released_vid > 0 AND @guard_caught = 1
        AND @guard_msg LIKE '%关键元信息不可篡改%');

-- ============================================================
-- 清理：删除临时数据集全部数据 + 辅助过程，恢复演示库原状
-- ============================================================
CALL sp_verify_cleanup(@ds_name);
DROP PROCEDURE IF EXISTS sp_verify_cleanup;
DROP PROCEDURE IF EXISTS sp_verify_expect_dup_restore;
DROP PROCEDURE IF EXISTS sp_verify_released_guard;

INSERT INTO tmp_verify (item, expected, actual, pass)
SELECT 'C01 临时数据集已清理（残留数据集 0）',
       '0', CAST(c AS CHAR), c = 0
  FROM (SELECT COUNT(*) c FROM dataset WHERE name = 'VERIFY_SPRINT_TMP_DS') t;

-- ============================================================
-- 断言结果汇总（全部 PASS 即验收通过）
-- ============================================================
SELECT seq AS `#`, item, expected, actual,
       CASE pass WHEN 1 THEN 'PASS' ELSE 'FAIL' END AS result
  FROM tmp_verify
 ORDER BY seq;

SELECT COUNT(*) AS total_checks,
       SUM(pass = 1) AS passed,
       SUM(pass = 0) AS failed,
       IF(SUM(pass = 0) = 0, 'ALL PASS', 'HAS FAILURE') AS verdict
  FROM tmp_verify;

DROP TEMPORARY TABLE IF EXISTS tmp_verify;
