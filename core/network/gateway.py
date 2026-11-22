#!/usr/bin/env python3
"""网关 Provider 接口与注册表。

平台已取消 Nginx 与内置反向代理。公网访问由 Python 服务直接监听，
这里只保留 Provider 抽象与 ESA 缓存状态，供管理端只读聚合。
"""


class GatewayProvider:
    """网关能力统一接口；未实现的方法返回明确的不可用结果。"""

    name = "base"
    label = "未命名网关"

    def status(self, detail: bool = False) -> dict:
        return {"available": False, "running": False, "detail": "未实现"}

    def validate(self, config) -> list:
        return []

    def apply(self, config=None):
        return False, "未实现"

    def reload(self):
        return False, "未实现"

    def rollback(self):
        return False, "未实现"


class EsaGateway(GatewayProvider):
    """阿里云 ESA：只读状态；实际刷新由管理器专用接口执行。"""

    name = "esa"
    label = "阿里云 ESA"

    def status(self, detail: bool = False) -> dict:
        from core.network.providers import esa

        config = esa.load_config()
        return {
            "available": True,
            "running": bool(config.get("site_id")),
            "site_id": config.get("site_id", ""),
            "last_purge": config.get("last_purge", 0),
            "last_result": config.get("last_result", ""),
        }

    def validate(self, config=None) -> list:
        from core.network.providers import esa

        try:
            esa.site_id()
            return []
        except Exception as exc:
            return [str(exc)]

    def apply(self, config=None):
        return False, "ESA 刷新请在综合管理器「网络与公网」中执行"

    def reload(self):
        return False, "ESA 不支持 reload"

    def rollback(self):
        return False, "ESA 不支持 rollback"


_PROVIDERS = {}


def register(provider) -> None:
    """注册或覆盖一个网关 Provider（供扩展与测试 mock 使用）。"""
    if not isinstance(provider, GatewayProvider):
        raise TypeError("provider 必须继承 GatewayProvider")
    _PROVIDERS[provider.name] = provider


def providers() -> list:
    return [{"name": item.name, "label": item.label} for item in _PROVIDERS.values()]


def get(name: str):
    return _PROVIDERS.get(name)


def unregister(name: str) -> None:
    """移除 Provider（测试 mock 或运行时禁用扩展时使用）。"""
    _PROVIDERS.pop(name, None)


def entry_status() -> dict:
    """平台取消 Nginx 后，公网入口固定为 Python 直连。"""
    return {"entry": "direct", "label": "Python 直连"}


def overview(detail: bool = False) -> dict:
    """聚合全部 Provider 状态；单个 Provider 异常不影响整体返回。"""
    result = {}
    for name, provider in _PROVIDERS.items():
        try:
            result[name] = provider.status(detail=detail)
        except Exception as exc:
            result[name] = {"available": False, "running": False, "error": str(exc)}
    entry = entry_status()
    return {"entry": entry["entry"], "entry_label": entry["label"], "providers": result}


register(EsaGateway())
