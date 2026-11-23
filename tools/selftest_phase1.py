#!/usr/bin/env python3
"""第一阶段平台化改造 · 本地模拟回归测试。

全部使用临时数据目录、临时数据库与临时端口（默认 8901），不触碰真实用户
数据，不绑定 80/443，不真实申请证书，不调用阿里云 ESA，不修改防火墙规则。

用法：
    python tools/selftest_phase1.py
退出码 0 表示全部通过。
"""

import http.client as http_client
import importlib.util
import json
import os
import plistlib
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TMP = Path(tempfile.mkdtemp(prefix="zshu_selftest_"))
PORT = int(os.environ.get("SELFTEST_PORT", "8901"))
BASE = "127.0.0.1"
ADMIN_USER = "rootadmin"
ADMIN_PASS = "Passw0rdX"

os.environ.update({
    "MEIHUA_DATA_DIR": str(TMP / "data"),
    "MEIHUA_DB": str(TMP / "data" / "logs.db"),
    "MEIHUA_LOG_DB": str(TMP / "data" / "journal.db"),
    "MEIHUA_USER_DB": str(TMP / "data" / "users.db"),
    "MEIHUA_RECORD_DB": str(TMP / "tianshu.db"),
    "MEIHUA_TIANYOU_DB": str(TMP / "tianyou.db"),
    "MEIHUA_AI_DB": str(TMP / "data" / "ai.db"),
    "MEIHUA_NETWORK_DB": str(TMP / "network.db"),
    "MEIHUA_RUNTIME": str(TMP / "runtime"),
    "MEIHUA_PORT": str(PORT),
    "MEIHUA_NO_MONITOR": "1",
    "MEIHUA_VAULT": str(TMP / "superadmin.vault"),
    "MEIHUA_VAULT_KEY": str(TMP / "superadmin.key"),
    "MEIHUA_TLS_DIR": str(TMP / "tls"),
    "MEIHUA_MUTEX": "Global\\ZshuSelftest-" + str(os.getpid()),
    "PYTHONIOENCODING": "utf-8",
})
sys.path.insert(0, str(ROOT))

RESULTS = []
PROC = None


def check(name, ok, detail=""):
    RESULTS.append((name, bool(ok), detail))
    print(("PASS  " if ok else "FAIL  ") + name + ((" · " + detail) if detail else ""))


def section(title):
    print("\n== " + title + " ==")


def http(method, path, data=None, cookie=None, headers=None):
    body = json.dumps(data).encode("utf-8") if data is not None else None
    hdrs = dict(headers or {})
    if body is not None:
        hdrs["Content-Type"] = "application/json"
    if cookie:
        hdrs["Cookie"] = cookie
    last_error = None
    for _ in range(2):
        conn = http_client.HTTPConnection(BASE, PORT, timeout=8)
        try:
            conn.request(method, path, body=body, headers=hdrs)
            resp = conn.getresponse()
            raw = resp.read()
            return resp.status, raw, dict(resp.getheaders())
        except (ConnectionAbortedError, ConnectionResetError, ConnectionRefusedError) as exc:
            # Windows 下短连接偶发 10053/10054；重试一次，避免误报。
            last_error = exc
            time.sleep(0.15)
        finally:
            conn.close()
    raise last_error


def json_of(result):
    try:
        return json.loads(result[1].decode("utf-8"))
    except Exception:
        return {}


def cookie_of(result):
    raw = result[2].get("Set-Cookie", "")
    return raw.split(";")[0] if raw else ""


def start_server():
    global PROC
    log_path = TMP / "server.log"
    log_file = open(log_path, "w", encoding="utf-8")
    PROC = subprocess.Popen(
        [sys.executable, "-u", "server.py"],
        cwd=str(ROOT),
        env=dict(os.environ),
        stdout=log_file,
        stderr=subprocess.STDOUT,
        text=True,
    )
    last_error = ""
    for _ in range(80):
        time.sleep(0.25)
        try:
            status, _, _ = http("GET", "/api/health")
            if status == 200:
                return True
        except Exception as exc:
            last_error = repr(exc)
            if PROC.poll() is not None:
                print(log_path.read_text(encoding="utf-8", errors="replace")[-1500:])
                return False
    print("最后一次健康检查错误：" + last_error)
    print(log_path.read_text(encoding="utf-8", errors="replace")[-2000:])
    stop_server()
    return False


def stop_server():
    global PROC
    if PROC is None:
        return
    try:
        if os.name == "nt":
            subprocess.run(
                ["taskkill", "/PID", str(PROC.pid), "/T", "/F"],
                capture_output=True,
                timeout=10,
            )
        else:
            PROC.terminate()
        PROC.wait(timeout=6)
    except Exception:
        try:
            PROC.kill()
        except Exception:
            pass
    PROC = None


def run(cmd, cwd=ROOT, env=None, timeout=120):
    return subprocess.run(
        cmd, cwd=str(cwd), env=env or dict(os.environ),
        capture_output=True, text=True, timeout=timeout,
    )


def latest_backup():
    folder = ROOT / "_backup"
    if not folder.exists():
        return None
    items = sorted(
        [
            p for p in folder.iterdir()
            if p.is_dir() and p.name.startswith("phase1-")
        ]
    )
    return items[-1] if items else None


def db_counts(path):
    import sqlite3

    if not path.exists():
        return {}
    try:
        with sqlite3.connect(path) as conn:
            tables = [
                row[0] for row in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
                )
            ]
            return {
                table: conn.execute('SELECT COUNT(*) FROM "' + table + '"').fetchone()[0]
                for table in tables
            }
    except Exception:
        return {}


def rename_with_retry(source, target, attempts: int = 10):
    """Windows 下模块目录可能被短暂占用，重试几次再失败。"""
    for attempt in range(attempts):
        try:
            os.rename(source, target)
            return
        except PermissionError:
            if attempt >= attempts - 1:
                raise
            time.sleep(0.2)


def tianyou_play_guess(cookie, tag):
    """用服务端返回的 low/high 做二分，最多 7 次猜中，返回最后一次响应。"""
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/games/guess/start",
        {"request_id": "start-" + tag}, cookie=cookie,
    )
    start_payload = json_of((status, raw, {}))
    session = start_payload.get("session") or {}
    if status != 200 or not session.get("id"):
        return status, start_payload, {}, "", {}
    state = session.get("state") or {}
    low = int(state.get("low") or 1)
    high = int(state.get("high") or 100)
    last_payload = {}
    last_rid = ""
    last_body = {}
    last_status = status
    for attempt in range(7):
        if attempt:
            # 天游对单用户操作有 350ms 最小间隔，自测按真实节奏提交。
            time.sleep(0.4)
        guess = (low + high) // 2
        last_rid = "act-" + tag + "-" + str(attempt)
        last_body = {
            "session_id": session.get("id"),
            "request_id": last_rid,
            "guess": guess,
        }
        last_status, raw, _ = http(
            "POST", "/api/v1/modules/tianyou/games/guess/action",
            last_body, cookie=cookie,
        )
        last_payload = json_of((last_status, raw, {}))
        session = last_payload.get("session") or {}
        state = session.get("state") or {}
        low = int(state.get("low") or low)
        high = int(state.get("high") or high)
        if session.get("status") != "active":
            break
    return last_status, start_payload, last_payload, last_rid, last_body


def raw_path_traversal():
    """用原始 socket 发送未规范化的路径，验证不会读到模块目录外文件。"""
    try:
        with socket.create_connection((BASE, PORT), timeout=5) as sock:
            sock.sendall(
                b"GET /m/tianshu/../module.json HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n"
            )
            data = sock.recv(200)
        return b" 404 " in data.split(b"\r\n", 1)[0] + b" "
    except Exception:
        return False


def main() -> int:
    global PORT
    from core import bootstrap, config
    from core.modules import registry as module_registry
    from core.network import gateway, public_access
    from core.network import store as network_store
    from core.network import firewall
    from core.network.providers import esa, tls as tls_provider
    from core.users import store as users

    section("1. 编译检查")
    compile_result = run(
        [sys.executable, "-m", "compileall", "-q", "core", "modules", "manager", "tools",
         "run.py", "server.py", "auth.py", "admin_vault.py", "tls_cert.py", "cert_renew.py",
         "esa_cache.py", "process_control.py",
         "tray_icon.py", "monitor.py", "service_entry.py", "deploy.py", "superadmin.py",
         "delete_superadmin.py", "manager_gui.py"]
    )
    check("python -m compileall 全部通过", compile_result.returncode == 0,
          (compile_result.stdout + compile_result.stderr)[-300:])

    section("2. 平台初始化与旧配置迁移")
    config.ensure_dirs()
    # 构造旧 settings 数据，验证一次性迁移
    with __import__("sqlite3").connect(config.DB_PATH) as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.executemany(
            "INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)",
            [
                ("network", json.dumps({"mode": "public", "enabled": True, "host": "old.example.com",
                                        "port": 8787, "protocol": "https"})),
                ("esa_cache", json.dumps({"site_id": "123456", "last_purge": 111})),
            ],
        )
    bootstrap.init_platform()
    migrated = network_store.load_json("public", {})
    check("旧 settings.network 迁移到 network.db",
          migrated.get("host") == "old.example.com" and migrated.get("protocol") == "https",
          str(migrated))
    esa_cfg = esa.load_config()
    check("旧 settings.esa_cache 迁移到 network.db", esa_cfg.get("site_id") == "123456")
    with __import__("sqlite3").connect(config.DB_PATH) as conn:
        legacy_keys = {
            row[0] for row in conn.execute("SELECT key FROM settings")
        }
    check("旧键保留只读兼容", {"network", "esa_cache"}.issubset(legacy_keys))

    # 恢复为测试用配置
    public_access.save_network_config(
        {"mode": "public", "enabled": False, "host": "", "port": PORT,
         "protocol": "http", "note": "selftest"},
        actor="selftest",
    )
    check("公网 URL/监听判定", public_access.build_public_url(
        {"host": "example.com", "port": 443, "protocol": "https"}) == "https://example.com")
    listen = public_access.listen_info(public_access.load_network_config(), "127.0.0.1", False)
    check("本机监听判定", listen.get("direct") is False and listen.get("needs_restart") is False)
    listen_mismatch = public_access.listen_info(
        public_access.load_network_config(), "127.0.0.1", False, PORT + 1
    )
    check("监听端口不一致会提示重启", listen_mismatch.get("needs_restart") is True,
          str(listen_mismatch.get("port")))

    # data_registry 必须清理已删除模块的陈旧记录
    with users.connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO data_registry "
            "(module_id, db_path, schema_version, views, permissions, updated_at) "
            "VALUES ('zzz_stale', '', '', '', '', 0)"
        )
    module_registry.init_data_registry()
    with users.connect() as conn:
        stale = conn.execute(
            "SELECT 1 FROM data_registry WHERE module_id = 'zzz_stale'"
        ).fetchone()
    check("data_registry 清理陈旧模块", stale is None)
    with users.connect() as conn:
        tianshu_row = conn.execute(
            "SELECT db_path FROM data_registry WHERE module_id = 'tianshu'"
        ).fetchone()
    check("data_registry 记录模块数据库", bool(tianshu_row and tianshu_row[0]))

    # 旧版超管占位行不能阻塞新超管用户名，并且可以安全清理。
    with users.connect() as conn:
        conn.execute(
            "INSERT OR REPLACE INTO users "
            "(username, username_lower, password_hash, salt, iterations, algorithm, created_at) "
            "VALUES ('legacyadmin', 'legacyadmin', '!vault-managed', '', 240000, 'vault-disabled', 0)"
        )
    check("旧版超管占位行不占用用户名",
          users.username_taken_by_user("legacyadmin") is False)
    users.purge_admin_rows()
    with users.connect() as conn:
        legacy_row = conn.execute(
            "SELECT 1 FROM users WHERE username_lower = 'legacyadmin'"
        ).fetchone()
    check("旧版超管占位行可被清理", legacy_row is None)

    fresh_root = TMP / "fresh_manager"
    fresh_script = TMP / "fresh_manager_init.py"
    fresh_script.write_text(
        "import os, sqlite3, sys\n"
        "fresh = r'" + str(fresh_root) + "'\n"
        "os.environ.update({\n"
        "  'MEIHUA_DATA_DIR': fresh + r'\\data',\n"
        "  'MEIHUA_DB': fresh + r'\\data\\logs.db',\n"
        "  'MEIHUA_LOG_DB': fresh + r'\\data\\journal.db',\n"
        "  'MEIHUA_USER_DB': fresh + r'\\data\\users.db',\n"
        "  'MEIHUA_ADMIN_DB': fresh + r'\\data\\admins.db',\n"
        "  'MEIHUA_RECORD_DB': fresh + r'\\tianshu.db',\n"
        "  'MEIHUA_NETWORK_DB': fresh + r'\\network.db',\n"
        "  'MEIHUA_RUNTIME': fresh + r'\\runtime',\n"
        "  'MEIHUA_TLS_DIR': fresh + r'\\runtime\\tls',\n"
        "  'MEIHUA_CERT_SOURCE': fresh + r'\\certs',\n"
        "  'MEIHUA_VAULT': fresh + r'\\superadmin.vault',\n"
        "  'MEIHUA_VAULT_KEY': fresh + r'\\superadmin.key',\n"
        "  'MEIHUA_PORT': '" + str(PORT) + "',\n"
        "  'MEIHUA_MUTEX': r'Global\\ZshuSelftestFresh',\n"
        "})\n"
        "sys.path.insert(0, r'" + str(ROOT) + "')\n"
        "from manager.modules import admin_account\n"
        "admin_account.prepare_storage()\n"
        "from core import config\n"
        "with sqlite3.connect(config.USER_DB_PATH) as conn:\n"
        "    exists = conn.execute(\"SELECT 1 FROM sqlite_master WHERE type='table' AND name='users'\").fetchone()\n"
        "print('users_table=' + str(bool(exists)))\n"
        "sys.exit(0 if exists else 1)\n",
        encoding="utf-8",
    )
    fresh_result = run([sys.executable, str(fresh_script)], timeout=90)
    check(
        "管理器首次启动会初始化用户表",
        fresh_result.returncode == 0 and "users_table=True" in fresh_result.stdout,
        (fresh_result.stdout + fresh_result.stderr)[-200:],
    )

    # 监控台必须读取 network.db，而不是旧 logs.db 键
    public_access.save_network_config(
        {"mode": "public", "enabled": False, "host": "monitor.example.com",
         "port": PORT, "protocol": "http", "note": "selftest"},
        actor="selftest",
    )
    from core.runtime import monitor as monitor_module

    check("监控台读取 network.db 配置",
          monitor_module.load_network_config().get("host") == "monitor.example.com")
    public_access.save_network_config(
        {"mode": "public", "enabled": False, "host": "", "port": PORT,
         "protocol": "http", "note": "selftest"},
        actor="selftest",
    )

    section("3. 认证、页面与 API")
    from core.auth import admin_sessions
    from core.auth import vault as admin_vault

    admin_vault.save_credentials(ADMIN_USER, ADMIN_PASS)
    vault_raw = admin_vault.VAULT_PATH.read_text(encoding="utf-8")
    check(
        "超管密码仅保存单向哈希",
        ADMIN_PASS not in vault_raw
        and '"hash"' in vault_raw
        and '"password"' not in vault_raw,
    )
    check(
        "超管凭证不绑定本机",
        not admin_vault.KEY_PATH.exists()
        and "不绑定本机" in str(admin_vault.status().get("protection") or ""),
        str(admin_vault.status().get("protection") or ""),
    )
    check(
        "超管错误密码被拒绝",
        not admin_vault.verify(ADMIN_USER, "WrongPass1"),
    )
    from core.auth.errors import AuthError

    try:
        users.register_user(ADMIN_USER, ADMIN_PASS)
        shadow_blocked = False
    except AuthError as exc:
        shadow_blocked = exc.status == 409
    check("普通注册不能占用超管用户名", shadow_blocked)

    if not start_server():
        check("临时服务启动", False, "无法监听端口 " + str(PORT))
        return report()

    check("临时服务启动", True)
    status, raw, _ = http("GET", "/api/health")
    check("/api/health", status == 200 and json_of((status, raw, {})).get("ok") is True)
    status, raw, _ = http("HEAD", "/api/health")
    check("HEAD /api/health 不返回正文", status == 200 and raw == b"", str(raw[:40]))

    status, raw, _ = http("GET", "/api/v1/modules")
    guest_ids = [m.get("id") for m in json_of((status, raw, {})).get("modules") or []]
    check("游客默认看不到需登录模块", "tianshu" not in guest_ids, str(guest_ids))
    status, raw, _ = http("GET", "/api/v1/modules?preview=1")
    preview = json_of((status, raw, {})).get("modules") or []
    check("游客预览可见锁定模块", any(
        m.get("id") == "tianshu" and m.get("locked") for m in preview
    ))

    status, raw, headers = http("POST", "/api/auth/register",
                                {"username": "alice01", "password": "Passw0rd"})
    check("普通用户注册", status == 201, str(status))
    status, raw, headers = http("POST", "/api/auth/login",
                                {"username": "alice01", "password": "Passw0rd"})
    user_cookie = cookie_of((status, raw, headers))
    check("普通用户登录", status == 200 and user_cookie.startswith("meihua_session="))

    status, raw, _ = http(
        "POST", "/api/v1/auth/register",
        {"username": "remote01", "password": "Passw0rd"},
        headers={"X-Forwarded-For": "8.8.8.8"},
    )
    check("公网 HTTP 不能通过 v1 注册", status == 403, str(status))

    status, raw, _ = http("GET", "/api/auth/me", cookie=user_cookie)
    check("普通用户会话 /api/auth/me", status == 200 and json_of((status, raw, {})).get("user", {}).get("username") == "alice01")

    status, raw, headers = http("GET", "/me", cookie=user_cookie)
    check("/me 可访问", status == 200)
    me_page = raw.decode("utf-8", "replace")
    me_topbar = me_page.split('<header class="topbar">', 1)[-1].split("</header>", 1)[0]
    check(
        "个人中心顶部只保留退出按钮",
        "天枢起卦" not in me_topbar
        and "问卦记录" not in me_topbar
        and "退出" in me_topbar,
    )
    check(
        "个人中心配色与登录页一致",
        "--bg:#f4f5f6" in me_page and "data-theme" in me_page and "--paper" not in me_page,
    )
    check("个人中心说明数据位于部署服务器", "数据保存在部署服务器" in me_page)
    status, raw, headers = http("GET", "/admin", cookie=user_cookie)
    check("普通用户访问 /admin 被拒绝", status == 403, str(status))
    status, raw, headers = http("GET", "/center")
    check("/center 302 → /me", status == 302 and headers.get("Location") == "/me")
    status, raw, headers = http("GET", "/index.html")
    check("/index.html 302 → /login",
          status == 302 and headers.get("Location") == "/login")
    status, raw, headers = http("GET", "/admin.html")
    check("/admin.html 302 → /admin", status == 302 and headers.get("Location") == "/admin")

    status, raw, headers = http("GET", "/")
    login_page = raw.decode("utf-8", "replace")
    check("游客首次进入只显示登录界面",
          status == 200 and "欢迎回来" in login_page and "模块中转预览" not in login_page)
    check("登录页已移除真人验证",
          "确认你是真人" not in login_page and "humanCheck" not in login_page)
    check("登录页数据位置文案指向部署服务器",
          "数据保存在部署服务器" in login_page and "数据保存在本机" not in login_page)
    status, raw, headers = http("GET", "/login")
    check("/login 登录界面可访问",
          status == 200 and b"<title>" in raw and "欢迎回来".encode("utf-8") in raw)
    status, raw, headers = http("GET", "/", cookie=user_cookie)
    check("已登录访问 / 302 → /me",
          status == 302 and headers.get("Location") == "/me", str(status))
    status, raw, headers = http("GET", "/login", cookie=user_cookie)
    check("已登录访问 /login 302 → /me",
          status == 302 and headers.get("Location") == "/me", str(status))
    status, raw, headers = http("GET", "/me")
    check("未登录访问 /me 302 → /", status == 302 and headers.get("Location") == "/")
    status, raw, headers = http("GET", "/m/tianshu/")
    check("游客访问天枢入口跳转登录页",
          status == 302 and headers.get("Location") == "/", str(status))
    status, raw, _ = http("GET", "/m/tianshu/", cookie=user_cookie)
    check("天枢入口 /m/tianshu/", status == 200 and b"<title>" in raw)
    status, raw, _ = http("GET", "/m/tianshu/history", cookie=user_cookie)
    check("天枢问卦记录页", status == 200)

    status, raw, _ = http("GET", "/api/v1/modules", cookie=user_cookie)
    modules = json_of((status, raw, {})).get("modules") or []
    check("/api/v1/modules 返回天枢", status == 200 and any(m.get("id") == "tianshu" for m in modules))

    with users.connect() as conn:
        legacy_admins = conn.execute(
            "SELECT COUNT(*) FROM users WHERE role = 'admin' OR algorithm LIKE 'vault%'"
        ).fetchone()[0]
    check("超管账户不进入用户库", int(legacy_admins or 0) == 0, str(legacy_admins))
    check("管理端会话独立存储", config.ADMIN_DB_PATH.exists())

    legacy_body = {
        "mode": "手动起卦", "question": "测试",
        "hexagram": "水雷屯", "detail": "坎上 震下 · 第 3 卦 · 初九",
        "vals": [9, 8, 8, 8, 7, 8],
    }
    status, raw, _ = http("POST", "/api/casts", legacy_body, cookie=user_cookie)
    check(
        "旧写入接口已下线",
        status == 410
        and json_of((status, raw, {})).get("code") == "legacy_cast_removed",
        str(status),
    )
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/casts", legacy_body, cookie=user_cookie
    )
    check("旧模块写入接口已下线", status == 410, str(status))
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast",
        {"mode": "number", "numbers": [7, 8], "question": "测试", "save": True},
        cookie=user_cookie,
    )
    first_record_id = (json_of((status, raw, {})).get("cast") or {}).get("record_id", 0)
    check("天枢写入问卦记录", status == 200 and first_record_id > 0, str(status))
    status, raw, _ = http("GET", "/api/casts", cookie=user_cookie)
    check("天枢读取问卦记录", status == 200 and json_of((status, raw, {})).get("total") == 1)

    section("3.1 App API 契约与 /cast")
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast",
        {"mode": "number", "numbers": [12, 27], "question": "契约测试"},
    )
    check("/cast 需要登录", status == 401, str(status))

    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast",
        {"mode": "number", "numbers": [12, 27], "question": "契约测试"},
        cookie=user_cookie,
    )
    payload = json_of((status, raw, {}))
    cast = payload.get("cast") or {}
    check("/cast 数字问卦返回 200", status == 200 and payload.get("ok") is True, str(status))
    check(
        "/cast 本卦正确",
        cast.get("ben", {}).get("name") == "雷火丰"
        and cast.get("ben", {}).get("order_no") == 55,
        str(cast.get("ben")),
    )
    check(
        "/cast 上下卦正确",
        cast.get("upper", {}).get("name") == "震"
        and cast.get("lower", {}).get("name") == "离",
    )
    check(
        "/cast 六爻结构完整",
        cast.get("vals") == [7, 8, 9, 7, 8, 8]
        and len(cast.get("lines") or []) == 6
        and len(cast.get("moving") or []) == 1
        and cast["moving"][0].get("name") == "九三",
    )
    check(
        "/cast 互错综正确",
        cast.get("hu", {}).get("name") == "泽风大过"
        and cast.get("bian", {}).get("name") == "震为雷"
        and cast.get("cuo", {}).get("name") == "风水涣"
        and cast.get("zong", {}).get("name") == "火山旅",
    )
    check(
        "/cast 体用与记录默认值",
        "体卦" in str(cast.get("tiyong") or "") and cast.get("record_id") == 0,
    )
    tiyong_detail = cast.get("tiyong_detail") or {}
    check(
        "/cast 结构化体用",
        tiyong_detail.get("relation", {}).get("label") == "体生用"
        and tiyong_detail.get("bian_relation", {}).get("label") == "体用比和"
        and tiyong_detail.get("multi") is False,
    )
    check(
        "/cast 上下卦展示字段",
        cast.get("upper", {}).get("symbol") == "☳"
        and cast.get("lower", {}).get("symbol") == "☲"
        and cast.get("lines_text") == "少阳、少阴、老阳、少阳、少阴、少阴"
        and cast.get("moving_text") == "九三",
    )
    check(
        "/cast 契约字段完整",
        {
            "time", "mode", "question", "vals", "ben", "upper", "lower", "lines",
            "moving", "hu", "bian", "cuo", "zong", "tiyong", "tiyong_detail",
            "lines_text", "moving_text", "detail", "record_id",
        }.issubset(cast.keys()),
    )

    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast",
        {"mode": "number", "numbers": [8, 8], "question": "边界测试"},
        cookie=user_cookie,
    )
    boundary_cast = json_of((status, raw, {})).get("cast") or {}
    check(
        "/cast 数字边界 8/8",
        status == 200
        and boundary_cast.get("ben", {}).get("name") == "坤为地"
        and boundary_cast.get("vals") == [8, 8, 8, 6, 8, 8]
        and boundary_cast.get("moving", [{}])[0].get("name") == "六四",
    )
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast",
        {"mode": "number", "numbers": [16, 16], "question": "循环边界"},
        cookie=user_cookie,
    )
    cycle_16 = json_of((status, raw, {})).get("cast") or {}
    check(
        "/cast 数字循环 16/16",
        status == 200
        and cycle_16.get("ben", {}).get("name") == "坤为地"
        and cycle_16.get("vals") == [8, 6, 8, 8, 8, 8]
        and cycle_16.get("moving", [{}])[0].get("name") == "六二",
        str(status) + " " + raw[:160].decode("utf-8", "replace"),
    )
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast",
        {"mode": "number", "numbers": [6, 6], "question": "动爻边界"},
        cookie=user_cookie,
    )
    cycle_6 = json_of((status, raw, {})).get("cast") or {}
    check(
        "/cast 数字循环 6/6",
        status == 200
        and cycle_6.get("ben", {}).get("name") == "坎为水"
        and cycle_6.get("vals") == [8, 7, 8, 8, 7, 6]
        and cycle_6.get("moving", [{}])[0].get("name") == "上六",
        str(status) + " " + raw[:160].decode("utf-8", "replace"),
    )
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast",
        {"mode": "number", "numbers": [1000000001, 1]},
        cookie=user_cookie,
    )
    check(
        "/cast 拒绝超大数字",
        status == 400 and json_of((status, raw, {})).get("code") == "bad_request",
        str(status),
    )

    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast", {"mode": "random"}, cookie=user_cookie
    )
    random_cast = json_of((status, raw, {})).get("cast") or {}
    check(
        "/cast 随机抽卦",
        status == 200
        and len(random_cast.get("vals") or []) == 6
        and all(value in (6, 7, 8, 9) for value in random_cast.get("vals") or [])
        and len(random_cast.get("moving") or []) == 1,
    )

    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast", {"mode": "coin"}, cookie=user_cookie
    )
    coin_cast = json_of((status, raw, {})).get("cast") or {}
    check(
        "/cast 铜钱摇卦",
        status == 200
        and len(coin_cast.get("vals") or []) == 6
        and all(value in (6, 7, 8, 9) for value in coin_cast.get("vals") or []),
    )

    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast", {"mode": "manual"}, cookie=user_cookie
    )
    check("/cast 拒绝未知模式", status == 400, str(status))
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast",
        {"mode": "number", "numbers": [0, 27]}, cookie=user_cookie,
    )
    check("/cast 拒绝非法数字", status == 400, str(status))

    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast",
        {"mode": "number", "numbers": [12, 27], "save": True}, cookie=user_cookie,
    )
    saved = json_of((status, raw, {})).get("cast") or {}
    check(
        "/cast save 写入问卦记录",
        status == 200 and saved.get("record_id", 0) > 0,
        str(saved.get("record_id")),
    )
    status, raw, _ = http("GET", "/api/casts", cookie=user_cookie)
    saved_payload = json_of((status, raw, {}))
    saved_record = next(
        (item for item in saved_payload.get("casts") or []
         if item.get("id") == saved.get("record_id")),
        {},
    )
    check("/cast 与 H5 记录同源", saved_payload.get("total") == 2)
    check("/cast save 保留原始空问题", saved_record.get("question") == "", str(saved_record))

    status, raw, _ = http(
        "GET", "/api/v1/modules/tianshu/ai/divination/quota", cookie=user_cookie
    )
    check("AI 额度接口", status == 200 and "daily_limit" in json_of((status, raw, {})),
          str(status) + " " + raw[:120].decode("utf-8", "replace"))

    status, raw, _ = http(
        "GET", "/api/v1/modules/tianshu/ai/prompt-template", cookie=user_cookie
    )
    check(
        "AI 提示词只读网关",
        status == 200 and isinstance(json_of((status, raw, {})).get("template"), str),
        str(status),
    )

    for legacy_path, legacy_method in (
        ("/api/ai/divination/quota", "GET"),
        ("/api/ai/divination", "POST"),
        ("/api/prompt-template", "GET"),
    ):
        status, raw, _ = http(legacy_method, legacy_path, cookie=user_cookie)
        payload = json_of((status, raw, {}))
        check(
            "旧 AI 接口已下线 · " + legacy_path,
            status == 410 and payload.get("code") == "legacy_ai_removed",
            str(status),
        )

    status, raw, _ = http("GET", "/api/v1/ai/divination/quota", cookie=user_cookie)
    check("内部 AI 模块无对外路由", status == 404, str(status))

    status, raw, _ = http("GET", "/core/ai/service.py")
    check("AI 模块文件不可直接访问", status == 404, str(status))

    from core.ai import prompt as ai_prompt

    check(
        "AI 提示词渲染",
        ai_prompt.render(
            "卦 {ben_name} · 动 {moving}", {"ben_name": "雷火丰", "moving": "九三"}
        ) == "卦 雷火丰 · 动 九三",
    )
    check(
        "AI 提示词未知占位保留",
        ai_prompt.render("{ben_name} {unknown}", {"ben_name": "乾"}) == "乾 {unknown}",
    )

    status, raw, _ = http("GET", "/api/v1/me/preferences", cookie=user_cookie)
    check("个人偏好读取", status == 200 and "prefs" in json_of((status, raw, {})))
    status, raw, _ = http("POST", "/api/v1/me/preferences",
                          {"theme": "dark", "language": "zh-CN"}, cookie=user_cookie)
    check("个人偏好保存", status == 200 and json_of((status, raw, {})).get("prefs", {}).get("theme") == "dark")
    status, raw, _ = http(
        "GET", "/api/v1/me/preferences", cookie=user_cookie,
        headers={"X-Forwarded-For": "8.8.8.8"},
    )
    check("偏好接口强制 HTTPS", status == 403, str(status))
    status, raw, _ = http(
        "GET", "/api/v1/me/preferences", cookie=user_cookie,
        headers={"CF-Connecting-IP": "8.8.8.8"},
    )
    check("Cloudflare 头不被当作本机请求", status == 403, str(status))
    status, raw, _ = http(
        "GET", "/api/v1/me/preferences", cookie=user_cookie,
        headers={
            "CF-Connecting-IP": "8.8.8.8",
            "X-Forwarded-For": "8.8.8.8",
            "X-Forwarded-Proto": "https",
        },
    )
    check("Cloudflare Tunnel 代理请求可用", status == 200, str(status))

    status, raw, _ = http("POST", "/api/v1/auth/login",
                          {"username": "alice01", "password": "Passw0rd",
                           "client": "app", "device_id": "selftest-device"})
    token_payload = json_of((status, raw, {}))
    access_token = token_payload.get("access_token", "")
    refresh_token = token_payload.get("refresh_token", "")
    check("App Token 登录", status == 200 and bool(access_token) and bool(refresh_token))
    status, raw, _ = http("GET", "/api/auth/me", headers={"Authorization": "Bearer " + access_token})
    check("Bearer Token 认证", status == 200 and json_of((status, raw, {})).get("user", {}).get("username") == "alice01")
    status, raw, _ = http("POST", "/api/v1/auth/refresh", {"refresh_token": refresh_token})
    refreshed = json_of((status, raw, {}))
    check("刷新令牌轮换", status == 200 and refreshed.get("access_token") and refreshed.get("refresh_token") != refresh_token)
    with __import__("sqlite3").connect(config.USER_DB_PATH) as conn:
        ttl_row = conn.execute(
            "SELECT created_at, expires_at, refresh_expires_at FROM sessions "
            "WHERE refresh_hash != '' ORDER BY id DESC LIMIT 1"
        ).fetchone()
    check(
        "刷新令牌 30 天且访问令牌 7 天",
        bool(ttl_row)
        and ttl_row[1] - ttl_row[0] == 7 * 86400
        and ttl_row[2] - ttl_row[0] == 30 * 86400,
        str(ttl_row),
    )
    status, raw, _ = http("POST", "/api/v1/auth/logout", headers={
        "Authorization": "Bearer " + str(refreshed.get("access_token") or "")
    })
    check("Token 退出", status == 200)
    status, raw, _ = http("GET", "/api/auth/me", headers={
        "Authorization": "Bearer " + str(refreshed.get("access_token") or "")
    })
    check("退出后 Token 失效", status == 401)

    section("3.2 App 配置、改密、注销与合规页面")
    status, raw, _ = http("GET", "/api/v1/app/config")
    app_payload = json_of((status, raw, {}))
    app_cfg = app_payload.get("app") or {}
    check(
        "App 配置接口",
        status == 200
        and app_cfg.get("min_version") == "0.1.0"
        and app_cfg.get("privacy_url") == "/privacy"
        and app_cfg.get("terms_url") == "/terms"
        and app_cfg.get("support_url") == "/support",
    )
    status, raw, _ = http(
        "GET", "/api/v1/modules", headers={"X-App-Version": "0.0.1"}
    )
    check(
        "旧 App 版本被拒绝",
        status == 426
        and json_of((status, raw, {})).get("code") == "app_upgrade_required",
        str(status),
    )
    status, raw, _ = http(
        "GET", "/api/v1/app/config", headers={"X-App-Version": "0.0.1"}
    )
    check("旧版本仍可读取 App 配置", status == 200, str(status))
    status, raw, _ = http(
        "GET", "/api/v1/modules", headers={"X-App-Version": "0.1.0"}
    )
    check("最低版本可访问", status == 200, str(status))

    for path, text in (
        ("/privacy", "隐私政策"),
        ("/terms", "服务条款"),
        ("/support", "帮助与支持"),
    ):
        status, raw, _ = http("GET", path)
        check("合规页面 " + path, status == 200 and text.encode("utf-8") in raw)
    status, raw, _ = http("GET", "/legal/legal.css")
    check("合规页面样式", status == 200 and b"--bg" in raw)

    status, raw, _ = http(
        "POST", "/api/auth/register", {"username": "pwapp01", "password": "Passw0rd"}
    )
    check("改密测试用户注册", status == 201, str(status))
    status, raw, _ = http(
        "POST", "/api/v1/auth/login",
        {"username": "pwapp01", "password": "Passw0rd",
         "client": "app", "device_id": "pw-device"},
    )
    pw_login = json_of((status, raw, {}))
    old_pw_access = pw_login.get("access_token", "")
    pw_user_id = (pw_login.get("user") or {}).get("id", 0)
    check("改密测试 App 登录", status == 200 and bool(old_pw_access), str(status))

    status, raw, _ = http(
        "POST", "/api/v1/auth/password",
        {"old_password": "Passw0rd", "new_password": "NewPassw0rd1",
         "device_id": "pw-device"},
        headers={"Authorization": "Bearer " + old_pw_access},
    )
    changed = json_of((status, raw, {}))
    new_pw_access = changed.get("access_token", "")
    new_pw_refresh = changed.get("refresh_token", "")
    check(
        "App 改密返回新 Token",
        status == 200
        and changed.get("client") == "app"
        and bool(new_pw_access)
        and bool(new_pw_refresh),
        str(status),
    )
    status, raw, _ = http(
        "GET", "/api/auth/me",
        headers={"Authorization": "Bearer " + old_pw_access},
    )
    check("App 改密后旧 Token 失效", status == 401, str(status))
    status, raw, _ = http(
        "GET", "/api/auth/me",
        headers={"Authorization": "Bearer " + new_pw_access},
    )
    check("App 改密后新 Token 可用", status == 200, str(status))
    status, raw, _ = http(
        "POST", "/api/v1/auth/refresh", {"refresh_token": new_pw_refresh}
    )
    refreshed_pw = json_of((status, raw, {}))
    check(
        "App 改密后刷新 Token",
        status == 200
        and bool(refreshed_pw.get("access_token"))
        and refreshed_pw.get("refresh_token") != new_pw_refresh,
    )
    status, raw, _ = http(
        "POST", "/api/auth/login", {"username": "pwapp01", "password": "Passw0rd"}
    )
    check("App 改密后旧密码不可登录", status == 401, str(status))
    status, raw, _ = http(
        "POST", "/api/auth/login", {"username": "pwapp01", "password": "NewPassw0rd1"}
    )
    check("App 改密后新密码可登录", status == 200, str(status))

    current_pw_access = str(refreshed_pw.get("access_token") or "")
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast",
        {"mode": "number", "numbers": [12, 27], "save": True},
        headers={"Authorization": "Bearer " + current_pw_access},
    )
    check(
        "注销前写入模块数据",
        status == 200
        and (json_of((status, raw, {})).get("cast") or {}).get("record_id", 0) > 0,
        str(status),
    )
    status, raw, _ = http(
        "POST", "/api/v1/me/delete",
        {"password": "WrongPass1", "confirm": "DELETE"},
        headers={"Authorization": "Bearer " + current_pw_access},
    )
    check("注销拒绝错误密码", status == 400, str(status))
    status, raw, _ = http(
        "POST", "/api/v1/me/delete",
        {"password": "NewPassw0rd1", "confirm": "WRONG"},
        headers={"Authorization": "Bearer " + current_pw_access},
    )
    check("注销拒绝错误确认", status == 400, str(status))
    status, raw, _ = http(
        "POST", "/api/v1/me/delete",
        {"password": "NewPassw0rd1", "confirm": "DELETE"},
    )
    check("注销需要登录", status == 401, str(status))
    status, raw, _ = http(
        "POST", "/api/v1/me/delete",
        {"password": "NewPassw0rd1", "confirm": "DELETE"},
        headers={"Authorization": "Bearer " + current_pw_access},
    )
    check(
        "账号注销成功",
        status == 200 and json_of((status, raw, {})).get("ok") is True,
        str(status),
    )
    status, raw, _ = http(
        "GET", "/api/auth/me",
        headers={"Authorization": "Bearer " + current_pw_access},
    )
    check("注销后 Token 失效", status == 401, str(status))
    status, raw, _ = http(
        "POST", "/api/auth/login", {"username": "pwapp01", "password": "NewPassw0rd1"}
    )
    check("注销后无法登录", status == 401, str(status))
    check("注销后用户已删除", users.get_user_by_username("pwapp01") is None)
    from core.ai import store as ai_store
    from modules.tianshu import store as tianshu_store

    ai_store.ensure_db()
    with ai_store.connect() as conn:
        ai_rows = conn.execute(
            "SELECT COUNT(*) FROM ai_usage WHERE user_id = ?", (pw_user_id,)
        ).fetchone()[0]
    check(
        "注销清理模块与 AI 数据",
        tianshu_store.list_records(pw_user_id) == [] and int(ai_rows or 0) == 0,
    )

    status, raw, _ = http(
        "POST", "/api/auth/register", {"username": "pwweb01", "password": "Passw0rd"}
    )
    check("网页改密测试用户注册", status == 201, str(status))
    status, raw, headers = http(
        "POST", "/api/auth/login", {"username": "pwweb01", "password": "Passw0rd"}
    )
    old_web_cookie = cookie_of((status, raw, headers))
    check("网页改密测试登录", status == 200 and bool(old_web_cookie))
    status, raw, headers = http(
        "POST", "/api/auth/password",
        {"old_password": "Passw0rd", "new_password": "NewPassw0rd1"},
        cookie=old_web_cookie,
    )
    new_web_cookie = cookie_of((status, raw, headers))
    check("网页改密仍返回 Cookie", status == 200 and bool(new_web_cookie), str(status))
    status, raw, _ = http("GET", "/api/auth/me", cookie=old_web_cookie)
    check("网页改密后旧 Cookie 失效", status == 401, str(status))
    status, raw, _ = http("GET", "/api/auth/me", cookie=new_web_cookie)
    check("网页改密后新 Cookie 可用", status == 200, str(status))

    section("3.3 会话设备、记录分页与账号找回")
    status, raw, _ = http(
        "GET", "/api/v1/modules/tianshu/casts?limit=1&offset=0", cookie=user_cookie
    )
    page = json_of((status, raw, {}))
    check(
        "问卦记录分页",
        status == 200
        and len(page.get("casts") or []) == 1
        and page.get("offset") == 0
        and page.get("has_more") is True,
        str(status) + " " + raw[:120].decode("utf-8", "replace"),
    )
    saved_id = saved.get("record_id", 0)
    status, raw, _ = http(
        "GET", "/api/v1/modules/tianshu/casts/" + str(saved_id), cookie=user_cookie
    )
    check(
        "问卦记录详情",
        status == 200
        and (json_of((status, raw, {})).get("record") or {}).get("id") == saved_id,
        str(status),
    )
    status, raw, _ = http(
        "DELETE", "/api/v1/modules/tianshu/casts/" + str(saved_id), cookie=user_cookie
    )
    check(
        "删除单条问卦记录",
        status == 200 and json_of((status, raw, {})).get("deleted") == 1,
        str(status),
    )
    status, raw, _ = http(
        "GET", "/api/v1/modules/tianshu/casts/" + str(saved_id), cookie=user_cookie
    )
    check(
        "删除后记录不存在",
        status == 404 and json_of((status, raw, {})).get("code") == "not_found",
        str(status),
    )

    status, raw, _ = http("GET", "/api/v1/me/sessions")
    check(
        "未登录设备列表返回统一错误码",
        status == 401 and json_of((status, raw, {})).get("code") == "unauthorized",
        str(status),
    )

    status, raw, _ = http(
        "POST", "/api/v1/auth/login",
        {"username": "pwweb01", "password": "NewPassw0rd1",
         "client": "app", "device_id": "device-a"},
    )
    tok_a = json_of((status, raw, {})).get("access_token", "")
    status, raw, _ = http(
        "POST", "/api/v1/auth/login",
        {"username": "pwweb01", "password": "NewPassw0rd1",
         "client": "app", "device_id": "device-b"},
    )
    login_b = json_of((status, raw, {}))
    tok_b = login_b.get("access_token", "")
    check("双设备 App 登录", bool(tok_a) and bool(tok_b) and bool(login_b.get("refresh_token")))

    status, raw, _ = http(
        "GET", "/api/v1/me/sessions", headers={"Authorization": "Bearer " + tok_b}
    )
    sessions_payload = json_of((status, raw, {}))
    session_items = sessions_payload.get("sessions") or []
    app_items = [item for item in session_items if item.get("client") == "app"]
    current = next((item for item in session_items if item.get("current")), {})
    device_a_item = next(
        (item for item in app_items if item.get("device_id") == "device-a"), {}
    )
    check(
        "设备列表标记当前会话",
        status == 200
        and len(app_items) == 2
        and current.get("device_id") == "device-b",
        str(status) + " " + raw[:160].decode("utf-8", "replace"),
    )

    status, raw, _ = http(
        "POST", "/api/v1/auth/refresh",
        {"refresh_token": login_b.get("refresh_token", "")},
    )
    tok_b2 = json_of((status, raw, {})).get("access_token", "")
    status, raw, _ = http(
        "GET", "/api/v1/me/sessions", headers={"Authorization": "Bearer " + tok_b2}
    )
    refreshed_current = next(
        (item for item in json_of((status, raw, {})).get("sessions") or []
         if item.get("current")),
        {},
    )
    check(
        "刷新令牌保留设备标识",
        status == 200 and refreshed_current.get("device_id") == "device-b",
        str(status) + " " + raw[:160].decode("utf-8", "replace"),
    )

    status, raw, _ = http(
        "POST", "/api/v1/me/sessions/revoke",
        {"session_id": device_a_item.get("id", 0)},
        headers={"Authorization": "Bearer " + tok_b2},
    )
    check("指定设备下线", status == 200 and json_of((status, raw, {})).get("revoked") == 1,
          str(status) + " " + raw[:120].decode("utf-8", "replace"))
    status, raw, _ = http("GET", "/api/auth/me", headers={"Authorization": "Bearer " + tok_a})
    check("被下线设备 Token 失效", status == 401, str(status))

    status, raw, _ = http(
        "POST", "/api/v1/auth/login",
        {"username": "pwweb01", "password": "NewPassw0rd1",
         "client": "app", "device_id": "device-c"},
    )
    tok_c = json_of((status, raw, {})).get("access_token", "")
    status, raw, _ = http(
        "POST", "/api/v1/me/sessions/revoke",
        {"all": True, "keep_current": True},
        headers={"Authorization": "Bearer " + tok_b2},
    )
    check("一键下线其他设备", status == 200 and json_of((status, raw, {})).get("revoked", 0) >= 1,
          str(status) + " " + raw[:120].decode("utf-8", "replace"))
    status, raw, _ = http("GET", "/api/auth/me", headers={"Authorization": "Bearer " + tok_c})
    check("其他设备已退出", status == 401, str(status))
    status, raw, _ = http("GET", "/api/auth/me", headers={"Authorization": "Bearer " + tok_b2})
    check("保留当前设备登录", status == 200, str(status))
    status, raw, _ = http(
        "POST", "/api/v1/me/sessions/revoke", {"all": True, "keep_current": False},
        headers={"Authorization": "Bearer " + tok_b2},
    )
    check("退出全部设备", status == 200 and json_of((status, raw, {})).get("revoked") == 1,
          str(status))
    status, raw, _ = http("GET", "/api/auth/me", headers={"Authorization": "Bearer " + tok_b2})
    check("全部退出后当前 Token 失效", status == 401, str(status))

    status, raw, _ = http(
        "POST", "/api/auth/register", {"username": "recov01", "password": "Passw0rd"}
    )
    check("找回测试用户注册", status == 201, str(status))
    status, raw, _ = http(
        "POST", "/api/v1/auth/recovery",
        {"username": "recov01", "contact": "13800000000", "note": "忘记密码"},
    )
    check("账号找回申请已提交", status == 200 and json_of((status, raw, {})).get("ok") is True,
          str(status))
    status, raw, _ = http("POST", "/api/v1/auth/recovery", {"username": "recov01"})
    check(
        "找回申请需要联系方式",
        status == 400 and json_of((status, raw, {})).get("code") == "bad_request",
        str(status),
    )
    status, raw, _ = http(
        "POST", "/api/v1/auth/recovery",
        {"username": "nobody9999", "contact": "nobody@example.com"},
    )
    check("找回申请不暴露账号是否存在", status == 200, str(status))

    section("3.4 OpenAPI、推送、深链与离线同步")
    status, raw, _ = http("GET", "/api/v1/openapi.json")
    openapi_spec = json_of((status, raw, {}))
    openapi_paths = openapi_spec.get("paths") or {}
    check(
        "OpenAPI 描述可访问",
        status == 200 and str(openapi_spec.get("openapi", "")).startswith("3."),
        str(status),
    )
    check(
        "OpenAPI 覆盖推送与离线同步",
        "/api/v1/me/push/register" in openapi_paths
        and "/api/v1/modules/tianshu/casts/sync" in openapi_paths,
    )
    status, raw, _ = http("GET", "/api/v1/app/config")
    app_cfg = json_of((status, raw, {}))
    check(
        "App 配置包含深链与推送",
        status == 200
        and (app_cfg.get("deep_link") or {}).get("scheme") == "zshu"
        and "apns" in (app_cfg.get("push") or {}).get("providers", []),
        str(status),
    )
    status, raw, _ = http("GET", "/.well-known/apple-app-site-association")
    check(
        "Universal Links 校验文件",
        status == 200 and "applinks" in json_of((status, raw, {})),
        str(status),
    )
    status, raw, _ = http("GET", "/.well-known/assetlinks.json")
    check(
        "Android App Links 校验文件",
        status == 200 and isinstance(json_of((status, raw, {})), list),
        str(status),
    )

    status, raw, _ = http(
        "POST", "/api/v1/auth/login",
        {"username": "alice01", "password": "Passw0rd",
         "client": "app", "device_id": "push-device"},
    )
    alice_app = json_of((status, raw, {})).get("access_token", "")
    check("推送测试 App 登录", status == 200 and bool(alice_app), str(status))
    push_headers = {"Authorization": "Bearer " + alice_app}
    status, raw, _ = http(
        "POST", "/api/v1/me/push/register",
        {"token": "apns-test-token-0123456789", "platform": "ios",
         "device_id": "push-device", "app_version": "0.1.0"},
        headers=push_headers,
    )
    check(
        "登记推送令牌",
        status == 200 and json_of((status, raw, {})).get("provider_configured") is False,
        str(status) + " " + raw[:120].decode("utf-8", "replace"),
    )
    status, raw, _ = http(
        "POST", "/api/v1/me/push/register",
        {"token": "bad-token-0000", "platform": "windows"},
        headers=push_headers,
    )
    check(
        "推送平台校验",
        status == 400 and json_of((status, raw, {})).get("code") == "bad_request",
        str(status),
    )
    status, raw, _ = http("GET", "/api/v1/me/push", headers=push_headers)
    push_payload = json_of((status, raw, {}))
    first_device = (push_payload.get("devices") or [{}])[0]
    check(
        "推送设备列表脱敏",
        status == 200 and push_payload.get("total") == 1
        and "…" in str(first_device.get("token", "")),
        str(status) + " " + raw[:160].decode("utf-8", "replace"),
    )
    status, raw, _ = http(
        "DELETE", "/api/v1/me/push/register",
        {"token": "apns-test-token-0123456789"},
        headers=push_headers,
    )
    check(
        "注销推送令牌",
        status == 200 and json_of((status, raw, {})).get("deleted") == 1,
        str(status),
    )
    status, raw, _ = http(
        "POST", "/api/v1/me/push/register",
        {"token": "fcm-test-token-9876543210", "platform": "android",
         "device_id": "android-device", "app_version": "0.1.0"},
        headers=push_headers,
    )
    check("登记 Android FCM 令牌", status == 200, str(status))
    status, raw, _ = http("GET", "/api/v1/me/push", headers=push_headers)
    android_device = (json_of((status, raw, {})).get("devices") or [{}])[0]
    check(
        "Android 令牌平台正确",
        status == 200 and android_device.get("platform") == "android",
        str(status) + " " + raw[:120].decode("utf-8", "replace"),
    )
    status, raw, _ = http(
        "DELETE", "/api/v1/me/push/register",
        {"token": "fcm-test-token-9876543210"},
        headers=push_headers,
    )
    check("注销 Android 令牌", status == 200, str(status))

    status, raw, _ = http(
        "GET", "/api/v1/modules/tianshu/casts/sync?since=0", cookie=user_cookie
    )
    sync_payload = json_of((status, raw, {}))
    sync_cursor = sync_payload.get("server_time", 0)
    check(
        "离线同步返回游标",
        status == 200 and isinstance(sync_payload.get("casts"), list)
        and sync_cursor > 0,
        str(status) + " " + raw[:120].decode("utf-8", "replace"),
    )
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianshu/cast",
        {"mode": "number", "numbers": [5, 6], "save": True},
        cookie=user_cookie,
    )
    new_record = (json_of((status, raw, {})).get("cast") or {}).get("record_id", 0)
    check("离线同步前写入记录", status == 200 and new_record > 0, str(status))
    status, raw, _ = http(
        "GET",
        "/api/v1/modules/tianshu/casts/sync?since=" + str(sync_cursor),
        cookie=user_cookie,
    )
    delta = json_of((status, raw, {}))
    check(
        "离线同步返回新增记录",
        status == 200
        and any(item.get("id") == new_record for item in delta.get("casts") or []),
        str(status) + " " + raw[:160].decode("utf-8", "replace"),
    )
    delta_cursor = delta.get("server_time", 0)
    time.sleep(0.02)
    status, raw, _ = http(
        "DELETE", "/api/v1/modules/tianshu/casts/" + str(new_record), cookie=user_cookie
    )
    status, raw, _ = http(
        "GET",
        "/api/v1/modules/tianshu/casts/sync?since=" + str(delta_cursor),
        cookie=user_cookie,
    )
    after_delete = json_of((status, raw, {}))
    check(
        "离线同步返回删除墓碑",
        status == 200 and new_record in (after_delete.get("deleted") or []),
        str(status) + " " + raw[:160].decode("utf-8", "replace"),
    )

    section("3.5 客户端配置脚本与推送 relay")
    relay_spec = importlib.util.spec_from_file_location(
        "zshu_push_relay_selftest", ROOT / "tools" / "push_relay.py"
    )
    relay = importlib.util.module_from_spec(relay_spec)
    relay_spec.loader.exec_module(relay)
    relay_body = b'{"provider":"apns"}'
    relay_sig = relay.sign(relay_body, "selftest-secret")
    check("relay 签名可校验", relay.verify_signature(relay_sig, relay_body, "selftest-secret"))
    check("relay 拒绝错误签名", not relay.verify_signature("sha256=bad", relay_body, "selftest-secret"))
    apns_payload = json.loads(relay.build_apns_payload({
        "title": "标题",
        "body": "内容",
        "data": {"deep_link": "zshu://history", "count": 2},
    }).decode("utf-8"))
    check(
        "relay APNs 载荷包含深链",
        apns_payload["aps"]["alert"]["title"] == "标题"
        and apns_payload["deep_link"] == "zshu://history"
        and apns_payload["count"] == "2",
    )
    check(
        "relay FCM data 字符串化",
        relay.normalize_data({"n": 2, "flag": True}) == {"n": "2", "flag": "true"},
    )

    ios_copy = TMP / "ios_config_test"
    shutil.copytree(ROOT / "clients" / "ios", ios_copy, dirs_exist_ok=True)
    configured = subprocess.run(
        [
            sys.executable,
            str(ios_copy / "scripts" / "configure.py"),
            "--domain", "app.example.com",
            "--bundle-id", "com.example.zshu",
            "--team-id", "ABCDE12345",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=60,
    )
    info = plistlib.loads((ios_copy / "Zshu" / "Info.plist").read_bytes())
    entitlements = plistlib.loads((ios_copy / "Zshu" / "Zshu.entitlements").read_bytes())
    project_text = (ios_copy / "project.yml").read_text(encoding="utf-8")
    check(
        "iOS 配置脚本写入域名",
        configured.returncode == 0
        and info.get("ZshuBaseURL") == "https://app.example.com"
        and info.get("ZshuUniversalLinkHost") == "app.example.com",
        configured.stdout[-200:] + configured.stderr[-200:],
    )
    check(
        "iOS 配置脚本写入关联域名",
        entitlements.get("com.apple.developer.associated-domains")
        == ["applinks:app.example.com"],
    )
    check(
        "iOS 配置脚本写入 Bundle ID 与 Team",
        "com.example.zshu" in project_text and "ABCDE12345" in project_text,
    )

    status, raw, _ = http("POST", "/api/auth/login", {"username": ADMIN_USER, "password": ADMIN_PASS})
    check("管理员不能通过门户登录", status == 403, str(status))
    status, raw, _ = http("POST", "/api/admin/auth/login",
                          {"username": ADMIN_USER, "password": ADMIN_PASS})
    check("网页管理端取消直接登录", status == 403, str(status))
    status, raw, _ = http("GET", "/admin")
    check("未持票据访问 /admin 被拒绝", status == 403, str(status))

    ticket = admin_sessions.create_ticket(ADMIN_USER)
    status, raw, headers = http("GET", "/admin?ticket=" + ticket)
    admin_cookie = cookie_of((status, raw, headers))
    check("综合管理器票据可打开管理端",
          status == 302 and headers.get("Location") == "/admin"
          and admin_cookie.startswith("meihua_admin_session="),
          str(status) + " " + str(headers.get("Location")))
    status, raw, _ = http("GET", "/admin?ticket=" + ticket)
    check("管理端票据只能使用一次", status == 403, str(status))
    ticket2 = admin_sessions.create_ticket(ADMIN_USER)
    status, raw, _ = http(
        "GET", "/admin?ticket=" + ticket2,
        headers={"X-Forwarded-For": "8.8.8.8"},
    )
    check("管理端票据拒绝代理来源", status == 403, str(status))
    status, raw, _ = http("GET", "/api/admin/auth/me", cookie=admin_cookie)
    check("管理员会话隔离", status == 200 and json_of((status, raw, {})).get("user", {}).get("role") == "admin")
    status, raw, _ = http("GET", "/api/admin/auth/me", cookie=user_cookie)
    check("普通会话不能访问管理端", status in (401, 403), str(status))
    status, raw, _ = http("GET", "/api/admin/recovery", cookie=admin_cookie)
    recovery_list = json_of((status, raw, {})).get("requests") or []
    recovery_target = next(
        (item for item in recovery_list if item.get("username") == "recov01"), {}
    )
    recovery_unknown = next(
        (item for item in recovery_list if item.get("username") == "nobody9999"), {}
    )
    check(
        "管理端查看账号找回申请",
        status == 200 and bool(recovery_target) and bool(recovery_unknown),
        str(status) + " " + raw[:160].decode("utf-8", "replace"),
    )
    status, raw, _ = http(
        "POST", "/api/admin/recovery/resolve",
        {"request_id": recovery_unknown.get("id", 0), "action": "reset"},
        cookie=admin_cookie,
    )
    check("无匹配账号不能重置", status == 400, str(status))
    status, raw, _ = http(
        "POST", "/api/admin/recovery/resolve",
        {"request_id": recovery_unknown.get("id", 0), "action": "reject"},
        cookie=admin_cookie,
    )
    check("管理端拒绝找回申请", status == 200, str(status))
    status, raw, _ = http(
        "POST", "/api/admin/recovery/resolve",
        {"request_id": recovery_target.get("id", 0), "action": "reset"},
        cookie=admin_cookie,
    )
    resolved = json_of((status, raw, {}))
    temporary_password = str(resolved.get("password") or "")
    check(
        "管理端处理找回并生成临时密码",
        status == 200 and resolved.get("username") == "recov01" and len(temporary_password) >= 12,
        str(status) + " " + raw[:160].decode("utf-8", "replace"),
    )
    status, raw, _ = http(
        "POST", "/api/auth/login",
        {"username": "recov01", "password": temporary_password},
    )
    check("找回后可用临时密码登录", status == 200, str(status))
    status, raw, _ = http("GET", "/api/admin/push/status", cookie=admin_cookie)
    push_status = json_of((status, raw, {}))
    check(
        "管理端推送状态",
        status == 200 and push_status.get("configured") is False
        and isinstance(push_status.get("outbox"), dict),
        str(status),
    )
    status, raw, _ = http(
        "POST", "/api/admin/push/test",
        {"username": "alice01", "title": "测试", "body": "推送内容"},
        cookie=admin_cookie,
    )
    check(
        "管理端测试推送入队",
        status == 200 and json_of((status, raw, {})).get("queued") == 1,
        str(status) + " " + raw[:120].decode("utf-8", "replace"),
    )
    status, raw, _ = http("GET", "/api/admin/overview", cookie=admin_cookie)
    overview = json_of((status, raw, {})).get("overview") or {}
    check("管理端总览", status == 200)
    check("管理端超管数量来自独立凭证库", overview.get("admins_total") == 1,
          str(overview.get("admins_total")))
    status, raw, _ = http("GET", "/api/admin/deploy/check", cookie=admin_cookie)
    check("管理端部署检查", status == 200, str(status) + " " + raw[:120].decode("utf-8", "replace"))
    status, raw, _ = http("GET", "/api/admin/users?q=alice01", cookie=admin_cookie)
    alice_id = 0
    for item in json_of((status, raw, {})).get("users") or []:
        if item.get("username") == "alice01":
            alice_id = item.get("id", 0)
    with users.connect() as conn:
        enc_row = conn.execute(
            "SELECT password_enc FROM users WHERE username_lower = 'alice01'"
        ).fetchone()
    password_enc = str(enc_row[0] if enc_row else "")
    if os.name == "nt":
        check("用户密码副本仅 DPAPI 可逆",
              password_enc.startswith(users.DPAPI_PREFIX) and "Passw0rd" not in password_enc,
              password_enc[:24])
        check("默认接口不解密用户密码", users.decrypt_password(password_enc) == "")
        check("本机 local_only 可解密用户密码",
              users.decrypt_password(password_enc, local_only=True) == "Passw0rd")
    else:
        check("非 Windows 不保存可逆密码副本", password_enc == "", password_enc[:24])
    users_payload = json.dumps(
        json_of((status, raw, {})), ensure_ascii=False
    )
    check("管理端用户接口不返回密码",
          "password_enc" not in users_payload
          and "password_plain" not in users_payload
          and "Passw0rd" not in users_payload)
    status, raw, _ = http(
        "GET", "/api/v1/admin/query?module=tianshu&view=records&user_id=" + str(alice_id),
        cookie=admin_cookie,
    )
    check("模块视图统一查询", status == 200 and json_of((status, raw, {})).get("total", 0) >= 1,
          str(alice_id) + " " + raw[:100].decode("utf-8", "replace"))
    for path in ("cert", "esa", "firewall", "dns"):
        status, raw, _ = http("GET", "/api/admin/network/" + path, cookie=admin_cookie)
        check("只读网络视图 API /" + path, status == 200)

    secret_key = "sk-selftest-" + "a" * 100 + "1234"
    status, raw, _ = http(
        "POST", "/api/admin/llm/config",
        {"provider": "custom", "base_url": "https://example.com/v1",
         "model": "selftest-model", "api_key": secret_key},
        cookie=admin_cookie,
    )
    check("保存大模型配置", status == 200)
    with __import__("sqlite3").connect(config.DB_PATH) as conn:
        llm_raw = conn.execute(
            "SELECT value FROM settings WHERE key = 'llm_config'"
        ).fetchone()[0]
    check("大模型 Key 仅 DPAPI 落盘",
          "dpapi:" in llm_raw and secret_key not in llm_raw,
          llm_raw[:60])
    status, raw, _ = http("GET", "/api/admin/llm/config", cookie=admin_cookie)
    cfg = json_of((status, raw, {})).get("config") or {}
    check("大模型 Key 不回显", cfg.get("api_key") == "")
    check("大模型 Key 仅提示后四位",
          cfg.get("api_key_configured") is True
          and str(cfg.get("api_key_hint") or "").endswith("1234"))
    status, raw, _ = http(
        "POST", "/api/admin/llm/config",
        {"provider": "custom", "base_url": "https://example.com/v1",
         "model": "selftest-model", "api_key": ""},
        cookie=admin_cookie,
    )
    status, raw, _ = http("GET", "/api/admin/llm/config", cookie=admin_cookie)
    cfg = json_of((status, raw, {})).get("config") or {}
    check("留空保存保留已存 Key", cfg.get("api_key_configured") is True)
    status, raw, _ = http("GET", "/admin/network/gateway", cookie=admin_cookie)
    check("只读网关视图", status == 200)
    status, raw, _ = http("POST", "/api/admin/network", {"enabled": True}, cookie=admin_cookie)
    check("Web 后台不能保存网络配置", status == 403)

    status, raw, _ = http("GET", "/api/v1/admin/query?module=core&view=users", cookie=admin_cookie)
    payload = json_of((status, raw, {}))
    fields = payload.get("fields") or []
    check("管理端统一查询仅管理员", status == 200 and payload.get("total", 0) >= 1,
          str(status) + " " + raw[:120].decode("utf-8", "replace"))
    check("统一查询无敏感字段",
          not any(item in fields for item in ("password_hash", "password_enc", "api_key", "access_key")))
    status, raw, _ = http("GET", "/api/v1/admin/query?module=core&view=users", cookie=user_cookie)
    check("普通用户不能使用统一查询", status == 403)
    status, raw, _ = http("GET", "/api/v1/admin/query?module=core&view=nope", cookie=admin_cookie)
    check("未注册视图被拒绝", status == 400)

    section("3.6 天游模块：大厅、游戏、金币与兑换")
    status, raw, headers = http("GET", "/m/tianyou/")
    check("游客访问天游入口跳转登录页",
          status == 302 and headers.get("Location") == "/", str(status))
    status, raw, _ = http("GET", "/m/tianyou/", cookie=user_cookie)
    check("天游大厅页面可访问",
          status == 200 and "天游" in raw.decode("utf-8", "replace"))
    status, raw, _ = http("GET", "/m/tianyou/guess.html", cookie=user_cookie)
    check("天游猜数字页面可访问", status == 200)
    status, raw, _ = http("GET", "/m/tianyou/tianyou.css", cookie=user_cookie)
    check("天游样式文件可访问", status == 200)
    status, raw, _ = http("GET", "/api/v1/modules/tianyou/lobby")
    check("未登录访问天游 API 被拒绝", status == 401, str(status))
    status, raw, _ = http("GET", "/api/v1/modules", cookie=user_cookie)
    login_module_ids = [m.get("id") for m in json_of((status, raw, {})).get("modules") or []]
    check("登录用户可见天游模块", "tianyou" in login_module_ids, str(login_module_ids))
    status, raw, _ = http("GET", "/api/v1/modules?preview=1")
    preview_modules = json_of((status, raw, {})).get("modules") or []
    check("游客预览可见锁定的天游模块", any(
        m.get("id") == "tianyou" and m.get("locked") for m in preview_modules
    ))

    status, raw, _ = http(
        "GET", "/api/v1/modules/tianyou/lobby", cookie=user_cookie
    )
    lobby = json_of((status, raw, {}))
    check(
        "天游首次进入自动创建钱包并发放 100 金币",
        status == 200 and (lobby.get("wallet") or {}).get("coins") == 100,
        str(status) + " " + raw[:120].decode("utf-8", "replace"),
    )
    check("天游大厅返回两个玩法", len(lobby.get("games") or []) == 2)
    check(
        "天游每日游玩上限为 30",
        (lobby.get("daily") or {}).get("plays_limit") == 30,
    )

    guess_status, guess_start, guess_final, guess_rid, guess_body = tianyou_play_guess(
        user_cookie, "main"
    )
    guess_session = guess_final.get("session") or {}
    guess_reward = int(guess_final.get("reward") or 0)
    guess_balance = int((guess_final.get("wallet") or {}).get("coins") or 0)
    check(
        "天游猜数字可开始并猜中",
        guess_status == 200 and guess_session.get("status") == "won",
        str(guess_status) + " " + str(guess_session.get("status")),
    )
    check("天游猜数字发放金币", guess_reward > 0, str(guess_reward))
    check(
        "天游余额包含本局奖励",
        guess_balance == 100 + guess_reward,
        str(guess_balance) + " / " + str(guess_reward),
    )
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/games/guess/action",
        guess_body, cookie=user_cookie,
    )
    replay = json_of((status, raw, {}))
    check(
        "天游操作 request_id 幂等",
        status == 200
        and replay.get("reward") == guess_reward
        and (replay.get("wallet") or {}).get("coins") == guess_balance,
        str(status),
    )

    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/games/memory/start",
        {"request_id": "mem-start-1"}, cookie=user_cookie,
    )
    memory_start = json_of((status, raw, {}))
    memory_session = memory_start.get("session") or {}
    check(
        "天游记忆翻牌可开始",
        status == 200 and (memory_session.get("state") or {}).get("cells") == 16,
        str(status),
    )
    time.sleep(0.4)
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/games/memory/action",
        {
            "session_id": memory_session.get("id"),
            "request_id": "mem-act-1",
            "index": 0,
        },
        cookie=user_cookie,
    )
    first_flip = json_of((status, raw, {}))
    check(
        "天游翻牌第一张返回牌面",
        status == 200
        and len((first_flip.get("result") or {}).get("revealed") or []) == 1,
        str(status),
    )
    time.sleep(0.4)
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/games/memory/action",
        {
            "session_id": memory_session.get("id"),
            "request_id": "mem-act-2",
            "index": 1,
        },
        cookie=user_cookie,
    )
    second_flip = json_of((status, raw, {}))
    check(
        "天游翻牌第二张返回两张牌面",
        status == 200
        and len((second_flip.get("result") or {}).get("revealed") or []) == 2,
        str(status),
    )
    status, raw, _ = http(
        "POST", "/api/v1/auth/login",
        {
            "username": "pwweb01", "password": "NewPassw0rd1",
            "client": "app", "device_id": "tianyou-owner",
        },
    )
    owner_payload = json_of((status, raw, {}))
    owner_headers = {
        "Authorization": "Bearer " + str(owner_payload.get("access_token") or "")
    }
    check("天游第二账号 App 登录", status == 200 and bool(owner_payload.get("access_token")),
          str(status))
    status, raw, _ = http(
        "GET", "/api/v1/modules/tianyou/sessions/" + str(memory_session.get("id")),
        headers=owner_headers,
    )
    check("天游禁止读取他人对局", status == 404, str(status))
    status, raw, _ = http(
        "GET", "/api/v1/modules/tianyou/sessions/" + str(memory_session.get("id")),
        cookie=user_cookie,
    )
    check(
        "天游可恢复本人进行中的对局",
        status == 200 and (json_of((status, raw, {})).get("session") or {}).get("id")
        == memory_session.get("id"),
        str(status),
    )

    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/exchange",
        {"item_id": "badge_dice", "request_id": "buy-main-1"},
        cookie=user_cookie,
    )
    bought = json_of((status, raw, {}))
    balance_after_buy = int((bought.get("wallet") or {}).get("coins") or 0)
    check(
        "天游可兑换虚拟道具",
        status == 200
        and (bought.get("item") or {}).get("owned") is True
        and balance_after_buy == guess_balance - 60,
        str(status) + " " + str(balance_after_buy),
    )
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/exchange",
        {"item_id": "badge_dice", "request_id": "buy-main-1"},
        cookie=user_cookie,
    )
    duplicate_buy = json_of((status, raw, {}))
    check(
        "天游兑换 request_id 幂等",
        status == 200
        and duplicate_buy.get("duplicate") is True
        and (duplicate_buy.get("wallet") or {}).get("coins") == balance_after_buy,
        str(status),
    )
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/exchange",
        {"item_id": "badge_dice", "request_id": "buy-main-2"},
        cookie=user_cookie,
    )
    check("天游重复购买返回 already_owned", status == 409, str(status))
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/exchange",
        {"item_id": "frame_jade", "request_id": "buy-main-3"},
        cookie=user_cookie,
    )
    check(
        "天游金币不足返回 insufficient_coins",
        status == 400 and json_of((status, raw, {})).get("code") == "insufficient_coins",
        str(status),
    )
    status, raw, _ = http(
        "GET", "/api/v1/modules/tianyou/items", cookie=user_cookie
    )
    items_payload = json_of((status, raw, {}))
    items = items_payload.get("items") or []
    check(
        "天游道具目录与已拥有标记",
        status == 200 and len(items) == 6
        and any(item.get("id") == "badge_dice" and item.get("owned") for item in items),
        str(status),
    )
    status, raw, _ = http(
        "GET", "/api/v1/modules/tianyou/ledger?limit=20&offset=0", cookie=user_cookie
    )
    ledger_payload = json_of((status, raw, {}))
    check(
        "天游金币流水包含欢迎、奖励与兑换",
        status == 200
        and ledger_payload.get("total", 0) >= 3
        and (ledger_payload.get("entries") or [{}])[0].get("balance_after") == balance_after_buy,
        str(status) + " " + str(ledger_payload.get("total")),
    )

    status, raw, _ = http(
        "GET", "/api/v1/modules/tianyou/wallet", cookie=user_cookie
    )
    balance_before_cap = int(
        ((json_of((status, raw, {}))).get("wallet") or {}).get("coins") or 0
    )
    day_key = time.strftime("%Y-%m-%d", time.gmtime(time.time() + 8 * 3600))
    import sqlite3

    with sqlite3.connect(str(TMP / "tianyou.db")) as conn:
        conn.execute(
            "INSERT INTO daily (user_id, day, plays, reward) VALUES (?, ?, 0, ?) "
            "ON CONFLICT(user_id, day) DO UPDATE SET reward = excluded.reward",
            (alice_id, day_key, 300),
        )
    time.sleep(0.4)
    cap_status, cap_start, cap_final, cap_rid, cap_body = tianyou_play_guess(
        user_cookie, "cap"
    )
    cap_session = cap_final.get("session") or {}
    cap_balance = int((cap_final.get("wallet") or {}).get("coins") or 0)
    check(
        "天游每日奖励上限生效",
        cap_status == 200
        and cap_session.get("status") == "won"
        and cap_final.get("reward") == 0
        and cap_final.get("reward_capped") is True,
        str(cap_status) + " " + str(cap_final.get("reward")),
    )
    check(
        "天游达到奖励上限后余额不变",
        cap_balance == balance_before_cap,
        str(cap_balance) + " / " + str(balance_before_cap),
    )

    section("3.6.1 天游幂等冲突、过期对局与清理")
    expire_rid = "expire-start-1"
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/games/guess/start",
        {"request_id": expire_rid}, cookie=user_cookie,
    )
    expire_start = json_of((status, raw, {}))
    expire_session = expire_start.get("session") or {}
    with sqlite3.connect(str(TMP / "tianyou.db")) as conn:
        conn.execute(
            "UPDATE sessions SET status = 'active', expires_at = ? WHERE id = ?",
            (int(time.time() * 1000) - 1000, expire_session.get("id")),
        )
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/games/guess/start",
        {"request_id": expire_rid}, cookie=user_cookie,
    )
    expired_replay = json_of((status, raw, {}))
    expired_session = expired_replay.get("session") or {}
    check(
        "天游过期对局重复 start 不返回 500",
        status == 200
        and expired_session.get("id") == expire_session.get("id")
        and expired_session.get("status") == "expired"
        and int(expired_session.get("finished_at") or 0) > 0,
        str(status) + " " + str(expired_session.get("status")),
    )
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/games/memory/start",
        {"request_id": expire_rid}, cookie=user_cookie,
    )
    check(
        "天游 start 复用 request_id 到其他玩法返回冲突",
        status == 409
        and json_of((status, raw, {})).get("code") == "request_id_conflict",
        str(status),
    )

    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/games/guess/start",
        {"request_id": "conflict-start-1"}, cookie=user_cookie,
    )
    conflict_start = json_of((status, raw, {}))
    conflict_session = conflict_start.get("session") or {}
    time.sleep(0.4)
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/games/guess/action",
        {
            "session_id": conflict_session.get("id"),
            "request_id": "conflict-act-1",
            "guess": 50,
        },
        cookie=user_cookie,
    )
    check("天游冲突测试操作成功", status == 200, str(status))
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/games/guess/action",
        {
            "session_id": conflict_session.get("id"),
            "request_id": "conflict-act-1",
            "guess": 60,
        },
        cookie=user_cookie,
    )
    check(
        "天游 action request_id 不同参数返回冲突",
        status == 409
        and json_of((status, raw, {})).get("code") == "request_id_conflict",
        str(status),
    )
    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/games/memory/action",
        {
            "session_id": conflict_session.get("id"),
            "request_id": "conflict-act-1",
            "index": 0,
        },
        cookie=user_cookie,
    )
    check(
        "天游 action request_id 跨玩法返回冲突",
        status == 409
        and json_of((status, raw, {})).get("code") == "request_id_conflict",
        str(status),
    )

    status, raw, _ = http(
        "POST", "/api/v1/modules/tianyou/exchange",
        {"item_id": "badge_cards", "request_id": "buy-main-1"},
        cookie=user_cookie,
    )
    check(
        "天游兑换 request_id 跨道具返回冲突",
        status == 409
        and json_of((status, raw, {})).get("code") == "request_id_conflict",
        str(status),
    )
    status, raw, _ = http(
        "GET", "/api/v1/modules/tianyou/items", cookie=user_cookie
    )
    items_after_conflict = json_of((status, raw, {})).get("items") or []
    check(
        "天游兑换冲突不会错误标记已拥有",
        not any(
            item.get("id") == "badge_cards" and item.get("owned")
            for item in items_after_conflict
        ),
        str(status),
    )

    from modules.tianyou import store as tianyou_store

    ty_now = int(time.time() * 1000)
    old_action = ty_now - tianyou_store.ACTION_RETENTION_MS - 1000
    old_session = ty_now - tianyou_store.SESSION_RETENTION_MS - 1000
    with sqlite3.connect(str(TMP / "tianyou.db")) as conn:
        conn.execute(
            "INSERT INTO actions (session_id, user_id, request_id, fingerprint, "
            "response, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (999999, 999999, "old-action-1", "", "{}", old_action),
        )
        conn.execute(
            "INSERT INTO sessions (user_id, game_id, status, state, reward, "
            "request_id, created_at, expires_at, finished_at) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                999999, "guess", "won", "{}", 0, "old-session-1",
                old_session, old_session, old_session,
            ),
        )
    with tianyou_store.transaction() as conn:
        cleaned = tianyou_store.cleanup_stale(conn, ty_now)
    with sqlite3.connect(str(TMP / "tianyou.db")) as conn:
        old_action_left = conn.execute(
            "SELECT COUNT(*) FROM actions WHERE user_id = 999999"
        ).fetchone()[0]
        old_session_left = conn.execute(
            "SELECT COUNT(*) FROM sessions WHERE user_id = 999999"
        ).fetchone()[0]
    check(
        "天游清理过期幂等缓存与对局",
        cleaned.get("actions", 0) >= 1
        and cleaned.get("sessions", 0) >= 1
        and old_action_left == 0
        and old_session_left == 0,
        str(cleaned) + " " + str(old_action_left) + "/" + str(old_session_left),
    )

    from core import openapi as openapi_spec

    action_spec = (
        (openapi_spec.spec().get("paths") or {})
        .get("/api/v1/modules/tianyou/games/{game_id}/action", {})
        .get("post", {})
    )
    check(
        "天游 OpenAPI 记录 409 冲突响应",
        "409" in (action_spec.get("responses") or {}),
    )

    section("3.6.2 天游子模块与中枢模块控制")
    status, raw, _ = http("GET", "/api/v1/admin/module-control", cookie=user_cookie)
    check("普通用户不能读取模块控制", status == 403, str(status))
    status, raw, _ = http("GET", "/api/v1/admin/module-control", cookie=admin_cookie)
    control = json_of((status, raw, {}))
    ty_module = next(
        (m for m in control.get("modules") or [] if m.get("id") == "tianyou"),
        None,
    )
    sub_ids = [s.get("id") for s in (ty_module or {}).get("submodules") or []]
    check(
        "中枢模块控制包含天游与子游戏",
        status == 200
        and ty_module is not None
        and {"guess", "memory"}.issubset(set(sub_ids)),
        str(sub_ids),
    )
    check(
        "天游子游戏默认启用",
        all(s.get("enabled") for s in (ty_module or {}).get("submodules") or []),
    )

    guess_manifest = ROOT / "modules" / "tianyou" / "games" / "guess" / "module.json"
    guess_manifest_text = guess_manifest.read_text(encoding="utf-8")
    ty_manifest = ROOT / "modules" / "tianyou" / "module.json"
    ty_original = ty_manifest.read_text(encoding="utf-8")
    try:
        status, raw, _ = http(
            "POST", "/api/v1/admin/module-control",
            {"module_id": "tianyou", "submodule_id": "guess", "enabled": False},
            cookie=admin_cookie,
        )
        check("禁用天游子游戏成功", status == 200, str(status))
        check(
            "子游戏启停不修改 Git 清单",
            guess_manifest.read_text(encoding="utf-8") == guess_manifest_text,
        )
        status, raw, _ = http(
            "GET", "/api/v1/modules/tianyou/lobby", cookie=user_cookie
        )
        lobby_after_disable = json_of((status, raw, {}))
        game_ids = [g.get("id") for g in lobby_after_disable.get("games") or []]
        check(
            "禁用后大厅不再展示该玩法",
            status == 200
            and "guess" not in game_ids
            and "memory" in game_ids,
            str(game_ids),
        )
        status, raw, _ = http(
            "POST", "/api/v1/modules/tianyou/games/guess/start",
            {"request_id": "disabled-start-1"}, cookie=user_cookie,
        )
        check(
            "禁用玩法 start 返回 game_disabled",
            status == 409
            and json_of((status, raw, {})).get("code") == "game_disabled",
            str(status),
        )

        http(
            "POST", "/api/v1/admin/module-control",
            {"module_id": "tianyou", "submodule_id": "guess", "enabled": True},
            cookie=admin_cookie,
        )
        status, raw, _ = http(
            "POST", "/api/v1/modules/tianyou/games/guess/start",
            {"request_id": "disabled-action-start"}, cookie=user_cookie,
        )
        disabled_session = json_of((status, raw, {})).get("session") or {}
        http(
            "POST", "/api/v1/admin/module-control",
            {"module_id": "tianyou", "submodule_id": "guess", "enabled": False},
            cookie=admin_cookie,
        )
        status, raw, _ = http(
            "POST", "/api/v1/modules/tianyou/games/guess/action",
            {
                "session_id": disabled_session.get("id"),
                "request_id": "disabled-action-1",
                "guess": 50,
            },
            cookie=user_cookie,
        )
        check(
            "禁用玩法 action 返回 game_disabled",
            status == 409
            and json_of((status, raw, {})).get("code") == "game_disabled",
            str(status),
        )

        http(
            "POST", "/api/v1/admin/module-control",
            {"module_id": "tianyou", "submodule_id": "memory", "enabled": False},
            cookie=admin_cookie,
        )
        status, raw, _ = http(
            "GET", "/api/v1/modules/tianyou/lobby", cookie=user_cookie
        )
        check(
            "全部子游戏关闭时大厅为空",
            status == 200
            and not (json_of((status, raw, {})).get("games") or []),
            str(status),
        )
        for game_id in ("guess", "memory"):
            status, raw, _ = http(
                "POST", "/api/v1/admin/module-control",
                {"module_id": "tianyou", "submodule_id": game_id, "enabled": True},
                cookie=admin_cookie,
            )
            check("恢复天游子游戏 " + game_id, status == 200, str(status))

        status, raw, _ = http(
            "POST", "/api/v1/admin/module-control",
            {"module_id": "tianyou", "enabled": False},
            cookie=admin_cookie,
        )
        check("中枢可直接禁用天游模块", status == 200, str(status))
        status, raw, _ = http("GET", "/api/v1/modules?preview=1")
        ids = [m.get("id") for m in json_of((status, raw, {})).get("modules") or []]
        check("禁用天游后模块清单消失", "tianyou" not in ids, str(ids))
        status, raw, _ = http("GET", "/m/tianyou/")
        check("禁用天游后前端 404", status == 404, str(status))
        status, raw, _ = http(
            "GET", "/api/v1/modules/tianyou/lobby", cookie=user_cookie
        )
        check("禁用天游后 API 404", status == 404, str(status))
        status, raw, _ = http(
            "GET", "/api/v1/admin/module-control", cookie=admin_cookie
        )
        disabled_ty = next(
            (
                m for m in json_of((status, raw, {})).get("modules") or []
                if m.get("id") == "tianyou"
            ),
            None,
        )
        check(
            "禁用后模块控制仍可看到天游",
            disabled_ty is not None and disabled_ty.get("enabled") is False,
            str(disabled_ty),
        )
        status, raw, _ = http(
            "POST", "/api/v1/admin/module-control",
            {"module_id": "tianyou", "enabled": True},
            cookie=admin_cookie,
        )
        check("中枢可重新启用天游模块", status == 200, str(status))
        time.sleep(0.2)
        status, raw, _ = http("GET", "/m/tianyou/", cookie=user_cookie)
        check("重新启用后天游前端恢复", status == 200, str(status))
    finally:
        ty_manifest.write_text(ty_original, encoding="utf-8")
        for game_id in ("guess", "memory"):
            http(
                "POST", "/api/v1/admin/module-control",
                {"module_id": "tianyou", "submodule_id": game_id, "enabled": True},
                cookie=admin_cookie,
            )
        time.sleep(0.2)

    status, raw, _ = http(
        "GET",
        "/api/v1/admin/query?module=tianyou&view=ledger&user_id=" + str(alice_id),
        cookie=admin_cookie,
    )
    admin_ledger = json_of((status, raw, {}))
    check(
        "天游账本可通过管理端只读查询",
        status == 200 and admin_ledger.get("total", 0) >= 3,
        str(status) + " " + str(admin_ledger.get("total")),
    )
    check(
        "天游管理视图不含敏感字段",
        not any(
            field in (admin_ledger.get("fields") or [])
            for field in ("password", "password_hash", "token", "request_id")
        ),
    )
    status, raw, _ = http(
        "GET", "/api/v1/modules/tianyou/status", cookie=user_cookie
    )
    user_status = json_of((status, raw, {}))
    check(
        "天游普通用户状态不含管理指标",
        status == 200 and "wallets" not in user_status,
        str(status),
    )
    status, raw, _ = http(
        "GET", "/api/v1/modules/tianyou/status", cookie=admin_cookie
    )
    admin_status = json_of((status, raw, {}))
    check(
        "天游管理端状态可读",
        status == 200
        and admin_status.get("games") == 2
        and admin_status.get("wallets", 0) >= 1,
        str(status) + " " + str(admin_status.get("wallets")),
    )
    status, raw, _ = http(
        "GET", "/api/v1/admin/query?module=tianyou&view=nope",
        cookie=admin_cookie,
    )
    check("天游未注册视图被拒绝", status == 400, str(status))
    status, raw, _ = http(
        "GET", "/api/v1/admin/query?module=tianyou&view=ledger",
        cookie=user_cookie,
    )
    check("普通用户不能查询天游账本", status == 403, str(status))

    pwweb_user = users.get_user_by_username("pwweb01") or {}
    pwweb_id = int(pwweb_user.get("id") or 0)
    status, raw, _ = http(
        "GET", "/api/v1/modules/tianyou/lobby", headers=owner_headers
    )
    check("天游注销测试账号可创建钱包", status == 200, str(status))
    from modules.tianyou import backend as tianyou_backend

    purge_detail = tianyou_backend.purge_user_data(pwweb_id)
    with sqlite3.connect(str(TMP / "tianyou.db")) as conn:
        remaining = {}
        for table in ("wallets", "ledger", "sessions", "actions", "daily", "inventory"):
            remaining[table] = conn.execute(
                "SELECT COUNT(*) FROM " + table + " WHERE user_id = ?", (pwweb_id,)
            ).fetchone()[0]
    check(
        "天游注销钩子清理账号数据",
        sum(int(value or 0) for value in purge_detail.values()) > 0
        and not any(remaining.values()),
        str(purge_detail) + " " + str(remaining),
    )

    section("4. 未授权、封禁与路径穿越")
    status, raw, _ = http("GET", "/api/casts")
    check("未登录访问模块 API 被拒绝", status == 401)
    status, raw, _ = http("GET", "/api/v1/modules/tianshu/status")
    check("未登录访问模块状态 API 被拒绝", status == 401, str(status))
    check("路径穿越被拒绝", raw_path_traversal())

    status, raw, _ = http("POST", "/api/auth/register", {"username": "bobuser", "password": "Passw0rd"})
    bob_id = 0
    status, raw, _ = http("GET", "/api/admin/users?q=bobuser", cookie=admin_cookie)
    for item in json_of((status, raw, {})).get("users") or []:
        if item.get("username") == "bobuser":
            bob_id = item.get("id", 0)
    status, raw, _ = http("POST", "/api/admin/users/ban", {"user_id": bob_id, "banned": True}, cookie=admin_cookie)
    check("封禁用户", status == 200)
    status, raw, _ = http("POST", "/api/auth/login", {"username": "bobuser", "password": "Passw0rd"})
    check("封禁用户无法登录", status == 403)

    section("5. 模块降级与容错")
    module_dir = ROOT / "modules" / "tianshu"
    tianshu_manifest = module_dir / "module.json"
    tianshu_manifest_off = module_dir / "module.json.off"
    rename_with_retry(tianshu_manifest, tianshu_manifest_off)
    try:
        time.sleep(0.2)
        status, raw, _ = http("GET", "/")
        core_ok = status == 200
        status, raw, _ = http("GET", "/m/tianshu/")
        module_404 = status == 404
        status, raw, _ = http("GET", "/api/v1/modules", cookie=user_cookie)
        no_tianshu = not any(m.get("id") == "tianshu" for m in json_of((status, raw, {})).get("modules") or [])
        check("模块清单缺失：核心正常", core_ok)
        check("模块清单缺失：天枢 404", module_404)
        check("模块清单缺失：清单自动消失", no_tianshu)
    finally:
        rename_with_retry(tianshu_manifest_off, tianshu_manifest)

    time.sleep(0.2)
    status, raw, _ = http("GET", "/m/tianshu/", cookie=user_cookie)
    check("恢复模块后天枢可用", status == 200)

    disabled_manifest = module_dir / "module.json"
    disabled_original = disabled_manifest.read_text(encoding="utf-8")
    disabled_data = json.loads(disabled_original)
    disabled_data.setdefault("clients", {}).setdefault("web", {})["enabled"] = False
    disabled_manifest.write_text(
        json.dumps(disabled_data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    try:
        time.sleep(0.2)
        status, raw, _ = http("GET", "/api/v1/modules", cookie=user_cookie)
        ids = [m.get("id") for m in json_of((status, raw, {})).get("modules") or []]
        check("禁用模块从清单消失", "tianshu" not in ids, str(ids))
        status, raw, _ = http("GET", "/m/tianshu/")
        check("禁用模块前端 404", status == 404, str(status))
        status, raw, _ = http("GET", "/api/casts", cookie=user_cookie)
        check("禁用模块旧 API 404", status == 404, str(status))
        status, raw, _ = http(
            "GET", "/api/v1/admin/query?module=tianshu&view=records",
            cookie=admin_cookie,
        )
        check("禁用模块统一查询被拒绝", status == 400, str(status))
    finally:
        disabled_manifest.write_text(disabled_original, encoding="utf-8")
    time.sleep(0.2)
    status, raw, _ = http("GET", "/m/tianshu/", cookie=user_cookie)
    check("重新启用后天枢恢复", status == 200)

    manifest = module_dir / "module.json"
    original = manifest.read_text(encoding="utf-8")
    manifest.write_text("{broken json", encoding="utf-8")
    try:
        status, raw, _ = http("GET", "/")
        core_ok = status == 200
        status, raw, _ = http("GET", "/api/v1/modules", cookie=user_cookie)
        payload = json_of((status, raw, {}))
        no_tianshu = status == 200 and not any(
            m.get("id") == "tianshu" for m in payload.get("modules") or []
        )
        check("manifest 损坏：核心不崩溃", core_ok)
        check("manifest 损坏：模块被跳过", no_tianshu)
    finally:
        manifest.write_text(original, encoding="utf-8")
    status, raw, _ = http("GET", "/api/v1/modules", cookie=user_cookie)
    check("manifest 恢复后模块回归", any(
        m.get("id") == "tianshu" for m in json_of((status, raw, {})).get("modules") or []
    ))

    section("6. 数据迁移数量")
    backup = latest_backup()
    if backup:
        pairs = [
            ("users", backup / "users.db", ROOT / "data" / "users.db"),
            ("logs", backup / "logs.db", ROOT / "data" / "logs.db"),
            ("journal", backup / "journal.db", ROOT / "data" / "journal.db"),
            ("records", backup / "records.db", ROOT / "modules" / "tianshu" / "data" / "tianshu.db"),
        ]
        for label, source, target in pairs:
            before = db_counts(source)
            after = db_counts(target)
            key = "page_views" if label == "logs" else ("records" if label == "records" else "users" if label == "users" else "logs")
            if label == "logs":
                key = "page_views"
            before_value = before.get(key, 0)
            after_value = after.get(key, 0)
            # 备份是迁移时的快照；迁移后真实数据可能继续增长，只要求不丢失历史数据。
            check(
                "迁移前后 " + label + " 数量不丢失",
                after_value >= before_value,
                str(before_value) + " -> " + str(after_value),
            )
    else:
        check("存在迁移前备份", False, "未找到 _backup/phase1-*")

    section("7. 公网/网关/证书（本地模拟）")
    status, raw, _ = http(
        "POST", "/api/v1/auth/login",
        {"username": "alice01", "password": "Passw0rd",
         "client": "app", "device_id": "selftest-persist"},
    )
    persist_payload = json_of((status, raw, {}))
    persist_token = persist_payload.get("access_token", "")
    check(
        "App 会话创建用于重启测试",
        status == 200 and bool(persist_token),
        str(status),
    )
    original_port = PORT
    new_port = PORT + 1
    try:
        public_access.save_network_config(
            {"mode": "public", "enabled": False, "host": "", "port": new_port,
             "protocol": "http", "note": "selftest-port"},
            actor="selftest",
        )
        check("保存端口立即写入 config.PORT", config.PORT == new_port, str(config.PORT))
        from manager import services as manager_services

        old_pids = manager_services.running_service_pids(original_port)
        check("端口变更后仍能定位旧服务进程", bool(old_pids), str(sorted(old_pids)))
        from core.runtime import monitor as monitor_module

        original_end_task = monitor_module.end_scheduled_task
        monitor_module.end_scheduled_task = lambda: False
        try:
            stopped, stop_message = manager_services.stop_service_for_reconfigure(
                original_port, old_pids
            )
        finally:
            monitor_module.end_scheduled_task = original_end_task
        check("重新配置会停止旧端口服务", stopped, stop_message)
        if not stopped:
            stop_server()
        PORT = new_port
        started = start_server()
        check("修改端口后重启监听新端口", started, str(new_port))
        if started:
            status, raw, _ = http("GET", "/api/health")
            check("新端口健康检查", status == 200, str(status))
    finally:
        public_access.save_network_config(
            {"mode": "public", "enabled": False, "host": "", "port": original_port,
             "protocol": "http", "note": "selftest"},
            actor="selftest",
        )
        stop_server()
        PORT = original_port
    check("端口恢复后服务重新启动", start_server() and config.PORT == original_port,
          str(original_port))

    status, raw, _ = http(
        "GET", "/api/auth/me",
        headers={"Authorization": "Bearer " + persist_token},
    )
    check(
        "App 会话跨服务重启保留",
        status == 200
        and json_of((status, raw, {})).get("user", {}).get("username") == "alice01",
        str(status),
    )
    status, raw, _ = http("GET", "/api/auth/me", cookie=user_cookie)
    check("网页会话重启后清空", status == 401, str(status))

    mock_names_before = {item["name"] for item in gateway.providers()}

    check("Provider 接口完整",
          all(callable(getattr(gateway.get("esa"), name, None))
              for name in ("status", "validate", "apply", "reload", "rollback")))

    class MockGateway(gateway.GatewayProvider):
        name = "mock"
        label = "Mock 网关"

    gateway.register(MockGateway())
    check("注册 mock provider 后网关列表自动出现", "mock" in {item["name"] for item in gateway.providers()})
    gateway.unregister("mock")
    check("移除 mock provider", {item["name"] for item in gateway.providers()} == mock_names_before)

    cert = tls_provider.certificate_info(ROOT / "runtime" / "tls")
    check("TLS 证书状态可读", bool(cert.get("available")), str(cert.get("detail"))[:80])
    check("TLS 状态不含私钥", "PRIVATE KEY" not in json.dumps(cert) and "key_pem" not in cert)
    check("证书域名匹配", tls_provider.host_matches(["tansx.xyz", "www.tansx.xyz"], "tansx.xyz"))

    from core.network.providers import cert_renew as cert_provider

    if os.name == "nt":
        secret_token = cert_provider.encrypt_secret("AccessKeySelftest")
        check("AccessKey 仅 DPAPI 落盘",
              secret_token.startswith(cert_provider.SECRET_PREFIX)
              and "AccessKeySelftest" not in secret_token)
        check("AccessKey 本机可解密",
              cert_provider.decrypt_secret(secret_token) == "AccessKeySelftest")
    check("旧 raw: AccessKey 不再解密",
          cert_provider.decrypt_secret("raw:" + __import__("base64").b64encode(b"x").decode()) == "")
    check("lego 缺失时不自动下载", cert_provider.ensure_lego(quiet=True) is False)

    cert_script = Path(cert_provider.__file__).resolve()
    foreign_cwd = (
        str(Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32")
        if os.name == "nt" else str(TMP)
    )
    script_result = run(
        [sys.executable, str(cert_script), "--check"],
        cwd=foreign_cwd,
        timeout=60,
    )
    check(
        "证书续期脚本可从任意工作目录执行",
        script_result.returncode == 0,
        (script_result.stdout + script_result.stderr)[-200:],
    )

    class FakeTaskResult:
        returncode = 0

    captured = {}
    original_run = cert_provider.subprocess.run

    def fake_run(args, **kwargs):
        captured["args"] = args
        return FakeTaskResult()

    cert_provider.subprocess.run = fake_run
    try:
        task_ok = cert_provider.install_task(quiet=True)
    finally:
        cert_provider.subprocess.run = original_run
    command = " ".join(str(item) for item in (captured.get("args") or []))
    if task_ok:
        wrapper_path = cert_provider.RUNTIME_DIR / "cert_renew_task.cmd"
        wrapper_text = (
            wrapper_path.read_text(encoding="utf-8", errors="replace")
            if wrapper_path.exists() else ""
        )
        check(
            "自动续期任务命令包含证书脚本",
            str(wrapper_path) in command and str(cert_script) in wrapper_text,
            command[-200:],
        )
    else:
        check(
            "缺少 SYSTEM Python 时拒绝注册自动续期任务",
            cert_provider.task_python() == "",
            "未找到 SYSTEM 可用 Python，已拒绝写入无效计划任务",
        )

    original_call = esa.call
    esa.call = lambda action, params, timeout=30: {"TaskId": "mock-task-1"}  # type: ignore
    try:
        task_id = esa.purge_files(["https://example.com/index.html"])
        check("ESA 刷新使用 mock", task_id == "mock-task-1")
        audit_rows = network_store.list_audit(10)
        check("ESA 刷新写入审计", any("ESA" in str(item.get("action")) for item in audit_rows))
    finally:
        esa.call = original_call

    dry = firewall.apply(confirm=False)
    check("防火墙默认 dry-run", dry.get("dry_run") is True and "items" in dry)
    items = dry.get("items") or []
    check("防火墙规则命名统一", all(
        str(item.get("rule", "")).startswith("Tianshu Web") or item.get("exists")
        for item in items
    ))

    section("8. 模块启用/禁用/卸载与可扩展性")
    # 上一节重启过服务，旧 Cookie 已随启动清空；这里重新登录继续业务测试。
    status, raw, headers = http(
        "POST", "/api/auth/login", {"username": "alice01", "password": "Passw0rd"}
    )
    login_cookie = cookie_of((status, raw, headers))
    check("端口重启后可重新登录", status == 200 and bool(login_cookie), str(status))
    user_cookie = login_cookie
    demo = ROOT / "modules" / "demo"
    if demo.exists():
        shutil.rmtree(demo)
    shutil.copytree(ROOT / "modules" / "_template", demo)
    demo_backup = None
    manifest_backup = None
    try:
        time.sleep(0.2)
        status, raw, _ = http("GET", "/api/v1/modules", cookie=user_cookie)
        ids = [m.get("id") for m in json_of((status, raw, {})).get("modules") or []]
        check("复制模板即可接入 demo 模块", "demo" in ids, str(ids))
        status, raw, _ = http("GET", "/m/demo/", cookie=user_cookie)
        check("demo 模块前端可访问", status == 200)
        status, raw, _ = http("GET", "/api/v1/modules/demo/status", cookie=user_cookie)
        check("demo 模块 API 可访问", status == 200)

        disabled = module_registry.set_module_status("demo", False)
        manifest_backup = Path(disabled.get("backup") or "")
        check("管理端禁用模块写入清单",
              disabled.get("status") == "disabled"
              and manifest_backup.is_file()
              and json.loads((demo / "module.json").read_text(encoding="utf-8")).get("status") == "disabled",
              str(disabled))
        time.sleep(0.2)
        status, raw, _ = http("GET", "/api/v1/modules", cookie=user_cookie)
        ids = [m.get("id") for m in json_of((status, raw, {})).get("modules") or []]
        check("禁用后模块清单消失", "demo" not in ids, str(ids))
        status, raw, _ = http("GET", "/m/demo/")
        check("禁用后模块前端 404", status == 404, str(status))
        status, raw, _ = http("GET", "/api/v1/modules/demo/status")
        check("禁用后模块 API 404", status == 404, str(status))

        module_registry.set_module_status("demo", True)
        time.sleep(0.2)
        status, raw, _ = http("GET", "/m/demo/", cookie=user_cookie)
        check("重新启用后模块前端恢复", status == 200, str(status))

        removed = module_registry.uninstall_module("demo")
        demo_backup = Path(removed.get("backup") or "")
        check("卸载模块先备份后删除",
              not demo.exists() and demo_backup.is_dir()
              and (demo_backup / "module.json").is_file(),
              str(removed))
        time.sleep(0.2)
        status, raw, _ = http("GET", "/m/demo/")
        check("卸载后模块前端 404", status == 404, str(status))
        status, raw, _ = http("GET", "/api/v1/modules", cookie=user_cookie)
        ids = [m.get("id") for m in json_of((status, raw, {})).get("modules") or []]
        check("卸载后模块清单消失", "demo" not in ids, str(ids))
    finally:
        shutil.rmtree(demo, ignore_errors=True)
        if demo_backup and demo_backup.exists():
            shutil.rmtree(demo_backup, ignore_errors=True)
        if manifest_backup and manifest_backup.is_file():
            manifest_backup.unlink(missing_ok=True)
    time.sleep(0.2)
    status, raw, _ = http("GET", "/api/v1/modules", cookie=user_cookie)
    ids = [m.get("id") for m in json_of((status, raw, {})).get("modules") or []]
    check("删除 demo 模块后自动消失", "demo" not in ids)

    # 失败注册也必须计入限流，避免重复用户名请求无限触发 PBKDF2。
    register_statuses = [
        http("POST", "/api/auth/register",
             {"username": "alice01", "password": "Passw0rd"})[0]
        for _ in range(6)
    ]
    check("注册失败也占用限流额度",
          register_statuses[:5] == [409] * 5 and register_statuses[5] == 429,
          str(register_statuses))

    section("9. 索引校验")
    checker = [sys.executable, "tools/check_project_index.py"]
    result = run(checker)
    check("check_project_index 通过", result.returncode == 0, result.stdout.strip()[-200:])
    extra = ROOT / "modules" / "zzz_extra"
    extra.mkdir(exist_ok=True)
    shutil.copy2(ROOT / "modules" / "_template" / "module.json", extra / "module.json")
    try:
        result = run(checker)
        check("新增目录未更新索引时校验失败", result.returncode != 0)
    finally:
        shutil.rmtree(extra, ignore_errors=True)
    result = run(checker)
    check("删除目录后校验恢复通过", result.returncode == 0)

    section("10. 综合管理器")
    from manager import services as manager_services
    from core.deploy import deploy as core_deploy

    core_deploy.PORT = 0
    manager_services.save_network(public_access.load_network_config())
    check("保存公网配置同步核心部署端口", core_deploy.PORT == config.PORT,
          str(core_deploy.PORT) + " / " + str(config.PORT))

    from core.network import firewall as firewall_module

    firewall_calls = {}
    original_firewall_apply = firewall_module.apply
    original_is_admin = manager_services.is_admin
    firewall_module.apply = lambda ports=None, confirm=False, actor="manager": (
        firewall_calls.update({"ports": ports, "confirm": confirm, "actor": actor})
        or {"dry_run": False, "items": [], "message": "TCP " + str(PORT) + " 已放行"}
    )
    manager_services.is_admin = lambda: True
    try:
        rule_ok, rule_message = manager_services.add_firewall_rule(PORT)
    finally:
        firewall_module.apply = original_firewall_apply
        manager_services.is_admin = original_is_admin
    check("管理器放行防火墙复用统一 Provider",
          rule_ok and firewall_calls.get("confirm") is True
          and firewall_calls.get("ports") == [PORT],
          str(firewall_calls) + " / " + rule_message)

    from manager.tabs.overview import OverviewTab

    http_public_state = {
        "config": {
            "mode": "public", "enabled": True, "host": "example.com",
            "port": PORT, "protocol": "http",
        },
        "snapshot": {
            "state": "running", "health": {"ok": True},
            "pids": {1}, "addresses": ["0.0.0.0:" + str(PORT)],
        },
        "cert": {"current": {"available": False}},
        "public_test": {"state": "ok"},
        "external": {"state": "ok"},
        "env": {
            "files_ok": True, "admin": {"configured": True},
            "task_registered": True, "is_admin": True, "python": "3.12",
        },
        "public_ip": "1.2.3.4",
        "resolved": ["1.2.3.4"],
    }
    verdict = OverviewTab.evaluate(None, http_public_state)
    cert_check = next(
        (item for item in verdict.get("checks") or [] if item.get("name") == "HTTPS 证书"),
        {},
    )
    check("HTTP 公网模式不再被判证书缺失",
          verdict.get("level") == "ok" and cert_check.get("level") == "info",
          str(verdict.get("level")) + " / " + str(cert_check.get("level")))

    from manager.tabs.cert import copy_cert_sources

    cert_src = TMP / "cert_src"
    cert_dst = TMP / "cert_dst"
    cert_src.mkdir(parents=True, exist_ok=True)
    cert_dst.mkdir(parents=True, exist_ok=True)
    (cert_dst / "server.pem").write_text("original", encoding="utf-8")
    new_cert = cert_src / "server.pem"
    new_cert.write_text("replacement", encoding="utf-8")
    copied = copy_cert_sources([str(new_cert)], cert_dst)
    check("导入同名证书不覆盖原件",
          (cert_dst / "server.pem").read_text(encoding="utf-8") == "original"
          and (cert_dst / "server-1.pem").read_text(encoding="utf-8") == "replacement"
          and copied and copied[0].name == "server-1.pem",
          str([path.name for path in copied]))

    import manager.tabs.cert as cert_tab

    check(
        "证书页签公开接口可用",
        hasattr(cert_tab, "invalidate_cert_task_cache")
        and hasattr(cert_tab.tls_cert, "candidate_state"),
    )
    sample_candidate = {
        "cert_text": "x",
        "key_text": "y",
        "key_ok": True,
        "not_before": 0,
        "not_after": int(time.time()) + 365 * 86400,
        "hosts": [],
        "self_signed": False,
        "chain_count": 2,
    }
    check(
        "证书候选状态可直接调用",
        cert_tab.tls_cert.candidate_state(sample_candidate, "")[0] is True,
    )

    from core.runtime import process_control

    task_config_path = config.RUNTIME_DIR / "service_config.json"
    task_config_backup = (
        task_config_path.read_text(encoding="utf-8")
        if task_config_path.exists() else None
    )
    try:
        task_config_path.write_text(
            json.dumps({"task": "ZshuCustomTask"}, ensure_ascii=False),
            encoding="utf-8",
        )
        check("进程清理包含自定义计划任务名",
              "ZshuCustomTask" in process_control.task_names())
    finally:
        if task_config_backup is None:
            task_config_path.unlink(missing_ok=True)
        else:
            task_config_path.write_text(task_config_backup, encoding="utf-8")

    manager_script = TMP / "manager_check.py"
    manager_result = TMP / "manager_result.json"
    manager_script.write_text(
        "import json, sys, time, tkinter as tk\n"
        "sys.path.insert(0, r'" + str(ROOT) + "')\n"
        "import manager.app as A\n"
        "import manager.services as S\n"
        "calls = {'terminate': 0}\n"
        "S.process_control.terminate_all = lambda **kw: (calls.__setitem__('terminate', calls['terminate'] + 1) or ([], []))\n"
        "A.os._exit = lambda code: None\n"
        "root = tk.Tk(); root.withdraw()\n"
        "app = A.ManagerApp(root)\n"
        "app.tray_ready = True\n"
        "tabs = [app.notebook.tab(i, 'text') for i in app.notebook.tabs()]\n"
        "import manager.modules.admin_console as AC\n"
        "opened = {'count': 0}\n"
        "AC.open_console = lambda parent=None: (opened.__setitem__('count', opened['count'] + 1) or True)\n"
        "app.on_open_admin()\n"
        "app.on_close()\n"
        "root.update()\n"
        "hidden = root.state()\n"
        "app.quit_from_tray()\n"
        "time.sleep(0.8)\n"
        "counts = S.db_counts()\n"
        "json.dump({'tabs': tabs, 'hidden': hidden, 'terminate': calls['terminate'], 'counts': counts, 'open_admin': opened['count']}, open(r'" + str(manager_result) + "', 'w', encoding='utf-8'))\n"
        "print('manager ok')\n",
        encoding="utf-8",
    )
    result = run([sys.executable, str(manager_script)], timeout=90)
    data = json.loads(manager_result.read_text(encoding="utf-8")) if manager_result.exists() else {}
    check("管理器八页签", len(data.get("tabs") or []) == 8, str(data.get("tabs")))
    check("管理器页签已移除 Nginx/反向代理",
          not any(("Nginx" in str(tab) or "反向代理" in str(tab))
                  for tab in (data.get("tabs") or [])),
          str(data.get("tabs")))
    check("关闭窗口隐藏到托盘", data.get("hidden") == "withdrawn", str(data.get("hidden")))
    check("打开本机后台使用一次性票据流程", data.get("open_admin") == 1, str(data.get("open_admin")))
    check("托盘彻底退出结束进程树", data.get("terminate") == 1, str(data.get("terminate")))
    check("管理器数据库路径正确", int((data.get("counts") or {}).get("users", -1)) >= 1,
          str(data.get("counts")))
    from manager.modules import admin_account, module_registry

    check("管理器超管密码校验",
          admin_account.verify_password(ADMIN_PASS)
          and not admin_account.verify_password("wrong-password"))
    from core.auth import admin_sessions

    old_admin_token = admin_sessions.create_session(ADMIN_USER)
    admin_account.apply_credentials(ADMIN_USER, ADMIN_PASS)
    check("重建超管凭证会清空管理端会话",
          admin_sessions.get_user(old_admin_token) is None)
    manager_rows = module_registry.manager_rows()
    check("管理器模块文件齐全", all(row["exists"] for row in manager_rows),
          str([row["id"] for row in manager_rows if not row["exists"]]))
    files = {row["id"]: row["file"] for row in manager_rows}
    check("本地/公网部署为独立模块",
          files.get("local_deploy") != files.get("public_deploy")
          and "local_deploy.py" in files.get("local_deploy", "")
          and "public_deploy.py" in files.get("public_deploy", ""))

    from manager.modules import local_deploy, public_deploy

    local_ok, local_message, _ = local_deploy.validate()
    check("本地部署参数校验可执行", local_ok, local_message)
    saved_public = network_store.load_json("public", {})
    try:
        network_store.save_json(
            "public", {**saved_public, "host": "", "enabled": False}
        )
        public_ok, public_message, *_ = public_deploy.validate(object())
        check(
            "公网部署缺信息被拦截",
            not public_ok and "公网域名" in public_message,
            public_message,
        )
    finally:
        network_store.save_json("public", saved_public)

    return report()


def report() -> int:
    stop_server()
    failed = [item for item in RESULTS if not item[1]]
    print("\n" + "=" * 60)
    print("测试结果：" + str(len(RESULTS) - len(failed)) + " 通过 / " + str(len(failed)) + " 失败")
    for name, ok, detail in failed:
        print("FAILED  " + name + ((" · " + detail) if detail else ""))
    print("临时目录：" + str(TMP))
    shutil.rmtree(TMP, ignore_errors=True)
    return 0 if not failed else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        import traceback

        traceback.print_exc()
        log_path = TMP / "server.log"
        if log_path.exists():
            print("--- 服务日志尾部 ---")
            print(log_path.read_text(encoding="utf-8", errors="replace")[-2500:])
        stop_server()
        sys.exit(2)
