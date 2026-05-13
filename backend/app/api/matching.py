"""
三单匹配 API
"""

import logging

from fastapi import APIRouter, HTTPException, Query

from app.core.database import get_db_cursor
from app.services.audit_trail_service import AuditAction, AuditEvent, audit_trail
from app.services.three_way_matching_service import ThreeWayMatcher

router = APIRouter()

logger = logging.getLogger(__name__)


@router.post("/projects/{project_id}/matching/execute")
async def execute_matching(project_id: str):
    """执行三单匹配"""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM projects WHERE id = ?", [project_id])
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="项目不存在")

    try:
        matcher = ThreeWayMatcher()
        results = matcher.match_from_database(project_id)

        # 记录审计轨迹：匹配执行
        audit_trail.record(
            project_id=project_id,
            event=AuditEvent(
                action=AuditAction.MATCHING_PERFORMED,
                target_type="matching",
                target_id=project_id,
                user_id="system",
                user_name="系统",
                reason="执行三单匹配",
                method="系统自动匹配",
                result=f"匹配完成，共{len(results)}条结果",
                details={"total": len(results)},
            ),
        )

        return {
            "message": "匹配完成",
            "total": len(results),
            "items": [_match_result_to_dict(r) for r in results],
        }

    except Exception as e:
        logger.error(f"Matching error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"匹配失败：{str(e)}") from e


@router.get("/projects/{project_id}/matching/results")
async def get_match_results(
    project_id: str,
    status: str | None = Query(None, description="按匹配状态筛选"),
):
    """获取匹配结果"""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM projects WHERE id = ?", [project_id])
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="项目不存在")

    try:
        matcher = ThreeWayMatcher()

        from app.schemas.enums import MatchStatus

        status_filter = MatchStatus(status) if status else None
        results = matcher.get_match_results(project_id, status_filter)

        return {
            "total": len(results),
            "items": [_match_result_to_dict(r) for r in results],
        }

    except Exception as e:
        logger.error(f"Get match results error: {str(e)}")
        raise HTTPException(status_code=500, detail=f"获取失败：{str(e)}") from e


def _match_result_to_dict(r) -> dict:
    """将 MatchResult 转换为 dict"""
    return {
        "id": r.id,
        "invoice_no": r.invoice_no,
        "order_no": r.order_no or "",
        "receipt_no": r.receipt_no or "",
        "match_status": r.match_status.value
        if hasattr(r.match_status, "value")
        else r.match_status,
        "match_score": r.match_score,
        "amount_difference": r.amount_difference,
        "date_difference": r.date_difference,
        "differences": [
            {
                "field": d.field,
                "invoice_value": str(d.invoice_value),
                "order_value": str(d.order_value) if d.order_value else "",
                "receipt_value": str(d.receipt_value) if d.receipt_value else "",
                "description": d.difference_description,
            }
            for d in r.differences
        ],
        "suggestions": r.suggestions,
        "matched_at": str(r.matched_at),
    }
