"""
pytest 共享 fixture
使用内存 DuckDB 隔离测试数据，不依赖外部数据库文件
"""

from contextlib import suppress
from datetime import datetime

import duckdb
import pytest

from app.core import database as db_module
from app.core.database import get_db, init_db


@pytest.fixture(autouse=True)
def _patch_db(monkeypatch):
    """每个 session 用一个独立内存 DuckDB，测试间互不干扰"""
    conn = duckdb.connect(":memory:")
    monkeypatch.setattr(db_module, "_db_connection", conn)
    init_db()
    yield


@pytest.fixture(autouse=True)
def _clean_tables():
    """每个测试后清空表数据（忽略不存在的表）"""
    yield
    conn = get_db()
    tables = [
        "compliance_alerts",
        "sample_test_results",
        "samples",
        "voucher_attachments",
        "vouchers",
        "audit_trail",
        "projects",
    ]
    for t in tables:
        with suppress(Exception):
            conn.execute(f"DELETE FROM {t}")
    conn.commit()


@pytest.fixture
def sample_project():
    """创建测试项目并返回项目ID"""
    project_id = "test-project-001"
    conn = get_db()
    conn.execute(
        "INSERT INTO projects (id, name, status, created_at) VALUES (?, ?, ?, ?)",
        [project_id, "测试项目", "active", datetime.now()],
    )
    conn.commit()
    return project_id


@pytest.fixture
def sample_vouchers(sample_project):
    """创建测试凭证（含大额，用于附件缺失测试）"""
    project_id = sample_project
    vouchers = [
        ("v-001", project_id, "Vv-001", "2025-01-15", "办公用品采购", 5000.00, "供应商A"),
        ("v-002", project_id, "Vv-002", "2025-01-20", "差旅费报销", 80000.00, "供应商B"),
        ("v-003", project_id, "Vv-003", "2025-02-10", "设备采购", 150000.00, "供应商C"),
    ]
    conn = get_db()
    for vid, pid, vno, vdate, desc, amount, counterparty in vouchers:
        conn.execute(
            "INSERT INTO vouchers "
            "(id, project_id, voucher_no, voucher_date, description, "
            "amount, counterparty, created_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [vid, pid, vno, vdate, desc, amount, counterparty, datetime.now()],
        )
    conn.commit()
    return [v[0] for v in vouchers]
