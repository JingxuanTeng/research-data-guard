-- ============================================================
-- 研数盾 数据库运维脚本（第 2 阶段）
-- 内容：
--   1. 最小权限账号：rdg_app（业务读写）/ rdg_ro（只读）
--   2. 审计日志定时归档事件（EVENT 调度器）
-- 前置：01~07 已执行
-- ============================================================

USE research_data_guard;

-- ============================================================
-- 1. 账号与授权（最小权限原则）
-- ============================================================

-- 1.1 应用账号：只有业务表的 DML 权限 + 存储过程/函数执行权限，无 DDL、无 GRANT
CREATE USER IF NOT EXISTS 'rdg_app'@'localhost' IDENTIFIED BY 'Rdg_app_2026!';
ALTER USER 'rdg_app'@'localhost' IDENTIFIED BY 'Rdg_app_2026!';
GRANT SELECT, INSERT, UPDATE, DELETE ON research_data_guard.* TO 'rdg_app'@'localhost';
GRANT EXECUTE ON research_data_guard.* TO 'rdg_app'@'localhost';

-- 1.2 只读账号：只能 SELECT，且只能执行只读过程/函数（无法调用发布等写过程）
CREATE USER IF NOT EXISTS 'rdg_ro'@'localhost' IDENTIFIED BY 'Rdg_ro_2026!';
ALTER USER 'rdg_ro'@'localhost' IDENTIFIED BY 'Rdg_ro_2026!';
GRANT SELECT ON research_data_guard.* TO 'rdg_ro'@'localhost';
GRANT EXECUTE ON FUNCTION research_data_guard.fn_issue_rate  TO 'rdg_ro'@'localhost';
GRANT EXECUTE ON FUNCTION research_data_guard.fn_version_root TO 'rdg_ro'@'localhost';
GRANT EXECUTE ON PROCEDURE research_data_guard.sp_version_diff  TO 'rdg_ro'@'localhost';
GRANT EXECUTE ON PROCEDURE research_data_guard.sp_compare_experiment TO 'rdg_ro'@'localhost';

-- 1.3 容器化部署账号：容器内的 backend 从其它主机连接，localhost 账号不生效
CREATE USER IF NOT EXISTS 'rdg_app'@'%' IDENTIFIED BY 'Rdg_app_2026!';
ALTER USER 'rdg_app'@'%' IDENTIFIED BY 'Rdg_app_2026!';
GRANT SELECT, INSERT, UPDATE, DELETE ON research_data_guard.* TO 'rdg_app'@'%';
GRANT EXECUTE ON research_data_guard.* TO 'rdg_app'@'%';

CREATE USER IF NOT EXISTS 'rdg_ro'@'%' IDENTIFIED BY 'Rdg_ro_2026!';
ALTER USER 'rdg_ro'@'%' IDENTIFIED BY 'Rdg_ro_2026!';
GRANT SELECT ON research_data_guard.* TO 'rdg_ro'@'%';

FLUSH PRIVILEGES;

-- ============================================================
-- 2. 审计日志定时归档
-- ============================================================
-- 事件体不能返回结果集，故提供无返回值的作业过程供 EVENT 调用
DROP PROCEDURE IF EXISTS sp_archive_audit_job;
DELIMITER //

CREATE PROCEDURE sp_archive_audit_job(IN p_keep_days INT)
BEGIN
  DECLARE v_cutoff DATETIME;
  SET v_cutoff = DATE_SUB(NOW(), INTERVAL p_keep_days DAY);

  INSERT INTO audit_log_archive
    (audit_id, operator_id, entity_type, entity_id, action, detail, created_at)
  SELECT audit_id, operator_id, entity_type, entity_id, action, detail, created_at
    FROM audit_log
   WHERE created_at < v_cutoff;

  DELETE FROM audit_log WHERE created_at < v_cutoff;
END //

DELIMITER ;

-- 开启事件调度器并注册每日归档任务（保留 90 天热数据）
SET GLOBAL event_scheduler = ON;

DROP EVENT IF EXISTS ev_archive_audit;
CREATE EVENT ev_archive_audit
  ON SCHEDULE EVERY 1 DAY
  STARTS CURRENT_TIMESTAMP + INTERVAL 1 DAY
  COMMENT '每天归档 90 天前的审计日志到 audit_log_archive'
  DO CALL sp_archive_audit_job(90);

-- 验证：账号权限与事件状态
SHOW GRANTS FOR 'rdg_app'@'localhost';
SHOW GRANTS FOR 'rdg_ro'@'localhost';
SELECT event_name, status, interval_value, interval_field
  FROM information_schema.events
 WHERE event_schema = 'research_data_guard';
