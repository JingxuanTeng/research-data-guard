-- ============================================================
-- 研数盾 视图脚本（3 个视图）
-- v_lineage_edge: 血缘边（三源UNION）
-- v_version_summary: 版本摘要
-- v_experiment_compare: 实验指标对比
-- ============================================================

USE research_data_guard;

-- 1. 血缘边视图：版本演进 + 异常修复指向 + 实验引用
CREATE OR REPLACE VIEW v_lineage_edge AS
SELECT CAST('version' AS CHAR(10)) AS from_type, parent_version_id AS from_id,
       CAST('version' AS CHAR(10)) AS to_type,   version_id AS to_id,       CAST('evolve' AS CHAR(10)) AS relation
  FROM dataset_version WHERE parent_version_id IS NOT NULL
UNION ALL
SELECT CAST('issue' AS CHAR(10)), issue_id, CAST('version' AS CHAR(10)), repaired_in_version_id, CAST('fixed_in' AS CHAR(10))
  FROM quality_issue WHERE repaired_in_version_id IS NOT NULL
UNION ALL
SELECT CAST('version' AS CHAR(10)), version_id, CAST('experiment' AS CHAR(10)), experiment_id, CAST('used_by' AS CHAR(10))
  FROM experiment;

-- 2. 版本摘要：版本 + 样本数 + open异常 + 实验数
CREATE OR REPLACE VIEW v_version_summary AS
SELECT v.version_id,
       v.dataset_id,
       v.version_no,
       v.status,
       v.sample_count,
       v.issue_open_count,
       v.published_at,
       v.parent_version_id,
       (SELECT COUNT(*) FROM experiment e WHERE e.version_id = v.version_id) AS experiment_count,
       (SELECT COUNT(*) FROM quality_issue qi WHERE qi.version_id = v.version_id AND qi.status = 'open') AS open_issue_count
  FROM dataset_version v;

-- 3. 实验指标对比：两实验同名指标并排
CREATE OR REPLACE VIEW v_experiment_compare AS
SELECT a.experiment_id AS exp_a_id,
       b.experiment_id AS exp_b_id,
       a.metric_name,
       a.split,
       a.metric_value AS value_a,
       b.metric_value AS value_b,
       (b.metric_value - a.metric_value) AS diff,
       ROUND((b.metric_value - a.metric_value) / a.metric_value * 100, 2) AS pct_change
  FROM experiment_metric a
  JOIN experiment_metric b
    ON a.metric_name = b.metric_name
   AND a.split = b.split
   AND a.experiment_id < b.experiment_id;
