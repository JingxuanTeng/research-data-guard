-- ============================================================
-- 研数盾 归档冷数据分区脚本（可选，第 2 阶段）
--
-- 为什么分区的是 audit_log_archive 而不是 audit_log：
--   MySQL 8 的 InnoDB 引擎「不支持带外键的分区表」（ERROR 1506），
--   而 audit_log 有 fk_audit_operator 指向 sys_user。
--   在「保住外键完整性」与「表分区」之间，本项目选择保住外键，
--   只对无外键的归档表做分区，形成冷热分离：
--     audit_log（热，仅 90 天）        → 由 EVENT 每日归档
--     audit_log_archive（冷，按年分区）→ 可按年份整分区 DROP，清理不产生大事务
--
-- 前置：01~08 已执行
-- ============================================================

USE research_data_guard;

DROP TABLE IF EXISTS audit_log_archive_part;

CREATE TABLE audit_log_archive_part (
  audit_id    BIGINT UNSIGNED NOT NULL,
  operator_id BIGINT UNSIGNED NOT NULL,
  entity_type VARCHAR(32)  NOT NULL,
  entity_id   BIGINT UNSIGNED NOT NULL,
  action      VARCHAR(32)  NOT NULL,
  detail      VARCHAR(500) NULL,
  created_at  DATETIME     NOT NULL COMMENT '原始发生时间',
  archived_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (audit_id, created_at),
  KEY idx_archive_created (created_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='审计日志归档（按年RANGE分区，无外键）'
PARTITION BY RANGE COLUMNS(created_at) (
  PARTITION p2025 VALUES LESS THAN ('2026-01-01'),
  PARTITION p2026 VALUES LESS THAN ('2027-01-01'),
  PARTITION p2027 VALUES LESS THAN ('2028-01-01'),
  PARTITION pmax  VALUES LESS THAN (MAXVALUE)
);

INSERT INTO audit_log_archive_part
  (audit_id, operator_id, entity_type, entity_id, action, detail, created_at, archived_at)
SELECT audit_id, operator_id, entity_type, entity_id, action, detail, created_at, archived_at
  FROM audit_log_archive;

RENAME TABLE audit_log_archive TO audit_log_archive_old,
             audit_log_archive_part TO audit_log_archive;
DROP TABLE audit_log_archive_old;

-- 分区裁剪验证：WHERE created_at 落在某年时只扫对应分区
EXPLAIN SELECT COUNT(*) FROM audit_log_archive WHERE created_at >= '2026-01-01' AND created_at < '2027-01-01';

SELECT partition_name, partition_method, table_rows
  FROM information_schema.partitions
 WHERE table_schema = 'research_data_guard' AND table_name = 'audit_log_archive'
 ORDER BY partition_ordinal_position;

-- 清理示例（按年份整分区删除，秒级完成，不产生逐行删除的大事务）：
--   ALTER TABLE audit_log_archive DROP PARTITION p2025;
