"""
轻量级服务注册中心

提供全局服务实例的注册、获取和测试时替换（Mock）能力。
不引入重量级DI框架，但保留了测试时可替换的灵活性。
"""
from typing import Dict, Any, Optional
import logging

logger = logging.getLogger(__name__)


class ServiceRegistry:
    """服务注册中心 - 全局单例"""

    _overrides: Dict[str, Any] = {}
    _defaults: Dict[str, Any] = {}

    def register(self, name: str, instance: Any) -> None:
        """注册默认服务实例。通常在模块导入时自动调用。"""
        self._defaults[name] = instance
        logger.debug(f"[ServiceRegistry] 注册服务: {name} -> {type(instance).__name__}")

    def get(self, name: str) -> Optional[Any]:
        """获取服务实例。如果有测试mock则返回mock，否则返回默认实例。"""
        if name in self._overrides:
            return self._overrides[name]
        return self._defaults.get(name)

    def override(self, name: str, instance: Any) -> None:
        """替换服务实例（用于测试Mock）。"""
        if name not in self._defaults:
            logger.warning(f"[ServiceRegistry] 覆盖未注册的服务: {name}")
        self._overrides[name] = instance
        logger.info(f"[ServiceRegistry] 覆盖服务: {name} -> {type(instance).__name__}")

    def reset(self, name: str = None) -> None:
        """重置为默认实例。不传name则重置全部。"""
        if name:
            self._overrides.pop(name, None)
        else:
            self._overrides.clear()


# 全局注册中心实例
registry = ServiceRegistry()
