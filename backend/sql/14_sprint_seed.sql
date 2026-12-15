-- ============================================================
-- 研数盾 冲刺演示数据补齐脚本（14 号，幂等可重跑）
-- 前置：01~13 已执行（13_sprint_enhance.sql 已应用）
-- 用法：mysql -uroot -p123 research_data_guard < backend/sql/14_sprint_seed.sql
--
-- 背景：主库 demo 数据存在四处缺口，会导致演示时雷达图只有 4 维、工作台无质检记录、
--       评分趋势全默认 100：
--         quality_rule 仅 7 行（required/unique/enum/format），缺 4 类规则；
--         quality_check_run 0 行；dataset_version.quality_score 全 NULL；
--         sample_record.numeric_value 全 NULL。
--
-- 本脚本只「增补」dataset 1（障碍物标注集）的演示数据，不改任何既有种子行：
--   A. 补 4 条 quality_rule（params/enabled/threshold 严格对齐 13 号
--      sp_run_quality_check 的真实解析逻辑，见各列注释）：
--        1) range                 field_name=numeric_value  params='{"min":0,"max":1}'
--           （过程读取 JSON_EXTRACT(params,'$.min'/'$.max') 与 s.numeric_value 比较）
--        2) json_format           field_name=bbox_json      params='["x","y","w","h"]'
--           （过程用 JSON_TABLE(r.params, '$[*]') 展开为键名列表，故 params 必须是 JSON 数组，
--             不是对象、也没有 "keys" 包裹）
--        3) class_imbalance       field_name=label          threshold='5'
--           （过程按 label 占比 < COALESCE(NULLIF(threshold,''),'5') % 判命中；5 样本各占 20% 不命中）
--        4) referential_integrity field_name=label          params=NULL
--           （过程 LEFT JOIN dataset_schema(label).allowed_values, 用 FIND_IN_SET 做存在性校验）
--   B. 用 sp_restore_version(2, 'V1.2', 1) 从已发布 V1.1（version_id=2）克隆出 draft 版本 V1.2；
--      若 V1.2 已存在则直接复用（幂等）；克隆后把 V1.2 全部样本 numeric_value 置 0.9000（合法 0~1），
--      仅 S003 置 1.5000（越界）→ 触发 range 规则。
--   C. 若 V1.2 尚无 quality_check_run 记录，则 CALL sp_run_quality_check(<V1.2 id>, 1, 'manual')：
--      预期 open 异常 1 条（range / S003 / medium），fn_quality_score = (5-1)/5*100 = 80.00，
--      quality_check_run 落 1 行（rule_breakdown={"range":1}），
--      触发器 trg_qcr_after_insert 回写 dataset_version.quality_score = 80.00。
--   D. V1.0（version_id=1）/ V1.1（version_id=2）为 released 快照，本脚本不做任何改动，
--      执行后它们 status 仍为 released、quality_score 仍为 NULL。
--
-- 幂等说明：规则用 INSERT ... WHERE NOT EXISTS（按 dataset_id + rule_type 去重）；
--           V1.2 存在则跳过恢复；已有质检运行记录则跳过过程调用。重复执行不新增规则/版本/运行行。
-- ============================================================

SET NAMES utf8mb4;
USE research_data_guard;

-- ------------------------------------------------------------
-- A. 补 4 类质检规则（dataset 1）
-- ------------------------------------------------------------
INSERT INTO quality_rule (dataset_id, rule_name, rule_type, field_name, params, severity, enabled, threshold)
SELECT 1, '数值范围校验', 'range', 'numeric_value', '{"min":0,"max":1}', 'medium', 1, NULL
  FROM DUAL
 WHERE NOT EXISTS (
   SELECT 1 FROM quality_rule WHERE dataset_id = 1 AND rule_type = 'range'
 );

INSERT INTO quality_rule (dataset_id, rule_name, rule_type, field_name, params, severity, enabled, threshold)
SELECT 1, '标注框JSON字段完整性', 'json_format', 'bbox_json', '["x","y","w","h"]', 'low', 1, NULL
  FROM DUAL
 WHERE NOT EXISTS (
   SELECT 1 FROM quality_rule WHERE dataset_id = 1 AND rule_type = 'json_format'
 );

INSERT INTO quality_rule (dataset_id, rule_name, rule_type, field_name, params, severity, enabled, threshold)
SELECT 1, '标签类别不平衡', 'class_imbalance', 'label', NULL, 'medium', 1, '5'
  FROM DUAL
 WHERE NOT EXISTS (
   SELECT 1 FROM quality_rule WHERE dataset_id = 1 AND rule_type = 'class_imbalance'
 );

INSERT INTO quality_rule (dataset_id, rule_name, rule_type, field_name, params, severity, enabled, threshold)
SELECT 1, '标签引用完整性', 'referential_integrity', 'label', NULL, 'medium', 1, NULL
  FROM DUAL
 WHERE NOT EXISTS (
   SELECT 1 FROM quality_rule WHERE dataset_id = 1 AND rule_type = 'referential_integrity'
 );

-- ------------------------------------------------------------
-- B + C. 恢复 draft V1.2 → 设置 numeric_value → 执行质检（封装为临时过程以支持条件调用）
-- ------------------------------------------------------------
DROP PROCEDURE IF EXISTS sp_sprint_seed_14;
DELIMITER //

CREATE PROCEDURE sp_sprint_seed_14()
BEGIN
  DECLARE v_ver_id BIGINT UNSIGNED DEFAULT NULL;
  DECLARE v_runs INT UNSIGNED DEFAULT 0;

  -- B1. 若 V1.2 尚不存在，从已发布 V1.1（version_id=2）恢复为 draft（过程内自带事务与审计）
  SELECT version_id INTO v_ver_id
    FROM dataset_version
   WHERE dataset_id = 1 AND version_no = 'V1.2'
   ORDER BY version_id LIMIT 1;

  IF v_ver_id IS NULL THEN
    CALL sp_restore_version(2, 'V1.2', 1);
    SELECT version_id INTO v_ver_id
      FROM dataset_version
     WHERE dataset_id = 1 AND version_no = 'V1.2'
     ORDER BY version_id LIMIT 1;
  END IF;

  IF v_ver_id IS NULL THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '14 号脚本失败：未能创建 V1.2';
  END IF;

  -- B2. numeric_value：全部样本 0.9000（合法区间 0~1），仅 S003 越界为 1.5000
  UPDATE sample_record
     SET numeric_value = 0.9000
   WHERE version_id = v_ver_id;
  UPDATE sample_record
     SET numeric_value = 1.5000
   WHERE version_id = v_ver_id AND sample_no = 'S003';

  -- C. 仅在无质检运行记录时执行一次（过程本身幂等：先清 open 再重算，但每次都会新增运行行）
  SELECT COUNT(*) INTO v_runs
    FROM quality_check_run
   WHERE version_id = v_ver_id;

  IF v_runs = 0 THEN
    CALL sp_run_quality_check(v_ver_id, 1, 'manual');
  END IF;
END //

DELIMITER ;

CALL sp_sprint_seed_14();
DROP PROCEDURE IF EXISTS sp_sprint_seed_14;

-- ------------------------------------------------------------
-- D. 执行结果自检（只读，便于核对）
-- ------------------------------------------------------------
SELECT '规则总数(dataset=1)' AS item, COUNT(*) AS val
  FROM quality_rule WHERE dataset_id = 1
UNION ALL
SELECT CONCAT('规则数-', rule_type), COUNT(*)
  FROM quality_rule WHERE dataset_id = 1 GROUP BY rule_type
UNION ALL
SELECT 'V1.2 版本ID', MAX(version_id)
  FROM dataset_version WHERE dataset_id = 1 AND version_no = 'V1.2'
UNION ALL
SELECT 'V1.2 状态/样本数/分数', CONCAT(MAX(status), '/', MAX(sample_count), '/', IFNULL(MAX(quality_score), 'NULL'))
  FROM dataset_version WHERE dataset_id = 1 AND version_no = 'V1.2'
UNION ALL
SELECT 'V1.2 open 异常条数', COUNT(*)
  FROM quality_issue qi
  JOIN dataset_version v ON v.version_id = qi.version_id
 WHERE v.dataset_id = 1 AND v.version_no = 'V1.2' AND qi.status = 'open'
UNION ALL
SELECT 'V1.0/V1.1 保持 released 且未改分', COUNT(*)
  FROM dataset_version
 WHERE version_id IN (1, 2) AND status = 'released' AND quality_score IS NULL;

-- V1.2 质检明细（应 1 条：range / S003 / medium / numeric_value=1.5000 超出阈值）
SELECT qi.issue_id, qi.sample_no, qi.severity, qi.status, r.rule_type, qi.detail
  FROM quality_issue qi
  JOIN quality_rule r ON r.rule_id = qi.rule_id
  JOIN dataset_version v ON v.version_id = qi.version_id
 WHERE v.dataset_id = 1 AND v.version_no = 'V1.2'
 ORDER BY qi.issue_id;

-- V1.2 最近一次质检运行（应 1 行：score=80.00, issue_count=1, rule_breakdown={"range": 1}）
SELECT q.run_id, q.version_id, q.dataset_id, q.score, q.sample_total,
       q.distinct_issue_samples, q.issue_count, q.rule_breakdown, q.triggered_by, q.run_at
  FROM quality_check_run q
  JOIN dataset_version v ON v.version_id = q.version_id
 WHERE v.dataset_id = 1 AND v.version_no = 'V1.2'
 ORDER BY q.run_id DESC LIMIT 1;
