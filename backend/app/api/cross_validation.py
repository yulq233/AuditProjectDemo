"""
交叉验证API
与银行流水、纳税申报表等外部数据进行交叉验证
"""

import logging

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.services.cross_validation_service import cross_validator

logger = logging.getLogger(__name__)

router = APIRouter()


class BankStatementItem(BaseModel):
    """银行流水条目"""

    date: str = Field(..., description="日期")
    amount: float = Field(..., description="金额")
    counterparty: str = Field(default="", description="交易对手")
    reference_no: str = Field(default="", description="参考号")
    description: str = Field(default="", description="描述")


class TaxReturnItem(BaseModel):
    """纳税申报条目"""

    date: str = Field(..., description="日期")
    amount: float = Field(..., description="金额")
    counterparty: str = Field(default="", description="交易对手")
    reference_no: str = Field(default="", description="参考号")
    description: str = Field(default="", description="描述")


class BankValidationRequest(BaseModel):
    """银行流水验证请求"""

    voucher_id: str = Field(..., description="凭证ID")
    bank_statements: list[BankStatementItem] = Field(..., description="银行流水数据")


class TaxValidationRequest(BaseModel):
    """纳税申报验证请求"""

    voucher_id: str = Field(..., description="凭证ID")
    tax_returns: list[TaxReturnItem] = Field(..., description="纳税申报数据")


class BatchValidationRequest(BaseModel):
    """批量验证请求"""

    voucher_ids: list[str] = Field(..., description="凭证ID列表")
    bank_statements: list[BankStatementItem] = Field(default=[], description="银行流水数据")
    tax_returns: list[TaxReturnItem] = Field(default=[], description="纳税申报数据")


class ImportBankStatementsRequest(BaseModel):
    """导入银行流水请求"""

    statements: list[BankStatementItem] = Field(..., description="银行流水数据列表")


def _parse_date(date_str: str):
    """将日期字符串转为 date 对象"""
    from datetime import datetime

    if isinstance(date_str, str):
        return datetime.strptime(date_str, "%Y-%m-%d").date()
    return date_str


@router.post("/projects/{project_id}/cross-validation/bank")
async def validate_with_bank(project_id: str, request: BankValidationRequest):
    """与银行流水验证"""
    try:
        from app.services.cross_validation_service import ExternalData, ValidationSource

        bank_data = [
            ExternalData(
                source=ValidationSource.BANK_STATEMENT,
                date=_parse_date(s.date),
                amount=s.amount,
                counterparty=s.counterparty,
                reference_no=s.reference_no,
                description=s.description,
            )
            for s in request.bank_statements
        ]
        result = cross_validator.validate_with_bank(project_id, request.voucher_id, bank_data)
        return _serialize_result(result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    except Exception as e:
        logger.exception(f"银行流水验证失败: {e}")
        raise HTTPException(status_code=500, detail=f"验证失败: {str(e)}") from None


@router.post("/projects/{project_id}/cross-validation/tax")
async def validate_with_tax(project_id: str, request: TaxValidationRequest):
    """与纳税申报表验证"""
    try:
        from app.services.cross_validation_service import ExternalData, ValidationSource

        tax_data = [
            ExternalData(
                source=ValidationSource.TAX_RETURN,
                date=_parse_date(t.date),
                amount=t.amount,
                counterparty=t.counterparty,
                reference_no=t.reference_no,
                description=t.description,
            )
            for t in request.tax_returns
        ]
        result = cross_validator.validate_with_tax(project_id, request.voucher_id, tax_data)
        return _serialize_result(result)
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    except Exception as e:
        logger.exception(f"纳税申报验证失败: {e}")
        raise HTTPException(status_code=500, detail=f"验证失败: {str(e)}") from None


@router.post("/projects/{project_id}/cross-validation/batch")
async def batch_validate(project_id: str, request: BatchValidationRequest):
    """批量验证"""
    try:
        from app.services.cross_validation_service import ExternalData, ValidationSource

        external_data = {}
        if request.bank_statements:
            external_data["bank_statements"] = [
                ExternalData(
                    source=ValidationSource.BANK_STATEMENT,
                    date=_parse_date(s.date),
                    amount=s.amount,
                    counterparty=s.counterparty,
                    reference_no=s.reference_no,
                    description=s.description,
                )
                for s in request.bank_statements
            ]
        if request.tax_returns:
            external_data["tax_returns"] = [
                ExternalData(
                    source=ValidationSource.TAX_RETURN,
                    date=_parse_date(t.date),
                    amount=t.amount,
                    counterparty=t.counterparty,
                    reference_no=t.reference_no,
                    description=t.description,
                )
                for t in request.tax_returns
            ]
        results = cross_validator.batch_validate(project_id, request.voucher_ids, external_data)
        return {"results": [_serialize_result(r) for r in results]}
    except Exception as e:
        logger.exception(f"批量验证失败: {e}")
        raise HTTPException(status_code=500, detail=f"批量验证失败: {str(e)}") from None


@router.post("/projects/{project_id}/cross-validation/bank-statements/import")
async def import_bank_statements(project_id: str, request: ImportBankStatementsRequest):
    """导入银行流水数据"""
    try:
        statements = [s.model_dump() for s in request.statements]
        count = cross_validator.import_bank_statements(project_id, statements)
        return {"message": f"成功导入 {count} 条银行流水", "count": count}
    except Exception as e:
        logger.exception(f"导入银行流水失败: {e}")
        raise HTTPException(status_code=500, detail=f"导入失败: {str(e)}") from None


@router.get("/projects/{project_id}/cross-validation/bank-statements")
async def list_bank_statements(project_id: str):
    """获取银行流水数据列表"""
    try:
        statements = cross_validator.get_bank_statements(project_id)
        return {
            "statements": [
                {
                    "date": str(s.date) if s.date else None,
                    "amount": s.amount,
                    "counterparty": s.counterparty,
                    "reference_no": s.reference_no,
                    "description": s.description,
                }
                for s in statements
            ],
            "total": len(statements),
        }
    except Exception as e:
        logger.exception(f"获取银行流水失败: {e}")
        raise HTTPException(status_code=500, detail=f"获取失败: {str(e)}") from None


@router.get("/projects/{project_id}/cross-validation/validate/{voucher_id}")
async def validate_voucher(project_id: str, voucher_id: str):
    """对指定凭证执行所有可用交叉验证"""
    try:
        results = []

        # 获取银行流水数据
        bank_statements = cross_validator.get_bank_statements(project_id)
        if bank_statements:
            result = cross_validator.validate_with_bank(project_id, voucher_id, bank_statements)
            results.append(_serialize_result(result))

        return {"voucher_id": voucher_id, "results": results}
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e)) from None
    except Exception as e:
        logger.exception(f"验证凭证失败: {e}")
        raise HTTPException(status_code=500, detail=f"验证失败: {str(e)}") from None


def _serialize_result(result) -> dict:
    """序列化验证结果"""
    return {
        "id": result.id,
        "project_id": result.project_id,
        "voucher_id": result.voucher_id,
        "voucher_no": result.voucher_no,
        "validation_source": result.validation_source.value,
        "status": result.status.value,
        "match_score": result.match_score,
        "items": [
            {
                "field": i.field,
                "voucher_value": str(i.voucher_value) if i.voucher_value is not None else None,
                "external_value": str(i.external_value) if i.external_value is not None else None,
                "difference": str(i.difference) if i.difference is not None else None,
                "status": i.status.value,
            }
            for i in result.items
        ],
        "summary": result.summary,
        "recommendations": result.recommendations,
        "validated_at": result.validated_at.isoformat(),
    }
