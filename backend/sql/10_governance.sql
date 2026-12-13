-- ============================================================
-- 研数盾 治理能力脚本（第 3 阶段）
-- 前置：01~09 已执行
-- 内容：
--   1. 放宽 ck_ver_time：允许归档版本保留 published_at
--      （原约束 (status='released')=(published_at IS NOT NULL) 会导致
--       已发布版本归档时 CHECK 失败）
--   2. 项目成员角色调整/移除所需的索引（uk_pm 已是主键，无需新增）
--   3. 审计日志按 action 过滤的索引
-- ============================================================

USE research_data_guard;

-- 1. 归档版本保留发布时间
ALTER TABLE dataset_version DROP CHECK ck_ver_time;
ALTER TABLE dataset_version
  ADD CONSTRAINT ck_ver_time CHECK (
    status = 'archived'
    OR ((status = 'released') = (published_at IS NOT NULL))
  );

-- 2. 审计按动作过滤（如「查所有 publish 操作」）
CREATE INDEX idx_audit_action ON audit_log(action, created_at);

-- 验证：约束与索引
SELECT constraint_name, check_clause
  FROM information_schema.check_constraints
 WHERE constraint_schema = 'research_data_guard' AND constraint_name = 'ck_ver_time';

SELECT index_name, GROUP_CONCAT(column_name ORDER BY seq_in_index) cols
  FROM information_schema.statistics
 WHERE table_schema = 'research_data_guard' AND table_name = 'audit_log'
 GROUP BY index_name;
