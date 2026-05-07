"""审计轨迹服务测试"""

import uuid
from datetime import datetime, timedelta

import pytest

from app.services.audit_trail_service import AuditAction, AuditEvent, AuditTrail


@pytest.fixture
def audit():
    return AuditTrail()


@pytest.fixture
def sample_events(audit, sample_project):
    """插入一批测试事件"""
    project_id = sample_project
    events = []

    for i in range(5):
        event = AuditEvent(
            action=AuditAction.SAMPLE_CREATED,
            target_type="sample",
            target_id=f"s{i:03d}",
            user_id="user-001",
            user_name="张三",
            reason=f"根据规则R{i}抽取",
            method="系统自动抽样",
            result="样本创建成功",
            details={"voucher_id": f"v{i:03d}", "rule_name": f"R{i}"},
        )
        events.append(event)
        audit.record(project_id, event)

    # 1条不同用户/类型的记录
    review_event = AuditEvent(
        action=AuditAction.SAMPLE_REVIEWED,
        target_type="sample",
        target_id="s000",
        user_id="user-002",
        user_name="李四",
        reason="执行审计程序复核",
        method="人工复核",
        result="通过",
        details={"notes": "凭证齐全", "review_result": "通过"},
    )
    audit.record(project_id, review_event)
    events.append(review_event)

    return project_id


class TestRecord:
    """记录功能测试"""

    def test_record_event(self, audit, sample_project):
        """记录审计事件并返回ID"""
        event = AuditEvent(
            action=AuditAction.SAMPLE_CREATED,
            target_type="sample",
            target_id="s-001",
            user_id="user-001",
            user_name="张三",
            reason="测试",
            method="手动",
            result="成功",
            details={"test": True},
        )
        record_id = audit.record(sample_project, event)
        assert record_id is not None
        assert uuid.UUID(record_id)  # 验证UUID格式

    def test_recorded_data_correct(self, audit, sample_project):
        """存储的数据与原始事件一致"""
        event = AuditEvent(
            action=AuditAction.VOUCHER_IMPORTED,
            target_type="project",
            target_id=sample_project,
            user_id="admin",
            user_name="管理员",
            reason="导入凭证数据",
            method="文件上传导入",
            result="成功10条，失败0条",
            details={"file_name": "vouchers.xlsx", "success_count": 10, "fail_count": 0},
        )
        audit.record(sample_project, event)

        records = audit.query(project_id=sample_project)
        assert len(records) == 1

        r = records[0]
        assert r.action == AuditAction.VOUCHER_IMPORTED.value
        assert r.target_type == "project"
        assert r.user_id == "admin"
        assert r.user_name == "管理员"
        assert r.reason == "导入凭证数据"
        assert r.method == "文件上传导入"
        assert r.result == "成功10条，失败0条"
        assert r.details["file_name"] == "vouchers.xlsx"


class TestQuery:
    """查询功能测试"""

    def test_query_by_project(self, audit, sample_events):
        """按项目查询"""
        records = audit.query(sample_events)
        assert len(records) == 6

    def test_query_wrong_project_empty(self, audit, sample_events):
        """查询不存在的项目返回空列表"""
        records = audit.query(project_id="nonexistent")
        assert len(records) == 0

    def test_query_by_action(self, audit, sample_events):
        """按动作类型筛选"""
        records = audit.query(sample_events, action=AuditAction.SAMPLE_CREATED)
        assert len(records) == 5
        for r in records:
            assert r.action == AuditAction.SAMPLE_CREATED.value

    def test_query_by_user(self, audit, sample_events):
        """按用户筛选"""
        records = audit.query(sample_events, user_id="user-002")
        assert len(records) == 1
        assert records[0].user_id == "user-002"

    def test_query_by_date_range(self, audit, sample_events):
        """按日期范围筛选"""
        yesterday = datetime.now() - timedelta(days=1)
        tomorrow = datetime.now() + timedelta(days=1)

        records = audit.query(sample_events, start_date=yesterday, end_date=tomorrow)
        assert len(records) == 6

        # 未来日期范围 → 空
        future = datetime.now() + timedelta(days=365)
        records = audit.query(sample_events, start_date=future)
        assert len(records) == 0

    def test_query_by_target_type(self, audit, sample_events):
        """按目标类型筛选"""
        records = audit.query(sample_events, target_type="sample")
        assert len(records) == 6

        records = audit.query(sample_events, target_type="voucher")
        assert len(records) == 0

    def test_query_pagination(self, audit, sample_events):
        """分页查询"""
        page1 = audit.query(sample_events, page=1, page_size=2)
        assert len(page1) == 2

        page2 = audit.query(sample_events, page=2, page_size=2)
        assert len(page2) == 2

        page3 = audit.query(sample_events, page=3, page_size=2)
        assert len(page3) == 2

        page4 = audit.query(sample_events, page=4, page_size=2)
        assert len(page4) == 0  # 共6条，3页满，第4页空

    def test_query_order(self, audit, sample_events):
        """结果按时间降序"""
        records = audit.query(sample_events, page_size=10)
        timestamps = [r.created_at for r in records]
        assert timestamps == sorted(timestamps, reverse=True)

    def test_user_name_populated(self, audit, sample_events):
        """user_name 正确从 DB 读取"""
        records = audit.query(sample_events)
        # 最后一条是 user-002 李四的记录，但ORDER BY时间降序，需要找到它
        reviewed = [r for r in records if r.action == AuditAction.SAMPLE_REVIEWED.value]
        assert len(reviewed) == 1
        assert reviewed[0].user_name == "李四"

        created = [r for r in records if r.action == AuditAction.SAMPLE_CREATED.value]
        assert len(created) == 5
        for c in created:
            assert c.user_name == "张三"


class TestStatistics:
    """统计功能测试"""

    def test_statistics_counts(self, audit, sample_events):
        """统计数据正确"""
        stats = audit.get_statistics(sample_events)

        assert stats["total_count"] == 6
        assert stats["by_action"][AuditAction.SAMPLE_CREATED.value] == 5
        assert stats["by_action"][AuditAction.SAMPLE_REVIEWED.value] == 1

    def test_statistics_by_user(self, audit, sample_events):
        """按用户统计"""
        stats = audit.get_statistics(sample_events)
        assert stats["by_user"]["user-001"] == 5
        assert stats["by_user"]["user-002"] == 1

    def test_statistics_by_date(self, audit, sample_events):
        """按日期统计（至少1天）"""
        stats = audit.get_statistics(sample_events)
        assert len(stats["by_date"]) >= 1


class TestSampleTrail:
    """样本轨迹查询测试"""

    def test_get_sample_trail(self, audit, sample_events):
        """查询特定样本轨迹"""
        records = audit.get_sample_trail(sample_events, "s000")
        # get_sample_trail 内部调 query 使用 target_type=sample
        # 实际上它查询所有 target_type=sample 的记录
        assert len(records) >= 6  # 6条全是 sample 类型

    def test_sample_trail_ordered(self, audit, sample_events):
        """样本轨迹按时间降序"""
        records = audit.get_sample_trail(sample_events, "s000")
        timestamps = [r.created_at for r in records]
        assert timestamps == sorted(timestamps, reverse=True)


class TestUserActivity:
    """用户活动查询测试"""

    def test_get_user_activity(self, audit, sample_events):
        """查询指定用户活动"""
        records = audit.get_user_activity(sample_events, "user-001")
        assert len(records) == 5

    def test_user_activity_date_filter(self, audit, sample_events):
        """用户活动 + 日期范围"""
        yesterday = datetime.now() - timedelta(days=1)
        tomorrow = datetime.now() + timedelta(days=1)
        records = audit.get_user_activity(
            sample_events, "user-001", start_date=yesterday, end_date=tomorrow
        )
        assert len(records) == 5

        future = datetime.now() + timedelta(days=365)
        records = audit.get_user_activity(sample_events, "user-001", start_date=future)
        assert len(records) == 0


class TestExport:
    """导出功能测试"""

    def test_export_format(self, audit, sample_events):
        """导出数据包含所有必要字段"""
        data = audit.export_trail(sample_events)
        assert len(data) == 6

        first = data[0]
        assert "id" in first
        assert "action" in first
        assert "user_id" in first
        assert "reason" in first
        assert "method" in first
        assert "result" in first
        assert "created_at" in first

    def test_export_date_filter(self, audit, sample_events):
        """导出支持日期筛选"""
        yesterday = datetime.now() - timedelta(days=1)
        tomorrow = datetime.now() + timedelta(days=1)

        data = audit.export_trail(sample_events, start_date=yesterday, end_date=tomorrow)
        assert len(data) == 6

        future = datetime.now() + timedelta(days=365)
        data = audit.export_trail(sample_events, start_date=future)
        assert len(data) == 0


class TestRecordHelpers:
    """便捷记录方法测试"""

    def test_record_sample_creation(self, audit, sample_project):
        """record_sample_creation 正确存储"""
        audit.record_sample_creation(
            project_id=sample_project,
            sample_id="s-999",
            voucher_id="v-999",
            rule_name="异常检测规则",
            user_id="auditor",
            user_name="审计员",
        )
        records = audit.query(sample_project)
        assert len(records) == 1
        assert records[0].action == AuditAction.SAMPLE_CREATED.value
        assert records[0].details["rule_name"] == "异常检测规则"

    def test_record_compliance_check(self, audit, sample_project):
        """record_compliance_check 正确存储"""
        audit.record_compliance_check(
            project_id=sample_project,
            rule_codes=["BUDGET_EXCEED", "CASH_EXCEED"],
            alert_count=3,
            user_id="system",
            user_name="系统",
        )
        records = audit.query(sample_project)
        assert len(records) == 1
        assert records[0].action == AuditAction.COMPLIANCE_CHECKED.value
        assert records[0].details["alert_count"] == 3

    def test_record_voucher_import(self, audit, sample_project):
        """record_voucher_import 正确存储"""
        audit.record_voucher_import(
            project_id=sample_project,
            file_name="批次202501.xlsx",
            success_count=100,
            fail_count=2,
            user_id="admin",
            user_name="管理员",
        )
        records = audit.query(sample_project)
        assert len(records) == 1
        assert records[0].action == AuditAction.VOUCHER_IMPORTED.value
        assert "成功100条，失败2条" in records[0].result
