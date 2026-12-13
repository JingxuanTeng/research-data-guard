-- ============================================================
-- 研数盾 种子数据（演示用）
-- 端到端答辩剧本：导入→质检→发布V1.0→实验E1→修复→发布V1.1→实验E2→影响追踪
-- ============================================================

USE research_data_guard;

-- 清理旧数据（关闭外键检查，避免删除顺序问题）
SET FOREIGN_KEY_CHECKS = 0;
DELETE FROM experiment_metric;
DELETE FROM experiment;
DELETE FROM repair_record;
DELETE FROM quality_issue;
DELETE FROM quality_rule;
DELETE FROM sample_record_hist;
DELETE FROM sample_record;
DELETE FROM dataset_version;
DELETE FROM import_file;
DELETE FROM import_batch;
DELETE FROM dataset_schema;
DELETE FROM dataset;
DELETE FROM audit_log;
DELETE FROM project_member;
DELETE FROM project;
DELETE FROM sys_user;
SET FOREIGN_KEY_CHECKS = 1;

-- 重置自增
ALTER TABLE sys_user AUTO_INCREMENT = 1;
ALTER TABLE project AUTO_INCREMENT = 1;
ALTER TABLE dataset AUTO_INCREMENT = 1;
ALTER TABLE dataset_version AUTO_INCREMENT = 1;
ALTER TABLE quality_rule AUTO_INCREMENT = 1;
ALTER TABLE quality_issue AUTO_INCREMENT = 1;
ALTER TABLE experiment AUTO_INCREMENT = 1;
ALTER TABLE import_batch AUTO_INCREMENT = 1;
ALTER TABLE import_file AUTO_INCREMENT = 1;
ALTER TABLE sample_record AUTO_INCREMENT = 1;
ALTER TABLE sample_record_hist AUTO_INCREMENT = 1;
ALTER TABLE repair_record AUTO_INCREMENT = 1;
ALTER TABLE audit_log AUTO_INCREMENT = 1;
ALTER TABLE dataset_schema AUTO_INCREMENT = 1;
ALTER TABLE project_member AUTO_INCREMENT = 1;
ALTER TABLE experiment_metric AUTO_INCREMENT = 1;

-- ============================================================
-- 1. 用户
-- ============================================================
-- 密码明文与账号一致：admin/admin, alice/alice123, bob/bob123（bcrypt cost=12 真实哈希）
INSERT INTO sys_user (username, password, display_name, role) VALUES
('admin', '$2b$12$VNLdIQ/RnnweBR9hphFSZeG/j4G.78vwBRepYqWgEv9dIyUur0FpS', '管理员', 'admin'),
('alice', '$2b$12$iaaMHnDLoeVGjz4eA29LPOAkJR8oOXAEuimnl.zMuq5NeGB9oPgBG', 'Alice', 'member'),
('bob',   '$2b$12$HgaBEJ0HFMU.7NWzWO2beOEYvY6PYMKs2ZlVMPr9.zHu7D/KOc1Se', 'Bob',   'member');

-- ============================================================
-- 2. 项目
-- ============================================================
INSERT INTO project (name, description, owner_id) VALUES
('无人车障碍物识别', '基于视觉的无人车障碍物检测标注数据集管理', 1);

INSERT INTO project_member (project_id, user_id, role) VALUES
(1, 1, 'owner'),
(1, 2, 'editor'),
(1, 3, 'reviewer');

-- ============================================================
-- 3. 数据集
-- ============================================================
INSERT INTO dataset (project_id, name, description) VALUES
(1, '障碍物标注集', '无人车前视摄像头障碍物标注数据集');

-- 字段字典
INSERT INTO dataset_schema (dataset_id, field_name, field_type, required, allowed_values) VALUES
(1, 'sample_no',  'string', 1, NULL),
(1, 'image_path', 'string', 1, NULL),
(1, 'label',      'label',  1, 'car,pedestrian,bicycle,traffic_light,none'),
(1, 'bbox_json',  'json',   0, NULL);

-- 质检规则
INSERT INTO quality_rule (dataset_id, rule_name, rule_type, field_name, params, severity) VALUES
(1, '样本编号必填',     'required', 'sample_no',  NULL, 'high'),
(1, '样本编号唯一',     'unique',   'sample_no',  NULL, 'high'),
(1, '标签必填',         'required', 'label',      NULL, 'high'),
(1, '标签合法值',       'enum',     'label',      '["car","pedestrian","bicycle","traffic_light","none"]', 'medium'),
(1, 'bbox格式校验',     'format',   'bbox_json',  '{"type":"json","keys":["x","y","w","h"]}', 'low');

-- ============================================================
-- 4. 导入批次
-- ============================================================
INSERT INTO import_batch (dataset_id, operator_id, status, file_count, record_count) VALUES
(1, 2, 'imported', 1, 5);

INSERT INTO import_file (batch_id, filename, checksum, row_count, is_valid) VALUES
(1, 'obstacle_labels_v1.csv', 'sha256:abc123def456', 5, 1);

-- ============================================================
-- 5. 版本 V1.0 + V1.1（先创建两个版本，解决外键依赖）
-- ============================================================
INSERT INTO dataset_version (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, published_at, created_by) VALUES
(1, 'V1.0', NULL, 'released', 5, 0, '2026-12-10 10:00:00', 2),
(1, 'V1.1', 1, 'released', 5, 0, '2026-12-11 14:00:00', 2);

-- V1.0 样本（5条，其中S003标签缺失标记is_valid=0）
INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json, is_valid) VALUES
(1, 'S001', '/images/img_001.jpg', 'car',          '{"x":100,"y":200,"w":50,"h":80}',  1),
(1, 'S002', '/images/img_002.jpg', 'pedestrian',   '{"x":150,"y":180,"w":40,"h":120}', 1),
(1, 'S003', '/images/img_003.jpg', NULL,           '{"x":200,"y":100,"w":60,"h":90}',  0),
(1, 'S004', '/images/img_004.jpg', 'bicycle',      '{"x":300,"y":250,"w":45,"h":70}',  1),
(1, 'S005', '/images/img_005.jpg', 'traffic_light','{"x":50,"y":50,"w":30,"h":80}',   1);

-- V1.0 异常（先插入open状态，触发器维护issue_open_count）
INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail) VALUES
(1, 3, 'S003', 'high', 'open', '标签缺失，sample_no=S003的label为空');

-- 然后更新为repaired（触发器会减count），设置repaired_in_version_id=2（V1.1已存在）
UPDATE quality_issue SET status = 'repaired', repaired_in_version_id = 2 WHERE issue_id = 1;

INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail) VALUES
(1, 2, 'S002', 'medium', 'waived', '检测到疑似重复编号，经核实为不同场景，已豁免');

-- 确保V1.0的issue_open_count=0（因为有1条repaired+1条waived，触发器维护后应为0）
UPDATE dataset_version SET issue_open_count = 0 WHERE version_id = 1;

-- ============================================================
-- 6. V1.1 样本 + 修复记录
-- ============================================================
-- V1.1 样本（全量快照，S003已修复标签为bicycle）
INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json, is_valid) VALUES
(2, 'S001', '/images/img_001.jpg', 'car',          '{"x":100,"y":200,"w":50,"h":80}',  1),
(2, 'S002', '/images/img_002.jpg', 'pedestrian',   '{"x":150,"y":180,"w":40,"h":120}', 1),
(2, 'S003', '/images/img_003.jpg', 'bicycle',      '{"x":200,"y":100,"w":60,"h":90}',  1),
(2, 'S004', '/images/img_004.jpg', 'bicycle',      '{"x":300,"y":250,"w":45,"h":70}',  1),
(2, 'S005', '/images/img_005.jpg', 'traffic_light','{"x":50,"y":50,"w":30,"h":80}',   1);

-- 修复记录（issue_id=1 从V1.0修复到V1.1）
INSERT INTO repair_record (from_version_id, to_version_id, issue_id, operator_id, repair_detail) VALUES
(1, 2, 1, 2, '为S003补充标签bicycle，修正bbox坐标');

-- 变更历史
INSERT INTO sample_record_hist (sample_id, version_id, repair_id, field_name, old_value, new_value)
SELECT sample_id, 2, 1, 'label', NULL, 'bicycle'
  FROM sample_record WHERE version_id = 2 AND sample_no = 'S003';

-- ============================================================
-- 7. 实验 E1（引用V1.0）、E2（引用V1.1）
-- ============================================================
INSERT INTO experiment (project_id, version_id, name, description, status, created_by) VALUES
(1, 1, 'E1-基线检测',   '基于V1.0数据集训练的目标检测基线模型', 'completed', 3),
(1, 2, 'E2-修复后检测', '基于V1.1修复后数据集训练的对比模型',   'completed', 3);

-- 实验指标（行式）
INSERT INTO experiment_metric (experiment_id, metric_name, split, metric_value) VALUES
(1, 'precision', 'val',  0.7820),
(1, 'recall',    'val',  0.7510),
(1, 'mAP50',     'val',  0.7690),
(1, 'precision', 'test', 0.7650),
(1, 'recall',    'test', 0.7380),
(1, 'mAP50',     'test', 0.7520),

(2, 'precision', 'val',  0.8410),
(2, 'recall',    'val',  0.8230),
(2, 'mAP50',     'val',  0.8350),
(2, 'precision', 'test', 0.8280),
(2, 'recall',    'test', 0.8110),
(2, 'mAP50',     'test', 0.8210);

-- ============================================================
-- 验证：影响追踪递归CTE（答辩高潮）
-- 查出 V1.0 的异常 → E1 直接受影响 → V1.1 已修复
-- ============================================================
-- WITH RECURSIVE impact AS (
--   SELECT 'version' AS node_type, version_id AS node_id, 0 AS depth,
--          CAST(version_no AS CHAR(200)) AS path
--     FROM dataset_version WHERE version_id = 1
--   UNION ALL
--   SELECT e.to_type, e.to_id, i.depth + 1, CONCAT(i.path, ' > ', e.to_id)
--     FROM impact i
--     JOIN v_lineage_edge e ON e.from_type = i.node_type AND e.from_id = i.node_id
--    WHERE i.depth < 6
-- )
-- SELECT node_type, node_id, depth, path FROM impact ORDER BY depth;
-- 预期结果：
-- depth=0: version 1 (V1.0)
-- depth=1: version 2 (V1.1, evolve) + experiment 1 (E1, used_by)
-- depth=2: experiment 2 (E2, used_by from V1.1)
