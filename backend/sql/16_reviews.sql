-- 复核对象由一条修复记录与一个引用原快照的实验唯一确定。
-- 待分派项按实验输入即时计算，只有分派后才持久化。
USE research_data_guard;
CREATE TABLE IF NOT EXISTS experiment_review (
  review_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  experiment_id BIGINT UNSIGNED NOT NULL,
  repair_id BIGINT UNSIGNED NOT NULL,
  assignee_id BIGINT UNSIGNED NOT NULL,
  due_date DATE NULL,
  status ENUM('reviewing','comparing','closed') NOT NULL DEFAULT 'reviewing',
  comparison_id BIGINT UNSIGNED NULL,
  decision ENUM('confirmed','excluded') NULL,
  revision INT UNSIGNED NOT NULL DEFAULT 1,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  CONSTRAINT uk_review_target UNIQUE (experiment_id, repair_id),
  CONSTRAINT fk_review_experiment FOREIGN KEY (experiment_id) REFERENCES experiment(experiment_id),
  CONSTRAINT fk_review_repair FOREIGN KEY (repair_id) REFERENCES repair_record(repair_id),
  CONSTRAINT fk_review_assignee FOREIGN KEY (assignee_id) REFERENCES sys_user(user_id),
  CONSTRAINT fk_review_comparison FOREIGN KEY (comparison_id) REFERENCES experiment(experiment_id),
  CONSTRAINT ck_review_closed CHECK ((status='closed') = (decision IS NOT NULL)),
  CONSTRAINT ck_review_comparison CHECK (status <> 'comparing' OR comparison_id IS NOT NULL),
  CONSTRAINT ck_review_distinct CHECK (comparison_id IS NULL OR comparison_id <> experiment_id),
  KEY idx_review_inbox (assignee_id, status, due_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS review_event (
  event_id BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  review_id BIGINT UNSIGNED NOT NULL,
  revision INT UNSIGNED NOT NULL,
  operator_id BIGINT UNSIGNED NOT NULL,
  action VARCHAR(24) NOT NULL,
  note VARCHAR(500) NOT NULL,
  evidence JSON NOT NULL,
  created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
  CONSTRAINT uk_review_revision UNIQUE (review_id, revision),
  CONSTRAINT fk_event_review FOREIGN KEY (review_id) REFERENCES experiment_review(review_id),
  CONSTRAINT fk_event_operator FOREIGN KEY (operator_id) REFERENCES sys_user(user_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
