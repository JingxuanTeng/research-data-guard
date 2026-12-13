-- ============================================================
-- 研数盾 索引性能对比与复杂查询验证脚本（EXPLAIN ANALYZE）
-- 前置：01~11 已执行
-- ============================================================

USE research_data_guard;

-- 1. 多表连接 + 分组聚合：统计各项目各版本下标签样本分布
SELECT p.name AS project_name,
       d.name AS dataset_name,
       v.version_no,
       v.status,
       s.label,
       COUNT(*) AS sample_cnt
  FROM project p
  JOIN dataset d ON p.project_id = d.project_id
  JOIN dataset_version v ON d.dataset_id = v.dataset_id
  JOIN sample_record s ON v.version_id = s.version_id
 GROUP BY p.name, d.name, v.version_no, v.status, s.label
 ORDER BY v.version_no, sample_cnt DESC;

-- 2. 嵌套子查询：检索引用了存在 high 严重度历史异常版本的实验
SELECT e.experiment_id, e.name, e.version_id, e.status
  FROM experiment e
 WHERE e.version_id IN (
   SELECT DISTINCT qi.version_id
     FROM quality_issue qi
    WHERE qi.severity = 'high'
 )
 ORDER BY e.experiment_id;

-- 3. 脱敏分析视图与递归血缘验证
SELECT * FROM v_version_overview ORDER BY version_id;
SELECT * FROM v_quality_summary ORDER BY version_id, rule_id;
CALL sp_compare_experiment(1, 2);

WITH RECURSIVE impact AS (
  SELECT CAST('version' AS CHAR(10)) AS node_type, version_id AS node_id, 0 AS depth,
         CAST(version_no AS CHAR(200)) AS path
    FROM dataset_version WHERE version_id = 1
  UNION ALL
  SELECT CAST(e.to_type AS CHAR(10)), e.to_id, i.depth + 1, CONCAT(i.path, ' > ', e.to_id)
    FROM impact i
    JOIN v_lineage_edge e ON e.from_type = i.node_type AND e.from_id = i.node_id
   WHERE i.depth < 6
)
SELECT node_type, node_id, depth, path FROM impact ORDER BY depth, node_id;

-- 4. 索引性能对比基准（灌入 3000 条样本与 1200 条异常至临时草稿版本 V99.0，结束后自动清理）
DROP PROCEDURE IF EXISTS sp_run_index_benchmark;
DELIMITER //
CREATE PROCEDURE sp_run_index_benchmark()
BEGIN
  DECLARE v_bench_ver BIGINT UNSIGNED;
  DECLARE i INT DEFAULT 1;

  DELETE FROM dataset_version WHERE dataset_id = 1 AND version_no = 'V99.0';

  INSERT INTO dataset_version (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, created_by)
  VALUES (1, 'V99.0', NULL, 'draft', 0, 0, 2);
  SET v_bench_ver = LAST_INSERT_ID();

  START TRANSACTION;
  WHILE i <= 3000 DO
    INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json, is_valid)
    VALUES (
      v_bench_ver,
      CONCAT('B', LPAD(i, 5, '0')),
      CONCAT('/images/bench_', i, '.jpg'),
      ELT((i MOD 5) + 1, 'car', 'pedestrian', 'bicycle', 'traffic_light', 'none'),
      JSON_OBJECT('x', i MOD 500, 'y', i MOD 300, 'w', 40, 'h', 60),
      1
    );
    IF i <= 1200 THEN
      INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail, repaired_in_version_id)
      VALUES (
        v_bench_ver,
        (i MOD 5) + 1,
        CONCAT('B', LPAD(i, 5, '0')),
        ELT((i MOD 3) + 1, 'high', 'medium', 'low'),
        ELT((i MOD 3) + 1, 'open', 'repaired', 'waived'),
        CONCAT('基准测试异常 #', i),
        IF((i MOD 3) = 1, 2, NULL)
      );
    END IF;
    SET i = i + 1;
  END WHILE;
  COMMIT;

  SELECT '--- 1) quality_issue 使用复合索引 idx_issue_dashboard (EXPLAIN ANALYZE) ---' AS note;
  EXPLAIN ANALYZE SELECT issue_id, sample_no, detail
    FROM quality_issue
   WHERE version_id = v_bench_ver AND status = 'open' AND severity = 'high';

  SELECT '--- 2) quality_issue 忽略组合索引时的扫描对比 (EXPLAIN ANALYZE) ---' AS note;
  EXPLAIN ANALYZE SELECT issue_id, sample_no, detail
    FROM quality_issue IGNORE INDEX (idx_issue_dashboard, idx_issue_list)
   WHERE version_id = v_bench_ver AND status = 'open' AND severity = 'high';

  SELECT '--- 3) sample_record(label, is_valid) 建索引前全表扫描 (EXPLAIN ANALYZE) ---' AS note;
  EXPLAIN ANALYZE SELECT sample_id, sample_no
    FROM sample_record
   WHERE label = 'car' AND is_valid = 1;

  CREATE INDEX idx_bench_sample_label ON sample_record(label, is_valid);

  SELECT '--- 4) sample_record(label, is_valid) 建索引后索引查找 (EXPLAIN ANALYZE) ---' AS note;
  EXPLAIN ANALYZE SELECT sample_id, sample_no
    FROM sample_record
   WHERE label = 'car' AND is_valid = 1;

  DROP INDEX idx_bench_sample_label ON sample_record;

  DELETE FROM dataset_version WHERE version_id = v_bench_ver;
END //
DELIMITER ;

CALL sp_run_index_benchmark();
DROP PROCEDURE sp_run_index_benchmark;
