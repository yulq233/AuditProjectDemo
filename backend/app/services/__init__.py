"""
服务模块
"""

from app.core.service_registry import ServiceRegistry, registry
from app.services.ai_risk_service import (
    AIRiskAnalyzer,
    AIRiskAssessment,
    VoucherAIRisk,
    ai_risk_analyzer,
)
from app.services.ai_sampling_service import (
    IntelligentSampler,
    RiskAssessment,
    SamplingRecommendation,
    VoucherRiskAnalyzer,
    VoucherUnderstandingService,
    intelligent_sampler,
    risk_analyzer,
    voucher_understanding_service,
)
from app.services.ai_usage_service import (
    AIUsageQueryService,
    AIUsageTracker,
    ai_usage_query,
    ai_usage_tracker,
)
from app.services.audit_trail_service import AuditAction, AuditEvent, AuditTrail, audit_trail
from app.services.classification_service import (
    BusinessType,
    RiskTag,
    VoucherClassifier,
    VoucherIndexer,
    VoucherType,
    voucher_classifier,
    voucher_indexer,
)
from app.services.compliance_service import (
    ComplianceAlert,
    ComplianceChecker,
    ComplianceSeverity,
    compliance_checker,
)
from app.services.crawler_service import CrawlerService, crawler_service
from app.services.cross_validation_service import (
    CrossValidator,
    ValidationResult,
    ValidationSource,
    cross_validator,
)
from app.services.embedding_service import (
    EmbeddingService,
    SemanticSearchService,
    embedding_service,
    semantic_search_service,
)
from app.services.export_service import ExcelExporter, PDFExporter, excel_exporter, pdf_exporter
from app.services.llm_service import (
    ChatMessage,
    LLMAdapter,
    LLMConfig,
    LLMFactory,
    LLMResponse,
    LLMService,
    llm_service,
)
from app.services.ocr_service import OCRResult, OCRService, ocr_service
from app.services.risk_config_service import RiskConfigService, risk_config_service
from app.services.risk_profile_service import (
    RiskLevel,
    RiskProfile,
    RiskProfileGenerator,
    risk_profile_generator,
)
from app.services.rule_engine import RuleEngine, RuleFactory, rule_engine
from app.services.sampling_strategy_service import (
    SamplingMethod,
    SamplingStrategy,
    SamplingStrategyRecommender,
    sampling_strategy_recommender,
)
from app.services.storage_service import FileStorageService, storage_service
from app.services.task_service import (
    AuditTask,
    TaskManager,
    TaskPriority,
    TaskStatus,
    TeamMember,
    task_manager,
)
from app.services.three_way_matching_service import (
    MatchResult,
    MatchStatus,
    ThreeWayMatcher,
    three_way_matcher,
)
from app.services.voucher_risk_service import VoucherRiskService, voucher_risk_service
from app.services.working_paper_service import (
    PaperType,
    WorkingPaper,
    WorkingPaperGenerator,
    working_paper_generator,
)

# ==================== 服务注册（用于DI/测试Mock） ====================
_registry_entries = [
    ("storage_service", storage_service),
    ("rule_engine", rule_engine),
    ("ocr_service", ocr_service),
    ("voucher_classifier", voucher_classifier),
    ("voucher_indexer", voucher_indexer),
    ("excel_exporter", excel_exporter),
    ("pdf_exporter", pdf_exporter),
    ("llm_service", llm_service),
    ("risk_analyzer", risk_analyzer),
    ("intelligent_sampler", intelligent_sampler),
    ("voucher_understanding_service", voucher_understanding_service),
    ("embedding_service", embedding_service),
    ("semantic_search_service", semantic_search_service),
    ("risk_profile_generator", risk_profile_generator),
    ("ai_risk_analyzer", ai_risk_analyzer),
    ("sampling_strategy_recommender", sampling_strategy_recommender),
    ("three_way_matcher", three_way_matcher),
    ("compliance_checker", compliance_checker),
    ("cross_validator", cross_validator),
    ("task_manager", task_manager),
    ("working_paper_generator", working_paper_generator),
    ("audit_trail", audit_trail),
    ("voucher_risk_service", voucher_risk_service),
    ("ai_usage_tracker", ai_usage_tracker),
    ("ai_usage_query", ai_usage_query),
    ("crawler_service", crawler_service),
    ("risk_config_service", risk_config_service),
]
for _svc_name, _svc_instance in _registry_entries:
    registry.register(_svc_name, _svc_instance)

__all__ = [
    # 存储服务
    "FileStorageService",
    "storage_service",
    # 规则引擎
    "RuleEngine",
    "rule_engine",
    "RuleFactory",
    # OCR服务
    "OCRService",
    "ocr_service",
    "OCRResult",
    # 分类服务
    "VoucherClassifier",
    "VoucherIndexer",
    "voucher_classifier",
    "voucher_indexer",
    "VoucherType",
    "BusinessType",
    "RiskTag",
    # 导出服务
    "ExcelExporter",
    "PDFExporter",
    "excel_exporter",
    "pdf_exporter",
    # LLM服务
    "LLMService",
    "LLMConfig",
    "LLMAdapter",
    "LLMResponse",
    "ChatMessage",
    "LLMFactory",
    "llm_service",
    # AI抽样服务
    "VoucherRiskAnalyzer",
    "IntelligentSampler",
    "VoucherUnderstandingService",
    "risk_analyzer",
    "intelligent_sampler",
    "voucher_understanding_service",
    "RiskAssessment",
    "SamplingRecommendation",
    # Embedding服务
    "EmbeddingService",
    "SemanticSearchService",
    "embedding_service",
    "semantic_search_service",
    # 风险画像服务
    "RiskProfileGenerator",
    "RiskProfile",
    "RiskLevel",
    "risk_profile_generator",
    # AI风险分析服务
    "AIRiskAnalyzer",
    "AIRiskAssessment",
    "VoucherAIRisk",
    "ai_risk_analyzer",
    # 抽样策略服务
    "SamplingStrategyRecommender",
    "SamplingStrategy",
    "SamplingMethod",
    "sampling_strategy_recommender",
    # 三单匹配服务
    "ThreeWayMatcher",
    "MatchResult",
    "MatchStatus",
    "three_way_matcher",
    # 合规检查服务
    "ComplianceChecker",
    "ComplianceAlert",
    "ComplianceSeverity",
    "compliance_checker",
    # 交叉验证服务
    "CrossValidator",
    "ValidationResult",
    "ValidationSource",
    "cross_validator",
    # 任务管理服务
    "TaskManager",
    "AuditTask",
    "TaskStatus",
    "TaskPriority",
    "TeamMember",
    "task_manager",
    # 工作底稿服务
    "WorkingPaperGenerator",
    "WorkingPaper",
    "PaperType",
    "working_paper_generator",
    # 审计轨迹服务
    "AuditTrail",
    "AuditEvent",
    "AuditAction",
    "audit_trail",
    # 凭证风险服务
    "VoucherRiskService",
    "voucher_risk_service",
    # AI用量服务
    "AIUsageTracker",
    "AIUsageQueryService",
    "ai_usage_tracker",
    "ai_usage_query",
    # 爬虫服务
    "CrawlerService",
    "crawler_service",
    # 风险配置服务
    "RiskConfigService",
    "risk_config_service",
    # 服务注册中心
    "ServiceRegistry",
    "registry",
]
