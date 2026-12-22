-- ============================================================
-- 研数盾 数据库实验中心支撑脚本（15 号，幂等）
-- ============================================================
-- 作用：为「数据库实验中心」(/lab) 提供独立演示对象与 3 个实验账号。
--   · 6 张 lab_* 演示表（lab_hash_demo 为 MEMORY，其余 InnoDB）
--   · 2 张 backup_* 运维表（backup_record 台账、backup_schedule 单行调度配置）
--   · 1 个可更新视图 v_lab_dataset_basic（唯一基表 lab_view_dataset）
--   · 3 个账号：rdg_backup（备份）、rdg_lab_admin（库级 ALL + GRANT OPTION + mysql.* 只读）、
--               rdg_lab_demo（初始仅 USAGE，用于 1142 演示）
-- 幂等：只使用 CREATE TABLE IF NOT EXISTS / CREATE OR REPLACE VIEW / CREATE USER IF NOT EXISTS /
--       ALTER USER / GRANT / INSERT ... WHERE NOT EXISTS；可重复执行：
--       - 表不重建；种子不重复；backup_record 不清空；视图覆盖重建；
--       - 3 个实验账号口令每次收敛为脚本内口令（如需更换口令请同时改 backend/.env）。
-- 严禁：DROP / ALTER / TRUNCATE 既有任何业务对象（20 张业务表、13 个业务视图、3 函数 8 过程 23 触发器 1 事件）。
-- 执行：mysql -h127.0.0.1 -uroot -p research_data_guard < backend/sql/15_lab_center.sql
-- ============================================================

SET NAMES utf8mb4;
USE research_data_guard;

-- 恢复导入必需：MySQL 8 默认开启 binlog，非 SUPER 账号（rdg_lab_admin）在导入 dump 里
-- CREATE TRIGGER / CREATE FUNCTION 时会报 ERROR 1419；打开此开关后无需授予全局 SUPER。
-- （使用 SET PERSIST，重启后仍生效；执行本脚本的账号需 SYSTEM_VARIABLES_ADMIN，按 README 用 root 执行。）
SET PERSIST log_bin_trust_function_creators = 1;

-- ------------------------------------------------------------
-- 1 演示表（6 张 lab_*）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS lab_view_dataset (
  id           INT UNSIGNED NOT NULL AUTO_INCREMENT,
  dataset_code VARCHAR(32)  NOT NULL COMMENT '业务编码（对照 dataset 的业务标识）',
  name         VARCHAR(128) NOT NULL,
  description  VARCHAR(500) NULL,
  PRIMARY KEY (id),
  UNIQUE KEY uk_lab_view_code (dataset_code)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='实验视图演示基表（v_lab_dataset_basic 唯一基表）';

CREATE TABLE IF NOT EXISTS lab_hash_demo (
  id         INT UNSIGNED NOT NULL AUTO_INCREMENT,
  bucket_key VARCHAR(32)  NOT NULL,
  payload    VARCHAR(128) NULL,
  PRIMARY KEY (id) USING BTREE,
  KEY idx_lab_hash_key (bucket_key) USING HASH
) ENGINE=MEMORY DEFAULT CHARSET=utf8mb4
  COMMENT='HASH 索引演示（MEMORY：重启行清空、索引结构持久；仅等值查找）';
-- 注：PK 显式 USING BTREE，使全库 index_type='HASH' 恰好 1 条（PRIMARY 不再计为 HASH）。

CREATE TABLE IF NOT EXISTS lab_ref_parent (
  pid  INT UNSIGNED NOT NULL,
  name VARCHAR(32)  NOT NULL,
  PRIMARY KEY (pid),
  UNIQUE KEY uk_lab_ref_name (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='实体完整性演示表（主键 + 唯一键）';

CREATE TABLE IF NOT EXISTS lab_ref_child (
  cid INT UNSIGNED NOT NULL,
  pid INT UNSIGNED NOT NULL,
  PRIMARY KEY (cid),
  CONSTRAINT fk_lab_child_parent FOREIGN KEY (pid) REFERENCES lab_ref_parent(pid)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='参照完整性演示表（外键）';
-- 注：刻意不建显式索引，让 InnoDB 自动建同名索引 fk_lab_child_parent —— 与报错文本一致。

CREATE TABLE IF NOT EXISTS lab_acl_demo (
  id   INT UNSIGNED NOT NULL,
  item VARCHAR(64)  NOT NULL,
  note VARCHAR(128) NULL,
  PRIMARY KEY (id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='自主存取控制演示目标表（仅授予 rdg_lab_demo）';

CREATE TABLE IF NOT EXISTS lab_lock_demo (
  id      INT UNSIGNED NOT NULL,
  holder  VARCHAR(32)  NOT NULL,
  balance INT          NOT NULL,
  PRIMARY KEY (id),
  CONSTRAINT ck_lab_lock_balance CHECK (balance >= 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='并发控制演示表（行锁/丢失更新）';

-- ------------------------------------------------------------
-- 2 运维表（2 张 backup_*）
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS backup_record (
  backup_id    BIGINT UNSIGNED NOT NULL AUTO_INCREMENT,
  file_name    VARCHAR(160)    NOT NULL,
  file_size    BIGINT UNSIGNED NOT NULL DEFAULT 0,
  trigger_type ENUM('manual','schedule','pre_restore') NOT NULL DEFAULT 'manual',
  operator_id  BIGINT UNSIGNED NULL COMMENT 'NULL = 调度器自动',
  status       ENUM('success','failed') NOT NULL DEFAULT 'success',
  error_msg    VARCHAR(400)    NULL,
  duration_ms  INT UNSIGNED    NOT NULL DEFAULT 0,
  created_at   DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (backup_id),
  KEY idx_backup_created (created_at),
  KEY idx_backup_trigger (trigger_type, created_at),
  CONSTRAINT fk_backup_operator FOREIGN KEY (operator_id) REFERENCES sys_user(user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='备份台账（只增不删）';

CREATE TABLE IF NOT EXISTS backup_schedule (
  id             TINYINT UNSIGNED NOT NULL DEFAULT 1,
  enabled        TINYINT(1)       NOT NULL DEFAULT 0,
  interval_hours TINYINT UNSIGNED NOT NULL DEFAULT 6,
  daily_time     TIME             NULL,
  keep_n         TINYINT UNSIGNED NOT NULL DEFAULT 7,
  last_run_at    DATETIME         NULL,
  next_run_at    DATETIME         NULL,
  updated_by     BIGINT UNSIGNED  NULL,
  updated_at     DATETIME         NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  PRIMARY KEY (id),
  CONSTRAINT ck_sched_single   CHECK (id = 1),
  CONSTRAINT ck_sched_interval CHECK (interval_hours BETWEEN 1 AND 24),
  CONSTRAINT ck_sched_keep     CHECK (keep_n BETWEEN 1 AND 30),
  CONSTRAINT fk_sched_user     FOREIGN KEY (updated_by) REFERENCES sys_user(user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='定时备份调度配置（单行）';

-- ------------------------------------------------------------
-- 3 唯一新增对象：可更新视图
-- ------------------------------------------------------------
CREATE OR REPLACE VIEW v_lab_dataset_basic AS
SELECT id, dataset_code, name, description
  FROM lab_view_dataset;

-- ------------------------------------------------------------
-- 4 种子（全部 INSERT … WHERE NOT EXISTS：重复执行不重复、不覆盖既有演示状态）
-- ------------------------------------------------------------
INSERT INTO lab_view_dataset (id, dataset_code, name, description)
SELECT 1, 'L-001', '障碍物标注集·视图副本', '种子描述：单表纯投影视图，可直接 UPDATE'
  FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_view_dataset WHERE id = 1);
INSERT INTO lab_view_dataset (id, dataset_code, name, description)
SELECT 2, 'L-002', '缺陷检测集·视图副本', '种子描述：更新视图等价于更新基表'
  FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_view_dataset WHERE id = 2);
INSERT INTO lab_view_dataset (id, dataset_code, name, description)
SELECT 3, 'L-003', '语义分割集·视图副本', '种子描述：一键复原回到本行文本'
  FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_view_dataset WHERE id = 3);

INSERT INTO lab_hash_demo (id, bucket_key, payload)
SELECT 1, 'K1', 'seed-A' FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_hash_demo WHERE id = 1);
INSERT INTO lab_hash_demo (id, bucket_key, payload)
SELECT 2, 'K2', 'seed-B' FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_hash_demo WHERE id = 2);
INSERT INTO lab_hash_demo (id, bucket_key, payload)
SELECT 3, 'K3', 'seed-C' FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_hash_demo WHERE id = 3);
INSERT INTO lab_hash_demo (id, bucket_key, payload)
SELECT 4, 'K4', 'seed-D' FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_hash_demo WHERE id = 4);
INSERT INTO lab_hash_demo (id, bucket_key, payload)
SELECT 5, 'K5', 'seed-E' FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_hash_demo WHERE id = 5);

INSERT INTO lab_ref_parent (pid, name)
SELECT 1, 'L-001' FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_ref_parent WHERE pid = 1);
INSERT INTO lab_ref_parent (pid, name)
SELECT 2, 'L-002' FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_ref_parent WHERE pid = 2);
INSERT INTO lab_ref_parent (pid, name)
SELECT 3, 'L-003' FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_ref_parent WHERE pid = 3);

INSERT INTO lab_ref_child (cid, pid)
SELECT 1, 1 FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_ref_child WHERE cid = 1);
INSERT INTO lab_ref_child (cid, pid)
SELECT 2, 2 FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_ref_child WHERE cid = 2);

INSERT INTO lab_acl_demo (id, item, note)
SELECT 1, '授权演示行A', '未授权时 rdg_lab_demo 读取返回 1142'
  FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_acl_demo WHERE id = 1);
INSERT INTO lab_acl_demo (id, item, note)
SELECT 2, '授权演示行B', 'GRANT 后应读到 2 行'
  FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_acl_demo WHERE id = 2);

INSERT INTO lab_lock_demo (id, holder, balance)
SELECT 1, 'account-A', 100 FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_lock_demo WHERE id = 1);
INSERT INTO lab_lock_demo (id, holder, balance)
SELECT 2, 'account-B', 100 FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM lab_lock_demo WHERE id = 2);

INSERT INTO backup_schedule (id, enabled, interval_hours, daily_time, keep_n)
SELECT 1, 0, 6, NULL, 7 FROM DUAL WHERE NOT EXISTS (SELECT 1 FROM backup_schedule WHERE id = 1);

-- ------------------------------------------------------------
-- 5 实验账号（3 个，仅 @localhost；幂等：CREATE IF NOT EXISTS + ALTER USER 收敛口令/插件）
-- ------------------------------------------------------------
CREATE USER IF NOT EXISTS 'rdg_backup'@'localhost'    IDENTIFIED WITH mysql_native_password BY 'Rdg_backup_2026!';
ALTER  USER 'rdg_backup'@'localhost'                  IDENTIFIED WITH mysql_native_password BY 'Rdg_backup_2026!';
GRANT SELECT, SHOW VIEW, TRIGGER, EVENT ON research_data_guard.* TO 'rdg_backup'@'localhost';
-- 必需：SHOW_ROUTINE 为 MySQL 8 全局静态权限；缺少时 mysqldump --routines 会静默漏 3 函数 8 过程
GRANT SHOW_ROUTINE ON *.* TO 'rdg_backup'@'localhost';

CREATE USER IF NOT EXISTS 'rdg_lab_admin'@'localhost' IDENTIFIED WITH mysql_native_password BY 'Rdg_lab_admin_2026!';
ALTER  USER 'rdg_lab_admin'@'localhost'               IDENTIFIED WITH mysql_native_password BY 'Rdg_lab_admin_2026!';
GRANT ALL PRIVILEGES ON research_data_guard.* TO 'rdg_lab_admin'@'localhost' WITH GRANT OPTION;
GRANT SELECT ON mysql.* TO 'rdg_lab_admin'@'localhost';
-- 必需：恢复导入的 dump 含 `CREATE DEFINER=... VIEW`（mysqldump 对 v_* 视图保留 SQL SECURITY DEFINER），
-- 缺 SYSTEM_USER 时 mysql 客户端导入报 ERROR 1227 (42000)，该权限为全局静态权限，必须 root 授予。
GRANT SYSTEM_USER ON *.* TO 'rdg_lab_admin'@'localhost';

CREATE USER IF NOT EXISTS 'rdg_lab_demo'@'localhost'  IDENTIFIED WITH mysql_native_password BY 'Rdg_lab_demo_2026!';
ALTER  USER 'rdg_lab_demo'@'localhost'                IDENTIFIED WITH mysql_native_password BY 'Rdg_lab_demo_2026!';
-- 刻意不授予任何库/表权限：初始仅 USAGE（1142 演示的"未授权基线"）

FLUSH PRIVILEGES;

-- ------------------------------------------------------------
-- 6 幂等自检（只读；输出 8 表 / 1 视图 / 3 账号）
-- ------------------------------------------------------------
SELECT '新表(8)' AS item, COUNT(*) AS cnt FROM information_schema.TABLES
 WHERE TABLE_SCHEMA='research_data_guard'
   AND TABLE_NAME IN ('lab_view_dataset','lab_hash_demo','lab_ref_parent','lab_ref_child',
                      'lab_acl_demo','lab_lock_demo','backup_record','backup_schedule')
UNION ALL SELECT '新视图(1)', COUNT(*) FROM information_schema.VIEWS
 WHERE TABLE_SCHEMA='research_data_guard' AND TABLE_NAME='v_lab_dataset_basic'
UNION ALL SELECT '新账号(3)', COUNT(*) FROM mysql.user
 WHERE user IN ('rdg_backup','rdg_lab_admin','rdg_lab_demo') AND host='localhost';
