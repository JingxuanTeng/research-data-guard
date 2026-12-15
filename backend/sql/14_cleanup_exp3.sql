-- ============================================================
-- 研数盾 主库测试残留清理脚本（实验三 exp3_concurrency_* 数据集）
-- 需 DDL 账号（root）执行：mysql -uroot -p123 research_data_guard < backend/sql/14_cleanup_exp3.sql
--
-- 背景：实验三 run_concurrency.py 以最小权限账号 rdg_app 在业务库中创建
--       dataset「exp3_concurrency_<时间戳>」，其场景会产生 released 版本 / repair_record /
--       sample_record_hist / audit_log——这些是不可变或只增数据（K19 防篡改设计），
--       rdg_app 按设计无法删除，故会残留在主库。
--
-- 本脚本用 DDL 账号做「物理清理」，并保持防篡改触发器集合原样恢复：
--   1. 归档并删除「已不存在的版本」对应的审计日志（走设计好的冷归档路径
--      audit_log_archive → audit_log，满足 trg_audit_before_delete 的校验条件）；
--   2. 临时 DROP 6 个会拦截删除/回写的触发器（样本/异常/版本/修复/历史 的 BEFORE DELETE
--      与版本 BEFORE UPDATE），删除测试数据集子树后按原定义重建：
--        trg_sample_before_delete / trg_issue_before_delete / trg_version_before_delete /
--        trg_repair_before_delete / trg_hist_before_delete（11 号原定义）
--        trg_version_before_update（13 号重定义，含 issue_open_count + quality_score 保护）
--   3. 删除范围：name LIKE 'exp3\_concurrency\_%' 的 dataset 及其
--      quality_issue / quality_check_run / repair_record / sample_record_hist /
--      experiment_version / sample_record / dataset_version / quality_rule /
--      dataset_schema / import_file / import_batch；
--      其它演示数据集（dataset 1 障碍物标注集及其 V1.0/V1.1/V1.2）不受影响。
-- 幂等：可重复执行；已清理后再执行不报错（各 DELETE 影响 0 行，触发器按原定义重建）。
-- ============================================================

SET NAMES utf8mb4;
USE research_data_guard;

-- ------------------------------------------------------------
-- 0. 收集待清理版本 id（后续 DELETE 只引用临时表，避免 1442 限制）
-- ------------------------------------------------------------
DROP TEMPORARY TABLE IF EXISTS tmp_cleanup_versions;
DROP TEMPORARY TABLE IF EXISTS tmp_cleanup_versions2;
DROP TEMPORARY TABLE IF EXISTS tmp_cleanup_repairs;
CREATE TEMPORARY TABLE tmp_cleanup_versions (
  version_id BIGINT UNSIGNED PRIMARY KEY
) ENGINE=InnoDB;
CREATE TEMPORARY TABLE tmp_cleanup_versions2 (
  version_id BIGINT UNSIGNED PRIMARY KEY
) ENGINE=InnoDB;
CREATE TEMPORARY TABLE tmp_cleanup_repairs (
  repair_id BIGINT UNSIGNED PRIMARY KEY
) ENGINE=InnoDB;

INSERT INTO tmp_cleanup_versions (version_id)
SELECT v.version_id
  FROM dataset_version v
  JOIN dataset d ON d.dataset_id = v.dataset_id
 WHERE d.name LIKE 'exp3\_concurrency\_%';

-- 同一 SQL 中不允许重复打开同一张临时表（ERROR 1137），故做一份副本并在双引用语句中各用一份
INSERT INTO tmp_cleanup_versions2 (version_id)
SELECT version_id FROM tmp_cleanup_versions;

INSERT INTO tmp_cleanup_repairs (repair_id)
SELECT r.repair_id
  FROM repair_record r
 WHERE r.from_version_id IN (SELECT version_id FROM tmp_cleanup_versions)
    OR r.to_version_id   IN (SELECT version_id FROM tmp_cleanup_versions2);

SELECT COUNT(*) AS cleanup_versions FROM tmp_cleanup_versions;

-- ------------------------------------------------------------
-- 1. 临时移除会拦截清理的触发器（清理完成后按原定义重建）
-- ------------------------------------------------------------
DROP TRIGGER IF EXISTS trg_sample_before_delete;
DROP TRIGGER IF EXISTS trg_issue_before_delete;
DROP TRIGGER IF EXISTS trg_version_before_delete;
DROP TRIGGER IF EXISTS trg_repair_before_delete;
DROP TRIGGER IF EXISTS trg_hist_before_delete;
DROP TRIGGER IF EXISTS trg_version_before_update;

-- ------------------------------------------------------------
-- 2. 删除测试数据集子树（自下而上，严格 FK 顺序）
-- ------------------------------------------------------------
DELETE FROM sample_record_hist
 WHERE version_id IN (SELECT version_id FROM tmp_cleanup_versions);

DELETE FROM sample_record_hist
 WHERE repair_id IN (SELECT repair_id FROM tmp_cleanup_repairs);

DELETE FROM repair_record
 WHERE repair_id IN (SELECT repair_id FROM tmp_cleanup_repairs);

DELETE FROM quality_issue
 WHERE version_id IN (SELECT version_id FROM tmp_cleanup_versions);

DELETE FROM quality_check_run
 WHERE version_id IN (SELECT version_id FROM tmp_cleanup_versions);

DELETE FROM experiment_version
 WHERE version_id IN (SELECT version_id FROM tmp_cleanup_versions);

DELETE FROM sample_record
 WHERE version_id IN (SELECT version_id FROM tmp_cleanup_versions);

DELETE FROM dataset_version
 WHERE version_id IN (SELECT version_id FROM tmp_cleanup_versions);

DELETE r FROM quality_rule r
  JOIN dataset d ON d.dataset_id = r.dataset_id
 WHERE d.name LIKE 'exp3\_concurrency\_%';

DELETE sc FROM dataset_schema sc
  JOIN dataset d ON d.dataset_id = sc.dataset_id
 WHERE d.name LIKE 'exp3\_concurrency\_%';

DELETE f FROM import_file f
  JOIN import_batch b ON b.batch_id = f.batch_id
  JOIN dataset d ON d.dataset_id = b.dataset_id
 WHERE d.name LIKE 'exp3\_concurrency\_%';

DELETE b FROM import_batch b
  JOIN dataset d ON d.dataset_id = b.dataset_id
 WHERE d.name LIKE 'exp3\_concurrency\_%';

DELETE d FROM dataset d WHERE d.name LIKE 'exp3\_concurrency\_%';

-- ------------------------------------------------------------
-- 3. 归档并删除已不存在版本对应的审计行（publish/restore）
--    （audit_log 只增不改，物理清理需先写入冷归档表，满足 trg_audit_before_delete）
-- ------------------------------------------------------------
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

-- ------------------------------------------------------------
-- 4. 按原定义重建被临时移除的防篡改触发器
-- ------------------------------------------------------------
DELIMITER //

-- 4.1 样本快照防删除（11 号原定义）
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

-- 4.2 质量异常防删除（11 号原定义）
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

-- 4.3 版本主记录防删除（11 号原定义）
CREATE TRIGGER trg_version_before_delete
BEFORE DELETE ON dataset_version
FOR EACH ROW
BEGIN
  IF OLD.status IN ('released', 'archived') THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '已发布或已归档版本禁止删除';
  END IF;
END //

-- 4.4 修复记录防删除（11 号原定义）
CREATE TRIGGER trg_repair_before_delete
BEFORE DELETE ON repair_record
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '修复记录不可删除';
END //

-- 4.5 行级变更历史防删除（11 号原定义）
CREATE TRIGGER trg_hist_before_delete
BEFORE DELETE ON sample_record_hist
FOR EACH ROW
BEGIN
  SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '变更历史不可删除';
END //

-- 4.6 版本主记录防篡改（13 号重定义：含 issue_open_count / quality_score 保护）
CREATE TRIGGER trg_version_before_update
BEFORE UPDATE ON dataset_version
FOR EACH ROW
BEGIN
  IF OLD.status IN ('released','archived') THEN
    IF NEW.dataset_id != OLD.dataset_id
       OR NEW.version_no != OLD.version_no
       OR NOT (NEW.parent_version_id <=> OLD.parent_version_id)
       OR NEW.sample_count != OLD.sample_count
       OR NEW.issue_open_count != OLD.issue_open_count
       OR NOT (NEW.quality_score <=> OLD.quality_score)
       OR NOT (NEW.published_at <=> OLD.published_at)
       OR NEW.created_by != OLD.created_by
       OR NEW.status = 'draft'
       OR (OLD.status='archived' AND NEW.status!='archived') THEN
      SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '已发布或已归档版本的关键元信息不可篡改';
    END IF;
  END IF;
END //

DELIMITER ;

DROP TEMPORARY TABLE IF EXISTS tmp_cleanup_versions;
DROP TEMPORARY TABLE IF EXISTS tmp_cleanup_versions2;
DROP TEMPORARY TABLE IF EXISTS tmp_cleanup_repairs;

-- ------------------------------------------------------------
-- 5. 清理后自检
-- ------------------------------------------------------------
SELECT '剩余数据集' AS item, GROUP_CONCAT(CONCAT(dataset_id, ':', name) ORDER BY dataset_id) AS val
  FROM dataset
UNION ALL
SELECT '剩余版本数', CAST(COUNT(*) AS CHAR) FROM dataset_version
UNION ALL
SELECT 'exp3 残留数据集', CAST(COUNT(*) AS CHAR) FROM dataset WHERE name LIKE 'exp3\_concurrency\_%'
UNION ALL
SELECT '防篡改触发器 6 个齐全', CAST(COUNT(*) AS CHAR)
  FROM information_schema.TRIGGERS
 WHERE TRIGGER_SCHEMA = 'research_data_guard'
   AND TRIGGER_NAME IN ('trg_sample_before_delete','trg_issue_before_delete',
                        'trg_version_before_delete','trg_repair_before_delete',
                        'trg_hist_before_delete','trg_version_before_update');
