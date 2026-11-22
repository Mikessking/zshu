#!/usr/bin/env python3
"""核心配置：项目路径、数据库位置与运行常量的唯一来源。

核心、公网子系统、业务模块、综合管理器都从这里取路径，不在各自文件里
硬编码绝对路径；环境变量仍然保留，便于用临时数据库和临时端口做自动化测试。
"""

import contextlib
import json
import os
import sqlite3
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("MEIHUA_DATA_DIR", BASE_DIR / "data"))
RUNTIME_DIR = Path(os.environ.get("MEIHUA_RUNTIME", BASE_DIR / "runtime"))
TLS_DIR = Path(os.environ.get("MEIHUA_TLS_DIR", RUNTIME_DIR / "tls"))
CERT_SOURCE_DIR = Path(
    os.environ.get("MEIHUA_CERT_SOURCE", BASE_DIR / "140证书")
)
MODULES_DIR = Path(os.environ.get("MEIHUA_MODULES_DIR", BASE_DIR / "modules"))
TOOLS_DIR = RUNTIME_DIR / "tools"

# 平台数据库：日志/设置、独立日志库、用户与会话。
DB_PATH = Path(os.environ.get("MEIHUA_DB", DATA_DIR / "logs.db"))
JOURNAL_DB_PATH = Path(os.environ.get("MEIHUA_LOG_DB", DATA_DIR / "journal.db"))
USER_DB_PATH = Path(os.environ.get("MEIHUA_USER_DB", DATA_DIR / "users.db"))
# 超管账户只存在 superadmin.vault；会话与一次性票据独立存放，不进入 users.db。
ADMIN_DB_PATH = Path(os.environ.get("MEIHUA_ADMIN_DB", DATA_DIR / "admins.db"))

# 迁移前的旧位置：仅用于一次性迁移与回滚，不再作为运行时默认值。
LEGACY_DB_PATH = BASE_DIR / "logs.db"
LEGACY_JOURNAL_DB_PATH = BASE_DIR / "journal.db"
LEGACY_USER_DB_PATH = BASE_DIR / "users.db"
LEGACY_RECORDS_DB_PATH = BASE_DIR / "records.db"

# 天枢模块数据库（模块自带数据，核心不得直接读写）。
TIANSHU_DIR = MODULES_DIR / "tianshu"
TIANSHU_DB_PATH = Path(
    os.environ.get("MEIHUA_RECORD_DB", TIANSHU_DIR / "data" / "tianshu.db")
)

# 内部 AI 模块数据库（仅服务端 AI 模块读写，不对客户端开放）。
AI_DB_PATH = Path(os.environ.get("MEIHUA_AI_DB", DATA_DIR / "ai.db"))

# 公网/网关子系统数据库。
NETWORK_DIR = BASE_DIR / "core" / "network"
NETWORK_DB_PATH = Path(
    os.environ.get("MEIHUA_NETWORK_DB", NETWORK_DIR / "data" / "network.db")
)

PORT = int(os.environ.get("MEIHUA_PORT", "8787"))
DEFAULT_PORT = 8787
HOST_ENV = os.environ.get("MEIHUA_HOST", "").strip()
MAX_LOG_ROWS = max(1000, int(os.environ.get("MEIHUA_LOG_MAX_ROWS", "200000")))
MAX_WORKERS = max(16, int(os.environ.get("MEIHUA_MAX_WORKERS", "128")))
TLS_HANDSHAKE_TIMEOUT = max(3, int(os.environ.get("MEIHUA_TLS_HANDSHAKE", "10")))

SESSION_COOKIE = "meihua_session"
ADMIN_COOKIE = "meihua_admin_session"
SINGLE_INSTANCE_MUTEX = os.environ.get(
    "MEIHUA_MUTEX", "Global\\TianshuServiceSingleton"
)
MONITOR_MUTEX = "Global\\TianshuMonitorSingleton"


def saved_port_from_db():
    """只返回 network.db 中保存的端口；没有配置时返回 None。"""
    try:
        path = NETWORK_DB_PATH
        if path.exists():
            # 显式关闭只读连接，避免 Windows 下句柄残留影响备份与目录替换。
            with contextlib.closing(sqlite3.connect(str(path), timeout=2)) as conn:
                row = conn.execute(
                    "SELECT value FROM config WHERE key = 'public'"
                ).fetchone()
            if row and row[0]:
                data = json.loads(row[0])
                port = int((data or {}).get("port") or 0)
                if 1 <= port <= 65535:
                    return port
    except Exception:
        pass
    return None


def load_saved_port() -> int:
    """读取 network.db 中保存的服务端口；数据库缺失时才使用环境变量。"""
    port = saved_port_from_db()
    if port is not None:
        return port
    env_value = os.environ.get("MEIHUA_PORT", "").strip()
    if env_value:
        try:
            port = int(env_value)
            if 1 <= port <= 65535:
                return port
        except ValueError:
            pass
    return DEFAULT_PORT


def apply_saved_port() -> int:
    """把保存端口应用到当前进程；启动服务与综合管理器时调用。"""
    global PORT
    PORT = load_saved_port()
    return PORT


def set_port(port) -> int:
    """更新当前进程端口；保存公网配置后调用，重启服务即生效。"""
    global PORT
    try:
        value = int(port)
    except (TypeError, ValueError):
        raise ValueError("端口必须是数字")
    if not (1 <= value <= 65535):
        raise ValueError("端口需在 1–65535 之间")
    PORT = value
    os.environ["MEIHUA_PORT"] = str(value)
    return PORT


def ensure_dirs() -> None:
    """创建运行所需目录；重复调用安全。"""
    for path in (
        DATA_DIR,
        RUNTIME_DIR,
        TLS_DIR,
        NETWORK_DB_PATH.parent,
        TIANSHU_DB_PATH.parent,
    ):
        try:
            path.mkdir(parents=True, exist_ok=True)
        except OSError:
            pass


def migrate_legacy_files() -> list:
    """把旧位置的数据库复制到新位置（只在目标不存在时复制）。

    只复制不删除，旧文件保留用于回滚；返回实际迁移的文件说明。
    """
    pairs = [
        (LEGACY_DB_PATH, DB_PATH),
        (LEGACY_JOURNAL_DB_PATH, JOURNAL_DB_PATH),
        (LEGACY_USER_DB_PATH, USER_DB_PATH),
        (LEGACY_RECORDS_DB_PATH, TIANSHU_DB_PATH),
    ]
    moved = []
    ensure_dirs()
    for source, target in pairs:
        try:
            if source.exists() and not target.exists() and source != target:
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(source.read_bytes())
                moved.append(str(source) + " -> " + str(target))
        except OSError:
            continue
    return moved
