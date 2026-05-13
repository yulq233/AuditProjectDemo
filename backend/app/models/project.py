"""
项目数据模型
"""

from datetime import datetime

from pydantic import BaseModel, Field


class ProjectBase(BaseModel):
    """项目基础模型"""

    name: str = Field(..., min_length=1, max_length=100)
    description: str | None = Field(None, max_length=500)


class ProjectCreate(ProjectBase):
    """创建项目"""

    pass


class ProjectUpdate(BaseModel):
    """更新项目"""

    name: str | None = Field(None, min_length=1, max_length=100)
    description: str | None = Field(None, max_length=500)
    status: str | None = Field(None, pattern="^(active|completed|archived)$")


class Project(ProjectBase):
    """项目完整模型"""

    id: str
    status: str = "active"
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True
