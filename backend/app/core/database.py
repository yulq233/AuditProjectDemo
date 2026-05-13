"""
数据库连接与初始化
"""

import logging
from contextlib import contextmanager, suppress

import duckdb

from app.core.config import settings

logger = logging.getLogger(__name__)


# 全局数据库连接
_db_connection: duckdb.DuckDBPyConnection | None = None


def get_db() -> duckdb.DuckDBPyConnection:
    """获取数据库连接（含WAL自动恢复）"""
    global _db_connection
    if _db_connection is None:
        try:
            _db_connection = duckdb.connect(settings.DATABASE_PATH)
        except Exception as e:
            error_msg = str(e)
            if "WAL" in error_msg or "replay" in error_msg.lower():
                # WAL文件损坏，删除WAL后重试
                import os as _os

                wal_path = settings.DATABASE_PATH + ".wal"
                if _os.path.exists(wal_path):
                    _os.remove(wal_path)
                    logger.warning(f"WAL file corrupted, removed: {wal_path}")
                _db_connection = duckdb.connect(settings.DATABASE_PATH)
            else:
                raise
    return _db_connection


@contextmanager
def get_db_cursor():
    """获取数据库游标的上下文管理器（退出时自动 checkpoint 确保持久化）"""
    conn = get_db()
    cursor = conn.cursor()
    try:
        yield cursor
    finally:
        cursor.close()
        # 每次游标使用完后 checkpoint，确保 WAL 数据写入主文件
        # 防止 uvicorn --reload 热重载杀死进程导致数据丢失
        checkpoint_db()


def init_db():
    """初始化数据库表结构"""
    conn = get_db()
    cursor = conn.cursor()

    # 用户表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id VARCHAR PRIMARY KEY,
            username VARCHAR NOT NULL UNIQUE,
            email VARCHAR,
            full_name VARCHAR,
            hashed_password VARCHAR NOT NULL,
            is_active BOOLEAN DEFAULT TRUE,
            is_superuser BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_users_username ON users(username)
    """)

    # 项目表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS projects (
            id VARCHAR PRIMARY KEY,
            name VARCHAR NOT NULL,
            description TEXT,
            status VARCHAR DEFAULT 'active',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 凭证表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS vouchers (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            voucher_no VARCHAR NOT NULL,
            voucher_date DATE,
            amount DECIMAL(18, 2),
            subject_code VARCHAR,
            subject_name VARCHAR,
            description TEXT,
            counterparty VARCHAR,
            attachment_path VARCHAR,
            raw_data JSON,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 创建索引
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_vouchers_project_id ON vouchers(project_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_vouchers_voucher_date ON vouchers(voucher_date)
    """)

    # 凭证附件表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS voucher_attachments (
            id VARCHAR PRIMARY KEY,
            voucher_id VARCHAR,
            file_name VARCHAR NOT NULL,
            file_path VARCHAR NOT NULL,
            file_size INTEGER,
            file_type VARCHAR,
            uploaded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            recognition_result TEXT
        )
    """)

    # 添加recognition_result列（如果不存在）
    with suppress(BaseException):
        cursor.execute("ALTER TABLE voucher_attachments ADD COLUMN recognition_result TEXT")

    # 创建附件索引
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_attachments_voucher_id ON voucher_attachments(voucher_id)
    """)

    # 抽凭规则表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sampling_rules (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            name VARCHAR NOT NULL,
            rule_type VARCHAR NOT NULL,
            rule_config JSON NOT NULL,
            is_active BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 抽样记录表 - 记录每次抽样操作
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sampling_records (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            rule_id VARCHAR,
            rule_name VARCHAR NOT NULL,
            rule_type VARCHAR NOT NULL,
            sample_size INTEGER DEFAULT 0,
            high_risk_count INTEGER DEFAULT 0,
            medium_risk_count INTEGER DEFAULT 0,
            low_risk_count INTEGER DEFAULT 0,
            status VARCHAR DEFAULT 'completed',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 创建索引
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_sampling_records_project_id ON sampling_records(project_id)
    """)

    # 抽凭结果表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS samples (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            record_id VARCHAR,
            rule_id VARCHAR,
            voucher_id VARCHAR,
            risk_score DECIMAL(5, 2),
            reason TEXT,
            sampled_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 创建索引
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_samples_project_id ON samples(project_id)
    """)

    # 迁移：检查并添加record_id列（如果不存在）
    try:
        cursor.execute("SELECT record_id FROM samples LIMIT 1")
    except:
        cursor.execute("ALTER TABLE samples ADD COLUMN record_id VARCHAR")
        logger.info("Added record_id column to samples table")

    # 回填NULL record_id：为无记录归属的样本创建占位抽样记录
    cursor.execute("SELECT COUNT(*) FROM samples WHERE record_id IS NULL")
    null_count = cursor.fetchone()[0]
    if null_count > 0:
        import uuid as _uuid

        placeholder_id = str(_uuid.uuid4())
        cursor.execute(
            """INSERT INTO sampling_records
               (id, project_id, rule_name, rule_type, sample_size, status, created_at)
               SELECT ?, project_id, '历史数据迁移', 'migration',
                      COUNT(*), 'completed', CURRENT_TIMESTAMP
               FROM samples WHERE record_id IS NULL""",
            [placeholder_id],
        )
        cursor.execute("UPDATE samples SET record_id = ? WHERE record_id IS NULL", [placeholder_id])
        logger.warning(
            f"Backfilled {null_count} samples with NULL record_id "
            f"→ placeholder record {placeholder_id}"
        )
        get_db().commit()

    with suppress(Exception):
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_samples_record_id ON samples(record_id)")

    # 风险画像表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS risk_profiles (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            subject_code VARCHAR NOT NULL,
            subject_name VARCHAR,
            risk_level VARCHAR DEFAULT 'medium',
            risk_factors JSON,
            material_amount DECIMAL(18, 2),
            anomaly_score DECIMAL(5, 2),
            recommendation TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # OCR结果表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS voucher_ocr_results (
            id VARCHAR PRIMARY KEY,
            voucher_id VARCHAR,
            ocr_provider VARCHAR,
            voucher_no VARCHAR,
            voucher_date DATE,
            amount DECIMAL(18, 2),
            counterparty VARCHAR,
            description TEXT,
            signatures JSON,
            raw_text TEXT,
            confidence DECIMAL(5, 2),
            raw_result JSON,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 凭证分类表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS voucher_categories (
            id VARCHAR PRIMARY KEY,
            voucher_id VARCHAR,
            category_type VARCHAR,
            subject_category VARCHAR,
            business_category VARCHAR,
            risk_tag VARCHAR,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 三单匹配结果表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS matching_results (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            invoice_id VARCHAR,
            order_id VARCHAR,
            receipt_id VARCHAR,
            match_status VARCHAR,
            amount_difference DECIMAL(18, 2),
            date_difference INTEGER,
            differences JSON,
            suggestions JSON,
            matched_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 合规检查预警表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS compliance_alerts (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            voucher_id VARCHAR,
            voucher_no VARCHAR,
            rule_code VARCHAR,
            rule_name VARCHAR,
            rule_description TEXT,
            severity VARCHAR,
            alert_message TEXT,
            details JSON,
            is_resolved BOOLEAN DEFAULT FALSE,
            resolved_at TIMESTAMP,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 审计任务表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_tasks (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            sample_ids JSON,
            assignee_id VARCHAR,
            assignee_name VARCHAR,
            status VARCHAR DEFAULT 'pending',
            deadline TIMESTAMP,
            priority VARCHAR DEFAULT 'medium',
            progress INTEGER DEFAULT 0,
            created_at TIMESTAMP,
            started_at TIMESTAMP,
            completed_at TIMESTAMP
        )
    """)

    # 迁移：为 audit_tasks 添加 title 和 description 列（兼容已有数据库）
    with suppress(BaseException):
        cursor.execute("ALTER TABLE audit_tasks ADD COLUMN title VARCHAR DEFAULT ''")
    with suppress(BaseException):
        cursor.execute("ALTER TABLE audit_tasks ADD COLUMN description TEXT DEFAULT ''")

    # 工作底稿表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS working_papers (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            paper_type VARCHAR,
            title VARCHAR,
            content JSON,
            ai_description TEXT,
            generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 审计轨迹表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS audit_trail (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            user_id VARCHAR,
            user_name VARCHAR DEFAULT '',
            action VARCHAR,
            target_type VARCHAR,
            target_id VARCHAR,
            details JSON,
            reason TEXT,
            method TEXT,
            result TEXT,
            ip_address VARCHAR,
            session_id VARCHAR,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 创建索引
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_audit_trail_project_id ON audit_trail(project_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_audit_trail_created_at ON audit_trail(created_at)
    """)

    # 迁移：audit_trail 表添加 user_name 列（兼容老表）
    try:
        cursor.execute("SELECT name FROM pragma_table_info('audit_trail') WHERE name = 'user_name'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE audit_trail ADD COLUMN user_name VARCHAR DEFAULT ''")
            logger.info("Added user_name column to audit_trail table")
    except Exception as e:
        logger.warning(f"Migration (audit_trail.user_name): {e}")

    # 爬虫任务表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS crawler_tasks (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            platform VARCHAR,
            status VARCHAR DEFAULT 'pending',
            total_count INTEGER,
            success_count INTEGER,
            error_message TEXT,
            started_at TIMESTAMP,
            finished_at TIMESTAMP
        )
    """)

    # 创建索引
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_crawler_tasks_project_id ON crawler_tasks(project_id)
    """)

    # 数据库迁移：为已存在的 compliance_alerts 表添加新字段
    # 使用 SQLite 兼容的 PRAGMA 方式检查列是否存在
    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('compliance_alerts') WHERE name = 'voucher_no'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE compliance_alerts ADD COLUMN voucher_no VARCHAR")

        cursor.execute(
            "SELECT name FROM pragma_table_info('compliance_alerts') WHERE name = 'rule_code'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE compliance_alerts ADD COLUMN rule_code VARCHAR")

        cursor.execute(
            "SELECT name FROM pragma_table_info('compliance_alerts') WHERE name = 'details'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE compliance_alerts ADD COLUMN details JSON")
    except Exception as e:
        logger.warning(f"Migration: {e}")

    # ==================== 智能抽样模块扩展 ====================

    # 错报记录表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sample_misstatements (
            id VARCHAR PRIMARY KEY,
            sample_id VARCHAR,
            project_id VARCHAR,
            misstatement_type VARCHAR NOT NULL,
            misstatement_amount DECIMAL(18, 2),
            original_amount DECIMAL(18, 2),
            correct_amount DECIMAL(18, 2),
            description TEXT,
            evidence_path VARCHAR,
            severity VARCHAR DEFAULT 'medium',
            identified_by VARCHAR,
            identified_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            reviewed_by VARCHAR,
            reviewed_at TIMESTAMP,
            review_notes TEXT,
            is_confirmed BOOLEAN DEFAULT FALSE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 创建索引
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_misstatements_sample_id ON sample_misstatements(sample_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_misstatements_project_id ON sample_misstatements(project_id)
    """)

    # 统计推断结果表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS statistical_inferences (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            record_id VARCHAR,
            inference_type VARCHAR NOT NULL,
            confidence_level DECIMAL(5, 2),
            tolerable_misstatement DECIMAL(18, 2),
            expected_misstatement DECIMAL(18, 2),
            sample_misstatement_count INTEGER,
            sample_misstatement_amount DECIMAL(18, 2),
            projected_misstatement DECIMAL(18, 2),
            upper_limit DECIMAL(18, 2),
            lower_limit DECIMAL(18, 2),
            precision DECIMAL(18, 2),
            conclusion TEXT,
            is_acceptable BOOLEAN,
            recommendations JSON,
            calculated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 创建索引
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_inferences_record_id ON statistical_inferences(record_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_inferences_project_id ON statistical_inferences(project_id)
    """)

    # AI测试结果表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS sample_ai_test_results (
            id VARCHAR PRIMARY KEY,
            sample_id VARCHAR,
            voucher_id VARCHAR,
            ai_conclusion VARCHAR NOT NULL,
            confidence DECIMAL(5, 2),
            risk_level VARCHAR,
            risk_factors JSON,
            anomaly_descriptions JSON,
            evidence_analysis JSON,
            key_fields_extracted JSON,
            recommended_action VARCHAR,
            needs_manual_review BOOLEAN DEFAULT FALSE,
            reviewed_at TIMESTAMP,
            manual_override VARCHAR,
            override_reason TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)

    # 创建索引
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ai_results_sample_id ON sample_ai_test_results(sample_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ai_results_voucher_id ON sample_ai_test_results(voucher_id)
    """)

    # ==================== 现有表字段扩展迁移 ====================

    # samples表扩展字段
    try:
        cursor.execute("SELECT name FROM pragma_table_info('samples') WHERE name = 'test_status'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE samples ADD COLUMN test_status VARCHAR DEFAULT 'pending'")
    except Exception as e:
        logger.warning(f"Migration (samples.test_status): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('samples') WHERE name = 'ai_test_result'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE samples ADD COLUMN ai_test_result VARCHAR")
    except Exception as e:
        logger.warning(f"Migration (samples.ai_test_result): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('samples') WHERE name = 'misstatement_amount'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE samples ADD COLUMN misstatement_amount DECIMAL(18, 2)")
    except Exception as e:
        logger.warning(f"Migration (samples.misstatement_amount): {e}")

    try:
        cursor.execute("SELECT name FROM pragma_table_info('samples') WHERE name = 'tested_at'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE samples ADD COLUMN tested_at TIMESTAMP")
    except Exception as e:
        logger.warning(f"Migration (samples.tested_at): {e}")

    try:
        cursor.execute("SELECT name FROM pragma_table_info('samples') WHERE name = 'tester'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE samples ADD COLUMN tester VARCHAR")
    except Exception as e:
        logger.warning(f"Migration (samples.tester): {e}")

    try:
        cursor.execute("SELECT name FROM pragma_table_info('samples') WHERE name = 'test_notes'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE samples ADD COLUMN test_notes TEXT")
    except Exception as e:
        logger.warning(f"Migration (samples.test_notes): {e}")

    # 添加风险详情字段
    try:
        cursor.execute("SELECT name FROM pragma_table_info('samples') WHERE name = 'risk_level'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE samples ADD COLUMN risk_level VARCHAR")
    except Exception as e:
        logger.warning(f"Migration (samples.risk_level): {e}")

    try:
        cursor.execute("SELECT name FROM pragma_table_info('samples') WHERE name = 'risk_factors'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE samples ADD COLUMN risk_factors TEXT")
    except Exception as e:
        logger.warning(f"Migration (samples.risk_factors): {e}")

    try:
        cursor.execute("SELECT name FROM pragma_table_info('samples') WHERE name = 'explanation'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE samples ADD COLUMN explanation TEXT")
    except Exception as e:
        logger.warning(f"Migration (samples.explanation): {e}")

    try:
        cursor.execute("SELECT name FROM pragma_table_info('samples') WHERE name = 'risk_tags'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE samples ADD COLUMN risk_tags TEXT")
    except Exception as e:
        logger.warning(f"Migration (samples.risk_tags): {e}")

    # sampling_rules表扩展字段
    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sampling_rules') WHERE name = 'confidence_level'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE sampling_rules ADD COLUMN confidence_level DECIMAL(5, 2)")
    except Exception as e:
        logger.warning(f"Migration (sampling_rules.confidence_level): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sampling_rules') WHERE name = 'tolerable_error'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE sampling_rules ADD COLUMN tolerable_error DECIMAL(5, 2)")
    except Exception as e:
        logger.warning(f"Migration (sampling_rules.tolerable_error): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sampling_rules') WHERE name = 'expected_error'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE sampling_rules ADD COLUMN expected_error DECIMAL(5, 2)")
    except Exception as e:
        logger.warning(f"Migration (sampling_rules.expected_error): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sampling_rules') WHERE name = 'population_amount'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE sampling_rules ADD COLUMN population_amount DECIMAL(18, 2)")
    except Exception as e:
        logger.warning(f"Migration (sampling_rules.population_amount): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sampling_rules') WHERE name = 'sampling_interval'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE sampling_rules ADD COLUMN sampling_interval DECIMAL(18, 2)")
    except Exception as e:
        logger.warning(f"Migration (sampling_rules.sampling_interval): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sampling_rules') WHERE name = 'random_start'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE sampling_rules ADD COLUMN random_start DECIMAL(18, 2)")
    except Exception as e:
        logger.warning(f"Migration (sampling_rules.random_start): {e}")

    # sampling_records表扩展字段
    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sampling_records') WHERE name = 'population_count'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE sampling_records ADD COLUMN population_count INTEGER")
    except Exception as e:
        logger.warning(f"Migration (sampling_records.population_count): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sampling_records') "
            "WHERE name = 'population_amount'"
        )
        if not cursor.fetchone():
            cursor.execute(
                "ALTER TABLE sampling_records ADD COLUMN population_amount DECIMAL(18, 2)"
            )
    except Exception as e:
        logger.warning(f"Migration (sampling_records.population_amount): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sampling_records') WHERE name = 'tested_count'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE sampling_records ADD COLUMN tested_count INTEGER DEFAULT 0")
    except Exception as e:
        logger.warning(f"Migration (sampling_records.tested_count): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sampling_records') "
            "WHERE name = 'misstatement_count'"
        )
        if not cursor.fetchone():
            cursor.execute(
                "ALTER TABLE sampling_records ADD COLUMN misstatement_count INTEGER DEFAULT 0"
            )
    except Exception as e:
        logger.warning(f"Migration (sampling_records.misstatement_count): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sampling_records') "
            "WHERE name = 'total_misstatement_amount'"
        )
        if not cursor.fetchone():
            cursor.execute(
                "ALTER TABLE sampling_records ADD COLUMN total_misstatement_amount DECIMAL(18, 2)"
            )
    except Exception as e:
        logger.warning(f"Migration (sampling_records.total_misstatement_amount): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sampling_records') "
            "WHERE name = 'inference_completed'"
        )
        if not cursor.fetchone():
            cursor.execute(
                "ALTER TABLE sampling_records ADD COLUMN inference_completed BOOLEAN DEFAULT FALSE"
            )
    except Exception as e:
        logger.warning(f"Migration (sampling_records.inference_completed): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sampling_records') "
            "WHERE name = 'inference_conclusion'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE sampling_records ADD COLUMN inference_conclusion VARCHAR")
    except Exception as e:
        logger.warning(f"Migration (sampling_records.inference_conclusion): {e}")

    # ==================== 风险画像模块扩展 ====================

    # 项目风险概览表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS project_risk_overview (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            overall_risk_score DECIMAL(5, 2),
            overall_risk_level VARCHAR,
            dimension_scores JSON,
            high_risk_subjects JSON,
            risk_trend JSON,
            generated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_project_risk_overview_project_id
        ON project_risk_overview(project_id)
    """)

    # 交易对手风险分析表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS counterparty_risk (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            counterparty_name VARCHAR,
            total_amount DECIMAL(18, 2),
            transaction_count INTEGER,
            concentration_ratio DECIMAL(5, 4),
            is_related_party BOOLEAN DEFAULT FALSE,
            is_new_customer BOOLEAN DEFAULT FALSE,
            first_transaction_date DATE,
            last_transaction_date DATE,
            risk_score DECIMAL(5, 2),
            risk_level VARCHAR,
            risk_factors JSON,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_counterparty_risk_project_id
        ON counterparty_risk(project_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_counterparty_risk_name
        ON counterparty_risk(counterparty_name)
    """)

    # 时间维度风险分析表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS time_risk_analysis (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            period VARCHAR,
            period_type VARCHAR,
            total_amount DECIMAL(18, 2),
            transaction_count INTEGER,
            volatility_score DECIMAL(5, 2),
            period_end_concentration DECIMAL(5, 4),
            anomaly_indicators JSON,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_time_risk_project_id ON time_risk_analysis(project_id)
    """)

    # 文档完整性检查表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS document_completeness_check (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            voucher_id VARCHAR,
            has_contract BOOLEAN DEFAULT FALSE,
            has_invoice BOOLEAN DEFAULT FALSE,
            has_logistics BOOLEAN DEFAULT FALSE,
            has_payment_proof BOOLEAN DEFAULT FALSE,
            completeness_score DECIMAL(5, 2),
            missing_documents JSON,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_doc_check_voucher_id
        ON document_completeness_check(voucher_id)
    """)

    # 凭证风险标签表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS voucher_risk_tags (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            voucher_id VARCHAR,
            tag_code VARCHAR,
            tag_name VARCHAR,
            tag_category VARCHAR,
            severity VARCHAR,
            details JSON,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_voucher_tags_voucher_id ON voucher_risk_tags(voucher_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_voucher_tags_tag_code ON voucher_risk_tags(tag_code)
    """)

    # 风险配置表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS risk_configurations (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            config_type VARCHAR,
            config_name VARCHAR,
            config_data JSON NOT NULL,
            is_default BOOLEAN DEFAULT FALSE,
            is_active BOOLEAN DEFAULT TRUE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_risk_config_project_id ON risk_configurations(project_id)
    """)

    # 风险历史记录表（用于趋势分析）
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS risk_history (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            subject_code VARCHAR,
            risk_score DECIMAL(5, 2),
            risk_level VARCHAR,
            risk_factors JSON,
            snapshot_date DATE,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_risk_history_project_id ON risk_history(project_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_risk_history_snapshot_date ON risk_history(snapshot_date)
    """)

    # ==================== 现有表扩展迁移（风险画像相关） ====================

    # risk_profiles表扩展字段
    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('risk_profiles') WHERE name = 'risk_score'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE risk_profiles ADD COLUMN risk_score DECIMAL(5, 2)")
    except Exception as e:
        logger.warning(f"Migration (risk_profiles.risk_score): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('risk_profiles') "
            "WHERE name = 'counterparty_risk_score'"
        )
        if not cursor.fetchone():
            cursor.execute(
                "ALTER TABLE risk_profiles ADD COLUMN counterparty_risk_score DECIMAL(5, 2)"
            )
    except Exception as e:
        logger.warning(f"Migration (risk_profiles.counterparty_risk_score): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('risk_profiles') WHERE name = 'time_risk_score'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE risk_profiles ADD COLUMN time_risk_score DECIMAL(5, 2)")
    except Exception as e:
        logger.warning(f"Migration (risk_profiles.time_risk_score): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('risk_profiles') WHERE name = 'document_risk_score'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE risk_profiles ADD COLUMN document_risk_score DECIMAL(5, 2)")
    except Exception as e:
        logger.warning(f"Migration (risk_profiles.document_risk_score): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('risk_profiles') WHERE name = 'updated_at'"
        )
        if not cursor.fetchone():
            cursor.execute(
                "ALTER TABLE risk_profiles ADD COLUMN updated_at "
                "TIMESTAMP DEFAULT CURRENT_TIMESTAMP"
            )
    except Exception as e:
        logger.warning(f"Migration (risk_profiles.updated_at): {e}")

    # vouchers表扩展风险字段
    try:
        cursor.execute("SELECT name FROM pragma_table_info('vouchers') WHERE name = 'risk_score'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE vouchers ADD COLUMN risk_score DECIMAL(5, 2)")
    except Exception as e:
        logger.warning(f"Migration (vouchers.risk_score): {e}")

    try:
        cursor.execute("SELECT name FROM pragma_table_info('vouchers') WHERE name = 'risk_level'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE vouchers ADD COLUMN risk_level VARCHAR")
    except Exception as e:
        logger.warning(f"Migration (vouchers.risk_level): {e}")

    try:
        cursor.execute("SELECT name FROM pragma_table_info('vouchers') WHERE name = 'risk_tags'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE vouchers ADD COLUMN risk_tags JSON")
    except Exception as e:
        logger.warning(f"Migration (vouchers.risk_tags): {e}")

    # vouchers表添加AI分析字段
    try:
        cursor.execute("SELECT name FROM pragma_table_info('vouchers') WHERE name = 'ai_analysis'")
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE vouchers ADD COLUMN ai_analysis JSON")
    except Exception as e:
        logger.warning(f"Migration (vouchers.ai_analysis): {e}")

    # vouchers 表添加风险缓存时间戳和数据指纹
    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('vouchers') WHERE name = 'risk_analyzed_at'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE vouchers ADD COLUMN risk_analyzed_at TIMESTAMP")
    except Exception as e:
        logger.warning(f"Migration (vouchers.risk_analyzed_at): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('vouchers') WHERE name = 'risk_data_hash'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE vouchers ADD COLUMN risk_data_hash VARCHAR(64)")
    except Exception as e:
        logger.warning(f"Migration (vouchers.risk_data_hash): {e}")

    # sample_ai_test_results表添加风险分数和分析说明字段
    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sample_ai_test_results') WHERE name = 'risk_score'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE sample_ai_test_results ADD COLUMN risk_score DECIMAL(5, 2)")
    except Exception as e:
        logger.warning(f"Migration (sample_ai_test_results.risk_score): {e}")

    try:
        cursor.execute(
            "SELECT name FROM pragma_table_info('sample_ai_test_results') "
            "WHERE name = 'risk_analysis'"
        )
        if not cursor.fetchone():
            cursor.execute("ALTER TABLE sample_ai_test_results ADD COLUMN risk_analysis TEXT")
    except Exception as e:
        logger.warning(f"Migration (sample_ai_test_results.risk_analysis): {e}")

    # ==================== 总体风险分析记录 ====================

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS population_risk_analyses (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            voucher_count INTEGER,
            status VARCHAR DEFAULT 'processing',
            result_json JSON,
            error_message TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            completed_at TIMESTAMP
        )
    """)

    # ==================== AI调用日志与用量统计 ====================

    # AI调用日志表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ai_call_logs (
            id VARCHAR PRIMARY KEY,
            project_id VARCHAR,
            purpose VARCHAR NOT NULL,
            provider VARCHAR NOT NULL,
            model VARCHAR NOT NULL,
            operation VARCHAR NOT NULL,
            input_tokens INTEGER DEFAULT 0,
            output_tokens INTEGER DEFAULT 0,
            total_tokens INTEGER DEFAULT 0,
            latency_ms DECIMAL(10, 2),
            status VARCHAR DEFAULT 'success',
            error_message TEXT,
            request_content TEXT,
            response_content TEXT,
            user_id VARCHAR,
            session_id VARCHAR,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ai_logs_project_id ON ai_call_logs(project_id)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ai_logs_created_at ON ai_call_logs(created_at)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ai_logs_provider ON ai_call_logs(provider)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ai_logs_purpose ON ai_call_logs(purpose)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ai_logs_status ON ai_call_logs(status)
    """)

    # AI用量汇总表
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS ai_usage_summary (
            id VARCHAR PRIMARY KEY,
            period_type VARCHAR NOT NULL,
            period_value VARCHAR NOT NULL,
            project_id VARCHAR,
            provider VARCHAR,
            model VARCHAR,
            purpose VARCHAR,
            total_calls INTEGER DEFAULT 0,
            success_count INTEGER DEFAULT 0,
            error_count INTEGER DEFAULT 0,
            total_input_tokens INTEGER DEFAULT 0,
            total_output_tokens INTEGER DEFAULT 0,
            total_tokens INTEGER DEFAULT 0,
            total_latency_ms DECIMAL(12, 2),
            avg_latency_ms DECIMAL(10, 2),
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ai_usage_period
        ON ai_usage_summary(period_type, period_value)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ai_usage_provider ON ai_usage_summary(provider)
    """)
    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_ai_usage_purpose ON ai_usage_summary(purpose)
    """)

    conn.commit()
    # 强制CHECKPOINT确保表结构和数据持久化到主文件
    checkpoint_db()
    logger.info(f"Database initialized at {settings.DATABASE_PATH}")


def checkpoint_db():
    """主动执行CHECKPOINT，将WAL数据持久化到主数据库文件
    防止因异常终止（taskkill //F、断电等）导致WAL损坏而丢失数据"""
    global _db_connection
    if _db_connection:
        try:
            _db_connection.execute("CHECKPOINT")
            logger.debug("Database checkpoint completed")
        except Exception as e:
            logger.warning(f"Database checkpoint failed: {e}")


def close_db():
    """关闭数据库连接（先checkpoint确保持久化）"""
    global _db_connection
    if _db_connection:
        checkpoint_db()
        _db_connection.close()
        _db_connection = None
        logger.info("Database connection closed")
