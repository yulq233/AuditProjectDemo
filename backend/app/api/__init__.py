"""
API路由模块
"""

from app.api import (
    ai,
    audit_trail,
    auth,
    compliance,
    crawler,
    files,
    matching,
    papers,
    projects,
    risk,
    sampling,
    tasks,
    vouchers,
)

__all__ = [
    "projects",
    "vouchers",
    "sampling",
    "ai",
    "auth",
    "files",
    "tasks",
    "papers",
    "audit_trail",
    "crawler",
    "compliance",
    "risk",
    "matching",
]
