"""研数盾后端配置"""
from pydantic_settings import BaseSettings
from typing import List


class Settings(BaseSettings):
    DATABASE_URL: str = "mysql+pymysql://root:root@localhost:3306/research_data_guard?charset=utf8mb4"
    READONLY_DATABASE_URL: str = ""
    SECRET_KEY: str = "rdg_secret_key_change_in_production_2026"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 1440
    CORS_ORIGINS: str = "http://localhost:5173,http://localhost:3000"
    DEEPSEEK_API_KEY: str = ""
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com"
    DEEPSEEK_MODEL: str = "deepseek-chat"

    # ===== 数据库实验中心（15_lab_center.sql）=====
    LAB_ADMIN_DATABASE_URL: str = ""      # rdg_lab_admin：DDL / GRANT / 恢复 / 账号查看 / 触发器清单
    BACKUP_DATABASE_URL: str = ""         # rdg_backup：mysqldump
    LAB_DEMO_DATABASE_URL: str = ""       # rdg_lab_demo：ACL 被授权方（初始仅 USAGE）
    BACKUP_DIR: str = "backups"           # 相对仓库根解析
    BACKUP_MYSQLDUMP_PATH: str = ""       # 空 = 自动探测
    BACKUP_MYSQL_PATH: str = ""           # 空 = 自动探测
    BACKUP_KEEP_N: int = 7                # 仅作为 backup_schedule 行的初始/兜底值
    LAB_SCHEDULER_POLL_SECONDS: int = 30  # 调度线程轮询间隔
    LAB_SCHEDULER_ENABLED: bool = True    # False 或 RDG_DISABLE_SCHEDULER=1 → 不启线程

    # ===== 向量数据库（ChromaDB）与非结构化存储 =====
    CHROMA_DIR: str = "uploads/chroma"    # ChromaDB 本地持久化目录（相对仓库根）
    MEDIA_DIR: str = "uploads/media"      # 非结构化图像/文本存储目录（相对仓库根）
    EMBEDDING_API_URL: str = ""           # 可选外部 Embedding 接口（OpenAI 兼容 /embeddings）
    EMBEDDING_API_KEY: str = ""
    EMBEDDING_MODEL: str = ""

    @property
    def cors_origins_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",")]

    class Config:
        env_file = ".env"
        extra = "ignore"


settings = Settings()
