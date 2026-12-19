-- ============================================================
-- 实验一：索引性能优化 —— 01 建库建表（DDL）
-- ============================================================
-- 【重要】本脚本需要 DDL 账号执行（root 或拥有 CREATE/DROP/ALTER 权限的账号）。
--         后端最小权限账号 rdg_app 只有 DML + EXECUTE，无法建表/建索引，
--         因此本实验在独立测试库 rdg_exp01 中执行，不污染业务库 research_data_guard。
-- 环境：MySQL 8.0+ / InnoDB / utf8mb4
-- 步骤：mysql -u<DDL账号> -p < 01_setup.sql
--       mysql -u<DDL账号> -p < 02_benchmark.sql
-- ============================================================

DROP DATABASE IF EXISTS rdg_exp01;
CREATE DATABASE rdg_exp01 DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE rdg_exp01;

-- ------------------------------------------------------------
-- 1. 基准表：同时承载「过滤查询」与「覆盖查询」两种负载
--    - 过滤负载列：version_id / status / severity（对应业务质检看板过滤）
--    - 覆盖负载列：label / is_valid（覆盖索引可完全覆盖查询列）
--    - payload：模拟覆盖索引无法覆盖、必须回表读取的真实业务列
-- ------------------------------------------------------------
CREATE TABLE idx_bench (
  id         BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  version_id BIGINT UNSIGNED NOT NULL,
  status     ENUM('open','closed','pending') NOT NULL,
  severity   ENUM('high','medium','low')     NOT NULL,
  label      VARCHAR(32) NOT NULL,
  is_valid   TINYINT(1)  NOT NULL,
  payload    VARCHAR(255) NOT NULL COMMENT '覆盖索引外需回表读取的业务列',
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci COMMENT='实验一索引基准表';

-- ------------------------------------------------------------
-- 2. 两个待测索引
--    2.1 复合索引（多列过滤）：服务 WHERE version_id=? AND status=? AND severity=?
--    2.2 覆盖索引：服务 WHERE label=? AND is_valid=?，且查询列均在索引内（含 InnoDB
--        二级索引隐式携带的主键 id），实现 index-only（Using index）不回表
-- ------------------------------------------------------------
CREATE INDEX idx_bench_comp  ON idx_bench(version_id, status, severity);
CREATE INDEX idx_bench_cover ON idx_bench(label, is_valid);

-- ------------------------------------------------------------
-- 3. 数字表：用于笛卡尔积批量生成 1~1,000,000 行，避免逐行循环
-- ------------------------------------------------------------
CREATE TABLE digits (n TINYINT UNSIGNED NOT NULL PRIMARY KEY);
INSERT INTO digits VALUES (0),(1),(2),(3),(4),(5),(6),(7),(8),(9);

-- ------------------------------------------------------------
-- 4. 结果记录表：存储过程把每档规模 × 三方案的耗时落表，便于导出对比
-- ------------------------------------------------------------
CREATE TABLE idx_bench_result (
  run_id        BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  scale         VARCHAR(20)  NOT NULL COMMENT '1w/10w/50w/100w',
  plan_name     VARCHAR(20)  NOT NULL COMMENT 'full_scan/composite/covering',
  query_label   VARCHAR(80)  NOT NULL,
  elapsed_ms    DECIMAL(12,3) NOT NULL COMMENT '3次执行取最小耗时',
  rows_examined BIGINT UNSIGNED NULL COMMENT 'EXPLAIN 预估扫描行数',
  access_type   VARCHAR(20)  NULL COMMENT 'EXPLAIN type: ALL/index/ref/range',
  used_key      VARCHAR(64)  NULL,
  extra         VARCHAR(200) NULL COMMENT 'Using index / Using filesort / Using temporary 等',
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='实验一基准结果';

-- 完成提示
SELECT '01_setup.sql 执行完成：已创建测试库 rdg_exp01 与 idx_bench/idx_bench_result/digits，下一步执行 02_benchmark.sql' AS note;
