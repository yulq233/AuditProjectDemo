"""合规规则测试 — 附件AI识别类规则"""

import json

import pytest

from app.core.database import get_db
from app.services.compliance_service import ComplianceChecker


@pytest.fixture
def checker():
    return ComplianceChecker()


def _add_attachment(voucher_id: str, recognition: dict, att_id: str = None):
    """helper: 插入附件记录"""
    conn = get_db()
    conn.execute(
        "INSERT INTO voucher_attachments "
        "(id, voucher_id, file_name, file_path, recognition_result) "
        "VALUES (?, ?, ?, ?, ?)",
        [
            att_id or f"att-{voucher_id}",
            voucher_id,
            f"{voucher_id}.jpg",
            f"/tmp/{voucher_id}.jpg",
            json.dumps(recognition),
        ],
    )
    conn.commit()


class TestAttachmentAmountMismatch:
    """附件金额不符规则"""

    def test_trigger_alert(self, sample_project, sample_vouchers):
        """差异>5%且>1000 → HIGH预警"""
        checker = ComplianceChecker()
        _add_attachment(
            "v-001",
            {
                "amount": 3000.00,
                "counterparty": "供应商A",
                "voucher_date": "2025-01-15",
                "confidence": 0.95,
            },
        )

        alerts = checker._check_attachment_amount_mismatch(
            sample_project,
            checker._get_project_vouchers_with_attachments(sample_project),
        )

        assert len(alerts) == 1
        assert alerts[0].rule_code == "ATTACHMENT_AMOUNT_MISMATCH"
        assert alerts[0].severity.value == "high"
        assert "Vv-001" in alerts[0].alert_message  # 凭证号包含在消息中
        assert "40.0%" in alerts[0].alert_message  # 差异比例

    def test_no_attachment_skipped(self, sample_project, sample_vouchers):
        """无附件不检查 → 无预警"""
        checker = ComplianceChecker()
        alerts = checker._check_attachment_amount_mismatch(
            sample_project,
            checker._get_project_vouchers_with_attachments(sample_project),
        )
        assert len(alerts) == 0

    def test_amount_match_skipped(self, sample_project, sample_vouchers):
        """附件金额与凭证一致 → 无预警"""
        checker = ComplianceChecker()
        _add_attachment(
            "v-001",
            {
                "amount": 5000.00,
                "counterparty": "供应商A",
                "voucher_date": "2025-01-15",
                "confidence": 0.95,
            },
        )

        alerts = checker._check_attachment_amount_mismatch(
            sample_project,
            checker._get_project_vouchers_with_attachments(sample_project),
        )
        assert len(alerts) == 0


class TestAttachmentCounterpartyMismatch:
    """附件交易对手不符规则"""

    def test_mismatch_detected(self, sample_project, sample_vouchers):
        """对手方不一致 → MEDIUM预警"""
        checker = ComplianceChecker()
        _add_attachment(
            "v-001",
            {
                "amount": 5000.00,
                "counterparty": "完全无关公司",
                "voucher_date": "2025-01-15",
                "confidence": 0.95,
            },
        )

        alerts = checker._check_attachment_counterparty_mismatch(
            sample_project,
            checker._get_project_vouchers_with_attachments(sample_project),
        )
        assert len(alerts) == 1
        assert alerts[0].rule_code == "ATTACHMENT_COUNTERPARTY_MISMATCH"
        assert "完全无关公司" in alerts[0].alert_message

    def test_partial_match_ok(self, sample_project, sample_vouchers):
        """名称部分包含 → 不预警"""
        checker = ComplianceChecker()
        _add_attachment(
            "v-001",
            {
                "amount": 5000.00,
                "counterparty": "供应商A有限公司",
                "voucher_date": "2025-01-15",
                "confidence": 0.95,
            },
        )

        alerts = checker._check_attachment_counterparty_mismatch(
            sample_project,
            checker._get_project_vouchers_with_attachments(sample_project),
        )
        assert len(alerts) == 0

    def test_no_recognition_skipped(self, sample_project, sample_vouchers):
        """无识别结果 → 跳过"""
        checker = ComplianceChecker()
        alerts = checker._check_attachment_counterparty_mismatch(
            sample_project,
            checker._get_project_vouchers_with_attachments(sample_project),
        )
        assert len(alerts) == 0


class TestAttachmentMissingLarge:
    """大额凭证缺少附件规则"""

    def test_large_no_attachment(self, sample_project, sample_vouchers):
        """金额>50000 无附件 → HIGH预警"""
        checker = ComplianceChecker()
        alerts = checker._check_attachment_missing_large(
            sample_project,
            checker._get_project_vouchers_with_attachments(sample_project),
        )
        # v-002: 80000, v-003: 150000 → 2条
        assert len(alerts) == 2
        for a in alerts:
            assert a.rule_code == "ATTACHMENT_MISSING_LARGE"
            assert a.severity.value == "high"

    def test_small_no_attachment_ok(self, sample_project, sample_vouchers):
        """金额<50000 无附件 → 不预警"""
        checker = ComplianceChecker()
        alerts = checker._check_attachment_missing_large(
            sample_project,
            checker._get_project_vouchers_with_attachments(sample_project),
        )
        small = [a for a in alerts if "v-001" in a.voucher_no]
        assert len(small) == 0

    def test_large_with_attachment_ok(self, sample_project, sample_vouchers):
        """大额有附件且识别成功 → 不预警"""
        checker = ComplianceChecker()
        _add_attachment(
            "v-003",
            {
                "amount": 150000.00,
                "counterparty": "供应商C",
                "voucher_date": "2025-02-10",
                "confidence": 0.95,
            },
        )

        alerts = checker._check_attachment_missing_large(
            sample_project,
            checker._get_project_vouchers_with_attachments(sample_project),
        )
        v3 = [a for a in alerts if "v-003" in a.voucher_no]
        assert len(v3) == 0


class TestAttachmentRecognitionFailed:
    """附件识别异常规则"""

    def test_low_confidence(self, sample_project, sample_vouchers):
        """置信度<0.6 → LOW预警"""
        checker = ComplianceChecker()
        _add_attachment(
            "v-001",
            {
                "amount": 5000.00,
                "counterparty": "供应商A",
                "voucher_date": "2025-01-15",
                "confidence": 0.45,
            },
        )

        alerts = checker._check_attachment_recognition_failed(
            sample_project,
            checker._get_project_vouchers_with_attachments(sample_project),
        )
        assert len(alerts) == 1
        assert alerts[0].rule_code == "ATTACHMENT_RECOGNITION_FAILED"
        assert "0.45" in alerts[0].alert_message

    def test_missing_fields(self, sample_project, sample_vouchers):
        """关键字段缺失 → LOW预警"""
        checker = ComplianceChecker()
        _add_attachment("v-001", {"amount": 5000.00, "confidence": 0.85})

        alerts = checker._check_attachment_recognition_failed(
            sample_project,
            checker._get_project_vouchers_with_attachments(sample_project),
        )
        assert len(alerts) == 1
        assert "缺少关键字段" in alerts[0].alert_message

    def test_high_confidence_complete(self, sample_project, sample_vouchers):
        """高置信度+字段完整 → 不预警"""
        checker = ComplianceChecker()
        _add_attachment(
            "v-001",
            {
                "amount": 5000.00,
                "counterparty": "供应商A",
                "voucher_date": "2025-01-15",
                "confidence": 0.92,
            },
        )

        alerts = checker._check_attachment_recognition_failed(
            sample_project,
            checker._get_project_vouchers_with_attachments(sample_project),
        )
        assert len(alerts) == 0


class TestCheckProjectIntegration:
    """check_project 完整流程测试"""

    def test_run_all_rules(self, sample_project, sample_vouchers):
        """运行全部规则，不报错、返回结构正确"""
        checker = ComplianceChecker()
        result = checker.check_project(sample_project)

        assert result.project_id == sample_project
        assert result.total_checked == 3
        assert isinstance(result.alerts, list)
        assert isinstance(result.summary, dict)
        assert "total" in result.summary
        assert result.checked_at is not None

    def test_run_specific_rules(self, sample_project, sample_vouchers):
        """指定规则代码"""
        checker = ComplianceChecker()
        result = checker.check_project(sample_project, rule_codes=["ATTACHMENT_MISSING_LARGE"])

        assert len(result.alerts) == 2
        for a in result.alerts:
            assert a.rule_code == "ATTACHMENT_MISSING_LARGE"

    def test_alerts_saved_to_db(self, sample_project, sample_vouchers):
        """预警持久化到DB"""
        checker = ComplianceChecker()
        result = checker.check_project(sample_project, rule_codes=["ATTACHMENT_MISSING_LARGE"])

        conn = get_db()
        saved = conn.execute(
            "SELECT COUNT(*) FROM compliance_alerts WHERE project_id = ?",
            [sample_project],
        ).fetchone()[0]
        assert saved == len(result.alerts)
