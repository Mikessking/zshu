#!/usr/bin/env python3
"""公网访问配置：读取、校验、保存、入口地址与监听状态。

配置保存在 core/network/data/network.db 的 public 键；旧的
logs.db settings.network 只在首次读取时迁移一次。网页后台只读，
保存入口固定为服务器本机的综合管理器。
"""

import ipaddress
import re

from core import config
from core.network import store
from core.network.providers import tls as tls_provider

DEFAULT_NETWORK = {
    "mode": "public",
    "enabled": False,
    "host": "",
    "port": config.PORT,
    "protocol": "http",
    "note": "",
}


def clean(value, limit: int) -> str:
    if value is None:
        return ""
    text = value if isinstance(value, str) else str(value)
    return text.replace("\x00", "").strip()[:limit]


def normalize_network_config(data) -> dict:
    """校验并规范化公网配置，非法输入抛出 ValueError。"""
    if not isinstance(data, dict):
        raise ValueError("配置格式不正确")

    host = clean(data.get("host"), 200)
    host = re.sub(r"^https?://", "", host, flags=re.IGNORECASE).strip().strip("/")
    if host and (
        "/" in host
        or any(ch.isspace() for ch in host)
        or not re.match(r"^[A-Za-z0-9._:\-\[\]]+$", host)
    ):
        raise ValueError("对外域名或 IP 格式不正确")

    if host and ":" in host:
        try:
            ipaddress.ip_address(host.strip("[]"))
        except ValueError:
            raise ValueError("域名不要包含端口，端口请填在「公网端口」栏")

    try:
        port = int(data.get("port", config.PORT))
    except (TypeError, ValueError):
        raise ValueError("公网端口必须是数字")
    if not (1 <= port <= 65535):
        raise ValueError("公网端口需在 1–65535 之间")

    protocol = str(data.get("protocol", "http")).lower()
    if protocol not in ("http", "https"):
        protocol = "http"

    raw_enabled = data.get("enabled", False)
    enabled = raw_enabled is True or str(raw_enabled).lower() in ("true", "1", "on", "yes")
    if enabled and not host:
        raise ValueError("启用公网访问前请填写对外域名或公网 IP")

    mode = str(data.get("mode") or "public").lower()
    if mode not in ("public", "local"):
        mode = "public"

    return {
        "mode": mode,
        "enabled": enabled,
        "host": host,
        "port": port,
        "protocol": protocol,
        "note": clean(data.get("note"), 500),
    }


def load_network_config() -> dict:
    data = store.load_json("public", {})
    try:
        return normalize_network_config(data)
    except ValueError:
        fallback = dict(DEFAULT_NETWORK)
        fallback["port"] = config.PORT
        return fallback


def save_network_config(data, actor: str = "manager") -> dict:
    """保存到 network.db；先校验后写入，并记录审计。"""
    normalized = normalize_network_config(data)
    store.save_json("public", normalized, actor=actor)
    store.audit(
        actor,
        "保存公网配置",
        normalized.get("host", ""),
        normalized.get("protocol", "") + " · " + str(normalized.get("port", "")),
    )
    # 端口保存后立即更新当前进程；服务重启时按新端口监听。
    config.set_port(normalized.get("port"))
    return normalized


def network_mode(data) -> str:
    return "local" if str((data or {}).get("mode") or "").lower() == "local" else "public"


def tls_enabled(data) -> bool:
    if network_mode(data) == "local":
        return False
    return bool((data or {}).get("enabled")) and str(
        (data or {}).get("protocol", "")
    ).lower() == "https"


def build_public_url(data) -> str:
    host = str((data or {}).get("host") or "")
    if not host:
        return ""
    host_part = "[" + host + "]" if ":" in host and not host.startswith("[") else host
    protocol = (data or {}).get("protocol", "http")
    port = int((data or {}).get("port", config.PORT))
    default_port = 443 if protocol == "https" else 80
    suffix = "" if port == default_port else ":" + str(port)
    return protocol + "://" + host_part + suffix


def ensure_tls_certificate(host: str = "") -> dict:
    """HTTPS 模式下确保证书可用：优先导入「140证书」中的匹配证书。"""
    hosts = tls_provider.collect_hosts(host)
    return tls_provider.ensure_certificate(
        config.TLS_DIR, hosts, source_dir=config.CERT_SOURCE_DIR, host=host
    )


def certificate_status(data=None, tls_active: bool = False) -> dict:
    cfg = load_network_config() if data is None else data
    info = tls_provider.certificate_info(config.TLS_DIR)
    info["active"] = bool(tls_active)
    info["wanted"] = tls_enabled(cfg)
    info["host"] = str(cfg.get("host") or "")
    info["host_covered"] = (
        not info["host"]
        or not info.get("hosts")
        or tls_provider.host_matches(info["hosts"], info["host"])
    )
    return info


def listen_info(
    data=None,
    listen_host: str = "127.0.0.1",
    tls_active: bool = False,
    listen_port: int = None,
) -> dict:
    """描述当前监听方式与是否需要重启；listen_host 由服务运行态传入。"""
    cfg = load_network_config() if data is None else data
    desired = config.HOST_ENV
    if not desired:
        if network_mode(cfg) == "local":
            desired = "127.0.0.1"
        elif cfg.get("enabled"):
            desired = "0.0.0.0"
        else:
            desired = "127.0.0.1"
    local_hosts = ("127.0.0.1", "localhost", "::1")
    direct = listen_host not in local_hosts
    wanted = tls_enabled(cfg)
    actual_port = int(listen_port or config.PORT)
    port_changed = listen_port is not None and actual_port != int(config.PORT)
    if direct:
        mode = (
            ("HTTPS 直连（内置 TLS）" if tls_active else "公网直连")
            if cfg.get("enabled")
            else "全网卡监听"
        )
    else:
        mode = "仅本机监听"
    return {
        "host": listen_host,
        "port": actual_port,
        "direct": direct,
        "scheme": "https" if tls_active else "http",
        "tls": bool(tls_active),
        "tls_wanted": wanted,
        "mode": mode,
        "desired_host": desired,
        "needs_restart": desired != listen_host or wanted != bool(tls_active) or port_changed,
        "managed_by_env": bool(config.HOST_ENV),
    }
