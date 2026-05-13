"""
凭证数据模型
"""

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, Field


class VoucherBase(BaseModel):
    """凭证基础模型"""

    voucher_no: str = Field(..., description="凭证编号")
    voucher_date: date | None = Field(None, description="凭证日期")
    amount: float | None = Field(None, ge=0, description="金额")
    subject_code: str | None = Field(None, description="科目代码")
    subject_name: str | None = Field(None, description="科目名称")
    description: str | None = Field(None, description="摘要")
    counterparty: str | None = Field(None, description="交易对手")


class VoucherCreate(VoucherBase):
    """创建凭证"""

    raw_data: dict[str, Any] | None = Field(None, description="原始数据")


class Voucher(VoucherBase):
    """凭证完整模型"""

    id: str
    project_id: str
    attachment_path: str | None = None
    created_at: datetime
    updated_at: datetime | None = None

    class Config:
        from_attributes = True
