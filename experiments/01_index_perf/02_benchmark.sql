-- ============================================================
-- 实验一：索引性能优化 —— 02 基准测试（批量造数 + 三方案对比）
-- ============================================================
-- 【重要】需 DDL 账号执行（先跑 01_setup.sql 建库建表）。
-- 本脚本定义一个存储过程 sp_benchmark(行数, 规模标签)：
--   1) 用笛卡尔积批量 INSERT...SELECT 造数（100w 控制在 <3 分钟）
--   2) 对「全表扫描 / 复合索引 / 覆盖索引」三方案各执行 3 次取最小耗时
--   3) 耗时写入 idx_bench_result，并输出三方案的 EXPLAIN ANALYZE 计划
-- 执行：CALL sp_benchmark(10000,   '1w');
--       CALL sp_benchmark(100000,  '10w');
--       CALL sp_benchmark(500000,  '50w');
--       CALL sp_benchmark(1000000, '100w');
-- 最后：SELECT * FROM idx_bench_result ORDER BY run_id;  得到完整对比表
-- ============================================================

USE rdg_exp01;

DROP PROCEDURE IF EXISTS sp_benchmark;
DELIMITER //

CREATE PROCEDURE sp_benchmark(IN p_rows INT, IN p_tag VARCHAR(20))
BEGIN
  DECLARE v_t0  DATETIME(6);
  DECLARE v_t1  DATETIME(6);
  DECLARE v_ms  DECIMAL(12,3);
  DECLARE v_cnt BIGINT;
  DECLARE v_loops INT DEFAULT 1;

  -- ----------------------------------------------------------
  -- 1. 重建数据：数字表 6 次笛卡尔积生成 1..1,000,000 连续序号
  --    （1w/10w/50w/100w 均 ≤ 100w，单表物化，避免逐行循环）
  -- ----------------------------------------------------------
  DELETE FROM idx_bench;
  SET v_t0 = SYSDATE(6);
  INSERT INTO idx_bench (version_id, status, severity, label, is_valid, payload)
  SELECT (t.n MOD 100) + 1                                  AS version_id,
         ELT((t.n MOD 3) + 1, 'open', 'closed', 'pending')  AS status,
         ELT((t.n MOD 3) + 1, 'high', 'medium', 'low')      AS severity,
         ELT((t.n MOD 5) + 1, 'car', 'pedestrian', 'bicycle', 'traffic_light', 'none') AS label,
         IF(t.n MOD 7 = 0, 0, 1)                            AS is_valid,
         CONCAT('payload-', LPAD(t.n, 10, '0'))             AS payload
    FROM (SELECT (d0.n*100000 + d1.n*10000 + d2.n*1000 + d3.n*100 + d4.n*10 + d5.n + 1) AS n
            FROM digits d0, digits d1, digits d2, digits d3, digits d4, digits d5) t
   WHERE t.n <= p_rows;
  SET v_t1 = SYSDATE(6);
  SELECT CONCAT('[', p_tag, '] 造数完成：', p_rows, ' 行，耗时 ',
                TIMESTAMPDIFF(MICROSECOND, v_t0, v_t1) / 1000000, ' s') AS note;

  -- ----------------------------------------------------------
  -- 2. 方案一：全表扫描（强制忽略复合索引，type=ALL）
  -- ----------------------------------------------------------
  SET v_loops = 1; SET v_ms = 999999999;
  WHILE v_loops <= 3 DO
    SET v_t0 = SYSDATE(6);
    SELECT COUNT(*) INTO v_cnt
      FROM idx_bench IGNORE INDEX (idx_bench_comp, idx_bench_cover)
     WHERE version_id = 1 AND status = 'open' AND severity = 'high';
    SET v_t1 = SYSDATE(6);
    SET v_ms = LEAST(v_ms, TIMESTAMPDIFF(MICROSECOND, v_t0, v_t1) / 1000);
    SET v_loops = v_loops + 1;
  END WHILE;
  INSERT INTO idx_bench_result (scale, plan_name, query_label, elapsed_ms)
  VALUES (p_tag, 'full_scan', 'version_id+status+severity (IGNORE INDEX)', v_ms);

  -- ----------------------------------------------------------
  -- 3. 方案二：复合索引（version_id,status,severity），type=ref
  -- ----------------------------------------------------------
  SET v_loops = 1; SET v_ms = 999999999;
  WHILE v_loops <= 3 DO
    SET v_t0 = SYSDATE(6);
    SELECT COUNT(*) INTO v_cnt
      FROM idx_bench
     WHERE version_id = 1 AND status = 'open' AND severity = 'high';
    SET v_t1 = SYSDATE(6);
    SET v_ms = LEAST(v_ms, TIMESTAMPDIFF(MICROSECOND, v_t0, v_t1) / 1000);
    SET v_loops = v_loops + 1;
  END WHILE;
  INSERT INTO idx_bench_result (scale, plan_name, query_label, elapsed_ms)
  VALUES (p_tag, 'composite', 'version_id+status+severity (idx_bench_comp)', v_ms);

  -- ----------------------------------------------------------
  -- 4. 方案三：覆盖索引（label,is_valid），index-only 不回表
  --    查询列 id,label,is_valid 均在 idx_bench_cover 内（id 为隐式主键后缀）
  -- ----------------------------------------------------------
  SET v_loops = 1; SET v_ms = 999999999;
  WHILE v_loops <= 3 DO
    SET v_t0 = SYSDATE(6);
    SELECT COUNT(*) INTO v_cnt
      FROM idx_bench
     WHERE label = 'car' AND is_valid = 1;
    SET v_t1 = SYSDATE(6);
    SET v_ms = LEAST(v_ms, TIMESTAMPDIFF(MICROSECOND, v_t0, v_t1) / 1000);
    SET v_loops = v_loops + 1;
  END WHILE;
  INSERT INTO idx_bench_result (scale, plan_name, query_label, elapsed_ms)
  VALUES (p_tag, 'covering', 'label+is_valid (idx_bench_cover, Using index)', v_ms);

  -- ----------------------------------------------------------
  -- 5. 输出三方案执行计划（EXPLAIN ANALYZE，供人核验 type/key/rows/Extra）
  -- ----------------------------------------------------------
  SELECT CONCAT('===== [', p_tag, '] 方案一 全表扫描 EXPLAIN ANALYZE =====') AS note;
  EXPLAIN ANALYZE SELECT COUNT(*)
    FROM idx_bench IGNORE INDEX (idx_bench_comp, idx_bench_cover)
   WHERE version_id = 1 AND status = 'open' AND severity = 'high';

  SELECT CONCAT('===== [', p_tag, '] 方案二 复合索引 EXPLAIN ANALYZE =====') AS note;
  EXPLAIN ANALYZE SELECT COUNT(*)
    FROM idx_bench
   WHERE version_id = 1 AND status = 'open' AND severity = 'high';

  SELECT CONCAT('===== [', p_tag, '] 方案三 覆盖索引 EXPLAIN ANALYZE =====') AS note;
  EXPLAIN ANALYZE SELECT id, label, is_valid
    FROM idx_bench
   WHERE label = 'car' AND is_valid = 1;
END //

DELIMITER ;

-- 便捷执行四档规模（逐档调用；100w 造数已控制为批量 INSERT...SELECT）
-- CALL sp_benchmark(10000,   '1w');
-- CALL sp_benchmark(100000,  '10w');
-- CALL sp_benchmark(500000,  '50w');
-- CALL sp_benchmark(1000000, '100w');
-- SELECT * FROM idx_bench_result ORDER BY run_id;
