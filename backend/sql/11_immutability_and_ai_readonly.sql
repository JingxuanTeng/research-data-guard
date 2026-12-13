-- ============================================================
-- 研数盾 不可变防篡改与 AI 只读脱敏隔离脚本
-- 前置：01~10 已执行
-- 内容：
--   1. 4 个 AI/分析专用脱敏视图（均含 project_id，屏蔽 sys_user.password）
--   2. 14 个 BEFORE 触发器：封死已发布/归档快照与历史记录篡改，同时兼容审计冷归档
--   3. AI 专用只读账号 rdg_ai_ro（物理禁止访问 sys_user 及任何写操作）
-- ============================================================

USE research_data_guard;

-- ============================================================
-- 1. 脱敏分析视图（与 03_view.sql / 07_enhance.sql 视图零重名）
-- ============================================================

-- 1.1 样本分析脱敏视图
CREATE OR REPLACE VIEW v_sample_overview AS
SELECT p.project_id,
       p.name AS project_name,
       d.dataset_id,
       d.name AS dataset_name,
       v.version_id,
       v.version_no,
       v.status AS version_status,
       s.sample_id,
       s.sample_no,
       s.image_path,
       s.label,
       s.bbox_json,
       s.is_valid
  FROM project p
  JOIN dataset d ON p.project_id = d.project_id
  JOIN dataset_version v ON d.dataset_id = v.dataset_id
  JOIN sample_record s ON v.version_id = s.version_id;

-- 1.2 质检规则异常汇总视图
CREATE OR REPLACE VIEW v_quality_summary AS
SELECT d.project_id,
       d.dataset_id,
       d.name AS dataset_name,
       v.version_id,
       v.version_no,
       v.status AS version_status,
       r.rule_id,
       r.rule_name,
       r.rule_type,
       qi.severity,
       qi.status AS issue_status,
       COUNT(*) AS issue_count
  FROM quality_issue qi
  JOIN quality_rule r ON qi.rule_id = r.rule_id
  JOIN dataset_version v ON qi.version_id = v.version_id
  JOIN dataset d ON v.dataset_id = d.dataset_id
 GROUP BY d.project_id, d.dataset_id, d.name, v.version_id, v.version_no, v.status,
          r.rule_id, r.rule_name, r.rule_type, qi.severity, qi.status;

-- 1.3 版本概览视图（带 project_id 与数据集名，供项目作用域隔离查询）
CREATE OR REPLACE VIEW v_version_overview AS
SELECT d.project_id,
       v.version_id,
       v.dataset_id,
       d.name AS dataset_name,
       v.version_no,
       v.status,
       v.sample_count,
       v.issue_open_count,
       v.published_at,
       v.parent_version_id,
       (SELECT COUNT(*) FROM experiment e WHERE e.version_id = v.version_id) AS experiment_count,
       (SELECT COUNT(*) FROM quality_issue qi WHERE qi.version_id = v.version_id AND qi.status = 'open') AS open_issue_count
  FROM dataset_version v
  JOIN dataset d ON v.dataset_id = d.dataset_id;

-- 1.4 实验与指标脱敏视图（仅暴露创建者显示名，屏蔽密码哈希）
CREATE OR REPLACE VIEW v_experiment_overview AS
SELECT e.experiment_id,
       e.project_id,
       p.name AS project_name,
       e.name AS experiment_name,
       e.status AS experiment_status,
       e.version_id,
       v.version_no,
       u.display_name AS creator_name,
       m.metric_name,
       m.split,
       m.metric_value,
       e.created_at
  FROM experiment e
  JOIN project p ON e.project_id = p.project_id
  JOIN dataset_version v ON e.version_id = v.version_id
  JOIN sys_user u ON e.created_by = u.user_id
  LEFT JOIN experiment_metric m ON e.experiment_id = m.experiment_id;

-- ============================================================
-- 2. 不可变快照与历史记录防篡改触发器（14 个 BEFORE 触发器）
-- ============================================================
DELIMITER //

-- 2.1 已发布/已归档版本的样本快照防新增、防修改（含跨版本转移）、防删除
DROP TRIGGER IF EXISTS trg_sample_before_insert //
CREATE TRIGGER trg_sample_before_insert
BEFORE INSERT ON sample_record
FOR EACH ROW
BEGIN
  DECLARE v_ver_status VARCHAR(16);
  SELECT status INTO v_ver_status FROM dataset_version WHERE version_id = NEW.version_id;
  IF v_ver_status IN ('released', 'archived') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '已发布或已归档版本禁止新增样本';
  END IF;
END //

DROP TRIGGER IF EXISTS trg_sample_before_update //
CREATE TRIGGER trg_sample_before_update
BEFORE UPDATE ON sample_record
FOR EACH ROW
BEGIN
  DECLARE v_old_status VARCHAR(16);
  DECLARE v_new_status VARCHAR(16);
  SELECT status INTO v_old_status FROM dataset_version WHERE version_id = OLD.version_id;
  IF v_old_status IN ('released', 'archived') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '已发布或已归档版本的样本快照禁止修改';
  END IF;
  IF NEW.version_id != OLD.version_id THEN
    SELECT status INTO v_new_status FROM dataset_version WHERE version_id = NEW.version_id;
    IF v_new_status IN ('released', 'archived') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '禁止将样本转移至已发布或已归档版本';
    END IF;
  END IF;
END //

DROP TRIGGER IF EXISTS trg_sample_before_delete //
CREATE TRIGGER trg_sample_before_delete
BEFORE DELETE ON sample_record
FOR EACH ROW
BEGIN
  DECLARE v_ver_status VARCHAR(16);
  SELECT status INTO v_ver_status FROM dataset_version WHERE version_id = OLD.version_id;
  IF v_ver_status IN ('released', 'archived') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '已发布或已归档版本的样本快照禁止删除';
  END IF;
END //

-- 2.2 已发布/已归档版本的质量异常防新增、防修改（含跨版本转移）、防删除
DROP TRIGGER IF EXISTS trg_issue_before_insert //
CREATE TRIGGER trg_issue_before_insert
BEFORE INSERT ON quality_issue
FOR EACH ROW
BEGIN
  DECLARE v_ver_status VARCHAR(16);
  SELECT status INTO v_ver_status FROM dataset_version WHERE version_id = NEW.version_id;
  IF v_ver_status IN ('released', 'archived') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '已发布或已归档版本禁止新增质量异常';
  END IF;
END //

DROP TRIGGER IF EXISTS trg_issue_before_update //
CREATE TRIGGER trg_issue_before_update
BEFORE UPDATE ON quality_issue
FOR EACH ROW
BEGIN
  DECLARE v_old_status VARCHAR(16);
  DECLARE v_new_status VARCHAR(16);
  SELECT status INTO v_old_status FROM dataset_version WHERE version_id = OLD.version_id;
  IF v_old_status IN ('released', 'archived') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '已发布或已归档版本的质量异常记录禁止修改';
  END IF;
  IF NEW.version_id != OLD.version_id THEN
    SELECT status INTO v_new_status FROM dataset_version WHERE version_id = NEW.version_id;
    IF v_new_status IN ('released', 'archived') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '禁止将质量异常转移至已发布或已归档版本';
    END IF;
  END IF;
END //

DROP TRIGGER IF EXISTS trg_issue_before_delete //
CREATE TRIGGER trg_issue_before_delete
BEFORE DELETE ON quality_issue
FOR EACH ROW
BEGIN
  DECLARE v_ver_status VARCHAR(16);
  SELECT status INTO v_ver_status FROM dataset_version WHERE version_id = OLD.version_id;
  IF v_ver_status IN ('released', 'archived') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '已发布或已归档版本的质量异常记录禁止删除';
  END IF;
END //

-- 2.3 已发布/已归档版本主记录防篡改（允许 released -> archived 归档流转）
DROP TRIGGER IF EXISTS trg_version_before_update //
CREATE TRIGGER trg_version_before_update
BEFORE UPDATE ON dataset_version
FOR EACH ROW
BEGIN
  IF OLD.status IN ('released', 'archived') THEN
    IF NEW.dataset_id != OLD.dataset_id
       OR NEW.version_no != OLD.version_no
       OR NOT (NEW.parent_version_id <=> OLD.parent_version_id)
       OR NEW.sample_count != OLD.sample_count
       OR NOT (NEW.published_at <=> OLD.published_at)
       OR NEW.created_by != OLD.created_by
       OR NEW.status = 'draft'
       OR (OLD.status = 'archived' AND NEW.status != 'archived') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '已发布或已归档版本的关键元信息不可篡改';
    END IF;
  END IF;
END //

DROP TRIGGER IF EXISTS trg_version_before_delete //
CREATE TRIGGER trg_version_before_delete
BEFORE DELETE ON dataset_version
FOR EACH ROW
BEGIN
  IF OLD.status IN ('released', 'archived') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '已发布或已归档版本禁止删除';
  END IF;
END //

-- 2.4 审计日志防篡改（UPDATE 一律禁止；DELETE 仅放行已写入 audit_log_archive 的冷归档清理）
DROP TRIGGER IF EXISTS trg_audit_before_update //
CREATE TRIGGER trg_audit_before_update
BEFORE UPDATE ON audit_log
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '审计日志只增不改，禁止更新';
END //

DROP TRIGGER IF EXISTS trg_audit_before_delete //
CREATE TRIGGER trg_audit_before_delete
BEFORE DELETE ON audit_log
FOR EACH ROW
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM audit_log_archive
     WHERE audit_id = OLD.audit_id AND created_at = OLD.created_at
  ) THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '审计日志未归档禁止删除';
  END IF;
END //

-- 2.5 修复记录与行级变更历史只增不改
DROP TRIGGER IF EXISTS trg_repair_before_update //
CREATE TRIGGER trg_repair_before_update
BEFORE UPDATE ON repair_record
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '修复记录不可篡改，禁止更新';
END //

DROP TRIGGER IF EXISTS trg_repair_before_delete //
CREATE TRIGGER trg_repair_before_delete
BEFORE DELETE ON repair_record
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '修复记录不可删除';
END //

DROP TRIGGER IF EXISTS trg_hist_before_update //
CREATE TRIGGER trg_hist_before_update
BEFORE UPDATE ON sample_record_hist
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '变更历史不可篡改，禁止更新';
END //

DROP TRIGGER IF EXISTS trg_hist_before_delete //
CREATE TRIGGER trg_hist_before_delete
BEFORE DELETE ON sample_record_hist
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '变更历史不可删除';
END //

DELIMITER ;

-- ============================================================
-- 3. AI 专用脱敏只读账号（严禁访问 sys_user，禁止任何写操作）
-- ============================================================
CREATE USER IF NOT EXISTS 'rdg_ai_ro'@'localhost' IDENTIFIED BY 'Rdg_ai_ro_2026!';
ALTER USER 'rdg_ai_ro'@'localhost' IDENTIFIED BY 'Rdg_ai_ro_2026!';
REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'rdg_ai_ro'@'localhost';

CREATE USER IF NOT EXISTS 'rdg_ai_ro'@'%' IDENTIFIED BY 'Rdg_ai_ro_2026!';
ALTER USER 'rdg_ai_ro'@'%' IDENTIFIED BY 'Rdg_ai_ro_2026!';
REVOKE ALL PRIVILEGES, GRANT OPTION FROM 'rdg_ai_ro'@'%';

-- 仅授予分析视图与非敏感业务表的 SELECT 权限（物理屏蔽 sys_user 与 project_member）
GRANT SELECT ON research_data_guard.v_sample_overview      TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.v_quality_summary      TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.v_version_overview     TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.v_experiment_overview  TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.v_version_summary      TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.v_experiment_compare   TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.v_lineage_edge         TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.v_quality_dashboard    TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.v_version_metric_trend TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.v_project_overview     TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';

GRANT SELECT ON research_data_guard.project                TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.dataset                TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.dataset_schema         TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.dataset_version        TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.sample_record          TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.sample_record_hist     TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.quality_rule           TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.quality_issue          TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.repair_record          TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.experiment             TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';
GRANT SELECT ON research_data_guard.experiment_metric      TO 'rdg_ai_ro'@'localhost', 'rdg_ai_ro'@'%';

FLUSH PRIVILEGES;
