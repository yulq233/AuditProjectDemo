"""
AI服务API
"""

import json
import logging
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, BackgroundTasks, HTTPException, Query
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.database import get_db, get_db_cursor
from app.services.ai_sampling_service import (
    risk_analyzer,
    voucher_understanding_service,
)
from app.services.ai_usage_service import ai_usage_query
from app.services.audit_trail_service import audit_trail
from app.services.embedding_service import semantic_search_service
from app.services.llm_service import LLMConfig, LLMFactory, llm_service
from app.services.voucher_risk_service import voucher_risk_service

logger = logging.getLogger(__name__)

router = APIRouter()


# ==================== 数据模型 ====================


class AIAnalyzeRequest(BaseModel):
    """AI分析请求"""

    project_id: str = Field(..., description="项目ID")
    voucher_ids: list[str] | None = Field(None, description="凭证ID列表，为空则分析前100张")
    analysis_type: str = Field(
        default="risk", description="分析类型: risk/anomaly/summary/population_risk"
    )
    population_stats: dict[str, Any] | None = Field(
        None, description="总体统计数据（用于population_risk分析）"
    )


class AIAnalyzeResponse(BaseModel):
    """AI分析响应"""

    analysis_id: str
    status: str
    total_analyzed: int
    results: list[dict[str, Any]] | None = None
    message: str | None = None


class AIIntelligentSampleRequest(BaseModel):
    """AI智能抽凭请求"""

    project_id: str = Field(..., description="项目ID")
    sample_size: int = Field(default=50, ge=1, le=500, description="期望样本量")
    focus_areas: list[str] | None = Field(None, description="重点关注领域")


class ModelInfo(BaseModel):
    """模型信息"""

    provider: str
    model: str
    is_available: bool
    description: str | None = None


class AIConfigUpdate(BaseModel):
    """AI配置更新"""

    provider: str = Field(..., description="提供商: ollama/qwen/ernie/zhipu")
    model: str | None = Field(None, description="模型名称")
    api_key: str | None = Field(None, description="API密钥(商业API需要)")
    base_url: str | None = Field(None, description="API基础URL")
    temperature: float | None = Field(0.7, ge=0, le=2, description="温度参数")
    max_tokens: int | None = Field(2048, ge=1, le=32000, description="最大输出token")


class SemanticSearchRequest(BaseModel):
    """语义搜索请求"""

    query: str = Field(..., min_length=1, description="搜索查询")
    project_id: str | None = Field(None, description="项目ID")
    top_k: int = Field(default=10, ge=1, le=50, description="返回数量")


class VoucherUnderstandingRequest(BaseModel):
    """凭证理解请求"""

    voucher_id: str = Field(..., description="凭证ID")
    include_ocr: bool = Field(default=True, description="是否包含OCR文本")


# ==================== API端点 ====================


@router.get("/models", response_model=list[ModelInfo])
async def list_models():
    """
    获取可用AI模型列表

    返回所有配置的模型及其可用状态
    """
    models = []

    # 从配置获取可用模型列表
    available_models = settings.get_available_models()

    for model_name in available_models:
        model_info = settings.get_model_info(model_name)
        models.append(
            ModelInfo(
                provider=settings.AI_PROVIDER,
                model=model_name,
                is_available=settings.QWEN_API_KEY is not None
                if settings.AI_PROVIDER == "qwen"
                else True,
                description=model_info.get("description", ""),
            )
        )

    # 添加Ollama本地模型
    if settings.OLLAMA_BASE_URL:
        models.append(
            ModelInfo(
                provider="ollama",
                model=settings.OLLAMA_DEFAULT_MODEL,
                is_available=True,
                description="本地部署，支持离线使用",
            )
        )

    # 添加其他提供商（如果有API Key）
    if settings.ERNIE_API_KEY and settings.ERNIE_SECRET_KEY:
        models.extend(
            [
                ModelInfo(
                    provider="ernie",
                    model="ernie-4.0-8k",
                    is_available=True,
                    description="百度文心一言4.0",
                ),
                ModelInfo(
                    provider="ernie",
                    model="ernie-3.5-8k",
                    is_available=True,
                    description="百度文心一言3.5",
                ),
            ]
        )

    if settings.ZHIPU_API_KEY:
        models.extend(
            [ModelInfo(provider="zhipu", model="glm-4", is_available=True, description="智谱GLM-4")]
        )

    return models


@router.put("/config")
async def update_ai_config(config: AIConfigUpdate):
    """
    配置AI模型

    更新当前使用的AI模型配置
    """
    adapter = None
    try:
        new_config = LLMConfig(
            provider=config.provider,
            model=config.model or "qwen2.5:14b",
            api_key=config.api_key,
            base_url=config.base_url,
            temperature=config.temperature or 0.7,
            max_tokens=config.max_tokens or 2048,
        )

        # 验证配置
        adapter = LLMFactory.create(new_config)

        # 更新全局配置
        llm_service.set_config(new_config)

        return {"message": "配置更新成功", "provider": config.provider, "model": config.model}

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"配置失败: {str(e)}") from None
    finally:
        # 确保关闭临时adapter
        if adapter:
            await adapter.close()


@router.get("/status")
async def get_ai_status():
    """
    获取AI服务状态

    返回当前AI服务的可用状态
    """
    is_available = await llm_service.is_available()

    return {
        "provider": llm_service.config.provider,
        "model": llm_service.config.model,
        "is_available": is_available,
        "status": "可用" if is_available else "不可用",
    }


# ==================== 用途配置API ====================


class PurposeModelConfig(BaseModel):
    """用途模型配置"""

    purpose: str
    provider: str
    model: str
    temperature: float = 0.7
    max_tokens: int = 2048
    is_available: bool = True
    has_api_key: bool = True


class PurposeConfigUpdateRequest(BaseModel):
    """用途配置更新请求"""

    configs: list[PurposeModelConfig]


class PurposeModelTestRequest(BaseModel):
    """用途模型测试请求"""

    purpose: str


@router.get("/models/purposes")
async def get_models_by_purpose():
    """
    获取各用途可用模型列表

    返回general、recognition、risk_analysis三种用途的模型列表
    """
    purposes = ["general", "recognition", "risk_analysis"]
    result = []

    for purpose in purposes:
        models = settings.get_models_for_purpose(purpose)
        model_list = []

        for model_name in models:
            model_info = settings.get_model_info(model_name)
            # 获取该用途的配置
            config = settings.get_ai_config_for_purpose(purpose)

            model_list.append(
                {
                    "provider": config["provider"],
                    "model": model_name,
                    "is_available": config["api_key"] is not None,
                    "description": model_info.get("description", ""),
                    "supports_image": model_info.get("supports_image", False),
                    "category": model_info.get("category", "general"),
                }
            )

        # 当前使用的模型
        current_config = settings.get_ai_config_for_purpose(purpose)
        current_model = current_config["model"]

        result.append(
            {
                "purpose": purpose,
                "current_model": current_model,
                "current_provider": current_config["provider"],
                "models": model_list,
            }
        )

    return result


@router.get("/config/purposes")
async def get_purpose_configs():
    """
    获取各用途的配置详情
    """
    purposes = ["general", "recognition", "risk_analysis"]
    result = []

    for purpose in purposes:
        config = settings.get_ai_config_for_purpose(purpose)
        result.append(
            {
                "purpose": purpose,
                "provider": config["provider"],
                "model": config["model"],
                "temperature": config["temperature"],
                "max_tokens": config["max_tokens"],
                "is_available": config["api_key"] is not None,
                "has_api_key": config["api_key"] is not None,
            }
        )

    return result


@router.put("/config/purposes")
async def update_purpose_configs(request: PurposeConfigUpdateRequest):
    """
    更新用途配置（持久化到数据库，重启后仍生效）
    """
    from app.services.llm_service import llm_service_manager

    updated = []
    for cfg in request.configs:
        settings.update_purpose_config(
            purpose=cfg.purpose,
            provider=cfg.provider,
            model=cfg.model,
            temperature=cfg.temperature,
            max_tokens=cfg.max_tokens,
        )
        # 刷新LLM服务实例使配置立即生效
        await llm_service_manager.refresh_service(cfg.purpose)

        # 持久化到数据库，重启后 load_ai_configs_from_db() 可读取
        _save_purpose_config_to_db(cfg)

        updated.append(
            {
                "purpose": cfg.purpose,
                "provider": cfg.provider,
                "model": cfg.model,
                "status": "updated",
            }
        )

    return {"message": "配置已更新并持久化", "updated": updated}


def _save_purpose_config_to_db(cfg) -> None:
    """将用途配置持久化到 risk_configurations 表"""
    import uuid

    config_data = {
        "provider": cfg.provider,
        "model": cfg.model,
        "temperature": cfg.temperature,
        "max_tokens": cfg.max_tokens,
    }

    with get_db_cursor() as cursor:
        cursor.execute(
            "SELECT id FROM risk_configurations WHERE config_type = 'ai_model' AND config_name = ?",
            [cfg.purpose],
        )
        row = cursor.fetchone()
        if row:
            cursor.execute(
                (
                    "UPDATE risk_configurations "
                    "SET config_data = ?, updated_at = CURRENT_TIMESTAMP "
                    "WHERE id = ?"
                ),
                [json.dumps(config_data, ensure_ascii=False), row[0]],
            )
        else:
            cursor.execute(
                (
                    "INSERT INTO risk_configurations "
                    "(id, project_id, config_type, config_name, config_data, is_active) "
                    "VALUES (?, NULL, 'ai_model', ?, ?, TRUE)"
                ),
                [str(uuid.uuid4()), cfg.purpose, json.dumps(config_data, ensure_ascii=False)],
            )
        get_db().commit()


@router.post("/test-purpose-model")
async def test_purpose_model(request: PurposeModelTestRequest):
    """
    测试指定用途的模型

    发送简单测试请求验证模型是否可用
    """
    import time

    config = settings.get_ai_config_for_purpose(request.purpose)

    if not config["api_key"]:
        return {"success": False, "error": "未配置API Key", "elapsed_time": 0}

    adapter = None
    try:
        start_time = time.time()

        # 创建临时LLM配置
        test_config = LLMConfig(
            provider=config["provider"],
            model=config["model"],
            api_key=config["api_key"],
            base_url=config["base_url"],
            temperature=0.1,
            max_tokens=50,
        )

        adapter = LLMFactory.create(test_config)

        # 发送简单测试请求
        from app.services.llm_service import ChatMessage

        response = await adapter.chat([ChatMessage(role="user", content="你好，请回复'测试成功'")])

        elapsed_time = int((time.time() - start_time) * 1000)

        return {
            "success": True,
            "model": config["model"],
            "response": response.content[:100] if response.content else "",
            "elapsed_time": elapsed_time,
        }

    except Exception as e:
        return {"success": False, "error": str(e), "elapsed_time": 0}
    finally:
        # 确保关闭临时adapter，避免资源泄漏
        if adapter:
            await adapter.close()


@router.post("/analyze")
async def analyze_vouchers(request: AIAnalyzeRequest, background_tasks: BackgroundTasks):
    """
    分析凭证风险

    使用AI分析凭证的风险等级、异常点等

    analysis_type:
    - risk: 单张凭证风险分析
    - population_risk: 总体风险分析（返回总体报告）
    """
    # 获取凭证数据
    with get_db_cursor() as cursor:
        # 验证项目
        cursor.execute("SELECT id FROM projects WHERE id = ?", [request.project_id])
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="项目不存在")

        # 获取凭证
        if request.voucher_ids:
            placeholders = ",".join(["?" for _ in request.voucher_ids])
            cursor.execute(
                (
                    f"SELECT id, voucher_no, voucher_date, amount, "
                    f"subject_code, subject_name, description, counterparty, "
                    f"(SELECT COUNT(*) FROM voucher_attachments va "
                    f"WHERE va.voucher_id = v.id) "
                    f"+ CASE WHEN v.attachment_path IS NOT NULL "
                    f"THEN 1 ELSE 0 END as has_attachment, "
                    f"(SELECT COUNT(*) FROM voucher_attachments va "
                    f"WHERE va.voucher_id = v.id "
                    f"AND va.recognition_result IS NOT NULL) "
                    f"as attachment_analyzed "
                    f"FROM vouchers v "
                    f"WHERE project_id = ? AND id IN ({placeholders})"
                ),
                [request.project_id] + request.voucher_ids,
            )
        else:
            cursor.execute(
                (
                    "SELECT id, voucher_no, voucher_date, amount, "
                    "subject_code, subject_name, description, counterparty, "
                    "(SELECT COUNT(*) FROM voucher_attachments va "
                    "WHERE va.voucher_id = v.id) "
                    "+ CASE WHEN v.attachment_path IS NOT NULL "
                    "THEN 1 ELSE 0 END as has_attachment, "
                    "(SELECT COUNT(*) FROM voucher_attachments va "
                    "WHERE va.voucher_id = v.id "
                    "AND va.recognition_result IS NOT NULL) "
                    "as attachment_analyzed "
                    "FROM vouchers v "
                    "WHERE project_id = ? "
                    "ORDER BY amount DESC"
                ),
                [request.project_id],
            )

        rows = cursor.fetchall()

    if not rows:
        raise HTTPException(status_code=400, detail="没有凭证数据可供分析")

    # 构建凭证列表
    vouchers = [
        {
            "id": row[0],
            "voucher_no": row[1],
            "voucher_date": str(row[2]) if row[2] else None,
            "amount": float(row[3]) if row[3] else 0,
            "subject_code": row[4],
            "subject_name": row[5],
            "description": row[6],
            "counterparty": row[7],
            "has_attachment": row[8] > 0 if row[8] else False,
            "attachment_analyzed": row[9] > 0 if row[9] else False,
        }
        for row in rows
    ]

    try:
        # 如果是总体风险分析类型，异步执行（BackgroundTasks + 轮询）
        if request.analysis_type == "population_risk":
            analysis_id = str(uuid.uuid4())
            voucher_ids_for_bg = [v["id"] for v in vouchers]

            with get_db_cursor() as cursor:
                cursor.execute(
                    """INSERT INTO population_risk_analyses (id, project_id, voucher_count, status)
                    VALUES (?, ?, ?, 'processing')""",
                    [analysis_id, request.project_id, len(vouchers)],
                )
                get_db().commit()

            filters = {"voucher_ids": voucher_ids_for_bg} if voucher_ids_for_bg else None
            background_tasks.add_task(
                _async_population_risk_analysis,
                analysis_id,
                request.project_id,
                voucher_ids_for_bg,
                vouchers,
                filters,
            )

            # 记录审计轨迹：AI分析
            audit_trail.record_ai_analysis(
                project_id=request.project_id,
                analysis_type="总体风险",
                voucher_count=len(vouchers),
            )

            return {
                "analysis_id": analysis_id,
                "status": "processing",
                "voucher_count": len(vouchers),
                "message": f"正在分析 {len(vouchers)} 张凭证，结果将在分析完成后自动展示",
            }

        # 普通风险分析
        assessments = await risk_analyzer.batch_analyze(vouchers)

        # 构建单张凭证分析结果
        results = [
            {
                "voucher_id": a.voucher_id,
                "risk_level": a.risk_level,
                "risk_score": a.risk_score,
                "risk_factors": a.risk_factors,
                "explanation": a.explanation,
                "confidence": a.confidence,
            }
            for a in assessments
        ]

        # 记录审计轨迹：AI分析
        audit_trail.record_ai_analysis(
            project_id=request.project_id,
            analysis_type="风险",
            voucher_count=len(vouchers),
        )

        return AIAnalyzeResponse(
            analysis_id=f"analysis_{request.project_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}",
            status="completed",
            total_analyzed=len(vouchers),
            results=results,
        )

    except Exception as e:
        logger.error(f"AI分析失败: {str(e)}")
        raise HTTPException(status_code=500, detail=f"分析失败: {str(e)}") from None


@router.get("/projects/{project_id}/population-risk-status/{analysis_id}")
async def get_population_risk_status(project_id: str, analysis_id: str):
    """查询总体风险分析状态（用于前端轮询）"""
    with get_db_cursor() as cursor:
        cursor.execute(
            """SELECT status, voucher_count, result_json, error_message
            FROM population_risk_analyses
            WHERE id=? AND project_id=?""",
            [analysis_id, project_id],
        )
        row = cursor.fetchone()
        if not row:
            raise HTTPException(status_code=404, detail="分析记录不存在")

        resp = {
            "status": row[0],
            "voucher_count": row[1],
            "completed": row[0] in ("completed", "failed"),
        }
        if row[2]:
            resp["result"] = json.loads(row[2]) if isinstance(row[2], str) else row[2]
        if row[3]:
            resp["error"] = row[3]
        return resp


async def _async_population_risk_analysis(
    analysis_id: str,
    project_id: str,
    voucher_ids: list[str],
    vouchers: list[dict[str, Any]],
    filters: dict[str, Any] | None,
):
    """后台执行总体风险分析，完成后写 population_risk_analyses 表"""
    logger.info(f"[总体风险分析] 后台开始: analysis_id={analysis_id}, 凭证数={len(voucher_ids)}")
    try:
        risk_results = await voucher_risk_service.batch_analyze_vouchers(
            project_id=project_id,
            filters=filters,
            use_ai=True,
            save_results=True,
        )
        result = _build_population_risk_result(project_id, vouchers, risk_results)

        with get_db_cursor() as cursor:
            cursor.execute(
                """UPDATE population_risk_analyses
                SET status='completed', result_json=?, completed_at=?
                WHERE id=?""",
                [json.dumps(result, ensure_ascii=False, default=str), datetime.now(), analysis_id],
            )
            get_db().commit()

        logger.info(f"[总体风险分析] 后台完成: analysis_id={analysis_id}")
    except Exception as e:
        logger.error(f"[总体风险分析] 后台失败: analysis_id={analysis_id}, error={e}")
        try:
            with get_db_cursor() as cursor:
                cursor.execute(
                    """UPDATE population_risk_analyses
                    SET status='failed', error_message=?, completed_at=?
                    WHERE id=?""",
                    [str(e)[:500], datetime.now(), analysis_id],
                )
                get_db().commit()
        except Exception:
            pass


def _build_population_risk_result(
    project_id: str, vouchers: list[dict[str, Any]], assessments: list[Any]
) -> dict[str, Any]:
    """
    构建总体风险分析报告（返回 dict，用于异步存储或直接返回）

    返回符合前端抽样向导期望的格式
    """
    total_count = len(vouchers)
    total_amount = sum(v.get("amount", 0) for v in vouchers)
    avg_amount = total_amount / total_count if total_count > 0 else 0

    # 统计风险分布
    high_risk_count = 0
    medium_risk_count = 0
    low_risk_count = 0

    # 查询凭证的风险分析时间（批量查询）
    voucher_timestamps = {}
    with get_db_cursor() as cursor:
        voucher_ids = [v["id"] for v in vouchers]
        placeholders = ",".join(["?" for _ in voucher_ids])
        cursor.execute(
            f"SELECT id, risk_analyzed_at FROM vouchers WHERE id IN ({placeholders})",
            voucher_ids,
        )
        voucher_timestamps = {row[0]: row[1] for row in cursor.fetchall()}

    # 构建凭证风险详情列表
    voucher_risk_details = []

    for voucher, assessment in zip(vouchers, assessments, strict=False):
        risk_level = assessment.risk_level
        if risk_level == "high":
            high_risk_count += 1
        elif risk_level == "medium":
            medium_risk_count += 1
        else:
            low_risk_count += 1

        # 判断附件是否已被AI识别（基于AI分析结果）
        ai_risk_explanation = getattr(assessment, "ai_risk_explanation", "")
        ai_audit_attention = getattr(assessment, "ai_audit_attention", [])

        # 如果AI有分析输出（含附件内容），说明附件已被识别
        has_attachment = voucher.get("has_attachment", False)
        attachment_analyzed = voucher.get("attachment_analyzed", False)
        if not attachment_analyzed and (ai_risk_explanation or assessment.risk_factors):
            # AI分析过程中已自动完成附件识别
            attachment_analyzed = True

        voucher_risk_details.append(
            {
                "voucher_id": voucher["id"],
                "voucher_no": voucher.get("voucher_no", ""),
                "voucher_date": voucher.get("voucher_date", ""),
                "amount": voucher.get("amount", 0),
                "subject_name": voucher.get("subject_name", ""),
                "counterparty": voucher.get("counterparty", ""),
                "risk_level": risk_level,
                "risk_score": assessment.risk_score,
                "risk_factors": assessment.risk_factors,
                "explanation": assessment.explanation,
                "ai_risk_explanation": ai_risk_explanation,
                "ai_audit_attention": ai_audit_attention,
                "has_attachment": has_attachment,
                "attachment_analyzed": attachment_analyzed,
                "risk_analyzed_at": voucher_timestamps.get(voucher["id"]),
            }
        )

    # 计算总体风险评分
    if high_risk_count > total_count * 0.2:
        overall_risk_level = "high"
        overall_risk_score = 70 + min(20, int(high_risk_count / total_count * 100))
    elif medium_risk_count > total_count * 0.3 or high_risk_count > 0:
        overall_risk_level = "medium"
        overall_risk_score = 50 + min(
            19, int((high_risk_count + medium_risk_count) / total_count * 50)
        )
    else:
        overall_risk_level = "low"
        overall_risk_score = (
            30 + min(19, int(medium_risk_count / total_count * 50)) if medium_risk_count > 0 else 25
        )

    # 收集主要风险因素（清理间隔号·）
    risk_factors_set = set()
    for assessment in assessments:
        for factor in assessment.risk_factors:
            # 清理间隔号·
            cleaned_factor = factor.replace("·", "").strip() if factor else factor
            if cleaned_factor:
                risk_factors_set.add(cleaned_factor)

    risk_factors = list(risk_factors_set)[:8]  # 取前8个

    # 生成分层抽样建议
    stratification_suggestion = _generate_stratification_suggestion(
        total_count, total_amount, avg_amount, high_risk_count, medium_risk_count, low_risk_count
    )

    # 生成分层配置（按金额分层，用于向导自动填充分层参数）
    stratification_config = {
        "layers": [
            {
                "name": "大额层",
                "min_amount": avg_amount * 2,
                "max_amount": None,
                "sampling_rate": 1.0,
            },
            {
                "name": "中额层",
                "min_amount": avg_amount * 0.5,
                "max_amount": avg_amount * 2,
                "sampling_rate": 0.3,
            },
            {
                "name": "小额层",
                "min_amount": 0,
                "max_amount": avg_amount * 0.5,
                "sampling_rate": 0.1,
            },
        ]
    }

    # 构建总体风险报告结果
    population_risk_result = {
        "overall_risk_score": overall_risk_score,
        "overall_risk_level": overall_risk_level,
        "high_risk_count": high_risk_count,
        "medium_risk_count": medium_risk_count,
        "low_risk_count": low_risk_count,
        "high_risk_ratio": round(high_risk_count / total_count * 100) if total_count > 0 else 0,
        "medium_risk_ratio": round(medium_risk_count / total_count * 100) if total_count > 0 else 0,
        "low_risk_ratio": round(low_risk_count / total_count * 100) if total_count > 0 else 0,
        "risk_factors": risk_factors,
        "stratification_suggestion": stratification_suggestion,
        "stratification_config": stratification_config,
        "voucher_risk_details": voucher_risk_details,
    }

    return population_risk_result


def _generate_stratification_suggestion(
    total_count: int,
    total_amount: float,
    avg_amount: float,
    high_risk: int,
    medium_risk: int,
    low_risk: int,
) -> str:
    """生成分层抽样建议"""
    high_ratio = high_risk / total_count * 100 if total_count > 0 else 0
    medium_ratio = medium_risk / total_count * 100 if total_count > 0 else 0

    suggestion = f"本次分析了 {total_count} 张凭证，总金额 ¥{total_amount:,.2f}。\n"
    suggestion += f"风险分布：高风险 {high_risk} 张 ({high_ratio:.1f}%)，"
    suggestion += f"中风险 {medium_risk} 张 ({medium_ratio:.1f}%)，"
    suggestion += f"低风险 {low_risk} 张。\n\n"

    if high_ratio > 20:
        suggestion += "建议采用分层抽样：高风险凭证100%检查，中风险凭证50%抽样，低风险凭证10%抽样。"
    elif medium_ratio > 30:
        suggestion += f"建议采用分层抽样：大额凭证（>=¥{avg_amount * 2:,.0f}）100%抽取，"
        suggestion += "中额凭证 30%抽取，小额凭证 10%抽取。"
    else:
        suggestion += f"建议采用分层抽样：大额凭证（>=¥{avg_amount * 2:,.0f}）50%抽取，"
        suggestion += "中额凭证 25%抽取，小额凭证 10%抽取。"

    return suggestion


def _simplify_risk_factor(factor: str, max_length: int = 12) -> str:
    """
    简化风险因素标签，提取关键词

    Args:
        factor: 原始风险因素文本
        max_length: 最大字符长度

    Returns:
        简化后的风险因素标签
    """
    # 常见风险关键词映射（优先提取）
    keywords_map = {
        "时间敏感": ["月末", "年末", "季度末", "非工作日", "周日", "周六", "截止", "跨期"],
        "凭证编号异常": ["凭证编号", "编号异常", "年份不符"],
        "科目使用不当": ["科目使用", "科目不规范", "科目分类", "会计科目"],
        "交易对手存疑": ["交易对手", "关联方", "个体户", "个人"],
        "金额异常": ["金额为整数", "大额", "金额异常"],
        "摘要信息不足": ["摘要", "信息不足", "描述模糊"],
        "内控缺陷": ["内控", "控制缺陷", "系统缺陷"],
        "税务风险": ["税务", "个税", "增值税"],
        "虚构交易嫌疑": ["虚构", "套取资金", "利益输送"],
    }

    # 尝试匹配关键词
    for tag, keywords in keywords_map.items():
        for keyword in keywords:
            if keyword in factor:
                return tag

    # 如果没有匹配到关键词，提取冒号前的内容
    if "：" in factor:
        prefix = factor.split("：")[0]
        if len(prefix) <= max_length:
            return prefix

    if ":" in factor:
        prefix = factor.split(":")[0]
        if len(prefix) <= max_length:
            return prefix

    # 直接截取前 max_length 个字符
    if len(factor) <= max_length:
        return factor

    # 尝试在标点处截断
    for sep in ["，", "、", "；", " "]:
        if sep in factor[: max_length + 5]:
            return factor[: factor.index(sep)]

    return factor[:max_length] + "..."


def _quick_select_for_ai(
    project_id: str, sample_size: int, focus_areas: list[str] | None
) -> list[str]:
    """根据关注领域快速预选凭证（不依赖AI，用于立即返回）"""
    with get_db_cursor() as cursor:
        conditions = ["project_id = ?"]
        params: list[Any] = [project_id]
        order_by = "amount DESC"

        if focus_areas:
            or_parts = []
            if "大额交易" in focus_areas:
                or_parts.append("amount > 50000")
            if "关联方" in focus_areas:
                or_parts.append("(counterparty IS NOT NULL AND counterparty != '')")
            if "跨期调整" in focus_areas:
                or_parts.append("(description LIKE '%调整%' OR subject_name LIKE '%调整%')")
            if "异常日期" in focus_areas:
                or_parts.append(
                    "(strftime('%m', voucher_date) IN ('01', '12') "
                    "OR strftime('%w', voucher_date) IN ('0', '6'))"
                )
            if or_parts:
                conditions.append(f"({' OR '.join(or_parts)})")

        where = " AND ".join(conditions)
        cursor.execute(
            f"SELECT id FROM vouchers WHERE {where} ORDER BY {order_by} LIMIT ?",
            params + [sample_size],
        )
        return [row[0] for row in cursor.fetchall()]


@router.post("/intelligent-sample")
async def intelligent_sample(
    request: AIIntelligentSampleRequest, background_tasks: BackgroundTasks
):
    """
    AI智能抽凭

    基于AI分析推荐最优抽样方案（异步：立即返回，AI分析在后台执行）
    """
    from app.api.sampling import _async_ai_analysis

    # 验证项目
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM projects WHERE id = ?", [request.project_id])
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="项目不存在")

    # 根据关注领域快速预选凭证（不依赖AI）
    voucher_ids = _quick_select_for_ai(request.project_id, request.sample_size, request.focus_areas)

    if not voucher_ids:
        raise HTTPException(status_code=400, detail="项目中没有符合条件的凭证")

    # 创建抽样记录和样本
    record_id = str(uuid.uuid4())
    now = datetime.now()
    high_risk_count = 0
    medium_risk_count = 0
    low_risk_count = 0

    with get_db_cursor() as cursor:
        cursor.execute(
            (
                "INSERT INTO sampling_records "
                "(id, project_id, rule_name, rule_type, "
                "sample_size, high_risk_count, medium_risk_count, "
                "low_risk_count, status, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            ),
            [
                record_id,
                request.project_id,
                "AI智能抽样",
                "ai",
                len(voucher_ids),
                0,
                0,
                0,
                "processing",
                now,
            ],
        )

        for vid in voucher_ids:
            cursor.execute("SELECT amount FROM vouchers WHERE id = ?", [vid])
            row = cursor.fetchone()
            amount = float(row[0]) if row and row[0] else 0

            risk_score = (
                80
                if amount > 100000
                else (60 if amount > 50000 else (40 if amount > 10000 else 30))
            )
            risk_level = "high" if risk_score >= 70 else ("medium" if risk_score >= 40 else "low")
            if risk_level == "high":
                high_risk_count += 1
            elif risk_level == "medium":
                medium_risk_count += 1
            else:
                low_risk_count += 1

            sample_id = str(uuid.uuid4())
            cursor.execute(
                """INSERT INTO samples
                (id, project_id, record_id, voucher_id, risk_score, risk_level, reason, sampled_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                [
                    sample_id,
                    request.project_id,
                    record_id,
                    vid,
                    risk_score,
                    risk_level,
                    "AI智能抽样预选",
                    now,
                ],
            )

        cursor.execute(
            (
                "UPDATE sampling_records "
                "SET high_risk_count=?, medium_risk_count=?, "
                "low_risk_count=? WHERE id=?"
            ),
            [high_risk_count, medium_risk_count, low_risk_count, record_id],
        )
        get_db().commit()

    # 记录审计轨迹：AI抽样
    audit_trail.record_ai_analysis(
        project_id=request.project_id,
        analysis_type="智能抽样",
        voucher_count=len(voucher_ids),
    )

    # 后台执行AI风险分析
    background_tasks.add_task(
        _async_ai_analysis, request.project_id, record_id, voucher_ids, "AI智能抽样"
    )

    return {
        "record_id": record_id,
        "sample_size": len(voucher_ids),
        "status": "processing",
        "message": "AI智能抽样已提交，风险分析将在后台执行",
    }


@router.post("/describe-voucher")
async def describe_voucher(request: VoucherUnderstandingRequest):
    """
    AI理解凭证内容

    分析凭证的业务类型、会计分录、风险点等
    """
    # 获取凭证数据
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, voucher_no, voucher_date, amount,
                   subject_code, subject_name, description, counterparty
            FROM vouchers
            WHERE id = ?
            """,
            [request.voucher_id],
        )
        row = cursor.fetchone()

        if not row:
            raise HTTPException(status_code=404, detail="凭证不存在")

        voucher = {
            "id": row[0],
            "voucher_no": row[1],
            "voucher_date": str(row[2]) if row[2] else None,
            "amount": float(row[3]) if row[3] else 0,
            "subject_code": row[4],
            "subject_name": row[5],
            "description": row[6],
            "counterparty": row[7],
        }

        # 获取OCR文本
        ocr_text = None
        if request.include_ocr:
            cursor.execute(
                "SELECT raw_text FROM voucher_ocr_results WHERE voucher_id = ?",
                [request.voucher_id],
            )
            ocr_row = cursor.fetchone()
            if ocr_row and ocr_row[0]:
                try:
                    raw_text = json.loads(ocr_row[0])
                    ocr_text = " ".join([t.get("text", "") for t in raw_text])
                except:
                    ocr_text = ocr_row[0]

    try:
        # 执行理解
        result = await voucher_understanding_service.understand_voucher(
            voucher=voucher, ocr_text=ocr_text
        )

        return {"voucher_id": request.voucher_id, "voucher": voucher, "understanding": result}

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"理解失败: {str(e)}") from None


@router.post("/semantic-search")
async def semantic_search(request: SemanticSearchRequest):
    """
    语义搜索凭证

    基于自然语言查询搜索相关凭证
    """
    try:
        results = await semantic_search_service.search(
            query=request.query, project_id=request.project_id, top_k=request.top_k
        )

        return {"query": request.query, "total": len(results), "results": results}

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"搜索失败: {str(e)}") from None


@router.post("/projects/{project_id}/build-index")
async def build_semantic_index(project_id: str, background_tasks: BackgroundTasks):
    """
    为项目构建语义索引

    在后台为项目的所有凭证构建语义索引
    """
    # 验证项目
    with get_db_cursor() as cursor:
        cursor.execute("SELECT id FROM projects WHERE id = ?", [project_id])
        if not cursor.fetchone():
            raise HTTPException(status_code=404, detail="项目不存在")

        # 获取凭证数量
        cursor.execute("SELECT COUNT(*) FROM vouchers WHERE project_id = ?", [project_id])
        count = cursor.fetchone()[0]

    if count == 0:
        raise HTTPException(status_code=400, detail="项目中没有凭证数据")

    # 添加后台任务
    background_tasks.add_task(_build_index_task, project_id)

    return {"message": "索引构建任务已启动", "project_id": project_id, "voucher_count": count}


async def _build_index_task(project_id: str):
    """后台构建索引任务"""
    with get_db_cursor() as cursor:
        cursor.execute(
            """
            SELECT id, voucher_no, voucher_date, amount,
                   subject_code, subject_name, description, counterparty
            FROM vouchers
            WHERE project_id = ?
            """,
            [project_id],
        )
        rows = cursor.fetchall()

        vouchers = [
            {
                "id": row[0],
                "voucher_no": row[1],
                "voucher_date": str(row[2]) if row[2] else None,
                "amount": float(row[3]) if row[3] else 0,
                "subject_code": row[4],
                "subject_name": row[5],
                "description": row[6],
                "counterparty": row[7],
            }
            for row in rows
        ]

    # 批量构建索引
    await semantic_search_service.batch_index_vouchers(vouchers)


# 附件识别函数已迁移至 app.services.ai_risk_service，此处保留重导出以兼容
from app.services.ai_risk_service import recognize_voucher_attachments  # noqa: F401, E402

# ==================== 用量统计API ====================


@router.get("/usage/summary")
async def get_usage_summary(
    start_date: str | None = Query(None, description="开始日期 (YYYY-MM-DD)"),
    end_date: str | None = Query(None, description="结束日期 (YYYY-MM-DD)"),
    provider: str | None = Query(None, description="供应商过滤"),
):
    """
    获取AI用量统计汇总

    返回总调用次数、Token数、成功率等统计信息
    """
    try:
        summary = ai_usage_query.get_summary(
            start_date=start_date, end_date=end_date, provider=provider
        )
        return summary
    except Exception as e:
        logger.error(f"[用量统计] 查询失败: {e}")
        raise HTTPException(status_code=500, detail=f"查询失败: {str(e)}") from None


@router.get("/usage/daily")
async def get_daily_usage(
    start_date: str | None = Query(None, description="开始日期 (YYYY-MM-DD)"),
    end_date: str | None = Query(None, description="结束日期 (YYYY-MM-DD)"),
    days: int = Query(30, ge=1, le=365, description="查询天数"),
):
    """
    获取每日AI用量统计

    返回每日的调用次数、Token数、成功率等趋势数据
    """
    try:
        daily_data = ai_usage_query.get_daily_usage(
            start_date=start_date, end_date=end_date, days=days
        )
        return daily_data
    except Exception as e:
        logger.error(f"[每日用量] 查询失败: {e}")
        raise HTTPException(status_code=500, detail=f"查询失败: {str(e)}") from None


@router.get("/logs")
async def get_usage_logs(
    page: int = Query(1, ge=1, description="页码"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量"),
    provider: str | None = Query(None, description="供应商过滤"),
    purpose: str | None = Query(None, description="用途过滤"),
    status: str | None = Query(None, description="状态过滤 (success/error)"),
    start_date: str | None = Query(None, description="开始日期"),
    end_date: str | None = Query(None, description="结束日期"),
):
    """
    获取AI调用日志列表

    返回详细的调用记录，支持分页和过滤
    """
    try:
        logs = ai_usage_query.get_logs(
            page=page,
            page_size=page_size,
            provider=provider,
            purpose=purpose,
            status=status,
            start_date=start_date,
            end_date=end_date,
        )
        return logs
    except Exception as e:
        logger.error(f"[调用日志] 查询失败: {e}")
        raise HTTPException(status_code=500, detail=f"查询失败: {str(e)}") from None


@router.get("/logs/{log_id}")
async def get_log_detail(log_id: str):
    """
    获取单条调用日志详情

    Args:
        log_id: 日志ID
    """
    try:
        log = ai_usage_query.get_log_detail(log_id)
        if not log:
            raise HTTPException(status_code=404, detail="日志不存在")
        return log
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"[日志详情] 查询失败: {e}")
        raise HTTPException(status_code=500, detail=f"查询失败: {str(e)}") from None


@router.get("/providers")
async def get_ai_providers():
    """
    获取AI供应商列表

    返回所有配置的供应商及其可用状态
    """
    providers = []

    # 通义千问
    qwen_models = settings.get_models_for_purpose("general")
    providers.append(
        {
            "name": "qwen",
            "display_name": "通义千问",
            "is_available": settings.QWEN_API_KEY is not None,
            "api_key_configured": settings.QWEN_API_KEY is not None,
            "base_url": settings.QWEN_BASE_URL,
            "models": qwen_models,
        }
    )

    # 智谱GLM
    zhipu_models = []
    if settings.AI_PROVIDER == "zhipu" or settings.ZHIPU_API_KEY:
        zhipu_models = ["glm-4", "glm-4v", "glm-4v-flash"]
    providers.append(
        {
            "name": "zhipu",
            "display_name": "智谱GLM",
            "is_available": settings.ZHIPU_API_KEY is not None,
            "api_key_configured": settings.ZHIPU_API_KEY is not None,
            "base_url": settings.ZHIPU_BASE_URL,
            "models": zhipu_models,
        }
    )

    # 百度文心
    ernie_models = []
    if settings.AI_PROVIDER == "ernie" or (settings.ERNIE_API_KEY and settings.ERNIE_SECRET_KEY):
        ernie_models = ["ernie-4.0-8k", "ernie-3.5-8k"]
    providers.append(
        {
            "name": "ernie",
            "display_name": "百度文心",
            "is_available": settings.ERNIE_API_KEY is not None
            and settings.ERNIE_SECRET_KEY is not None,
            "api_key_configured": settings.ERNIE_API_KEY is not None,
            "base_url": "https://qianfan.baidubce.com/cms/compatible-mode/v1",
            "models": ernie_models,
        }
    )

    # Ollama本地模型
    ollama_models = [settings.OLLAMA_DEFAULT_MODEL] if settings.OLLAMA_DEFAULT_MODEL else []
    providers.append(
        {
            "name": "ollama",
            "display_name": "Ollama本地",
            "is_available": True,  # 本地模型默认可用
            "api_key_configured": True,  # 本地模型不需要API Key
            "base_url": settings.OLLAMA_BASE_URL,
            "models": ollama_models,
        }
    )

    return providers
