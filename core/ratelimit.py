#!/usr/bin/env python3
"""登录、注册与日志写入限流。

限流状态只保存在内存中，服务重启后自然清空；按 IP 与「IP + 用户名」
两个维度计数，避免恶意刷接口。
"""

import os
import threading
import time

LOGIN_MAX = 20
LOGIN_IP_MAX = 100
LOGIN_WINDOW = 60
REGISTER_HOURLY_LIMIT = max(1, int(os.environ.get("MEIHUA_REGISTER_HOURLY", "5")))
REGISTER_DAILY_LIMIT = max(
    REGISTER_HOURLY_LIMIT, int(os.environ.get("MEIHUA_REGISTER_DAILY", "20"))
)
LOG_WRITE_LIMIT = max(10, int(os.environ.get("MEIHUA_LOG_WRITE_PER_MIN", "60")))
LOG_WRITE_WINDOW = 60
RECOVERY_HOURLY_LIMIT = max(1, int(os.environ.get("MEIHUA_RECOVERY_HOURLY", "3")))
# 改密、注销等需要再次校验密码的敏感操作：只统计失败次数。
SENSITIVE_WINDOW = 600
SENSITIVE_USER_MAX = max(1, int(os.environ.get("MEIHUA_SENSITIVE_USER_MAX", "10")))
SENSITIVE_IP_MAX = max(1, int(os.environ.get("MEIHUA_SENSITIVE_IP_MAX", "30")))

_LOGIN_ATTEMPTS = {}
_LOGIN_IP_ATTEMPTS = {}
_REGISTER_ATTEMPTS = {}
_LOG_WRITE_ATTEMPTS = {}
_RECOVERY_ATTEMPTS = {}
_SENSITIVE_USER_ATTEMPTS = {}
_SENSITIVE_IP_ATTEMPTS = {}
_LOCK = threading.Lock()


def _trim(store: dict, max_size: int) -> None:
    """超过容量时淘汰最久未活跃的键，避免攻击者用新 IP 挤掉仍有效的限流。"""
    if len(store) <= max_size:
        return

    def latest(item):
        value = item[1]
        if isinstance(value, list):
            return value[-1] if value else 0
        try:
            return float(value)
        except (TypeError, ValueError):
            return 0

    remove = len(store) - max_size
    for key, _value in sorted(store.items(), key=latest)[:remove]:
        store.pop(key, None)


def login_allowed(ip: str, username: str = "") -> bool:
    """失败按「IP + 用户名」计数；成功登录不占用额度。"""
    now = time.monotonic()
    pair_key = (ip, (username or "").strip().lower()[:32])
    with _LOCK:
        attempts = [t for t in _LOGIN_ATTEMPTS.get(pair_key, []) if now - t < LOGIN_WINDOW]
        if attempts:
            _LOGIN_ATTEMPTS[pair_key] = attempts
        else:
            _LOGIN_ATTEMPTS.pop(pair_key, None)
        ip_attempts = [t for t in _LOGIN_IP_ATTEMPTS.get(ip, []) if now - t < LOGIN_WINDOW]
        if ip_attempts:
            _LOGIN_IP_ATTEMPTS[ip] = ip_attempts
        else:
            _LOGIN_IP_ATTEMPTS.pop(ip, None)
        _trim(_LOGIN_ATTEMPTS, 50000)
        _trim(_LOGIN_IP_ATTEMPTS, 20000)
        return len(attempts) < LOGIN_MAX and len(ip_attempts) < LOGIN_IP_MAX


def record_login_failure(ip: str, username: str = "") -> None:
    now = time.monotonic()
    pair_key = (ip, (username or "").strip().lower()[:32])
    with _LOCK:
        _LOGIN_ATTEMPTS.setdefault(pair_key, []).append(now)
        _LOGIN_IP_ATTEMPTS.setdefault(ip, []).append(now)


def register_allowed(ip: str) -> bool:
    """注册限流：每 IP 每小时与每天各有上限。"""
    now = time.time()
    with _LOCK:
        stamps = [t for t in _REGISTER_ATTEMPTS.get(ip, []) if now - t < 86400]
        if stamps:
            _REGISTER_ATTEMPTS[ip] = stamps
        else:
            _REGISTER_ATTEMPTS.pop(ip, None)
        hourly = sum(1 for t in stamps if now - t < 3600)
        _trim(_REGISTER_ATTEMPTS, 20000)
        return hourly < REGISTER_HOURLY_LIMIT and len(stamps) < REGISTER_DAILY_LIMIT


def record_register(ip: str) -> None:
    with _LOCK:
        _REGISTER_ATTEMPTS.setdefault(ip, []).append(time.time())


def recovery_allowed(ip: str) -> bool:
    """账号找回申请限流：每 IP 每小时最多 RECOVERY_HOURLY_LIMIT 次。"""
    now = time.time()
    with _LOCK:
        stamps = [t for t in _RECOVERY_ATTEMPTS.get(ip, []) if now - t < 3600]
        if stamps:
            _RECOVERY_ATTEMPTS[ip] = stamps
        else:
            _RECOVERY_ATTEMPTS.pop(ip, None)
        _trim(_RECOVERY_ATTEMPTS, 20000)
        return len(stamps) < RECOVERY_HOURLY_LIMIT


def record_recovery(ip: str) -> None:
    with _LOCK:
        _RECOVERY_ATTEMPTS.setdefault(ip, []).append(time.time())


def log_write_allowed(ip: str) -> bool:
    """限制单个来源的日志写入频率，防止恶意刷日志。"""
    now = time.monotonic()
    with _LOCK:
        stamps = [t for t in _LOG_WRITE_ATTEMPTS.get(ip, []) if now - t < LOG_WRITE_WINDOW]
        if len(stamps) >= LOG_WRITE_LIMIT:
            _LOG_WRITE_ATTEMPTS[ip] = stamps
            return False
        stamps.append(now)
        _LOG_WRITE_ATTEMPTS[ip] = stamps
        _trim(_LOG_WRITE_ATTEMPTS, 20000)
        return True


def _recent_failures(store: dict, key, now: float) -> list:
    stamps = [t for t in store.get(key, []) if now - t < SENSITIVE_WINDOW]
    if stamps:
        store[key] = stamps
    else:
        store.pop(key, None)
    return stamps


def sensitive_allowed(user_id: int, ip: str, action: str) -> bool:
    """敏感操作（改密、注销）失败次数限流，按用户与 IP 双维度。"""
    now = time.monotonic()
    action = str(action)[:20]
    user_key = (action, int(user_id))
    ip_key = (action, str(ip or ""))
    with _LOCK:
        user_attempts = _recent_failures(_SENSITIVE_USER_ATTEMPTS, user_key, now)
        ip_attempts = _recent_failures(_SENSITIVE_IP_ATTEMPTS, ip_key, now)
        _trim(_SENSITIVE_USER_ATTEMPTS, 20000)
        _trim(_SENSITIVE_IP_ATTEMPTS, 20000)
        return (
            len(user_attempts) < SENSITIVE_USER_MAX
            and len(ip_attempts) < SENSITIVE_IP_MAX
        )


def record_sensitive_failure(user_id: int, ip: str, action: str) -> None:
    now = time.monotonic()
    action = str(action)[:20]
    with _LOCK:
        _SENSITIVE_USER_ATTEMPTS.setdefault((action, int(user_id)), []).append(now)
        _SENSITIVE_IP_ATTEMPTS.setdefault((action, str(ip or "")), []).append(now)
        _trim(_SENSITIVE_USER_ATTEMPTS, 20000)
        _trim(_SENSITIVE_IP_ATTEMPTS, 20000)


def clear_sensitive_failures(user_id: int, action: str) -> None:
    """成功通过密码校验后清除该用户的失败计数；IP 维度保留，防止换号绕过。"""
    with _LOCK:
        _SENSITIVE_USER_ATTEMPTS.pop((str(action)[:20], int(user_id)), None)
