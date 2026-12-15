-- ============================================================
-- 实验三：事务一致性与并发控制 —— 5 场景 SQL（双会话手写参考）
-- ============================================================
-- 说明：
--   1) 本脚本是「手写/课堂演示」参考，标注【会话A】【会话B】表示需要在两个
--      mysql 客户端连接中分别执行，以真实模拟并发。
--   2) 一键自动化实跑请用 run_concurrency.py（用两个 pymysql 连接 + 线程模拟）。
--   3) 连接账号：rdg_app（最小权限，DML + EXECUTE）；场景 5 另用 rdg_ro 只读账号。
--   4) 业务库 seed 已含：项目 project_id=1、数据集 dataset_id=1、用户 alice=2(editor)
--      bob=3(reviewer)。本脚本用独立数据集演示，避免污染 seed 数据。
-- ============================================================

USE research_data_guard;

-- ------------------------------------------------------------
-- 0. 准备：独立数据集 + draft 版本 + 样本
-- ------------------------------------------------------------
INSERT INTO dataset (project_id, name, description) VALUES (1, 'exp3_并发控制演示', '实验三');
SET @ds = LAST_INSERT_ID();
INSERT INTO quality_rule (dataset_id, rule_name, rule_type, field_name, params, severity)
VALUES (@ds, '演示规则', 'required', 'sample_no', NULL, 'high');
SET @rule = LAST_INSERT_ID();

INSERT INTO dataset_version (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, created_by)
VALUES (@ds, 'V8.1', NULL, 'draft', 0, 0, 3);
SET @ver = LAST_INSERT_ID();
INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json)
VALUES (@ver, 'C1', '/img/c1.jpg', 'cat', '{"x":1,"y":2,"w":3,"h":4}');

-- ============================================================
-- 场景 1：并发发布同一版本（FOR UPDATE 行锁串行化）
-- ============================================================
-- 【会话A】开启事务并对版本行加排他锁（保持不提交）
START TRANSACTION;
SELECT version_id FROM dataset_version WHERE version_id = @ver FOR UPDATE;
-- （此时行被 A 锁定，先不 COMMIT）

-- 【会话B】并发调用发布过程（内部 SELECT ... FOR UPDATE，将阻塞等待 A）
CALL sp_publish_version(@ver, 3);
-- 预期：B 在此阻塞，直到 A 释放锁

-- 【会话A】释放锁
ROLLBACK;

-- 【会话B】B 获得锁后完成发布（版本状态 draft→released）
-- 预期：B 发布成功；随后任何人再次发布同一版本：
CALL sp_publish_version(@ver, 3);
-- 预期：SIGNAL SQLSTATE '45000' → '版本状态不是draft，无法发布'

-- ============================================================
-- 场景 2：中途异常回滚（整批回滚，无半成品）
-- ============================================================
INSERT INTO dataset_version (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, created_by)
VALUES (@ds, 'V8.2', NULL, 'draft', 0, 0, 3);
SET @ver2 = LAST_INSERT_ID();

START TRANSACTION;
INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json)
VALUES (@ver2, 'D1', '/img/d1.jpg', 'cat', '{"x":1,"y":2,"w":3,"h":4}');
-- 第二次插入同 sample_no，违反 uk_sample_no 唯一约束
INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json)
VALUES (@ver2, 'D1', '/img/d1b.jpg', 'dog', '{"x":1,"y":2,"w":3,"h":4}');
-- 预期：第 2 条报 Duplicate entry，事务进入失败态
ROLLBACK;
-- 验证：无半成品
SELECT COUNT(*) AS cnt_after_rollback FROM sample_record WHERE version_id = @ver2;  -- 期望 0

-- ============================================================
-- 场景 3：批量修复部分失败（整批回滚，不产生新版本）
-- ============================================================
INSERT INTO dataset_version (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, created_by)
VALUES (@ds, 'V8.3', NULL, 'draft', 0, 0, 3);
SET @vs = LAST_INSERT_ID();
INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json) VALUES
(@vs, 'E1', '/img/e1.jpg', 'cat', '{"x":1,"y":2,"w":3,"h":4}'),
(@vs, 'E2', '/img/e2.jpg', 'cat', '{"x":1,"y":2,"w":3,"h":4}');
INSERT INTO quality_issue (version_id, rule_id, sample_no, severity, status, detail) VALUES
(@vs, @rule, 'E1', 'high', 'open', '异常E1'),
(@vs, @rule, 'E2', 'high', 'open', '异常E2');
SET @i1 = LAST_INSERT_ID() - 1;
SET @i2 = LAST_INSERT_ID();

-- 模拟 issue2 已被修复过（先造一条修复，trg_repair 回写 repaired）
INSERT INTO dataset_version (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, created_by)
VALUES (@ds, 'V8.30', @vs, 'draft', 0, 0, 3);
SET @vm = LAST_INSERT_ID();
INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json)
VALUES (@vm, 'E2', '/img/e2.jpg', 'cat', '{"x":1,"y":2,"w":3,"h":4}');
INSERT INTO repair_record (from_version_id, to_version_id, issue_id, operator_id, repair_detail)
VALUES (@vs, @vm, @i2, 2, '预先修复i2');

START TRANSACTION;
-- 建新版本 + 拷贝样本（batch_repair 前半段）
INSERT INTO dataset_version (dataset_id, version_no, parent_version_id, status, sample_count, issue_open_count, created_by)
VALUES (@ds, 'V8.4', @vs, 'draft', 0, 0, 2);
SET @vnew = LAST_INSERT_ID();
INSERT INTO sample_record (version_id, sample_no, image_path, label, bbox_json) VALUES
(@vnew, 'E1', '/img/e1.jpg', 'cat', '{"x":1,"y":2,"w":3,"h":4}'),
(@vnew, 'E2', '/img/e2.jpg', 'cat', '{"x":1,"y":2,"w":3,"h":4}');
-- 修复 i1（成功）
INSERT INTO repair_record (from_version_id, to_version_id, issue_id, operator_id, repair_detail)
VALUES (@vs, @vnew, @i1, 2, '批量修复i1');
-- 修复 i2（失败：i2 已有 repair_record，违反 uk_repair_issue 唯一约束）
INSERT INTO repair_record (from_version_id, to_version_id, issue_id, operator_id, repair_detail)
VALUES (@vs, @vnew, @i2, 2, '批量修复i2（应失败）');
-- 预期：第 3 条报 Duplicate entry
ROLLBACK;
-- 验证：新版本未残留、i1 未被部分修复
SELECT COUNT(*) AS new_version_left FROM dataset_version WHERE version_no = 'V8.4';  -- 期望 0
SELECT status FROM quality_issue WHERE issue_id = @i1;  -- 期望 open

-- ============================================================
-- 场景 4：发布后改原始样本（触发器拦截）
-- ============================================================
-- 前提：@ver 已在场景 1 被发布为 released
UPDATE sample_record SET label = 'hacked' WHERE version_id = @ver AND sample_no = 'C1';
-- 预期：SIGNAL SQLSTATE '45000' → '已发布或已归档版本的样本快照禁止修改'

-- ============================================================
-- 场景 5：越权操作
-- ============================================================
-- 5a. DB 层最小权限：rdg_ro 只读账号无 EXECUTE sp_publish_version
-- （用 rdg_ro 账号登录后执行）
-- CALL sp_publish_version(@ver, 3);
-- 预期：ERROR 1370 (42000): execute command denied to user 'rdg_ro'@'localhost' for routine ...

-- 5b. 应用层 RBAC（403）：后端代码路径
--   versions.py:69  require_version_role(db, user, version_id, "reviewer")
--   permissions.py  角色等级 viewer(1)<reviewer(2)<editor(3)<owner(4)
-- 用 alice(editor) 调用 POST /versions/{id}/publish → HTTP 403
-- 预期 message：权限不足：需要 reviewer 及以上，当前为 editor

-- ------------------------------------------------------------
-- 清理（可选）
-- ------------------------------------------------------------
-- DELETE FROM dataset WHERE dataset_id = @ds;   -- 级联清理版本/样本/异常/规则
