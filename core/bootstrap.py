#!/usr/bin/env python3
"""平台基础初始化：目录、数据库迁移、平台表与数据注册表。

被 HTTP 服务启动、综合管理器与一键部署共同调用，保证三条入口
初始化出的数据结构一致。
"""

import sqlite3

from core import config
from core.logging import store as platform_log
from core.modules import registry as module_registry
from core.network import store as network_store
from core.settings import store as settings
from core.users import store as users


def init_platform() -> list:
    """建目录、迁移旧数据库、初始化平台表；返回迁移说明。"""
    migrated = config.migrate_legacy_files()
    platform_log.init_db()
    platform_log.migrate_legacy_logs()
    users.init_db()
    with settings.connect() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS page_views (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts INTEGER NOT NULL,
                path TEXT NOT NULL,
                ip TEXT NOT NULL DEFAULT '',
                user_agent TEXT NOT NULL DEFAULT '',
                device TEXT NOT NULL DEFAULT ''
            )
            """
        )
        conn.execute("CREATE INDEX IF NOT EXISTS idx_views_ts ON page_views(ts)")
        conn.execute("DELETE FROM page_views WHERE ts < ?", (int(__import__("time").time()) - 90 * 86400,))
    network_store.init_db()
    network_store.ensure_migrated()
    module_registry.init_data_registry()
    return migrated


def record_page_view(ip: str, user_agent: str, path: str = "/") -> None:
    """记录一次页面访问；失败不影响页面返回。"""
    try:
        with settings.connect() as conn:
            conn.execute(
                "INSERT INTO page_views (ts, path, ip, user_agent, device) VALUES (?, ?, ?, ?, ?)",
                (
                    int(__import__("time").time()),
                    (path or "/")[:200],
                    (ip or "")[:60],
                    (user_agent or "")[:300],
                    device_from_ua(user_agent),
                ),
            )
    except sqlite3.Error:
        pass


def device_from_ua(user_agent: str) -> str:
    ua = user_agent or ""
    if "iPhone" in ua or "iPad" in ua or "iPod" in ua:
        return "iOS"
    if "Android" in ua:
        return "Android"
    if "Windows" in ua:
        return "Windows"
    if "Mac OS X" in ua:
        return "macOS"
    if "Linux" in ua:
        return "Linux"
    return "其他"
