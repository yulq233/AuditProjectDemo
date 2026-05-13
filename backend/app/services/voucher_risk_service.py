"""
凭证风险服务
提供凭证级别的风险分析、标签生成、批量操作等功能
"""

import hashlib
import json
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.core.database import get_db, get_db_cursor


def _simplify_tag_name(raw: str, max_len: int = 15) -> str:
    """简化风险标签名：截断过长文本，保留核心关键词"""
    import re

    if not raw:
        return ""
    name = raw.strip().replace("·", "").rstrip(".。,，;；:：")
    if len(name) <= max_len:
        return name
    name = re.split(r"[，,。；;：:]", name)[0].strip()
    if len(name) <= max_len:
        return name
    return name[:max_len] + "…"


def _simplify_risk_tags_inplace(tags: list) -> list:
    """对risk_tags列表做原地简化，返回简化后的列表"""
    if not tags:
        return tags
    for tag in tags:
        if isinstance(tag, dict):
            name = _simplify_tag_name(tag.get("tag_name", tag.get("name", "")))
            tag["tag_name"] = name
            tag["name"] = name
    return tags


logger = logging.getLogger(__name__)

from app.services.risk_profile_service import (  # noqa: E402
    ATTENTION_SUBJECTS,
    HIGH_RISK_SUBJECTS,
    STANDARD_RISK_TAGS,
    VoucherRiskTag,
)


@dataclass
class VoucherRiskResult:
    """凭证风险分析结果"""

    voucher_id: str
    voucher_no: str
    risk_score: float
    risk_level: str
    risk_tags: list[VoucherRiskTag]
    risk_factors: list[str]
    explanation: str
    ai_risk_explanation: str = ""  # AI风险解释
    ai_audit_attention: list[str] = None  # AI审计关注点

    def __post_init__(self):
        if self.ai_audit_attention is None:
            self.ai_audit_attention = []


class VoucherRiskService:
    """凭证风险服务"""

    def __init__(self):
        self.risk_tags = STANDARD_RISK_TAGS

    def _compute_data_hash(self, voucher: dict[str, Any]) -> str:
        """计算凭证关键字段的 SHA256 指纹，用于检测数据变更"""
        key = (
            f"{voucher.get('amount', 0)}|"
            f"{voucher.get('subject_code', '')}|"
            f"{voucher.get('description', '')}|"
            f"{voucher.get('counterparty', '')}"
        )
        return hashlib.sha256(key.encode()).hexdigest()

    def analyze_voucher(
        self,
        voucher: dict[str, Any],
        ai_result: Any = None,  # AI分析结果
        subject_risk_level: str = None,  # 科目风险等级
    ) -> VoucherRiskResult:
        """
        分析单个凭证风险

        Args:
            voucher: 凭证数据
            ai_result: AI分析结果（可选）
            subject_risk_level: 科目风险等级（可选，用于保持风险一致性）

        Returns:
            VoucherRiskResult: 风险分析结果
        """
        voucher_id = voucher.get("id", "")
        voucher_no = voucher.get("voucher_no", "")

        # 生成风险标签（规则引擎）
        risk_tags = self._generate_risk_tags(voucher)

        # 计算风险分数
        risk_score = self._calculate_risk_score(risk_tags, voucher)

        # 确定风险等级
        if risk_score >= 70:
            risk_level = "high"
        elif risk_score >= 40:
            risk_level = "medium"
        else:
            risk_level = "low"

        # 生成风险因素列表
        risk_factors = [tag.tag_name for tag in risk_tags]

        # 生成解释
        explanation = self._generate_explanation(voucher_no, risk_level, risk_score, risk_factors)

        # AI分析结果融合
        ai_risk_explanation = ""
        ai_audit_attention = []
        if ai_result:
            # 融合AI分析的风险分数（权重从配置读取）
            from app.core.config import settings

            ai_score = getattr(ai_result, "risk_score", 50)
            fused_score = (
                risk_score * settings.RISK_FUSION_RULE_WEIGHT
                + ai_score * settings.RISK_FUSION_AI_WEIGHT
            )
            risk_score = round(fused_score, 2)

            # 更新风险等级
            if risk_score >= 70:
                risk_level = "high"
            elif risk_score >= 40:
                risk_level = "medium"
            else:
                risk_level = "low"

            # 添加AI风险标签（无论是否有科目风险等级）
            ai_tags = getattr(ai_result, "risk_tags", [])
            for tag_name in ai_tags:
                # 清理标签，移除中间位置的间隔号·
                tag_name = tag_name.strip().replace("·", "").rstrip(".。,，")
                if tag_name and tag_name not in risk_factors:
                    risk_tags.append(
                        VoucherRiskTag(
                            tag_code="AI_ANALYSIS",
                            tag_name=tag_name,
                            tag_category="ai",
                            severity="medium",
                            details={"source": "AI分析"},
                        )
                    )
                    risk_factors.append(tag_name)

            # 获取AI风险解释和审计关注点
            ai_risk_explanation = getattr(ai_result, "risk_explanation", "")
            ai_audit_attention = getattr(ai_result, "audit_attention", [])

        # 融合科目风险等级（确保与科目维度一致性）
        if subject_risk_level:
            # 科目风险等级作为保底约束
            # 如果科目是高风险，凭证最低也是中风险
            if subject_risk_level == "high" and risk_level == "low":
                risk_level = "medium"
                risk_score = max(risk_score, 40)
                risk_factors.append("科目高风险关联")
            elif subject_risk_level == "medium" and risk_level == "low":
                # 中风险科目下的凭证保持原判，但记录关联
                pass

            # 如果科目是高风险，凭证风险等级提升
            if subject_risk_level == "high":
                # 高风险科目下的凭证，风险分数增加10分
                risk_score = min(100, risk_score + 10)

        return VoucherRiskResult(
            voucher_id=voucher_id,
            voucher_no=voucher_no,
            risk_score=round(risk_score, 2),
            risk_level=risk_level,
            risk_tags=risk_tags,
            risk_factors=risk_factors,
            explanation=explanation,
            ai_risk_explanation=ai_risk_explanation,
            ai_audit_attention=ai_audit_attention,
        )

    async def get_or_analyze_vouchers(
        self,
        project_id: str,
        voucher_ids: list[str],
        force_refresh: bool = False,
    ) -> dict[str, dict[str, Any]]:
        """
        统一风险数据入口：优先读缓存，缺失/过期/数据变更的才调 AI

        Args:
            project_id: 项目ID
            voucher_ids: 凭证ID列表
            force_refresh: 是否强制刷新（跳过缓存）

        Returns:
            dict，key=voucher_id，value 包含
            risk_score/risk_level/risk_factors/risk_tags/explanation
        """
        from app.core.config import settings

        ttl_days = getattr(settings, "RISK_CACHE_TTL_DAYS", 7)
        now = datetime.now()
        cache_hit_ids = set()
        pending_ids = set()
        cached_results = {}

        with get_db_cursor() as cursor:
            # 查询 vouchers 表中的风险缓存
            placeholders = ",".join(["?" for _ in voucher_ids])
            cursor.execute(
                f"""SELECT id, voucher_no, amount, subject_code, description, counterparty,
                   risk_score, risk_level, risk_tags, ai_analysis,
                   risk_analyzed_at, risk_data_hash
                FROM vouchers WHERE id IN ({placeholders})""",
                voucher_ids,
            )
            rows = {row[0]: row for row in cursor.fetchall()}

        for vid in voucher_ids:
            row = rows.get(vid)
            if force_refresh or not row:
                pending_ids.add(vid)
                continue

            risk_analyzed_at = row[10]
            risk_data_hash = row[11]
            risk_score = row[6]
            risk_level = row[7]

            # 缓存失效条件：无分析时间 或 无风险分数 或 超过TTL
            if not risk_analyzed_at or risk_score is None:
                pending_ids.add(vid)
                continue

            if isinstance(risk_analyzed_at, str):
                risk_analyzed_at = datetime.fromisoformat(risk_analyzed_at)
            if (now - risk_analyzed_at).days >= ttl_days:
                pending_ids.add(vid)
                continue

            # 数据变更检测：计算当前指纹，与存储的指纹比对
            voucher_data = {
                "amount": row[2],
                "subject_code": row[3],
                "description": row[4],
                "counterparty": row[5],
            }
            current_hash = self._compute_data_hash(voucher_data)
            if current_hash != risk_data_hash:
                pending_ids.add(vid)
                continue

            # 缓存有效
            cache_hit_ids.add(vid)
            risk_tags_data = json.loads(row[8]) if isinstance(row[8], str) else row[8] or []
            _simplify_risk_tags_inplace(risk_tags_data)
            ai_analysis = json.loads(row[9]) if isinstance(row[9], str) else row[9] or {}
            risk_factors = []
            for tag in risk_tags_data:
                name = (
                    tag.get("name", tag.get("tag_name", "")) if isinstance(tag, dict) else str(tag)
                )
                if name:
                    risk_factors.append(_simplify_tag_name(name))
            if ai_analysis:
                explanation = ai_analysis.get("explanation", "")
                if explanation:
                    risk_factors.append(f"AI分析: {explanation}")
                audit_attention = ai_analysis.get("audit_attention", [])
                for attention in audit_attention:
                    if attention:
                        risk_factors.append(f"AI建议: {attention}")

            cached_results[vid] = {
                "risk_score": float(risk_score) if risk_score else 0,
                "risk_level": risk_level or "medium",
                "risk_tags": risk_tags_data,
                "risk_factors": risk_factors,
                "explanation": "",
                "from_cache": True,
            }

        logger.info(
            f"[风险缓存] {len(cache_hit_ids)}/{len(voucher_ids)} 凭证命中缓存, "
            f"{len(pending_ids)} 凭证需要AI分析"
        )

        # 对缓存未命中的凭证调 AI 分析
        new_results = {}
        if pending_ids:
            results_list = await self.batch_analyze_vouchers(
                project_id=project_id,
                filters={"voucher_ids": list(pending_ids)},
                use_ai=True,
                save_results=True,
            )
            for r in results_list:
                new_results[r.voucher_id] = {
                    "risk_score": r.risk_score,
                    "risk_level": r.risk_level,
                    "risk_tags": [
                        {
                            "code": t.tag_code,
                            "name": _simplify_tag_name(t.tag_name),
                            "tag_name": _simplify_tag_name(t.tag_name),
                            "category": t.tag_category,
                            "severity": t.severity,
                        }
                        for t in r.risk_tags
                    ],
                    "risk_factors": [_simplify_tag_name(f) for f in r.risk_factors],
                    "explanation": r.explanation,
                    "from_cache": False,
                }

        # 合并缓存 + 新分析结果
        all_results = dict(cached_results)
        all_results.update(new_results)
        return all_results

    async def batch_analyze_vouchers(
        self,
        project_id: str,
        filters: dict[str, Any] = None,
        use_ai: bool = True,
        save_results: bool = True,
    ) -> list[VoucherRiskResult]:
        """
        批量分析凭证风险（支持AI增强，与第二步总体风险分析方案一致）

        Args:
            project_id: 项目ID
            filters: 筛选条件
            use_ai: 是否使用AI分析
            save_results: 是否保存结果到数据库（第二步总体风险分析可设为False）

        Returns:
            List[VoucherRiskResult]: 风险分析结果列表
        """
        vouchers = self._get_vouchers(project_id, filters)
        if not vouchers:
            logger.warning(f"[凭证风险] 项目 {project_id} 没有凭证数据")
            return []

        results = []

        # 获取科目风险画像，用于保持风险一致性
        subject_risks = self._get_subject_risk_levels(project_id)
        logger.info(f"[凭证风险] 已加载 {len(subject_risks)} 个科目风险等级")

        # 如果使用AI，先进行附件识别预处理，然后AI批量分析
        ai_results = {}
        if use_ai:
            try:
                from app.services.ai_risk_service import (
                    ai_risk_analyzer,
                    recognize_voucher_attachments,
                )

                # 第一步：附件识别预处理（与第二步总体风险分析方案一致）
                voucher_ids = [v.get("id") for v in vouchers]
                logger.info(f"[凭证风险] 第一步：开始附件识别预处理，凭证数={len(voucher_ids)}")
                attachment_contents = await recognize_voucher_attachments(project_id, voucher_ids)
                logger.info(
                    f"[凭证风险] 第一步完成：附件识别完成，识别内容数={len(attachment_contents)}"
                )

                # 第二步：AI风险分析（传入附件识别结果）
                logger.info(f"[凭证风险] 第二步：开始AI分析 {len(vouchers)} 张凭证...")
                ai_results_list = await ai_risk_analyzer.batch_analyze_vouchers(
                    vouchers, batch_size=10, attachment_contents=attachment_contents
                )

                # 转换为字典方便查找
                for ai_result in ai_results_list:
                    ai_results[ai_result.voucher_id] = ai_result

                logger.info(f"[凭证风险] 第二步完成：AI分析完成，共 {len(ai_results)} 条结果")
            except Exception as e:
                logger.error(f"[凭证风险] AI分析失败: {e}")
                ai_results = {}

        # 逐个分析凭证（融合规则引擎、AI结果和科目风险）
        for voucher in vouchers:
            ai_result = ai_results.get(voucher.get("id"))
            # 获取凭证所属科目的风险等级
            subject_code = voucher.get("subject_code")
            subject_risk_level = subject_risks.get(subject_code)
            result = self.analyze_voucher(voucher, ai_result, subject_risk_level)
            results.append(result)

        # 保存结果（可选）
        if save_results:
            self._save_voucher_risks(project_id, results)

        return results

    def _get_subject_risk_levels(self, project_id: str) -> dict[str, str]:
        """获取项目科目风险等级映射"""
        subject_risks = {}
        try:
            with get_db_cursor() as cursor:
                cursor.execute(
                    """
                    SELECT subject_code, risk_level
                    FROM risk_profiles
                    WHERE project_id = ?
                    """,
                    [project_id],
                )
                for row in cursor.fetchall():
                    subject_risks[row[0]] = row[1]
        except Exception as e:
            logger.error(f"[凭证风险] 获取科目风险等级失败: {e}")
        return subject_risks

    def _get_vouchers(
        self, project_id: str, filters: dict[str, Any] = None
    ) -> list[dict[str, Any]]:
        """获取凭证列表"""
        with get_db_cursor() as cursor:
            sql = """
                SELECT id, voucher_no, voucher_date, amount,
                       subject_code, subject_name, description, counterparty
                FROM vouchers
                WHERE project_id = ?
            """
            params = [project_id]

            if filters:
                if filters.get("voucher_ids"):
                    # 按凭证ID列表筛选
                    voucher_ids = filters["voucher_ids"]
                    if voucher_ids:
                        placeholders = ",".join(["?" for _ in voucher_ids])
                        sql += f" AND id IN ({placeholders})"
                        params.extend(voucher_ids)
                if filters.get("risk_level"):
                    risk_level = filters["risk_level"]
                    severity_map = {
                        "high_risk": "high",
                        "高风险": "high",
                        "medium_risk": "medium",
                        "中风险": "medium",
                        "low_risk": "low",
                        "低风险": "low",
                        "high": "high",
                        "medium": "medium",
                        "low": "low",
                    }
                    severity = severity_map.get(risk_level)
                    if severity:
                        sql = """
                            SELECT DISTINCT v.id, v.voucher_no, v.voucher_date, v.amount,
                                   v.subject_code, v.subject_name, v.description, v.counterparty
                            FROM vouchers v
                            JOIN voucher_risk_tags t ON t.voucher_id = v.id
                            WHERE v.project_id = ? AND t.severity = ?
                        """
                        # 重新构建参数：需要保留project_id和severity，再加上其他filters
                        params = [project_id, severity]
                        # 重新应用除risk_level外的其他过滤器
                        if filters.get("voucher_ids"):
                            voucher_ids = filters["voucher_ids"]
                            if voucher_ids:
                                placeholders = ",".join(["?" for _ in voucher_ids])
                                sql += f" AND v.id IN ({placeholders})"
                                params.extend(voucher_ids)
                        if filters.get("min_amount"):
                            sql += " AND v.amount >= ?"
                            params.append(filters["min_amount"])
                        if filters.get("max_amount"):
                            sql += " AND v.amount <= ?"
                            params.append(filters["max_amount"])
                        if filters.get("start_date"):
                            sql += " AND v.voucher_date >= ?"
                            params.append(filters["start_date"])
                        if filters.get("end_date"):
                            sql += " AND v.voucher_date <= ?"
                            params.append(filters["end_date"])
                    else:
                        logger.warning(
                            "get_transaction_list: unknown risk_level value (%s), skipping filter",
                            risk_level,
                        )
                if filters.get("min_amount"):
                    sql += " AND amount >= ?"
                    params.append(filters["min_amount"])
                if filters.get("max_amount"):
                    sql += " AND amount <= ?"
                    params.append(filters["max_amount"])
                if filters.get("start_date"):
                    sql += " AND voucher_date >= ?"
                    params.append(filters["start_date"])
                if filters.get("end_date"):
                    sql += " AND voucher_date <= ?"
                    params.append(filters["end_date"])
                if filters.get("counterparty"):
                    sql += " AND counterparty LIKE ?"
                    params.append(f"%{filters['counterparty']}%")

            sql += " ORDER BY amount DESC"

            cursor.execute(sql, params)
            rows = cursor.fetchall()

            return [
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

    def _generate_risk_tags(self, voucher: dict[str, Any]) -> list[VoucherRiskTag]:
        """生成风险标签"""
        tags = []

        # 辅助函数：创建风险标签
        def make_tag(tag_code: str, details: dict[str, Any] = None) -> VoucherRiskTag:
            tag_info = STANDARD_RISK_TAGS.get(tag_code, {})
            return VoucherRiskTag(
                tag_code=tag_code,
                tag_name=tag_info.get("name", tag_code),
                tag_category=tag_info.get("category", "unknown"),
                severity=tag_info.get("severity", "medium"),
                details=details or {},
            )

        # 金额检查
        amount = voucher.get("amount", 0) or 0
        if amount > 500000:
            tags.append(make_tag("SUPER_LARGE_AMOUNT", {"amount": amount}))
        elif amount > 100000:
            tags.append(make_tag("LARGE_AMOUNT", {"amount": amount}))

        if amount >= 10000 and amount % 10000 == 0:
            tags.append(make_tag("ROUND_AMOUNT", {"amount": amount}))

        # 时间检查
        voucher_date = voucher.get("voucher_date")
        if voucher_date:
            try:
                if isinstance(voucher_date, str):
                    date_obj = datetime.strptime(voucher_date[:10], "%Y-%m-%d")
                else:
                    date_obj = voucher_date

                if date_obj.weekday() >= 5:
                    tags.append(make_tag("WEEKEND_TRANSACTION", {"date": str(voucher_date)}))

                if date_obj.day >= 26:
                    tags.append(make_tag("MONTH_END_CONCENTRATION", {"date": str(voucher_date)}))

                if date_obj.month == 12 and date_obj.day >= 25:
                    tags.append(make_tag("YEAR_END_TRANSACTION", {"date": str(voucher_date)}))
            except Exception:
                logger.warning(
                    "[凭证风险] 日期解析失败, voucher_no=%s, voucher_date=%s",
                    voucher.get("voucher_no", "?"),
                    voucher_date,
                )

        # 交易对手检查
        counterparty = voucher.get("counterparty", "")
        if counterparty:
            related_keywords = ["关联", "股东", "子公司", "母公司", "兄弟公司", "联营", "合营"]
            if any(kw in counterparty for kw in related_keywords):
                tags.append(make_tag("RELATED_PARTY", {"counterparty": counterparty}))

            if len(counterparty) <= 3 or "个人" in counterparty:
                tags.append(make_tag("PERSONAL_TRANSACTION", {"counterparty": counterparty}))

        # 摘要检查
        description = voucher.get("description", "")
        if description:
            sensitive_words = [
                "调整",
                "冲销",
                "暂估",
                "补记",
                "更正",
                "结转",
                "待摊",
                "预提",
                "挂账",
                "清理",
            ]
            found_words = [w for w in sensitive_words if w in description]
            if found_words:
                tags.append(make_tag("SENSITIVE_KEYWORD", {"keywords": found_words}))

            if len(description) < 8:
                tags.append(make_tag("VAGUE_DESCRIPTION", {"description": description}))
        elif amount > 50000:
            tags.append(make_tag("VAGUE_DESCRIPTION", {"description": "缺失"}))

        # 科目检查
        subject_code = voucher.get("subject_code", "") or ""
        prefix = subject_code[:4]

        if prefix in HIGH_RISK_SUBJECTS:
            tags.append(make_tag("HIGH_RISK_SUBJECT", {"subject_code": subject_code}))
        elif prefix in ATTENTION_SUBJECTS:
            tags.append(make_tag("ATTENTION_SUBJECT", {"subject_code": subject_code}))

        return tags

    def _calculate_risk_score(self, tags: list[VoucherRiskTag], voucher: dict[str, Any]) -> float:
        """计算风险分数"""
        base_score = 30.0

        severity_scores = {"high": 25, "medium": 15, "low": 5}

        for tag in tags:
            base_score += severity_scores.get(tag.severity, 0)

        # 金额因素
        amount = voucher.get("amount", 0) or 0
        if amount > 500000:
            base_score += 15
        elif amount > 100000:
            base_score += 8

        return min(base_score, 100)

    def _generate_explanation(
        self, voucher_no: str, risk_level: str, risk_score: float, risk_factors: list[str]
    ) -> str:
        """生成风险解释"""
        level_text = {"high": "高风险", "medium": "中风险", "low": "低风险"}

        level = level_text.get(risk_level, "未知")
        explanation = f"凭证{voucher_no}风险评分{risk_score:.0f}分，属于{level}凭证。"

        if risk_factors:
            explanation += f"主要风险点：{'；'.join(risk_factors[:4])}。"

        if risk_level == "high":
            explanation += "建议重点审查业务真实性和凭证完整性。"
        elif risk_level == "medium":
            explanation += "建议进一步核实相关业务背景。"
        else:
            explanation += "可按常规程序进行审计抽查。"

        return explanation

    def _save_voucher_risks(self, project_id: str, results: list[VoucherRiskResult]):
        """保存凭证风险分析结果（批量写入，仅覆盖本次涉及的凭证）"""
        if not results:
            return

        now = datetime.now()

        with get_db_cursor() as cursor:
            # 只删除本次涉及的凭证的旧标签，不影响其他凭证
            voucher_ids = [r.voucher_id for r in results]
            placeholders = ",".join(["?" for _ in voucher_ids])

            # 查询凭证数据用于计算数据指纹
            cursor.execute(
                f"""SELECT id, amount, subject_code, description, counterparty
                FROM vouchers WHERE id IN ({placeholders})""",
                voucher_ids,
            )
            voucher_rows = {
                row[0]: {
                    "amount": row[1],
                    "subject_code": row[2] or "",
                    "description": row[3] or "",
                    "counterparty": row[4] or "",
                }
                for row in cursor.fetchall()
            }

            cursor.execute(
                f"DELETE FROM voucher_risk_tags WHERE voucher_id IN ({placeholders})",
                voucher_ids,
            )

            # 批量构建UPDATE参数
            update_params = []
            for r in results:
                risk_tags_json = json.dumps(
                    [
                        {
                            "code": t.tag_code,
                            "name": t.tag_name,
                            "category": t.tag_category,
                            "severity": t.severity,
                        }
                        for t in r.risk_tags
                    ],
                    ensure_ascii=False,
                )

                ai_analysis = {}
                if r.ai_risk_explanation:
                    ai_analysis["explanation"] = r.ai_risk_explanation
                if r.ai_audit_attention:
                    ai_analysis["audit_attention"] = r.ai_audit_attention

                vdata = voucher_rows.get(r.voucher_id, {})
                data_hash = self._compute_data_hash(vdata)

                update_params.append(
                    [
                        r.risk_score,
                        r.risk_level,
                        risk_tags_json,
                        json.dumps(ai_analysis, ensure_ascii=False) if ai_analysis else None,
                        now,
                        data_hash,
                        r.voucher_id,
                    ]
                )

            cursor.executemany(
                """
                UPDATE vouchers
                SET risk_score = ?, risk_level = ?, risk_tags = ?, ai_analysis = ?,
                    risk_analyzed_at = ?, risk_data_hash = ?
                WHERE id = ?
                """,
                update_params,
            )

            # 批量构建INSERT标签参数
            tag_params = []
            for r in results:
                for tag in r.risk_tags:
                    tag_params.append(
                        [
                            str(uuid.uuid4()),
                            project_id,
                            r.voucher_id,
                            tag.tag_code,
                            tag.tag_name,
                            tag.tag_category,
                            tag.severity,
                            json.dumps(tag.details, ensure_ascii=False),
                        ]
                    )

            if tag_params:
                cursor.executemany(
                    """
                    INSERT INTO voucher_risk_tags
                    (id, project_id, voucher_id,
                     tag_code, tag_name, tag_category, severity, details)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    tag_params,
                )

            get_db().commit()
            logger.info(f"[凭证风险] 已保存 {len(results)} 条凭证风险分析结果")

    def get_vouchers_by_risk_level(
        self, project_id: str, risk_level: str, page: int = 1, page_size: int = 50
    ) -> dict[str, Any]:
        """
        按风险等级获取凭证列表

        Args:
            project_id: 项目ID
            risk_level: 风险等级
            page: 页码
            page_size: 每页数量

        Returns:
            Dict: 分页结果
        """
        with get_db_cursor() as cursor:
            # 获取总数
            cursor.execute(
                """
                SELECT COUNT(*) FROM vouchers
                WHERE project_id = ? AND risk_level = ?
                """,
                [project_id, risk_level],
            )
            total = cursor.fetchone()[0] or 0

            # 获取分页数据
            offset = (page - 1) * page_size
            cursor.execute(
                """
                SELECT id, voucher_no, voucher_date, amount,
                       subject_code, subject_name, description, counterparty,
                       risk_score, risk_level, risk_tags
                FROM vouchers
                WHERE project_id = ? AND risk_level = ?
                ORDER BY risk_score DESC, amount DESC
                LIMIT ? OFFSET ?
                """,
                [project_id, risk_level, page_size, offset],
            )
            rows = cursor.fetchall()

            items = []
            for row in rows:
                risk_tags = _simplify_risk_tags_inplace(
                    json.loads(row[10]) if isinstance(row[10], str) else row[10] or []
                )
                items.append(
                    {
                        "id": row[0],
                        "voucher_no": row[1],
                        "voucher_date": str(row[2]) if row[2] else None,
                        "amount": float(row[3]) if row[3] else 0,
                        "subject_code": row[4],
                        "subject_name": row[5],
                        "description": row[6],
                        "counterparty": row[7],
                        "risk_score": float(row[8]) if row[8] else 0,
                        "risk_level": row[9],
                        "risk_tags": risk_tags,
                    }
                )

            return {
                "items": items,
                "total": total,
                "page": page,
                "page_size": page_size,
                "total_pages": (total + page_size - 1) // page_size,
            }

    def get_vouchers_by_tags(
        self, project_id: str, tag_codes: list[str], page: int = 1, page_size: int = 50
    ) -> dict[str, Any]:
        """
        按风险标签获取凭证列表

        Args:
            project_id: 项目ID
            tag_codes: 标签代码列表
            page: 页码
            page_size: 每页数量

        Returns:
            Dict: 分页结果
        """
        with get_db_cursor() as cursor:
            placeholders = ",".join(["?" for _ in tag_codes])

            # 获取总数
            cursor.execute(
                f"""
                SELECT COUNT(DISTINCT v.id)
                FROM vouchers v
                JOIN voucher_risk_tags t ON v.id = t.voucher_id
                WHERE v.project_id = ? AND t.tag_code IN ({placeholders})
                """,
                [project_id] + tag_codes,
            )
            total = cursor.fetchone()[0] or 0

            # 获取分页数据
            offset = (page - 1) * page_size
            cursor.execute(
                f"""
                SELECT DISTINCT v.id, v.voucher_no, v.voucher_date, v.amount,
                       v.subject_code, v.subject_name, v.description, v.counterparty,
                       v.risk_score, v.risk_level, v.risk_tags
                FROM vouchers v
                JOIN voucher_risk_tags t ON v.id = t.voucher_id
                WHERE v.project_id = ? AND t.tag_code IN ({placeholders})
                ORDER BY v.risk_score DESC, v.amount DESC
                LIMIT ? OFFSET ?
                """,
                [project_id] + tag_codes + [page_size, offset],
            )
            rows = cursor.fetchall()

            items = []
            for row in rows:
                risk_tags = _simplify_risk_tags_inplace(
                    json.loads(row[10]) if isinstance(row[10], str) else row[10] or []
                )
                items.append(
                    {
                        "id": row[0],
                        "voucher_no": row[1],
                        "voucher_date": str(row[2]) if row[2] else None,
                        "amount": float(row[3]) if row[3] else 0,
                        "subject_code": row[4],
                        "subject_name": row[5],
                        "description": row[6],
                        "counterparty": row[7],
                        "risk_score": float(row[8]) if row[8] else 0,
                        "risk_level": row[9],
                        "risk_tags": risk_tags,
                    }
                )

            return {
                "items": items,
                "total": total,
                "page": page,
                "page_size": page_size,
                "total_pages": (total + page_size - 1) // page_size,
            }

    def get_risk_tag_statistics(self, project_id: str) -> list[dict[str, Any]]:
        """
        获取风险标签统计

        Args:
            project_id: 项目ID

        Returns:
            List[Dict]: 标签统计列表
        """
        with get_db_cursor() as cursor:
            cursor.execute(
                """
                SELECT tag_code, tag_name, tag_category, severity, COUNT(*) as count
                FROM voucher_risk_tags
                WHERE project_id = ?
                GROUP BY tag_code, tag_name, tag_category, severity
                ORDER BY count DESC
                """,
                [project_id],
            )
            rows = cursor.fetchall()

            return [
                {
                    "tag_code": row[0],
                    "tag_name": row[1],
                    "tag_category": row[2],
                    "severity": row[3],
                    "count": row[4],
                }
                for row in rows
            ]

    def batch_add_to_sampling(
        self, project_id: str, voucher_ids: list[str], reason: str = "风险画像批量添加"
    ) -> dict[str, Any]:
        """
        批量添加凭证到抽样清单

        Args:
            project_id: 项目ID
            voucher_ids: 凭证ID列表
            reason: 添加原因

        Returns:
            Dict: 操作结果
        """
        now = datetime.now()

        with get_db_cursor() as cursor:
            # 创建抽样规则记录
            rule_id = str(uuid.uuid4())
            rule_config = json.dumps(
                {"source": "risk_profile", "reason": reason}, ensure_ascii=False
            )
            cursor.execute(
                """
                INSERT INTO sampling_rules
                (id, project_id, name, rule_type, rule_config, is_active, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [rule_id, project_id, "风险画像抽样", "risk_profile", rule_config, True, now],
            )

            # 创建抽样记录（关联rule_id）
            record_id = str(uuid.uuid4())
            cursor.execute(
                """
                INSERT INTO sampling_records
                (id, project_id, rule_id, rule_name, rule_type, sample_size, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    record_id,
                    project_id,
                    rule_id,
                    "风险画像抽样",
                    "risk_profile",
                    len(voucher_ids),
                    "completed",
                    now,
                ],
            )

            # 添加样本
            added_count = 0
            for vid in voucher_ids:
                # 获取凭证风险信息
                cursor.execute(
                    """
                    SELECT voucher_no, risk_score, risk_level
                    FROM vouchers WHERE id = ?
                    """,
                    [vid],
                )
                row = cursor.fetchone()
                if row:
                    sample_id = str(uuid.uuid4())
                    cursor.execute(
                        """
                        INSERT INTO samples
                        (id, project_id, record_id, rule_id,
                         voucher_id, risk_score, risk_level, reason, sampled_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        [
                            sample_id,
                            project_id,
                            record_id,
                            rule_id,
                            vid,
                            row[1],
                            row[2],
                            reason,
                            now,
                        ],
                    )
                    added_count += 1

            get_db().commit()

        return {
            "success": True,
            "record_id": record_id,
            "added_count": added_count,
            "message": f"成功添加{added_count}条凭证到抽样清单",
        }

    def get_transaction_list(
        self, project_id: str, filters: dict[str, Any] = None, page: int = 1, page_size: int = 50
    ) -> dict[str, Any]:
        """
        获取交易风险清单（支持高级筛选）

        Args:
            project_id: 项目ID
            filters: 筛选条件
            page: 页码
            page_size: 每页数量

        Returns:
            Dict: 分页结果
        """
        with get_db_cursor() as cursor:
            sql = """
                SELECT id, voucher_no, voucher_date, amount,
                       subject_code, subject_name, description, counterparty,
                       risk_score, risk_level, risk_tags, ai_analysis
                FROM vouchers
                WHERE project_id = ?
            """
            params = [project_id]

            if filters:
                if filters.get("risk_level"):
                    sql += " AND risk_level = ?"
                    params.append(filters["risk_level"])
                if filters.get("min_amount"):
                    sql += " AND amount >= ?"
                    params.append(filters["min_amount"])
                if filters.get("max_amount"):
                    sql += " AND amount <= ?"
                    params.append(filters["max_amount"])
                if filters.get("start_date"):
                    sql += " AND voucher_date >= ?"
                    params.append(filters["start_date"])
                if filters.get("end_date"):
                    sql += " AND voucher_date <= ?"
                    params.append(filters["end_date"])
                if filters.get("counterparty"):
                    sql += " AND counterparty LIKE ?"
                    params.append(f"%{filters['counterparty']}%")
                if filters.get("subject_code"):
                    sql += " AND subject_code LIKE ?"
                    params.append(f"{filters['subject_code']}%")

            # 获取总数
            count_sql = f"SELECT COUNT(*) FROM ({sql})"
            cursor.execute(count_sql, params)
            total = cursor.fetchone()[0] or 0

            # 排序和分页（参数化）
            sql += " ORDER BY risk_score DESC, amount DESC LIMIT ? OFFSET ?"
            params.extend([page_size, (page - 1) * page_size])

            cursor.execute(sql, params)
            rows = cursor.fetchall()

            items = []
            for row in rows:
                risk_tags = json.loads(row[10]) if isinstance(row[10], str) else row[10] or []
                ai_analysis = json.loads(row[11]) if isinstance(row[11], str) else row[11] or {}

                # 简化风险标签
                for tag in risk_tags:
                    if isinstance(tag, dict):
                        name = _simplify_tag_name(tag.get("tag_name", tag.get("name", "")))
                        tag["tag_name"] = name
                        tag["name"] = name

                # 构建风险因素说明
                risk_factors = []
                for tag in risk_tags:
                    if isinstance(tag, dict):
                        risk_factors.append(_simplify_tag_name(tag.get("name", "")))

                # 添加AI分析的风险因素
                if ai_analysis:
                    ai_explanation = ai_analysis.get("explanation", "")
                    ai_attention = ai_analysis.get("audit_attention", [])
                    if ai_explanation and ai_explanation not in risk_factors:
                        risk_factors.append(f"AI分析: {ai_explanation}")
                    for attention in ai_attention:
                        if attention and attention not in risk_factors:
                            risk_factors.append(f"AI建议: {attention}")

                items.append(
                    {
                        "id": row[0],
                        "voucher_no": row[1],
                        "voucher_date": str(row[2]) if row[2] else None,
                        "amount": float(row[3]) if row[3] else 0,
                        "subject_code": row[4],
                        "subject_name": row[5],
                        "description": row[6],
                        "counterparty": row[7],
                        "risk_score": float(row[8]) if row[8] else 0,
                        "risk_level": row[9] or "low",
                        "risk_tags": risk_tags,
                        "risk_factors": risk_factors,
                        "ai_analysis": ai_analysis,
                    }
                )

            return {
                "items": items,
                "total": total,
                "page": page,
                "page_size": page_size,
                "total_pages": (total + page_size - 1) // page_size,
            }


# 全局服务实例
voucher_risk_service = VoucherRiskService()
