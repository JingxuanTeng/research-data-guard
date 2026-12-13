-- ============================================================
-- 研数盾 存储过程（2 个）
-- sp_publish_version: 发布事务（校验→改状态→写审计）
-- sp_compare_experiment: 传入两个实验id，返回指标差异
-- ============================================================

USE research_data_guard;
DELIMITER //

-- 1. 发布版本存储过程
-- 校验：status=draft 且 issue_open_count=0
-- 成功：改状态为released，写published_at，写审计
-- 失败：SIGNAL中断
CREATE PROCEDURE sp_publish_version(
  IN p_version_id BIGINT UNSIGNED,
  IN p_operator_id BIGINT UNSIGNED
)
BEGIN
  DECLARE v_status VARCHAR(10);
  DECLARE v_issue_count INT UNSIGNED;
  DECLARE v_dataset_id BIGINT UNSIGNED;

  START TRANSACTION;

  SELECT status, issue_open_count, dataset_id
    INTO v_status, v_issue_count, v_dataset_id
    FROM dataset_version
    WHERE version_id = p_version_id
    FOR UPDATE;

  -- 校验1：版本必须存在
  IF v_status IS NULL THEN
    ROLLBACK;
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = '版本不存在';
  END IF;

  -- 校验2：状态必须是draft
  IF v_status != 'draft' THEN
    ROLLBACK;
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = '版本状态不是draft，无法发布';
  END IF;

  -- 校验3：open异常必须为0
  IF v_issue_count > 0 THEN
    ROLLBACK;
    SIGNAL SQLSTATE '45000'
      SET MESSAGE_TEXT = '存在未解决的open异常，无法发布';
  END IF;

  -- 执行发布
  UPDATE dataset_version
    SET status = 'released', published_at = NOW()
    WHERE version_id = p_version_id;

  -- 写审计
  INSERT INTO audit_log (operator_id, entity_type, entity_id, action, detail)
    VALUES (p_operator_id, 'version', p_version_id, 'publish',
            CONCAT('发布版本, dataset_id=', v_dataset_id));

  COMMIT;
END //

-- 2. 实验指标对比存储过程
-- 传入两个实验id，返回同名指标的值与差异
CREATE PROCEDURE sp_compare_experiment(
  IN p_exp_a_id BIGINT UNSIGNED,
  IN p_exp_b_id BIGINT UNSIGNED
)
BEGIN
  SELECT a.experiment_id AS exp_a_id,
         b.experiment_id AS exp_b_id,
         a.metric_name,
         a.split,
         a.metric_value AS value_a,
         b.metric_value AS value_b,
         ROUND(b.metric_value - a.metric_value, 4) AS diff,
         ROUND((b.metric_value - a.metric_value) / NULLIF(a.metric_value, 0) * 100, 2) AS pct_change
    FROM experiment_metric a
    JOIN experiment_metric b
      ON a.metric_name = b.metric_name
     AND a.split = b.split
     AND a.experiment_id = p_exp_a_id
     AND b.experiment_id = p_exp_b_id
   ORDER BY a.metric_name, a.split;
END //

DELIMITER ;
