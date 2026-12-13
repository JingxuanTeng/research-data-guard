-- ============================================================
-- 研数盾 (research-data-guard) 数据库建表脚本
-- MySQL 8.0+, InnoDB, utf8mb4
-- 16 张业务表，约束下沉到数据库层
-- ============================================================

CREATE DATABASE IF NOT EXISTS research_data_guard
  DEFAULT CHARACTER SET utf8mb4
  DEFAULT COLLATE utf8mb4_0900_ai_ci;

USE research_data_guard;

-- 清理旧表（按依赖逆序）
DROP TABLE IF EXISTS experiment_metric;
DROP TABLE IF EXISTS experiment;
DROP TABLE IF EXISTS repair_record;
DROP TABLE IF EXISTS quality_issue;
DROP TABLE IF EXISTS quality_rule;
DROP TABLE IF EXISTS sample_record_hist;
DROP TABLE IF EXISTS sample_record;
DROP TABLE IF EXISTS dataset_version;
DROP TABLE IF EXISTS import_file;
DROP TABLE IF EXISTS import_batch;
DROP TABLE IF EXISTS dataset_schema;
DROP TABLE IF EXISTS dataset;
DROP TABLE IF EXISTS audit_log;
DROP TABLE IF EXISTS project_member;
DROP TABLE IF EXISTS project;
DROP TABLE IF EXISTS sys_user;

-- ============================================================
-- 主体组（4 张表）
-- ============================================================

-- 1. 用户
CREATE TABLE sys_user (
  user_id    BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  username   VARCHAR(64)     NOT NULL,
  password   VARCHAR(128)    NOT NULL COMMENT 'bcrypt hash',
  display_name VARCHAR(128)  NOT NULL,
  role       ENUM('admin','member') NOT NULL DEFAULT 'member',
  created_at DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uk_user_username UNIQUE (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='系统用户';

-- 2. 项目
CREATE TABLE project (
  project_id   BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  name         VARCHAR(128)  NOT NULL,
  description  VARCHAR(500)  NULL,
  owner_id     BIGINT UNSIGNED NOT NULL,
  created_at   DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_proj_owner FOREIGN KEY (owner_id) REFERENCES sys_user(user_id),
  CONSTRAINT uk_proj_name UNIQUE (owner_id, name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='科研项目';

-- 3. 项目成员
CREATE TABLE project_member (
  project_id  BIGINT UNSIGNED NOT NULL,
  user_id     BIGINT UNSIGNED NOT NULL,
  role        ENUM('owner','editor','reviewer','viewer') NOT NULL DEFAULT 'viewer',
  joined_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (project_id, user_id),
  CONSTRAINT fk_pm_project FOREIGN KEY (project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  CONSTRAINT fk_pm_user    FOREIGN KEY (user_id) REFERENCES sys_user(user_id) ON DELETE CASCADE,
  CONSTRAINT ck_pm_role CHECK (role IN ('owner','editor','reviewer','viewer'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='项目成员（RBAC）';

-- 4. 操作审计（只增不改）
CREATE TABLE audit_log (
  audit_id    BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  operator_id BIGINT UNSIGNED NOT NULL,
  entity_type VARCHAR(32)  NOT NULL COMMENT 'version/issue/experiment等',
  entity_id   BIGINT UNSIGNED NOT NULL,
  action      VARCHAR(32)  NOT NULL,
  detail      VARCHAR(500) NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_audit_operator FOREIGN KEY (operator_id) REFERENCES sys_user(user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='操作审计日志';

-- ============================================================
-- 资产组（4 张表）
-- ============================================================

-- 5. 数据集
CREATE TABLE dataset (
  dataset_id  BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  project_id  BIGINT UNSIGNED NOT NULL,
  name        VARCHAR(128)  NOT NULL,
  description VARCHAR(500)  NULL,
  created_at  DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_ds_project FOREIGN KEY (project_id) REFERENCES project(project_id) ON DELETE CASCADE,
  CONSTRAINT uk_ds_name UNIQUE (project_id, name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='数据集（逻辑容器）';

-- 6. 字段与标签字典
CREATE TABLE dataset_schema (
  schema_id   BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  dataset_id  BIGINT UNSIGNED NOT NULL,
  field_name  VARCHAR(64)  NOT NULL,
  field_type  ENUM('string','number','json','label') NOT NULL DEFAULT 'string',
  required    TINYINT(1)   NOT NULL DEFAULT 0,
  allowed_values VARCHAR(500) NULL COMMENT '逗号分隔的合法值',
  CONSTRAINT fk_schema_ds FOREIGN KEY (dataset_id) REFERENCES dataset(dataset_id) ON DELETE CASCADE,
  CONSTRAINT uk_schema_field UNIQUE (dataset_id, field_name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='字段与标签字典';

-- 7. 导入批次
CREATE TABLE import_batch (
  batch_id    BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  dataset_id  BIGINT UNSIGNED NOT NULL,
  operator_id BIGINT UNSIGNED NOT NULL,
  status      ENUM('pending','parsing','checked','failed','imported') NOT NULL DEFAULT 'pending',
  file_count  INT UNSIGNED NOT NULL DEFAULT 0,
  record_count INT UNSIGNED NOT NULL DEFAULT 0,
  error_msg   VARCHAR(500) NULL,
  created_at  DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_batch_ds   FOREIGN KEY (dataset_id) REFERENCES dataset(dataset_id),
  CONSTRAINT fk_batch_user FOREIGN KEY (operator_id) REFERENCES sys_user(user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='导入批次';

-- 8. 原始文件（checksum 幂等去重）
CREATE TABLE import_file (
  file_id     BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  batch_id    BIGINT UNSIGNED NOT NULL,
  filename    VARCHAR(255) NOT NULL,
  checksum    VARCHAR(64)  NOT NULL,
  row_count   INT UNSIGNED NOT NULL DEFAULT 0,
  is_valid    TINYINT(1)   NOT NULL DEFAULT 1,
  CONSTRAINT fk_file_batch FOREIGN KEY (batch_id) REFERENCES import_batch(batch_id) ON DELETE CASCADE,
  CONSTRAINT uk_file_checksum UNIQUE (checksum)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='原始导入文件（幂等去重）';

-- ============================================================
-- 版本组（3 张表）
-- ============================================================

-- 9. 数据版本（不可变快照 + 自引用版本链）
CREATE TABLE dataset_version (
  version_id        BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  dataset_id        BIGINT UNSIGNED NOT NULL,
  version_no        VARCHAR(16)     NOT NULL COMMENT 'V1.0 / V1.1',
  parent_version_id BIGINT UNSIGNED NULL,
  status            ENUM('draft','released','archived') NOT NULL DEFAULT 'draft',
  sample_count      INT UNSIGNED    NOT NULL DEFAULT 0,
  issue_open_count  INT UNSIGNED    NOT NULL DEFAULT 0,
  published_at      DATETIME        NULL,
  created_by        BIGINT UNSIGNED NOT NULL,
  created_at        DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uk_ds_verno UNIQUE (dataset_id, version_no),
  CONSTRAINT fk_ver_dataset FOREIGN KEY (dataset_id) REFERENCES dataset(dataset_id),
  CONSTRAINT fk_ver_parent  FOREIGN KEY (parent_version_id) REFERENCES dataset_version(version_id),
  CONSTRAINT fk_ver_creator FOREIGN KEY (created_by) REFERENCES sys_user(user_id),
  CONSTRAINT ck_ver_no   CHECK (version_no REGEXP '^V[0-9]+\\.[0-9]+$'),
  -- 归档版本保留原发布时间，故 archived 不参与该互斥约束
  CONSTRAINT ck_ver_time CHECK (status = 'archived'
                                OR (status = 'released') = (published_at IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='数据版本（全量快照，不可变）';

-- 10. 样本（版本内全量快照）
CREATE TABLE sample_record (
  sample_id   BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  version_id  BIGINT UNSIGNED NOT NULL,
  sample_no   VARCHAR(64)     NOT NULL,
  image_path  VARCHAR(255)    NULL,
  label       VARCHAR(32)     NULL,
  bbox_json   JSON            NULL,
  is_valid    TINYINT(1)      NOT NULL DEFAULT 1,
  CONSTRAINT uk_sample_no UNIQUE (version_id, sample_no),
  CONSTRAINT fk_sample_ver FOREIGN KEY (version_id)
      REFERENCES dataset_version(version_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='样本记录（版本内全量快照）';

-- ============================================================
-- 质量组（3 张表）
-- ============================================================

-- 12. 质检规则
CREATE TABLE quality_rule (
  rule_id     BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  dataset_id  BIGINT UNSIGNED NOT NULL,
  rule_name   VARCHAR(64)  NOT NULL,
  rule_type   ENUM('required','unique','range','enum','format') NOT NULL,
  field_name  VARCHAR(64)  NOT NULL,
  params      VARCHAR(500) NULL COMMENT 'JSON格式参数',
  severity    ENUM('high','medium','low') NOT NULL DEFAULT 'medium',
  CONSTRAINT fk_rule_ds FOREIGN KEY (dataset_id) REFERENCES dataset(dataset_id) ON DELETE CASCADE,
  CONSTRAINT ck_rule_type CHECK (rule_type IN ('required','unique','range','enum','format'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='质检规则';

-- 13. 异常明细
CREATE TABLE quality_issue (
  issue_id      BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  version_id    BIGINT UNSIGNED NOT NULL,
  rule_id       BIGINT UNSIGNED NOT NULL,
  sample_no     VARCHAR(64) NULL,
  severity      ENUM('high','medium','low') NOT NULL DEFAULT 'medium',
  status        ENUM('open','repaired','waived') NOT NULL DEFAULT 'open',
  detail        VARCHAR(500) NULL,
  repaired_in_version_id BIGINT UNSIGNED NULL,
  detected_at   DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_issue_ver  FOREIGN KEY (version_id) REFERENCES dataset_version(version_id) ON DELETE CASCADE,
  CONSTRAINT fk_issue_rule FOREIGN KEY (rule_id)    REFERENCES quality_rule(rule_id),
  CONSTRAINT fk_issue_fix  FOREIGN KEY (repaired_in_version_id) REFERENCES dataset_version(version_id),
  CONSTRAINT ck_issue_fix  CHECK ((status='repaired') = (repaired_in_version_id IS NOT NULL))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='质量异常明细';

-- 14. 修复记录
CREATE TABLE repair_record (
  repair_id      BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  from_version_id BIGINT UNSIGNED NOT NULL,
  to_version_id   BIGINT UNSIGNED NOT NULL,
  issue_id        BIGINT UNSIGNED NOT NULL,
  operator_id     BIGINT UNSIGNED NOT NULL,
  repair_detail   VARCHAR(500) NULL,
  created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_repair_from FOREIGN KEY (from_version_id) REFERENCES dataset_version(version_id),
  CONSTRAINT fk_repair_to   FOREIGN KEY (to_version_id)   REFERENCES dataset_version(version_id),
  CONSTRAINT fk_repair_issue FOREIGN KEY (issue_id)        REFERENCES quality_issue(issue_id),
  CONSTRAINT fk_repair_user  FOREIGN KEY (operator_id)     REFERENCES sys_user(user_id),
  CONSTRAINT uk_repair_issue UNIQUE (issue_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='修复记录';

-- 11. 行级变更前后像（移至此处以解决与 repair_record 的循环依赖）
CREATE TABLE sample_record_hist (
  hist_id     BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  sample_id   BIGINT UNSIGNED NOT NULL,
  version_id  BIGINT UNSIGNED NOT NULL,
  repair_id   BIGINT UNSIGNED NULL,
  field_name  VARCHAR(64)     NOT NULL,
  old_value   TEXT            NULL,
  new_value   TEXT            NULL,
  changed_at  DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_hist_sample  FOREIGN KEY (sample_id)  REFERENCES sample_record(sample_id),
  CONSTRAINT fk_hist_version FOREIGN KEY (version_id) REFERENCES dataset_version(version_id),
  CONSTRAINT fk_hist_repair  FOREIGN KEY (repair_id)  REFERENCES repair_record(repair_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='样本行级变更前后像';

-- ============================================================
-- 实验组（2 张表）
-- ============================================================

-- 15. 实验
CREATE TABLE experiment (
  experiment_id BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT,
  project_id    BIGINT UNSIGNED NOT NULL,
  version_id    BIGINT UNSIGNED NOT NULL,
  name          VARCHAR(128)  NOT NULL,
  description   VARCHAR(500)  NULL,
  status        ENUM('running','completed','failed') NOT NULL DEFAULT 'running',
  created_by    BIGINT UNSIGNED NOT NULL,
  created_at    DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT fk_exp_project FOREIGN KEY (project_id) REFERENCES project(project_id),
  CONSTRAINT fk_exp_version FOREIGN KEY (version_id) REFERENCES dataset_version(version_id),
  CONSTRAINT fk_exp_creator FOREIGN KEY (created_by) REFERENCES sys_user(user_id),
  CONSTRAINT uk_exp_name UNIQUE (project_id, name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='实验';

-- 16. 实验指标（行式，1NF）
CREATE TABLE experiment_metric (
  experiment_id BIGINT UNSIGNED NOT NULL,
  metric_name   VARCHAR(64)  NOT NULL,
  split         ENUM('train','val','test') NOT NULL DEFAULT 'val',
  metric_value  DECIMAL(10,4) NOT NULL,
  PRIMARY KEY (experiment_id, metric_name, split),
  CONSTRAINT fk_metric_exp FOREIGN KEY (experiment_id) REFERENCES experiment(experiment_id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='实验指标（行式，1NF）';
