-- ============================================================
-- 研数盾 触发器（5 个）
-- trg_issue_after_insert: issue插入后 → issue_open_count + 1
-- trg_issue_after_update: issue更新后 → 维护 issue_open_count
-- trg_issue_after_delete: issue删除后 → issue_open_count - 1
-- trg_repair_after_insert: repair_record插入后回写issue状态
-- trg_experiment_audit: 实验创建写审计
-- ============================================================

USE research_data_guard;
DELIMITER //

-- 1. issue插入后 → issue_open_count + 1
CREATE TRIGGER trg_issue_after_insert
AFTER INSERT ON quality_issue
FOR EACH ROW
BEGIN
  IF NEW.status = 'open' THEN
    UPDATE dataset_version
      SET issue_open_count = issue_open_count + 1
      WHERE version_id = NEW.version_id;
  END IF;
END //

-- 2. issue更新后 → 维护 issue_open_count
CREATE TRIGGER trg_issue_after_update
AFTER UPDATE ON quality_issue
FOR EACH ROW
BEGIN
  IF OLD.status = 'open' AND NEW.status != 'open' THEN
    UPDATE dataset_version
      SET issue_open_count = issue_open_count - 1
      WHERE version_id = NEW.version_id;
  ELSEIF OLD.status != 'open' AND NEW.status = 'open' THEN
    UPDATE dataset_version
      SET issue_open_count = issue_open_count + 1
      WHERE version_id = NEW.version_id;
  END IF;
END //

-- 3. issue删除后 → issue_open_count - 1
CREATE TRIGGER trg_issue_after_delete
AFTER DELETE ON quality_issue
FOR EACH ROW
BEGIN
  IF OLD.status = 'open' THEN
    UPDATE dataset_version
      SET issue_open_count = issue_open_count - 1
      WHERE version_id = OLD.version_id;
  END IF;
END //

-- 4. repair_record插入后 → 回写issue状态为repaired
CREATE TRIGGER trg_repair_after_insert
AFTER INSERT ON repair_record
FOR EACH ROW
BEGIN
  UPDATE quality_issue
    SET status = 'repaired',
        repaired_in_version_id = NEW.to_version_id
    WHERE issue_id = NEW.issue_id;
END //

-- 5. 实验创建后 → 写审计
CREATE TRIGGER trg_experiment_after_insert
AFTER INSERT ON experiment
FOR EACH ROW
BEGIN
  INSERT INTO audit_log (operator_id, entity_type, entity_id, action, detail)
    VALUES (NEW.created_by, 'experiment', NEW.experiment_id, 'create',
            CONCAT('创建实验, version_id=', NEW.version_id));
END //

DELIMITER ;
