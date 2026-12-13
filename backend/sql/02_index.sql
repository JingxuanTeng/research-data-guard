-- ============================================================
-- 研数盾 索引脚本
-- 执行计划验证用，每条索引服务于具体查询
-- ============================================================

USE research_data_guard;

-- sample_record: 版本内样本分页、重复编号检测（唯一索引已在DDL中）
-- 补充：按 version_id 范围扫描
CREATE INDEX idx_sample_version ON sample_record(version_id);

-- quality_issue: 质检看板按版本+状态+severity筛选、发布前open计数
CREATE INDEX idx_issue_dashboard ON quality_issue(version_id, status, severity);

-- experiment: 影响追踪反向查找
CREATE INDEX idx_exp_version ON experiment(version_id);
CREATE INDEX idx_exp_project_time ON experiment(project_id, created_at);

-- audit_log: 单对象操作时间线
CREATE INDEX idx_audit_entity ON audit_log(entity_type, entity_id, created_at);

-- import_batch: 按数据集查导入历史
CREATE INDEX idx_batch_dataset ON import_batch(dataset_id, created_at);

-- repair_record: 按源版本查修复
CREATE INDEX idx_repair_from ON repair_record(from_version_id);

-- sample_record_hist: 按版本+修复记录查变更
CREATE INDEX idx_hist_version ON sample_record_hist(version_id, repair_id);

-- dataset_version: 按数据集查版本列表
CREATE INDEX idx_ver_dataset ON dataset_version(dataset_id, status);
