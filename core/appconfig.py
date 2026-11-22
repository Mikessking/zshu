#!/usr/bin/env python3
"""App 配置与最低版本策略。

只提供公开配置，不包含任何密钥；App 在登录前即可读取。
"""

import os
import re
from datetime import datetime, timezone

APP_NAME = "zshu"
API_VERSION = "v1"
MIN_APP_VERSION = os.environ.get("ZSHU_APP_MIN_VERSION", "0.1.0").strip() or "0.1.0"
LATEST_APP_VERSION = (
    os.environ.get("ZSHU_APP_LATEST_VERSION", MIN_APP_VERSION).strip() or MIN_APP_VERSION
)
UPDATE_URL = os.environ.get("ZSHU_APP_UPDATE_URL", "").strip()
PRIVACY_URL = "/privacy"
TERMS_URL = "/terms"
SUPPORT_URL = "/support"

# 深链配置：scheme 立即可用；Universal Links / App Links 需要域名与校验文件。
DEEP_LINK_SCHEME = (
    os.environ.get("ZSHU_DEEP_LINK_SCHEME", "zshu").strip().lower() or "zshu"
)
UNIVERSAL_LINK_HOST = (
    os.environ.get("ZSHU_UNIVERSAL_LINK_HOST", "").strip().lower().strip("/")
)
IOS_APP_ID = os.environ.get("ZSHU_IOS_APP_ID", "").strip()
ANDROID_PACKAGE = os.environ.get("ZSHU_ANDROID_PACKAGE", "").strip()
ANDROID_SHA256 = [
    item.strip().upper()
    for item in os.environ.get("ZSHU_ANDROID_SHA256", "").split(",")
    if item.strip()
]
DEEP_LINK_PATHS = ["/m/tianshu/*", "/me/*", "/login/*"]
DEEP_LINK_ROUTES = {
    "cast": "/m/tianshu/",
    "history": "/m/tianshu/history",
    "me": "/me",
    "login": "/login",
}


def _version_tuple(value: str):
    parts = re.findall(r"\d+", str(value or ""))[:4]
    if not parts:
        return None
    numbers = tuple(int(item) for item in parts)
    return numbers + (0,) * (4 - len(numbers))


def is_supported(version: str) -> bool:
    """客户端版本是否达到最低要求；空版本由调用方决定是否放行。"""
    current = _version_tuple(version)
    minimum = _version_tuple(MIN_APP_VERSION)
    if current is None or minimum is None:
        return False
    return current >= minimum


def deep_link() -> dict:
    return {
        "scheme": DEEP_LINK_SCHEME,
        "universal_link_host": UNIVERSAL_LINK_HOST,
        "paths": DEEP_LINK_PATHS,
        "routes": DEEP_LINK_ROUTES,
    }


def apple_app_site_association() -> dict:
    """iOS Universal Links 校验文件；未配置 App ID 时返回合法的空列表。"""
    details = []
    if IOS_APP_ID:
        details.append({
            "appIDs": [IOS_APP_ID],
            "components": [{"/": path} for path in DEEP_LINK_PATHS],
        })
    return {"applinks": {"details": details}}


def asset_links() -> list:
    """Android App Links 校验文件；未配置包名或指纹时返回空数组。"""
    if not ANDROID_PACKAGE or not ANDROID_SHA256:
        return []
    return [{
        "relation": ["delegate_permission/common.handle_all_urls"],
        "target": {
            "namespace": "android_app",
            "package_name": ANDROID_PACKAGE,
            "sha256_cert_fingerprints": ANDROID_SHA256,
        },
    }]


def payload() -> dict:
    from core.notify import push

    return {
        "ok": True,
        "app": {
            "name": APP_NAME,
            "api_version": API_VERSION,
            "min_version": MIN_APP_VERSION,
            "latest_version": LATEST_APP_VERSION,
            "update_url": UPDATE_URL,
            "privacy_url": PRIVACY_URL,
            "terms_url": TERMS_URL,
            "support_url": SUPPORT_URL,
        },
        "deep_link": deep_link(),
        "push": {"enabled": push.is_configured(), "providers": ["apns", "fcm"]},
        "server_time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
