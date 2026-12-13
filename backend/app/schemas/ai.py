"""AI 只读分析与 Text-to-SQL DTO"""
from pydantic import BaseModel, Field


class TextToSqlRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    project_id: int | None = None
    use_fallback_only: bool = False


class SqlExecuteRequest(BaseModel):
    sql: str = Field(..., min_length=1, max_length=2000)


class QualityReportRequest(BaseModel):
    version_id: int
    use_fallback_only: bool = False
