#!/usr/bin/env python3
"""DNS、公网 IP、端口连通与证书到期检查。

只做检测，不保存任何私钥；公网检测失败时返回可读原因，供管理端与
综合管理器展示。自动化测试通过注入本地地址与假证书完成。
"""

import ipaddress
import queue
import socket
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from core import config
from core.network import public_access
from core.network.providers import tls as tls_provider

BEIJING_TZ = timezone(timedelta(hours=8))


def _resolve_with_timeout(host: str, port: int, timeout: float = 3.0):
    """getaddrinfo 没有超时参数，用受控线程防止 DNS 卡死请求线程。"""
    results = queue.Queue(maxsize=1)

    def worker():
        try:
            results.put((socket.getaddrinfo(host, port, type=socket.SOCK_STREAM), None))
        except Exception as exc:
            results.put((None, exc))

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    try:
        infos, error = results.get(timeout=timeout)
    except queue.Empty:
        raise TimeoutError("DNS 解析超时（" + str(timeout) + " 秒）")
    if error is not None:
        raise error
    return infos


def local_service_check(port=None, tls_active=False) -> dict:
    """访问本机 /api/health，确认 HTTP/HTTPS 服务可响应。"""
    started = time.time()
    port = int(port or config.PORT)
    scheme = "https" if tls_active else "http"
    context = tls_provider.insecure_context() if tls_active else None
    try:
        with urllib.request.urlopen(
            scheme + "://127.0.0.1:" + str(port) + "/api/health",
            timeout=5,
            context=context,
        ) as resp:
            resp.read(200)
            return {
                "name": "本地服务",
                "ok": resp.status == 200,
                "detail": "HTTP " + str(resp.status),
                "latency_ms": int((time.time() - started) * 1000),
            }
    except Exception as exc:
        return {"name": "本地服务", "ok": False, "detail": "无法访问：" + str(exc)}


def dns_check(host: str, port: int) -> dict:
    if not host:
        return {
            "name": "域名解析",
            "ok": False,
            "detail": "未填写对外域名或公网 IP",
            "resolved": "",
        }
    bare_host = host.strip("[]")
    try:
        ipaddress.ip_address(bare_host)
        return {
            "name": "域名解析",
            "ok": True,
            "detail": "直接使用 IP：" + bare_host,
            "resolved": bare_host,
        }
    except ValueError:
        pass
    try:
        infos = _resolve_with_timeout(bare_host, port, 3.0)
        resolved = infos[0][4][0]
        return {
            "name": "域名解析",
            "ok": True,
            "detail": host + " → " + resolved,
            "resolved": resolved,
        }
    except Exception as exc:
        return {
            "name": "域名解析",
            "ok": False,
            "detail": "解析失败：" + str(exc),
            "resolved": "",
        }


def public_ip_check() -> dict:
    for service in (
        "https://api.ipify.org",
        "https://ifconfig.me/ip",
        "https://ip.3322.net",
    ):
        try:
            with urllib.request.urlopen(service, timeout=4) as resp:
                value = resp.read(64).decode("utf-8", errors="ignore").strip()
            if value:
                return {"name": "出口公网 IP", "ok": True, "detail": value, "ip": value}
        except Exception:
            continue
    return {
        "name": "出口公网 IP",
        "ok": False,
        "detail": "无法获取，可能无外网连接或被网络屏蔽",
        "ip": "",
    }


def public_url_check(public_url: str) -> dict:
    if not public_url:
        return {"name": "公网连通", "ok": False, "detail": "未配置公网地址"}
    started = time.time()
    try:
        request = urllib.request.Request(
            public_url + "/api/health",
            headers={"User-Agent": "Tianshu-Network-Test/1.0"},
        )
        context = tls_provider.insecure_context() if public_url.startswith("https://") else None
        with urllib.request.urlopen(request, timeout=8, context=context) as resp:
            resp.read(200)
            return {
                "name": "公网连通",
                "ok": resp.status == 200,
                "detail": "HTTP " + str(resp.status) + " · " + public_url,
                "latency_ms": int((time.time() - started) * 1000),
            }
    except Exception as exc:
        message = str(exc)
        lowered = message.lower()
        if "10061" in message or "refused" in lowered or "积极拒绝" in message:
            message = (
                "端口未响应：请确认服务已按当前协议重启、"
                "防火墙与云安全组已放行该端口，或路由器支持 NAT 环回"
            )
        elif "handshake" in lowered or "_ssl.c" in lowered:
            message = "TLS 握手超时：端口上可能仍是旧的 HTTP 服务，请重启服务后再测试"
        elif "timed out" in lowered or "超时" in message:
            message = "连接超时：请确认防火墙/云安全组已放行该端口"
        return {"name": "公网连通", "ok": False, "detail": "访问失败：" + message}


def lan_ip() -> str:
    """仅通过本机主机名解析获取局域网地址，不向公网地址发起连接。"""
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        for info in infos:
            ip = str(info[4][0])
            if not ip.startswith("127."):
                return ip
    except OSError:
        pass
    return "127.0.0.1"


def port_open(host: str, port: int, timeout: float = 2.0) -> dict:
    """从本机检测目标端口是否可建立 TCP 连接。"""
    started = time.time()
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return {
                "name": "端口连通",
                "ok": True,
                "detail": host + ":" + str(port) + " 可连接",
                "latency_ms": int((time.time() - started) * 1000),
            }
    except OSError as exc:
        return {
            "name": "端口连通",
            "ok": False,
            "detail": host + ":" + str(port) + " 无法连接：" + str(exc),
        }


def certificate_expiry(config_data=None, tls_active: bool = False) -> dict:
    cert = public_access.certificate_status(config_data, tls_active=tls_active)
    not_after = int(cert.get("not_after") or 0)
    expires = (
        datetime.fromtimestamp(not_after, BEIJING_TZ).strftime("%Y-%m-%d")
        if not_after
        else "未知"
    )
    return {
        "name": "TLS 证书",
        "ok": bool(cert.get("available"))
        and bool(cert.get("host_covered"))
        and not_after > time.time(),
        "detail": (cert.get("detail") or "证书") + " · 有效期至 " + expires,
        "certificate": cert,
    }


def test_network(config_data: dict, listen_host: str = "127.0.0.1", tls_active: bool = False):
    """并行检查本机、DNS、出口 IP、公网连通、证书与域名指向。"""
    host = config_data.get("host", "")
    public_url = public_access.build_public_url(config_data)
    try:
        public_port = int(config_data.get("port", config.PORT))
    except (TypeError, ValueError):
        public_port = config.PORT
    listen = public_access.listen_info(config_data, listen_host, tls_active)

    if not config_data.get("enabled"):
        listen_check = {
            "name": "监听模式",
            "ok": True,
            "detail": "公网访问未启用，当前仅本机监听",
        }
    elif listen.get("needs_restart"):
        listen_check = {
            "name": "监听模式",
            "ok": False,
            "detail": "配置已保存但尚未生效，请重启服务后再测试",
        }
    else:
        listen_check = {
            "name": "监听模式",
            "ok": bool(listen.get("direct")),
            "detail": ("HTTPS" if listen.get("tls") else "HTTP")
            + " · 监听 " + str(listen.get("host")) + ":" + str(listen.get("port")),
        }

    checks = [local_service_check(public_port if listen.get("direct") else config.PORT, tls_active), listen_check]
    if public_access.tls_enabled(config_data):
        checks.append(certificate_expiry(config_data, tls_active))

    with ThreadPoolExecutor(max_workers=4) as pool:
        dns_future = pool.submit(dns_check, host, public_port)
        ip_future = pool.submit(public_ip_check)
        public_future = pool.submit(public_url_check, public_url)
        dns_result = dns_future.result()
        ip_result = ip_future.result()
        public_result = public_future.result()

    resolved_ip = dns_result.pop("resolved", "")
    public_ip = ip_result.pop("ip", "")
    checks.extend([dns_result, ip_result, public_result])
    if resolved_ip and public_ip:
        checks.append(
            {
                "name": "域名指向",
                "ok": resolved_ip == public_ip,
                "detail": (
                    "解析地址与本机出口公网 IP 一致"
                    if resolved_ip == public_ip
                    else "解析到 " + resolved_ip + "，出口 IP 为 " + public_ip + "，请检查 DNS 或 NAT 环回"
                ),
            }
        )
    return public_url, checks
