-- 发布页面和存储过程共用检查口径。质量批次必须属于待发布快照。
USE research_data_guard;

CREATE OR REPLACE VIEW v_publish_readiness AS
SELECT evidence.*,
       CASE
           WHEN status <> 'draft' THEN 'not_draft'
           WHEN sample_total = 0 THEN 'empty_version'
           WHEN sample_total <> sample_count THEN 'sample_count_mismatch'
           WHEN enabled_rules = 0 THEN 'no_enabled_rules'
           WHEN run_id IS NULL THEN 'no_quality_run'
           WHEN checked_samples <> sample_total THEN 'sample_coverage_mismatch'
           WHEN open_issues > 0 OR issue_open_count > 0 THEN 'open_issues'
           WHEN repaired_issues > 0 THEN 'source_of_repair'
           ELSE NULL
       END AS blocker
FROM (
    SELECT v.version_id, v.dataset_id, v.version_no, v.status, v.sample_count, v.issue_open_count,
           q.run_id, q.run_at, q.sample_total AS checked_samples, q.score AS checked_score,
           (SELECT COUNT(*) FROM sample_record s WHERE s.version_id=v.version_id) AS sample_total,
           (SELECT COUNT(*) FROM quality_rule r WHERE r.dataset_id=v.dataset_id AND r.enabled=1) AS enabled_rules,
           (SELECT COUNT(*) FROM quality_issue i WHERE i.version_id=v.version_id AND i.status='open') AS open_issues,
           (SELECT COUNT(*) FROM quality_issue i WHERE i.version_id=v.version_id AND i.status='waived') AS waived_issues,
           (SELECT COUNT(*) FROM quality_issue i WHERE i.version_id=v.version_id AND i.status='repaired') AS repaired_issues
    FROM dataset_version v
    LEFT JOIN quality_check_run q ON q.run_id=(
        SELECT cr.run_id FROM quality_check_run cr
        WHERE cr.version_id=v.version_id AND cr.dataset_id=v.dataset_id
        ORDER BY cr.run_id DESC LIMIT 1
    )
) AS evidence;

DROP PROCEDURE IF EXISTS sp_publish_version;
DELIMITER //
CREATE PROCEDURE sp_publish_version(
    IN p_version_id BIGINT UNSIGNED,
    IN p_operator_id BIGINT UNSIGNED
)
COMMENT 'release_readiness_v1'
BEGIN
    DECLARE v_dataset_id BIGINT UNSIGNED;
    DECLARE v_run_id BIGINT UNSIGNED;
    DECLARE v_waived INT UNSIGNED;
    DECLARE v_blocker VARCHAR(32);
    DECLARE v_message VARCHAR(128);
    DECLARE EXIT HANDLER FOR SQLEXCEPTION
    BEGIN
        ROLLBACK;
        RESIGNAL;
    END;

    START TRANSACTION;
    SELECT dataset_id INTO v_dataset_id
    FROM dataset_version WHERE version_id=p_version_id FOR UPDATE;

    IF v_dataset_id IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='版本不存在';
    END IF;

    SELECT blocker, run_id, waived_issues INTO v_blocker, v_run_id, v_waived
    FROM v_publish_readiness WHERE version_id=p_version_id;

    IF v_blocker IS NOT NULL THEN
        SET v_message = CASE v_blocker
            WHEN 'not_draft' THEN '仅草稿版本可以发布'
            WHEN 'empty_version' THEN '空版本无法发布'
            WHEN 'sample_count_mismatch' THEN '样本总数与版本记录不一致，请核查导入或恢复结果'
            WHEN 'no_enabled_rules' THEN '请先配置并启用质检规则'
            WHEN 'no_quality_run' THEN '该版本尚未执行质检'
            WHEN 'sample_coverage_mismatch' THEN '最新质检记录覆盖的样本数不符，请重新质检'
            WHEN 'open_issues' THEN '存在未解决异常，无法发布'
            WHEN 'source_of_repair' THEN '此版本保留修复前样本，请发布修复后的版本'
            ELSE '版本未通过发布检查'
        END;
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT=v_message;
    END IF;

    UPDATE dataset_version SET status='released', published_at=NOW()
    WHERE version_id=p_version_id;
    INSERT INTO audit_log(operator_id, entity_type, entity_id, action, detail)
    VALUES(p_operator_id, 'version', p_version_id, 'publish',
           CONCAT('发布版本, dataset_id=', v_dataset_id, ', quality_run_id=', v_run_id,
                  ', waived_count=', v_waived));

    COMMIT;
END //
DELIMITER ;
