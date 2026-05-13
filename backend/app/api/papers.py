"""
工作底稿 API
"""

import dataclasses
import logging
import urllib.parse

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.core.database import get_db_cursor
from app.services.audit_trail_service import AuditAction, AuditEvent, audit_trail
from app.services.export_service import excel_exporter, pdf_exporter
from app.services.three_way_matching_service import ThreeWayMatcher
from app.services.working_paper_service import PaperType, working_paper_generator

router = APIRouter()

logger = logging.getLogger(__name__)


# ==================== 数据模型 ====================


class PaperGenerateRequest(BaseModel):
    """生成底稿请求"""

    paper_type: str = Field(..., description="底稿类型")
    subject_code: str | None = Field(None, description="科目代码 (实质性测试需要)")
    include_ai_description: bool = Field(default=True, description="是否包含 AI 描述")


class PaperUpdateRequest(BaseModel):
    """更新底稿请求"""

    title: str | None = Field(None, description="标题")
    ai_description: str | None = Field(None, description="AI 描述")


# ==================== API 端点 ====================


@router.post("/projects/{project_id}/papers/generate")
async def generate_paper(project_id: str, request: PaperGenerateRequest):
    """生成工作底稿"""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM projects WHERE id = ?", [project_id])
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="项目不存在")

    try:
        paper_type = PaperType(request.paper_type)

        if paper_type == PaperType.SAMPLING_SUMMARY:
            paper = working_paper_generator.generate_sampling_summary(
                project_id=project_id, include_ai_description=request.include_ai_description
            )

        elif paper_type == PaperType.SUBSTANTIVE_TEST:
            if not request.subject_code:
                raise HTTPException(status_code=400, detail="实质性测试需要指定科目代码")

            paper = working_paper_generator.generate_substantive_test(
                project_id=project_id, subject_code=request.subject_code
            )

        elif paper_type == PaperType.THREE_WAY_MATCH:
            matcher = ThreeWayMatcher()
            match_results_raw = matcher.match_from_database(project_id)
            match_results = [dataclasses.asdict(r) for r in match_results_raw]
            paper = working_paper_generator.generate_three_way_match_paper(
                project_id=project_id, match_results=match_results
            )

        elif paper_type == PaperType.COMPLIANCE_TEST:
            paper = working_paper_generator.generate_compliance_test(project_id)

        elif paper_type == PaperType.RISK_ASSESSMENT:
            paper = working_paper_generator.generate_risk_assessment(project_id)

        elif paper_type == PaperType.AUDIT_ADJUSTMENT:
            paper = working_paper_generator.generate_audit_adjustment(project_id)

        elif paper_type == PaperType.MANAGEMENT_LETTER:
            paper = working_paper_generator.generate_management_letter(project_id)

        else:
            raise HTTPException(status_code=400, detail=f"未知底稿类型：{request.paper_type}")

        # 记录审计轨迹：底稿生成
        audit_trail.record_paper_generation(
            project_id=project_id,
            paper_id=paper.id,
            paper_type=paper.paper_type.value,
        )

        return {
            "message": "底稿生成成功",
            "paper_id": paper.id,
            "title": paper.title,
            "paper_type": paper.paper_type.value,
            "section_count": len(paper.sections),
        }

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"生成失败：{str(e)}") from e


@router.get("/projects/{project_id}/papers")
async def list_papers(
    project_id: str, paper_type: str | None = Query(None, description="按类型筛选")
):
    """获取底稿列表"""
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM projects WHERE id = ?", [project_id])
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="项目不存在")

    papers = working_paper_generator.get_project_papers(project_id)

    if paper_type:
        papers = [p for p in papers if p.paper_type.value == paper_type]

    return {
        "total": len(papers),
        "items": [
            {
                "id": p.id,
                "title": p.title,
                "paper_type": p.paper_type.value,
                "created_at": str(p.created_at),
                "updated_at": str(p.updated_at),
            }
            for p in papers
        ],
    }


@router.get("/projects/{project_id}/papers/{paper_id}")
async def get_paper(project_id: str, paper_id: str):
    """获取底稿详情"""
    paper = working_paper_generator.get_paper(paper_id)

    if not paper or paper.project_id != project_id:
        raise HTTPException(status_code=404, detail="底稿不存在")

    return {
        "id": paper.id,
        "project_id": paper.project_id,
        "paper_type": paper.paper_type.value,
        "title": paper.title,
        "sections": [
            {"title": s.title, "content": s.content, "order": s.order} for s in paper.sections
        ],
        "ai_description": paper.ai_description,
        "created_at": str(paper.created_at),
        "updated_at": str(paper.updated_at),
    }


@router.put("/projects/{project_id}/papers/{paper_id}")
async def update_paper(project_id: str, paper_id: str, update: PaperUpdateRequest):
    """更新底稿"""
    paper = working_paper_generator.get_paper(paper_id)

    if not paper or paper.project_id != project_id:
        raise HTTPException(status_code=404, detail="底稿不存在")

    if update.title:
        paper.title = update.title

    if update.ai_description is not None:
        paper.ai_description = update.ai_description

    working_paper_generator.update_paper(paper)

    return {"message": "底稿更新成功"}


@router.delete("/projects/{project_id}/papers/{paper_id}")
async def delete_paper(project_id: str, paper_id: str):
    """删除底稿"""
    paper = working_paper_generator.get_paper(paper_id)

    if not paper or paper.project_id != project_id:
        raise HTTPException(status_code=404, detail="底稿不存在")

    working_paper_generator.delete_paper(paper_id)

    return {"message": "底稿删除成功"}


def _make_content_disposition(filename: str) -> str:
    """构建安全的 Content-Disposition 头值"""
    encoded = urllib.parse.quote(filename)
    return f"attachment; filename*=UTF-8''{encoded}"


@router.get("/projects/{project_id}/papers/{paper_id}/export")
async def export_paper(
    project_id: str, paper_id: str, format: str = Query("pdf", description="导出格式：pdf/excel")
):
    """导出底稿"""
    paper = working_paper_generator.get_paper(paper_id)

    if not paper or paper.project_id != project_id:
        raise HTTPException(status_code=404, detail="底稿不存在")

    try:
        if format == "pdf":
            if not pdf_exporter.available:
                raise RuntimeError("PDF 导出库未安装，请安装 reportlab: pip install reportlab")

            with get_db_cursor() as cursor:
                cursor.execute("SELECT id, name FROM projects WHERE id = ?", [project_id])
                project = cursor.fetchone()

            sections_data = []
            for s in paper.sections:
                sections_data.append(
                    {"title": s.title, "content": s.content or "", "order": s.order}
                )

            paper_data = {
                "title": paper.title,
                "paper_type": paper.paper_type.value,
                "sections": sections_data,
                "ai_description": paper.ai_description or "",
            }
            project_info = {"id": project[0], "name": project[1]} if project else None

            logger.info(f"Exporting paper: title={paper.title}, sections={len(sections_data)}")

            file_data = pdf_exporter.export_working_paper(
                paper=paper_data, project_info=project_info
            )
            filename = f"{paper.title}.pdf"
            media_type = "application/pdf"
            logger.info(f"PDF exported successfully: {len(file_data)} bytes")
        else:
            file_data = excel_exporter.export_project_summary(project_id)
            filename = f"{paper.title}.xlsx"
            media_type = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"

        # 记录审计轨迹：底稿导出
        audit_trail.record(
            project_id=project_id,
            event=AuditEvent(
                action=AuditAction.PAPER_EXPORTED,
                target_type="paper",
                target_id=paper_id,
                user_id="system",
                user_name="系统",
                reason=f"导出底稿【{paper.title}】",
                method=f"{format.upper()}导出",
                result=f"导出成功：{filename}",
                details={"paper_type": paper.paper_type.value, "format": format},
            ),
        )

        return Response(
            content=file_data,
            media_type=media_type,
            headers={"Content-Disposition": _make_content_disposition(filename)},
        )

    except HTTPException:
        raise
    except RuntimeError as e:
        logger.error(f"Export error: {str(e)}")
        raise HTTPException(status_code=500, detail=str(e)) from e
    except Exception as e:
        logger.error(f"Export error: {type(e).__name__}: {str(e)}")
        raise HTTPException(status_code=500, detail=f"导出失败：{str(e)}") from e


@router.get("/paper-types")
async def list_paper_types():
    """获取底稿类型列表"""
    return {
        "items": [
            {"value": "sampling_summary", "label": "抽样情况汇总表"},
            {"value": "substantive_test", "label": "实质性程序测试底稿"},
            {"value": "compliance_test", "label": "合规性测试底稿"},
            {"value": "risk_assessment", "label": "风险评估底稿"},
            {"value": "three_way_match", "label": "三单匹配核对底稿"},
            {"value": "audit_adjustment", "label": "审计调整底稿"},
            {"value": "management_letter", "label": "管理建议书"},
        ]
    }
