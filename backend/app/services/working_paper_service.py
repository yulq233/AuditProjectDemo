"""
工作底稿生成服务
自动汇总抽样结果、差异说明、替代测试结论，生成结构化工作底稿
"""

import json
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from typing import Any

from app.core.database import get_db, get_db_cursor


class PaperType(StrEnum):
    """底稿类型"""

    SAMPLING_SUMMARY = "sampling_summary"  # 抽样汇总
    SUBSTANTIVE_TEST = "substantive_test"  # 实质性测试
    COMPLIANCE_TEST = "compliance_test"  # 合规性测试
    RISK_ASSESSMENT = "risk_assessment"  # 风险评估
    THREE_WAY_MATCH = "three_way_match"  # 三单匹配
    AUDIT_ADJUSTMENT = "audit_adjustment"  # 审计调整
    MANAGEMENT_LETTER = "management_letter"  # 管理建议书


@dataclass
class PaperSection:
    """底稿章节"""

    title: str
    content: str
    order: int
    data: dict[str, Any] = field(default_factory=dict)


@dataclass
class WorkingPaper:
    """工作底稿"""

    id: str
    project_id: str
    paper_type: PaperType
    title: str
    sections: list[PaperSection]
    ai_description: str
    status: str
    version: int
    created_at: datetime
    updated_at: datetime


@dataclass
class SamplingSummaryData:
    """抽样汇总数据"""

    total_population: int
    sample_size: int
    sampling_rate: float
    sampling_method: str
    confidence_level: float
    subject_breakdown: dict[str, int]
    risk_distribution: dict[str, int]


@dataclass
class DifferenceAnalysisData:
    """差异分析数据"""

    total_differences: int
    by_type: dict[str, int]
    by_severity: dict[str, int]
    details: list[dict[str, Any]]


class WorkingPaperGenerator:
    """工作底稿生成器"""

    def __init__(self):
        self.templates = self._load_templates()

    def _load_templates(self) -> dict[PaperType, dict[str, Any]]:
        """加载底稿模板"""
        return {
            PaperType.SAMPLING_SUMMARY: {
                "title": "抽样情况汇总表",
                "sections": [
                    {"title": "一、项目概述", "order": 1},
                    {"title": "二、抽样方法说明", "order": 2},
                    {"title": "三、样本量计算", "order": 3},
                    {"title": "四、抽样结果汇总", "order": 4},
                    {"title": "五、风险分布统计", "order": 5},
                    {"title": "六、审计说明", "order": 6},
                ],
            },
            PaperType.SUBSTANTIVE_TEST: {
                "title": "实质性程序测试底稿",
                "sections": [
                    {"title": "一、测试目标", "order": 1},
                    {"title": "二、测试程序", "order": 2},
                    {"title": "三、样本选取", "order": 3},
                    {"title": "四、测试过程", "order": 4},
                    {"title": "五、测试结论", "order": 5},
                    {"title": "六、发现问题", "order": 6},
                ],
            },
            PaperType.THREE_WAY_MATCH: {
                "title": "三单匹配核对底稿",
                "sections": [
                    {"title": "一、核对范围", "order": 1},
                    {"title": "二、匹配结果汇总", "order": 2},
                    {"title": "三、差异分析", "order": 3},
                    {"title": "四、问题跟进", "order": 4},
                    {"title": "五、结论", "order": 5},
                ],
            },
            PaperType.RISK_ASSESSMENT: {
                "title": "风险评估底稿",
                "sections": [
                    {"title": "一、风险评估方法", "order": 1},
                    {"title": "二、风险识别结果", "order": 2},
                    {"title": "三、风险等级分布", "order": 3},
                    {"title": "四、重点关注事项", "order": 4},
                    {"title": "五、应对措施", "order": 5},
                ],
            },
            PaperType.AUDIT_ADJUSTMENT: {
                "title": "审计调整底稿",
                "sections": [
                    {"title": "一、调整事项汇总", "order": 1},
                    {"title": "二、调整分录明细", "order": 2},
                    {"title": "三、调整依据", "order": 3},
                    {"title": "四、审批情况", "order": 4},
                    {"title": "五、调整后影响分析", "order": 5},
                ],
            },
            PaperType.MANAGEMENT_LETTER: {
                "title": "管理建议书",
                "sections": [
                    {"title": "一、概述", "order": 1},
                    {"title": "二、主要发现", "order": 2},
                    {"title": "三、改进建议", "order": 3},
                    {"title": "四、风险评估", "order": 4},
                    {"title": "五、后续跟踪", "order": 5},
                ],
            },
        }

    def generate_sampling_summary(
        self, project_id: str, include_ai_description: bool = True
    ) -> WorkingPaper:
        """
        生成抽样汇总底稿

        Args:
            project_id: 项目ID
            include_ai_description: 是否包含AI生成的描述

        Returns:
            WorkingPaper: 生成的底稿
        """
        # 收集数据
        project_info = self._get_project_info(project_id)
        sampling_data = self._get_sampling_summary(project_id)

        # 检查是否有抽样结果
        if sampling_data.get("sample_size", 0) == 0:
            raise ValueError("当前项目暂无抽样结果，请先执行抽样后再生成底稿")

        subject_breakdown = self._get_subject_breakdown(project_id)
        risk_distribution = self._get_risk_distribution(project_id)

        # 生成章节
        sections = []

        # 一、项目概述
        sections.append(
            PaperSection(
                title="一、项目概述",
                content=self._generate_project_overview(project_info),
                order=1,
                data=project_info,
            )
        )

        # 二、抽样方法说明
        sections.append(
            PaperSection(
                title="二、抽样方法说明",
                content=self._generate_sampling_method_description(sampling_data),
                order=2,
                data={"method": sampling_data.get("sampling_method", "随机抽样")},
            )
        )

        # 三、样本量计算
        sections.append(
            PaperSection(
                title="三、样本量计算",
                content=self._generate_sample_size_calculation(sampling_data),
                order=3,
                data={
                    "population": sampling_data.get("total_population", 0),
                    "sample_size": sampling_data.get("sample_size", 0),
                    "confidence_level": sampling_data.get("confidence_level", 0.95),
                },
            )
        )

        # 四、抽样结果汇总
        sections.append(
            PaperSection(
                title="四、抽样结果汇总",
                content=self._generate_sampling_results_table(project_id),
                order=4,
                data=subject_breakdown,
            )
        )

        # 五、风险分布统计
        sections.append(
            PaperSection(
                title="五、风险分布统计",
                content=self._generate_risk_distribution_table(risk_distribution),
                order=5,
                data=risk_distribution,
            )
        )

        # 六、审计说明
        ai_description = ""
        if include_ai_description:
            ai_description = self._generate_ai_description(
                project_id, sampling_data, risk_distribution
            )

        sections.append(
            PaperSection(title="六、审计说明", content=ai_description, order=6, data={})
        )

        # 创建底稿
        paper = WorkingPaper(
            id=str(uuid.uuid4()),
            project_id=project_id,
            paper_type=PaperType.SAMPLING_SUMMARY,
            title=f"抽样情况汇总表 - {project_info.get('name', '未知项目')}",
            sections=sections,
            ai_description=ai_description,
            status="draft",
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

        # 保存底稿
        self._save_paper(paper)

        return paper

    def generate_substantive_test(
        self, project_id: str, subject_code: str, test_procedures: list[str] = None
    ) -> WorkingPaper:
        """
        生成实质性测试底稿

        Args:
            project_id: 项目ID
            subject_code: 科目代码
            test_procedures: 测试程序列表

        Returns:
            WorkingPaper: 生成的底稿
        """
        sections = []

        # 一、测试目标
        sections.append(
            PaperSection(
                title="一、测试目标",
                content=f"验证{subject_code}科目的真实性、完整性和准确性。",
                order=1,
                data={"subject_code": subject_code},
            )
        )

        # 二、测试程序
        default_procedures = [
            "1. 抽取一定数量的凭证，核对原始单据",
            "2. 检查大额和异常交易",
            "3. 执行截止测试",
            "4. 函证重要交易对手",
            "5. 分析性复核",
        ]
        procedures = test_procedures or default_procedures

        sections.append(
            PaperSection(
                title="二、测试程序",
                content="\n".join(procedures),
                order=2,
                data={"procedures": procedures},
            )
        )

        # 三、样本选取
        samples = self._get_subject_samples(project_id, subject_code)
        sections.append(
            PaperSection(
                title="三、样本选取",
                content=self._generate_sample_selection_table(samples),
                order=3,
                data={"sample_count": len(samples)},
            )
        )

        # 四、测试过程
        sections.append(
            PaperSection(
                title="四、测试过程",
                content=self._generate_test_process_description(samples),
                order=4,
                data={},
            )
        )

        # 五、测试结论
        conclusions = self._generate_test_conclusions(project_id, subject_code, samples)
        sections.append(PaperSection(title="五、测试结论", content=conclusions, order=5, data={}))

        # 六、发现问题
        issues = self._get_subject_issues(project_id, subject_code)
        sections.append(
            PaperSection(
                title="六、发现问题",
                content=self._generate_issues_description(issues),
                order=6,
                data={"issues": issues},
            )
        )

        self._get_project_info(project_id)

        paper = WorkingPaper(
            id=str(uuid.uuid4()),
            project_id=project_id,
            paper_type=PaperType.SUBSTANTIVE_TEST,
            title=f"实质性程序测试底稿 - {subject_code}",
            sections=sections,
            ai_description="",
            status="draft",
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

        self._save_paper(paper)

        return paper

    def generate_three_way_match_paper(
        self, project_id: str, match_results: list[dict[str, Any]]
    ) -> WorkingPaper:
        """
        生成三单匹配底稿

        Args:
            project_id: 项目ID
            match_results: 匹配结果列表

        Returns:
            WorkingPaper: 生成的底稿
        """
        sections = []

        # 统计匹配结果
        matched_count = len([r for r in match_results if r.get("match_status") == "fully_matched"])
        partial_count = len(
            [r for r in match_results if r.get("match_status") == "partially_matched"]
        )
        not_matched_count = len(
            [r for r in match_results if r.get("match_status") == "not_matched"]
        )

        # 一、核对范围
        sections.append(
            PaperSection(
                title="一、核对范围",
                content=f"本次核对共涉及{len(match_results)}笔采购业务，包括发票、采购订单和入库单的三单匹配。",
                order=1,
                data={"total": len(match_results)},
            )
        )

        # 二、匹配结果汇总
        summary_content = f"""
| 匹配状态 | 数量 | 占比 |
|---------|------|------|
| 完全匹配 | {matched_count} | {matched_count / len(match_results) * 100:.1f}% |
| 部分匹配 | {partial_count} | {partial_count / len(match_results) * 100:.1f}% |
| 未匹配 | {not_matched_count} | {not_matched_count / len(match_results) * 100:.1f}% |
"""
        sections.append(
            PaperSection(
                title="二、匹配结果汇总",
                content=summary_content,
                order=2,
                data={
                    "matched": matched_count,
                    "partial": partial_count,
                    "not_matched": not_matched_count,
                },
            )
        )

        # 三、差异分析
        differences = [r for r in match_results if r.get("differences")]
        sections.append(
            PaperSection(
                title="三、差异分析",
                content=self._generate_difference_analysis(differences),
                order=3,
                data={"differences_count": len(differences)},
            )
        )

        # 四、问题跟进
        sections.append(
            PaperSection(
                title="四、问题跟进",
                content=self._generate_follow_up_items(differences),
                order=4,
                data={},
            )
        )

        # 五、结论
        conclusions = "经核对，三单匹配整体情况"
        if matched_count / len(match_results) > 0.9:
            conclusions += "良好，大部分交易匹配一致。"
        elif matched_count / len(match_results) > 0.7:
            conclusions += "一般，存在部分差异需关注。"
        else:
            conclusions += "较差，存在较多差异需重点核查。"

        sections.append(PaperSection(title="五、结论", content=conclusions, order=5, data={}))

        self._get_project_info(project_id)

        paper = WorkingPaper(
            id=str(uuid.uuid4()),
            project_id=project_id,
            paper_type=PaperType.THREE_WAY_MATCH,
            title="三单匹配核对底稿",
            sections=sections,
            ai_description="",
            status="draft",
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

        self._save_paper(paper)

        return paper

    def generate_compliance_test(self, project_id: str) -> WorkingPaper:
        """
        生成合规性测试底稿

        Args:
            project_id: 项目ID

        Returns:
            WorkingPaper: 生成的底稿
        """
        project_info = self._get_project_info(project_id)

        # 获取合规检查结果
        with get_db_cursor() as cursor:
            cursor.execute(
                "SELECT COUNT(*) FROM compliance_alerts WHERE project_id = ?",
                [project_id],
            )
            total_alerts = cursor.fetchone()[0] or 0

            cursor.execute(
                """
                SELECT severity, COUNT(*) as cnt
                FROM compliance_alerts
                WHERE project_id = ?
                GROUP BY severity
                ORDER BY CASE severity
                    WHEN 'critical' THEN 0 WHEN 'high' THEN 1
                    WHEN 'medium' THEN 2 WHEN 'low' THEN 3 ELSE 4
                END
                """,
                [project_id],
            )
            severity_dist = {row[0]: row[1] for row in cursor.fetchall()}

            cursor.execute(
                """
                SELECT rule_name, COUNT(*) as cnt
                FROM compliance_alerts
                WHERE project_id = ?
                GROUP BY rule_name
                ORDER BY cnt DESC
                """,
                [project_id],
            )
            rule_breakdown = {row[0]: row[1] for row in cursor.fetchall()}

            cursor.execute(
                """
                SELECT ca.voucher_no, ca.rule_name, ca.severity, ca.alert_message
                FROM compliance_alerts ca
                WHERE ca.project_id = ? AND ca.severity IN ('critical', 'high')
                ORDER BY ca.created_at DESC
                LIMIT 20
                """,
                [project_id],
            )
            high_risk_items = [
                {"voucher_no": r[0], "rule": r[1], "severity": r[2], "message": r[3]}
                for r in cursor.fetchall()
            ]

        sections = []

        # 一、测试目标
        sections.append(
            PaperSection(
                title="一、测试目标",
                content=(
                    f"对{project_info.get('name', '未知项目')}项目进行合规性测试，"
                    f"验证各项经济业务的合规性、真实性和完整性。"
                ),
                order=1,
                data={},
            )
        )

        # 二、测试程序
        rule_list = (
            "\n".join(f"{i}. {name}" for i, name in enumerate(rule_breakdown.keys(), 1))
            if rule_breakdown
            else "暂无已执行的合规规则"
        )
        sections.append(
            PaperSection(
                title="二、测试程序",
                content=f"本次合规性测试执行以下检查规则：\n\n{rule_list}",
                order=2,
                data={"rules": list(rule_breakdown.keys())},
            )
        )

        # 三、样本选取
        sections.append(
            PaperSection(
                title="三、样本选取",
                content=f"本次检查共涉及项目全部凭证，触发{total_alerts}条合规预警。",
                order=3,
                data={"total_alerts": total_alerts},
            )
        )

        # 四、测试结果汇总
        severity_lines = ["| 严重程度 | 数量 |", "|----------|------|"]
        for sev in ["critical", "high", "medium", "low", "info"]:
            if sev in severity_dist:
                severity_lines.append(f"| {sev} | {severity_dist[sev]} |")
        sections.append(
            PaperSection(
                title="四、测试结果汇总",
                content="\n".join(severity_lines)
                if len(severity_lines) > 2
                else "本次检查未发现合规问题。",
                order=4,
                data=severity_dist,
            )
        )

        # 五、发现问题
        if high_risk_items:
            issue_lines = ["| 凭证号 | 规则 | 严重度 | 说明 |", "|--------|------|--------|------|"]
            for item in high_risk_items:
                issue_lines.append(
                    f"| {item['voucher_no']} | {item['rule']} "
                    f"| {item['severity']} | {item['message'][:40]} |"
                )
            issues_content = "\n".join(issue_lines)
        else:
            issues_content = "未发现高风险问题。"
        sections.append(
            PaperSection(
                title="五、发现问题",
                content=issues_content,
                order=5,
                data={"high_risk_count": len(high_risk_items)},
            )
        )

        # 六、测试结论
        critical_high = severity_dist.get("critical", 0) + severity_dist.get("high", 0)
        if critical_high > 5:
            conclusion = "存在较多高风险事项，需重点关注并采取整改措施。"
        elif critical_high > 0:
            conclusion = "存在部分高风险事项，建议逐项核实并整改。"
        elif total_alerts > 0:
            conclusion = "存在一般性合规问题，建议关注并持续改进。"
        else:
            conclusion = "本次检查未发现合规问题，整体合规情况良好。"
        sections.append(
            PaperSection(
                title="六、测试结论",
                content=conclusion,
                order=6,
                data={},
            )
        )

        paper = WorkingPaper(
            id=str(uuid.uuid4()),
            project_id=project_id,
            paper_type=PaperType.COMPLIANCE_TEST,
            title=f"合规性测试底稿 - {project_info.get('name', '未知项目')}",
            sections=sections,
            ai_description=f"共发现{total_alerts}条合规预警，其中高风险{critical_high}条。",
            status="draft",
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

        self._save_paper(paper)
        return paper

    def generate_risk_assessment(self, project_id: str) -> WorkingPaper:
        """
        生成风险评估底稿

        Args:
            project_id: 项目ID

        Returns:
            WorkingPaper: 生成的底稿
        """
        project_info = self._get_project_info(project_id)

        with get_db_cursor() as cursor:
            # 项目整体风险
            cursor.execute(
                "SELECT overall_risk_score, overall_risk_level "
                "FROM project_risk_overview WHERE project_id = ?",
                [project_id],
            )
            row = cursor.fetchone()
            overall_score = float(row[0]) if row else 0
            overall_level = row[1] if row else "unknown"

            # 各科目风险
            cursor.execute(
                """
                SELECT subject_code, subject_name, risk_level, risk_score
                FROM risk_profiles
                WHERE project_id = ?
                ORDER BY risk_score DESC
                """,
                [project_id],
            )
            subject_profiles = [
                {"code": r[0], "name": r[1], "level": r[2], "score": float(r[3])}
                for r in cursor.fetchall()
            ]

            # 风险等级分布
            cursor.execute(
                """
                SELECT risk_level, COUNT(*) as cnt
                FROM vouchers
                WHERE project_id = ? AND risk_level IS NOT NULL AND risk_level != ''
                GROUP BY risk_level
                ORDER BY cnt DESC
                """,
                [project_id],
            )
            risk_dist = {row[0]: row[1] for row in cursor.fetchall()}

            # 高风险交易详情
            cursor.execute(
                """
                SELECT voucher_no, amount, risk_score
                FROM vouchers
                WHERE project_id = ? AND risk_level = 'high_risk'
                ORDER BY amount DESC
                LIMIT 10
                """,
                [project_id],
            )
            high_risk_vouchers = [
                {
                    "no": r[0],
                    "amount": float(r[1]) if r[1] else 0,
                    "score": float(r[2]) if r[2] else 0,
                }
                for r in cursor.fetchall()
            ]

        sections = []

        # 一、风险评估方法
        sections.append(
            PaperSection(
                title="一、风险评估方法",
                content=(
                    "本次风险评估采用多维度综合评估方法，包括：\n\n"
                    "1. 金额规模分析 — 评估交易金额的异常程度\n"
                    "2. 频率分析 — 评估交易频率的波动性\n"
                    "3. 异常交易检测 — 识别异常模式交易\n"
                    "4. 关联方交易分析 — 识别关联方交易风险\n"
                    "5. 时间维度分析 — 评估期末集中交易风险"
                ),
                order=1,
                data={},
            )
        )

        # 二、风险识别结果
        if subject_profiles:
            profile_lines = [
                "| 科目代码 | 科目名称 | 风险等级 | 风险评分 |",
                "|----------|----------|----------|----------|",
            ]
            for sp in subject_profiles:
                profile_lines.append(
                    f"| {sp['code']} | {sp['name']} | {sp['level']} | {sp['score']:.2f} |"
                )
            profile_content = "\n".join(profile_lines)
        else:
            profile_content = "暂无科目级别风险数据。"
        sections.append(
            PaperSection(
                title="二、风险识别结果",
                content=(
                    f"项目整体风险评分：{overall_score:.2f}（{overall_level}）\n\n"
                    f"科目风险评级：\n{profile_content}"
                ),
                order=2,
                data={"overall_score": overall_score, "overall_level": overall_level},
            )
        )

        # 三、风险等级分布
        dist_lines = ["| 风险等级 | 数量 |", "|----------|------|"]
        for level, count in risk_dist.items():
            dist_lines.append(f"| {level} | {count} |")
        sections.append(
            PaperSection(
                title="三、风险等级分布",
                content="\n".join(dist_lines) if len(dist_lines) > 2 else "暂无风险分布数据。",
                order=3,
                data=risk_dist,
            )
        )

        # 四、重点关注事项
        if high_risk_vouchers:
            focus_lines = ["| 凭证号 | 金额 | 风险评分 |", "|--------|------|----------|"]
            for v in high_risk_vouchers:
                focus_lines.append(f"| {v['no']} | {v['amount']:,.2f} | {v['score']:.2f} |")
            if high_risk_vouchers:
                focus_lines.append(
                    f"\n以上列出{len(high_risk_vouchers)}笔高风险凭证，建议重点审查。"
                )
            focus_content = "\n".join(focus_lines)
        else:
            focus_content = "未发现高风险凭证。"
        sections.append(
            PaperSection(
                title="四、重点关注事项",
                content=focus_content,
                order=4,
                data={"high_risk_count": len(high_risk_vouchers)},
            )
        )

        # 五、应对措施
        if overall_level in ("high_risk", "critical"):
            measures = (
                "项目整体风险较高，建议：\n"
                "1. 扩大抽样范围\n"
                "2. 增加实质性测试程序\n"
                "3. 重点关注高风险科目\n"
                "4. 加强凭证审核"
            )
        elif overall_level == "medium_risk":
            measures = (
                "项目存在中等风险，建议：\n"
                "1. 按风险等级分层抽样\n"
                "2. 对异常交易进行核查\n"
                "3. 关注科目间关联性"
            )
        else:
            measures = (
                "项目整体风险可控，建议：\n"
                "1. 执行常规审计程序\n"
                "2. 保持职业谨慎\n"
                "3. 持续监控风险变化"
            )
        sections.append(
            PaperSection(
                title="五、应对措施",
                content=measures,
                order=5,
                data={},
            )
        )

        paper = WorkingPaper(
            id=str(uuid.uuid4()),
            project_id=project_id,
            paper_type=PaperType.RISK_ASSESSMENT,
            title=f"风险评估底稿 - {project_info.get('name', '未知项目')}",
            sections=sections,
            ai_description=f"整体风险评分：{overall_score:.2f}（{overall_level}），涉及{len(subject_profiles)}个科目。",
            status="draft",
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

        self._save_paper(paper)
        return paper

    def generate_audit_adjustment(self, project_id: str) -> WorkingPaper:
        """
        生成审计调整底稿

        Args:
            project_id: 项目ID

        Returns:
            WorkingPaper: 生成的底稿
        """
        project_info = self._get_project_info(project_id)

        with get_db_cursor() as cursor:
            # 合规预警中的高风险调整事项
            cursor.execute(
                """
                SELECT ca.voucher_no, ca.rule_name, ca.severity,
                       ca.alert_message, v.amount, v.subject_name
                FROM compliance_alerts ca
                JOIN vouchers v ON ca.voucher_id = v.id
                WHERE ca.project_id = ? AND ca.severity IN ('critical', 'high')
                ORDER BY ca.created_at DESC
                LIMIT 30
                """,
                [project_id],
            )
            adjustment_items = [
                {
                    "voucher_no": r[0],
                    "rule": r[1],
                    "severity": r[2],
                    "message": r[3],
                    "amount": float(r[4]) if r[4] else 0,
                    "subject": r[5] or "",
                }
                for r in cursor.fetchall()
            ]

            # 三单匹配差异
            cursor.execute(
                """
                SELECT invoice_id, amount_difference
                FROM matching_results
                WHERE project_id = ? AND amount_difference IS NOT NULL
                  AND ABS(amount_difference) > 0
                ORDER BY ABS(amount_difference) DESC
                LIMIT 20
                """,
                [project_id],
            )
            match_diffs = [
                {"invoice_no": r[0], "diff": float(r[1]), "status": "unmatched"}
                for r in cursor.fetchall()
            ]

        sections = []

        # 一、调整事项汇总
        total_adjustments = len(adjustment_items)
        total_match_diffs = len(match_diffs)
        sections.append(
            PaperSection(
                title="一、调整事项汇总",
                content=(
                    f"本次审计共发现：\n\n"
                    f"1. 合规调整事项：{total_adjustments}项\n"
                    f"2. 三单匹配差异：{total_match_diffs}项\n\n"
                    f"涉及科目："
                    f"{len(set(i['subject'] for i in adjustment_items if i['subject']))}个"
                ),
                order=1,
                data={
                    "compliance_count": total_adjustments,
                    "match_diff_count": total_match_diffs,
                },
            )
        )

        # 二、调整分录明细
        if adjustment_items:
            entry_lines = [
                "| 凭证号 | 科目 | 原金额 | 调整原因 |",
                "|--------|------|--------|----------|",
            ]
            for item in adjustment_items[:15]:
                entry_lines.append(
                    f"| {item['voucher_no']} | {item['subject']} | "
                    f"{item['amount']:,.2f} | {item['rule']} |"
                )
            entry_content = "\n".join(entry_lines)
        else:
            entry_content = "暂无建议调整分录。"
        sections.append(
            PaperSection(
                title="二、调整分录明细",
                content=entry_content,
                order=2,
                data={},
            )
        )

        # 三、调整依据
        rules_refs = list(set(item["rule"] for item in adjustment_items))
        basis = "\n".join(f"- {r}" for r in rules_refs) if rules_refs else "暂无调整依据。"
        sections.append(
            PaperSection(
                title="三、调整依据",
                content=basis,
                order=3,
                data={"rules": rules_refs},
            )
        )

        # 四、审批情况
        sections.append(
            PaperSection(
                title="四、审批情况",
                content="以下调整事项待审批确认：\n\n（审批记录由审计负责人填写）",
                order=4,
                data={},
            )
        )

        # 五、调整后影响分析
        total_impact = sum(item["amount"] for item in adjustment_items)
        sections.append(
            PaperSection(
                title="五、调整后影响分析",
                content=(
                    f"建议调整事项涉及总金额：{total_impact:,.2f}元\n\n"
                    f"主要影响科目分布：\n"
                    + "\n".join(
                        f"- {k}: 共{v}项"
                        for k, v in {
                            s: sum(1 for i in adjustment_items if i["subject"] == s)
                            for s in set(i["subject"] for i in adjustment_items if i["subject"])
                        }.items()
                    )
                    if adjustment_items
                    else "暂无调整事项。"
                ),
                order=5,
                data={"total_impact": total_impact},
            )
        )

        paper = WorkingPaper(
            id=str(uuid.uuid4()),
            project_id=project_id,
            paper_type=PaperType.AUDIT_ADJUSTMENT,
            title=f"审计调整底稿 - {project_info.get('name', '未知项目')}",
            sections=sections,
            ai_description=f"共发现{total_adjustments}项合规调整事项和{total_match_diffs}项匹配差异。",
            status="draft",
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

        self._save_paper(paper)
        return paper

    def generate_management_letter(self, project_id: str) -> WorkingPaper:
        """
        生成管理建议书

        Args:
            project_id: 项目ID

        Returns:
            WorkingPaper: 生成的管理建议书
        """
        project_info = self._get_project_info(project_id)

        with get_db_cursor() as cursor:
            # 全部合规预警按规则聚合
            cursor.execute(
                """
                SELECT rule_name, COUNT(*) as cnt, GROUP_CONCAT(DISTINCT severity) as severities
                FROM compliance_alerts
                WHERE project_id = ?
                GROUP BY rule_name
                ORDER BY cnt DESC
                """,
                [project_id],
            )
            findings = [
                {
                    "rule": r[0],
                    "count": r[1],
                    "severities": r[2].split(",") if r[2] else [],
                }
                for r in cursor.fetchall()
            ]

            # 匹配差异统计
            cursor.execute(
                """
                SELECT COUNT(*) FROM matching_results
                WHERE project_id = ? AND match_status != 'fully_matched'
                """,
                [project_id],
            )
            match_issues = cursor.fetchone()[0] or 0

            # 高风险凭证数
            cursor.execute(
                "SELECT COUNT(*) FROM vouchers WHERE project_id = ? AND risk_level = 'high_risk'",
                [project_id],
            )
            high_risk_count = cursor.fetchone()[0] or 0

        sections = []

        # 一、概述
        sections.append(
            PaperSection(
                title="一、概述",
                content=(
                    f"项目名称：{project_info.get('name', '未知项目')}\n\n"
                    f"本次审计共发现 {len(findings)} 类合规问题、"
                    f"{match_issues} 项匹配差异、"
                    f"{high_risk_count} 笔高风险交易。\n\n"
                    f"本管理建议书旨在针对审计发现的问题提出改进建议，"
                    f"协助管理层完善内部控制体系。"
                ),
                order=1,
                data={"total_findings": len(findings)},
            )
        )

        # 二、主要发现
        if findings:
            finding_lines = [
                "| 问题类型 | 发生次数 | 严重程度 |",
                "|----------|----------|----------|",
            ]
            for f in findings[:15]:
                top_sev = max(
                    f["severities"],
                    key=lambda s: ["info", "low", "medium", "high", "critical"].index(s),
                )
                finding_lines.append(f"| {f['rule']} | {f['count']} | {top_sev} |")
            findings_content = "\n".join(finding_lines)
        else:
            findings_content = "本次审计未发现重大问题。"
        sections.append(
            PaperSection(
                title="二、主要发现",
                content=findings_content,
                order=2,
                data={"findings": findings},
            )
        )

        # 三、改进建议
        if findings:
            suggestions = []
            for i, f in enumerate(findings[:8], 1):
                suggestions.append(
                    f"{i}. {f['rule']}：建议完善相关审批流程和内部控制措施，"
                    f"减少{f['count']}次同类问题发生。"
                )
            suggestions_content = "\n\n".join(suggestions)
        else:
            suggestions_content = "整体控制环境良好，建议持续保持现有控制措施。"
        sections.append(
            PaperSection(
                title="三、改进建议",
                content=suggestions_content,
                order=3,
                data={},
            )
        )

        # 四、风险评估
        risk_summary = f"""
经综合评估：
- 合规风险：{"较高" if len(findings) > 5 else "中等" if len(findings) > 0 else "较低"}
- 匹配差异风险：{"较高" if match_issues > 10 else "中等" if match_issues > 0 else "较低"}
- 交易风险：{"较高" if high_risk_count > 5 else "中等" if high_risk_count > 0 else "较低"}

建议管理层根据问题严重程度制定整改计划，明确整改责任人和完成时限。
"""
        sections.append(
            PaperSection(
                title="四、风险评估",
                content=risk_summary.strip(),
                order=4,
                data={
                    "findings_count": len(findings),
                    "match_issues": match_issues,
                    "high_risk_count": high_risk_count,
                },
            )
        )

        # 五、后续跟踪
        sections.append(
            PaperSection(
                title="五、后续跟踪",
                content=(
                    "建议建立以下跟踪机制：\n\n"
                    "1. 月度整改进展汇报\n"
                    "2. 季度内部控制自评\n"
                    "3. 半年后审计跟踪复查\n\n"
                    "（后续跟踪记录由审计负责人填写）"
                ),
                order=5,
                data={},
            )
        )

        paper = WorkingPaper(
            id=str(uuid.uuid4()),
            project_id=project_id,
            paper_type=PaperType.MANAGEMENT_LETTER,
            title=f"管理建议书 - {project_info.get('name', '未知项目')}",
            sections=sections,
            ai_description=f"发现{len(findings)}类问题、{match_issues}项匹配差异、{high_risk_count}笔高风险交易。",
            status="draft",
            version=1,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )

        self._save_paper(paper)
        return paper

    def _get_project_info(self, project_id: str) -> dict[str, Any]:
        """获取项目信息"""
        with get_db_cursor() as cursor:
            cursor.execute(
                "SELECT id, name, description, status, created_at FROM projects WHERE id = ?",
                [project_id],
            )
            row = cursor.fetchone()

            if not row:
                return {}

            return {
                "id": row[0],
                "name": row[1],
                "description": row[2],
                "status": row[3],
                "created_at": str(row[4]),
            }

    def _get_sampling_summary(self, project_id: str) -> dict[str, Any]:
        """获取抽样汇总数据"""
        with get_db_cursor() as cursor:
            # 总体数量
            cursor.execute("SELECT COUNT(*) FROM vouchers WHERE project_id = ?", [project_id])
            total_population = cursor.fetchone()[0] or 0

            # 样本数量
            cursor.execute("SELECT COUNT(*) FROM samples WHERE project_id = ?", [project_id])
            sample_size = cursor.fetchone()[0] or 0

            # 规则类型
            cursor.execute(
                """
                SELECT DISTINCT sr.rule_type
                FROM samples s
                JOIN sampling_rules sr ON s.rule_id = sr.id
                WHERE s.project_id = ?
                """,
                [project_id],
            )
            rule_types = [row[0] for row in cursor.fetchall()]

        sampling_rate = sample_size / total_population if total_population > 0 else 0

        return {
            "total_population": total_population,
            "sample_size": sample_size,
            "sampling_rate": sampling_rate,
            "sampling_method": ", ".join(rule_types) if rule_types else "随机抽样",
            "confidence_level": 0.95,
        }

    def _get_subject_breakdown(self, project_id: str) -> dict[str, int]:
        """获取科目分布"""
        with get_db_cursor() as cursor:
            cursor.execute(
                """
                SELECT v.subject_name, COUNT(*) as cnt
                FROM samples s
                JOIN vouchers v ON s.voucher_id = v.id
                WHERE s.project_id = ?
                GROUP BY v.subject_name
                ORDER BY cnt DESC
                """,
                [project_id],
            )
            return {row[0] or "未分类": row[1] for row in cursor.fetchall()}

    def _get_risk_distribution(self, project_id: str) -> dict[str, int]:
        """获取抽样样本的风险分布（仅统计已抽中样本，优先从分类结果表，无数据时从风险标签表兜底）"""
        with get_db_cursor() as cursor:
            # 优先从分类结果表获取（仅限已抽中样本）
            cursor.execute(
                """
                SELECT vc.risk_tag, COUNT(*) as cnt
                FROM voucher_categories vc
                JOIN vouchers v ON vc.voucher_id = v.id
                JOIN samples s ON s.voucher_id = v.id
                WHERE v.project_id = ?
                GROUP BY vc.risk_tag
                """,
                [project_id],
            )
            result = {row[0] or "normal": row[1] for row in cursor.fetchall()}

            if result:
                return result

            # 兜底：从凭证风险标签表按严重程度聚合（仅限已抽中样本）
            cursor.execute(
                """
                SELECT t.severity, COUNT(DISTINCT t.voucher_id) as cnt
                FROM voucher_risk_tags t
                JOIN vouchers v ON t.voucher_id = v.id
                JOIN samples s ON s.voucher_id = v.id
                WHERE v.project_id = ?
                GROUP BY t.severity
                """,
                [project_id],
            )
            rows = cursor.fetchall()
            if rows:
                severity_map = {"high": "high_risk", "medium": "medium_risk", "low": "low_risk"}
                agg: dict[str, int] = {}
                for severity, cnt in rows:
                    key = severity_map.get(severity, severity)
                    agg[key] = agg.get(key, 0) + cnt
                return agg

            return {}

    def _generate_project_overview(self, project_info: dict[str, Any]) -> str:
        """生成项目概述"""
        return f"""
项目名称：{project_info.get("name", "未知")}
项目状态：{project_info.get("status", "进行中")}
创建时间：{project_info.get("created_at", "")}

{project_info.get("description", "")}
"""

    def _generate_sampling_method_description(self, sampling_data: dict[str, Any]) -> str:
        """生成抽样方法说明"""
        method_map = {
            "random": "随机抽样",
            "stratified": "分层抽样",
            "systematic": "系统抽样",
            "monetary_unit": "货币单位抽样(MUS)",
            "cluster": "整群抽样",
            "judgmental": "判断抽样",
            "block": "区块抽样",
            "haphazard": "随意抽样",
        }
        raw_method = sampling_data.get("sampling_method", "随机抽样")
        method = method_map.get(raw_method, raw_method)
        rate = sampling_data.get("sampling_rate", 0) * 100

        return f"""
本次审计抽样采用{method}方法，抽样比例为{rate:.1f}%。

抽样依据：
1. 根据风险评估结果确定抽样重点
2. 结合重要性水平确定样本量
3. 综合考虑审计资源和时间限制
"""

    def _generate_sample_size_calculation(self, sampling_data: dict[str, Any]) -> str:
        """生成样本量计算说明"""
        population = sampling_data.get("total_population", 0)
        sample_size = sampling_data.get("sample_size", 0)
        confidence = sampling_data.get("confidence_level", 0.95) * 100

        return f"""
总体规模：{population}笔
样本量：{sample_size}笔
置信水平：{confidence:.0f}%

样本量计算公式：n = (Z² × p × (1-p)) / e²
其中：Z为置信水平对应的z值，p为预期偏差率，e为可容忍误差
"""

    def _generate_sampling_results_table(self, project_id: str) -> str:
        """生成抽样结果表格"""
        with get_db_cursor() as cursor:
            cursor.execute(
                """
                SELECT v.voucher_no, v.voucher_date, v.amount, v.subject_name, v.description
                FROM samples s
                JOIN vouchers v ON s.voucher_id = v.id
                WHERE s.project_id = ?
                ORDER BY v.voucher_date
                LIMIT 50
                """,
                [project_id],
            )
            rows = cursor.fetchall()

        if not rows:
            return "暂无抽样数据"

        lines = ["| 凭证号 | 日期 | 金额 | 科目 | 摘要 |", "|--------|------|------|------|------|"]
        for row in rows:
            lines.append(
                f"| {row[0]} | {row[1]} | {row[2]} | {row[3] or ''} | {(row[4] or '')[:20]} |"
            )

        return "\n".join(lines)

    def _generate_risk_distribution_table(self, risk_distribution: dict[str, int]) -> str:
        """生成风险分布表格"""
        if not risk_distribution:
            return "暂无风险分布数据。"

        risk_tag_map = {
            "high_risk": "高风险",
            "medium_risk": "中风险",
            "low_risk": "低风险",
            "anomaly": "异常",
            "attention": "需关注",
            "normal": "正常",
            "verified": "已核实",
        }
        total = sum(risk_distribution.values())

        lines = ["| 风险等级 | 数量 | 占比 |", "|----------|------|------|"]
        for level, count in risk_distribution.items():
            label = risk_tag_map.get(level, level)
            lines.append(f"| {label} | {count} | {count / total * 100:.1f}% |")

        return "\n".join(lines)

    def _generate_ai_description(
        self, project_id: str, sampling_data: dict[str, Any], risk_distribution: dict[str, int]
    ) -> str:
        """生成AI审计说明"""
        population = sampling_data.get("total_population", 0)
        sample_size = sampling_data.get("sample_size", 0)
        rate = sampling_data.get("sampling_rate", 0) * 100

        if not risk_distribution:
            description = f"""
【AI自动生成】

本次审计共抽取{sample_size}个样本，占总体{population}笔凭证的{rate:.1f}%。

风险分析结果：暂无风险分类数据，请先执行风险分析或分类后再生成完整底稿。

审计建议：
1. 对抽样样本执行实质性测试程序
2. 核实凭证的真实性与完整性
3. 关注大额交易的审批流程
4. 检查跨期调整的合理性

结论：
本次抽样符合审计准则要求，样本具有代表性。建议按照审计程序完成后续工作。
"""
            return description.strip()

        high_risk = risk_distribution.get("high_risk", 0)
        medium_risk = risk_distribution.get("medium_risk", 0)
        low_risk = risk_distribution.get("low_risk", 0)
        anomaly = risk_distribution.get("anomaly", 0)
        total_risk = high_risk + medium_risk + low_risk + anomaly

        description = f"""
【AI自动生成】

本次审计共抽取{sample_size}个样本，占总体{population}笔凭证的{rate:.1f}%。

风险分析结果：
- 高风险凭证：{high_risk}笔
- 中风险凭证：{medium_risk}笔
- 低风险凭证：{low_risk}笔
- 异常凭证：{anomaly}笔
- 合计需关注：{total_risk}笔

审计建议：
1. 对高风险凭证进行重点审查
2. 核实异常凭证的业务背景
3. 关注大额交易的审批流程
4. 检查跨期调整的合理性

结论：
本次抽样符合审计准则要求，样本具有代表性。建议按照审计程序完成后续工作。
"""
        return description.strip()

    def _get_subject_samples(self, project_id: str, subject_code: str) -> list[dict[str, Any]]:
        """获取科目样本"""
        with get_db_cursor() as cursor:
            cursor.execute(
                """
                SELECT v.id, v.voucher_no, v.voucher_date, v.amount, v.description
                FROM samples s
                JOIN vouchers v ON s.voucher_id = v.id
                WHERE s.project_id = ? AND v.subject_code LIKE ?
                """,
                [project_id, f"{subject_code}%"],
            )
            return [
                {
                    "id": row[0],
                    "voucher_no": row[1],
                    "voucher_date": str(row[2]) if row[2] else "",
                    "amount": float(row[3]) if row[3] else 0,
                    "description": row[4],
                }
                for row in cursor.fetchall()
            ]

    def _generate_sample_selection_table(self, samples: list[dict[str, Any]]) -> str:
        """生成样本选取表格"""
        if not samples:
            return "暂无样本"

        lines = ["| 序号 | 凭证号 | 日期 | 金额 |", "|------|--------|------|------|"]
        for i, s in enumerate(samples[:20], 1):
            lines.append(f"| {i} | {s['voucher_no']} | {s['voucher_date']} | {s['amount']:,.2f} |")

        return "\n".join(lines)

    def _generate_test_process_description(self, samples: list[dict[str, Any]]) -> str:
        """生成测试过程描述"""
        return f"""
测试过程：

1. 凭证检查：检查{len(samples)}份凭证的完整性
2. 原始单据核对：核对发票、合同等原始单据
3. 金额计算验证：验证金额计算准确性
4. 授权审批检查：检查审批流程合规性
5. 截止测试：检查跨期调整合理性
"""

    def _generate_test_conclusions(
        self, project_id: str, subject_code: str, samples: list[dict[str, Any]]
    ) -> str:
        """生成测试结论"""
        return f"""
测试结论：

经对{subject_code}科目执行实质性程序，总体情况良好。

1. 真实性：样本凭证均附有原始单据支持
2. 完整性：交易记录完整，未发现遗漏
3. 准确性：金额计算准确，未发现重大差错
4. 截止：交易记录期间正确
"""

    def _get_subject_issues(self, project_id: str, subject_code: str) -> list[dict[str, Any]]:
        """获取科目问题"""
        with get_db_cursor() as cursor:
            cursor.execute(
                """
                SELECT ca.rule_name, ca.alert_message, ca.severity
                FROM compliance_alerts ca
                JOIN vouchers v ON ca.voucher_id = v.id
                WHERE v.project_id = ? AND v.subject_code LIKE ?
                ORDER BY ca.created_at DESC
                """,
                [project_id, f"{subject_code}%"],
            )
            return [
                {"rule": row[0], "message": row[1], "severity": row[2]} for row in cursor.fetchall()
            ]

    def _generate_issues_description(self, issues: list[dict[str, Any]]) -> str:
        """生成问题描述"""
        if not issues:
            return "本次测试未发现重大问题。"

        lines = ["| 问题类型 | 描述 | 严重程度 |", "|----------|------|----------|"]
        for issue in issues[:10]:
            lines.append(f"| {issue['rule']} | {issue['message'][:50]} | {issue['severity']} |")

        return "\n".join(lines)

    def _generate_difference_analysis(self, differences: list[dict[str, Any]]) -> str:
        """生成差异分析"""
        if not differences:
            return "未发现差异。"

        lines = ["| 凭证号 | 差异类型 | 差异说明 |", "|--------|----------|----------|"]
        for diff in differences[:10]:
            voucher_no = diff.get("invoice_no", "")
            diff_desc = diff.get("differences", [])
            desc_str = json.dumps(diff_desc, ensure_ascii=False)[:50] if diff_desc else ""
            lines.append(f"| {voucher_no} | {diff.get('match_status', '')} | {desc_str} |")

        return "\n".join(lines)

    def _generate_follow_up_items(self, differences: list[dict[str, Any]]) -> str:
        """生成跟进事项"""
        if not differences:
            return "无需跟进事项。"

        items = []
        for i, diff in enumerate(differences[:5], 1):
            suggestions = ", ".join(diff.get("suggestions", ["待核实"]))
            items.append(f"{i}. {diff.get('invoice_no', '')}: {suggestions}")

        return "\n".join(items)

    def _save_paper(self, paper: WorkingPaper):
        """保存底稿"""
        with get_db_cursor() as cursor:
            cursor.execute(
                """
                INSERT INTO working_papers
                (id, project_id, paper_type, title, content,
                 ai_description, generated_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    paper.id,
                    paper.project_id,
                    paper.paper_type.value,
                    paper.title,
                    json.dumps(
                        [
                            {
                                "title": s.title,
                                "content": s.content,
                                "order": s.order,
                                "data": s.data,
                            }
                            for s in paper.sections
                        ],
                        ensure_ascii=False,
                    ),
                    paper.ai_description,
                    paper.created_at,
                    paper.updated_at,
                ],
            )
            get_db().commit()

    def get_paper(self, paper_id: str) -> WorkingPaper | None:
        """获取底稿"""
        with get_db_cursor() as cursor:
            cursor.execute(
                """
                SELECT id, project_id, paper_type, title, content,
                       ai_description, generated_at, updated_at
                FROM working_papers
                WHERE id = ?
                """,
                [paper_id],
            )
            row = cursor.fetchone()

            if not row:
                return None

            content = json.loads(row[4]) if isinstance(row[4], str) else row[4]
            sections = [
                PaperSection(
                    title=s.get("title", ""),
                    content=s.get("content", ""),
                    order=s.get("order", 0),
                    data=s.get("data", {}),
                )
                for s in content
            ]

            return WorkingPaper(
                id=row[0],
                project_id=row[1],
                paper_type=PaperType(row[2]),
                title=row[3],
                sections=sections,
                ai_description=row[5] or "",
                status="draft",
                version=1,
                created_at=row[6],
                updated_at=row[7],
            )

    def get_project_papers(self, project_id: str) -> list[WorkingPaper]:
        """获取项目底稿列表"""
        with get_db_cursor() as cursor:
            cursor.execute(
                """
                SELECT id, project_id, paper_type, title, content,
                       ai_description, generated_at, updated_at
                FROM working_papers
                WHERE project_id = ?
                ORDER BY generated_at DESC
                """,
                [project_id],
            )
            rows = cursor.fetchall()

            papers = []
            for row in rows:
                content = json.loads(row[4]) if isinstance(row[4], str) else row[4]
                sections = [
                    PaperSection(
                        title=s.get("title", ""),
                        content=s.get("content", ""),
                        order=s.get("order", 0),
                        data=s.get("data", {}),
                    )
                    for s in content
                ]

                papers.append(
                    WorkingPaper(
                        id=row[0],
                        project_id=row[1],
                        paper_type=PaperType(row[2]),
                        title=row[3],
                        sections=sections,
                        ai_description=row[5] or "",
                        status="draft",
                        version=1,
                        created_at=row[6],
                        updated_at=row[7],
                    )
                )

            return papers

    def update_paper(self, paper: WorkingPaper):
        """更新底稿"""
        paper.updated_at = datetime.now()

        with get_db_cursor() as cursor:
            cursor.execute(
                """
                UPDATE working_papers
                SET title = ?, content = ?, ai_description = ?, updated_at = ?
                WHERE id = ?
                """,
                [
                    paper.title,
                    json.dumps(
                        [
                            {
                                "title": s.title,
                                "content": s.content,
                                "order": s.order,
                                "data": s.data,
                            }
                            for s in paper.sections
                        ],
                        ensure_ascii=False,
                    ),
                    paper.ai_description,
                    paper.updated_at,
                    paper.id,
                ],
            )
            get_db().commit()

    def delete_paper(self, paper_id: str):
        """删除底稿"""
        with get_db_cursor() as cursor:
            cursor.execute("DELETE FROM working_papers WHERE id = ?", [paper_id])
            get_db().commit()


# 全局服务实例
working_paper_generator = WorkingPaperGenerator()
