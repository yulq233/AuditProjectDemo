"""
共享枚举定义
"""

from enum import StrEnum


class RiskLevel(StrEnum):
    """风险等级"""

    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class TaskStatus(StrEnum):
    """任务状态"""

    PENDING = "pending"
    ASSIGNED = "assigned"
    IN_PROGRESS = "in_progress"
    REVIEW = "review"
    COMPLETED = "completed"
    BLOCKED = "blocked"
    OVERDUE = "overdue"


class SamplingMethod(StrEnum):
    """抽样方法"""

    RANDOM = "random"
    STRATIFIED = "stratified"
    SYSTEMATIC = "systematic"
    JUDGMENT = "judgment"
    MONETARY_UNIT = "monetary_unit"


class MatchStatus(StrEnum):
    """匹配状态"""

    FULLY_MATCHED = "fully_matched"
    PARTIALLY_MATCHED = "partially_matched"
    NOT_MATCHED = "not_matched"
    EXCEPTION = "exception"


class ComplianceSeverity(StrEnum):
    """合规严重程度"""

    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"
    INFO = "info"
