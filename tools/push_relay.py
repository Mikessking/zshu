#!/usr/bin/env python3
"""天枢推送 relay（APNs + FCM）。

平台主服务只持有 relay 地址与 HMAC 密钥；本 relay 负责真正的 APNs/FCM 调用。
它依赖 `cryptography` / `PyJWT` / `httpx[http2]`，与主服务的零依赖核心隔离。

环境变量：
  RELAY_SECRET            必填，和主服务 ZSHU_PUSH_RELAY_SECRET 一致
  RELAY_HOST / RELAY_PORT 监听地址，默认 127.0.0.1:8790
  RELAY_DRY_RUN=1         只校验签名与参数，不真正发送
  APNS_KEY_PATH           .p8 私钥路径
  APNS_KEY_ID             Apple Key ID
  APNS_TEAM_ID            Apple Team ID
  APNS_TOPIC              App Bundle ID
  APNS_ENV                sandbox 或 production，默认 production
  FCM_SERVICE_ACCOUNT     Firebase 服务账号 JSON 路径
  FCM_PROJECT_ID          可选；默认取服务账号中的 project_id

启动：
  python tools/push_relay.py
检查配置：
  python tools/push_relay.py --check
"""

import argparse
import hashlib
import hmac
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

MAX_BODY = 64 * 1024


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


SECRET = _env("RELAY_SECRET")
HOST = _env("RELAY_HOST", "127.0.0.1") or "127.0.0.1"
PORT = int(_env("RELAY_PORT", "8790") or 8790)
DRY_RUN = _env("RELAY_DRY_RUN", "").lower() in ("1", "true", "yes", "on")
APNS_KEY_PATH = _env("APNS_KEY_PATH")
APNS_KEY_ID = _env("APNS_KEY_ID")
APNS_TEAM_ID = _env("APNS_TEAM_ID")
APNS_TOPIC = _env("APNS_TOPIC")
APNS_ENV = (_env("APNS_ENV", "production") or "production").lower()
FCM_SERVICE_ACCOUNT = _env("FCM_SERVICE_ACCOUNT")
FCM_PROJECT_ID = _env("FCM_PROJECT_ID")

_LOCK = threading.Lock()
_APNS_TOKEN = {"value": "", "expires": 0.0}
_FCM_TOKEN = {"value": "", "expires": 0.0}


def sign(body: bytes, secret: str = None) -> str:
    key = (SECRET if secret is None else secret).encode("utf-8")
    return "sha256=" + hmac.new(key, body, hashlib.sha256).hexdigest()


def verify_signature(signature: str, body: bytes, secret: str = None) -> bool:
    if not signature:
        return False
    expected = sign(body, secret)
    return hmac.compare_digest(signature.strip(), expected)


def normalize_data(data) -> dict:
    """FCM data 只接受字符串值；嵌套结构转成 JSON 字符串。"""
    result = {}
    if not isinstance(data, dict):
        return result
    for key, value in list(data.items())[:40]:
        if value is None:
            continue
        name = str(key)[:64]
        if isinstance(value, str):
            result[name] = value[:1000]
        else:
            result[name] = json.dumps(value, ensure_ascii=False)[:1000]
    return result


def build_apns_payload(message: dict) -> bytes:
    data = normalize_data(message.get("data"))
    payload = {
        "aps": {
            "alert": {
                "title": str(message.get("title") or "")[:100],
                "body": str(message.get("body") or "")[:500],
            },
            "sound": "default",
        }
    }
    if data:
        # 自定义字段必须放在 APNs payload 顶层，客户端从 userInfo 直接读取。
        payload.update(data)
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


def _mask(token: str) -> str:
    token = str(token or "")
    if len(token) <= 12:
        return token[:2] + "***"
    return token[:6] + "…" + token[-4:]


def apns_ready() -> bool:
    return bool(
        APNS_KEY_PATH
        and APNS_KEY_ID
        and APNS_TEAM_ID
        and APNS_TOPIC
        and os.path.exists(APNS_KEY_PATH)
    )


def fcm_ready() -> bool:
    return bool(FCM_SERVICE_ACCOUNT and os.path.exists(FCM_SERVICE_ACCOUNT))


def _apns_jwt() -> str:
    import jwt

    now = int(time.time())
    with _LOCK:
        if _APNS_TOKEN["value"] and _APNS_TOKEN["expires"] > now + 60:
            return _APNS_TOKEN["value"]
    with open(APNS_KEY_PATH, "rb") as handle:
        private_key = handle.read()
    token = jwt.encode(
        {"iss": APNS_TEAM_ID, "iat": now},
        private_key,
        algorithm="ES256",
        headers={"kid": APNS_KEY_ID},
    )
    with _LOCK:
        _APNS_TOKEN["value"] = token
        _APNS_TOKEN["expires"] = now + 2400
    return token


class ProviderError(RuntimeError):
    """APNs/FCM 返回的错误；permanent 表示设备令牌已失效。"""

    def __init__(self, provider: str, status: int, code: str, message: str, permanent: bool):
        super().__init__(message)
        self.provider = provider
        self.status = int(status or 0)
        self.code = str(code or "")
        self.permanent = bool(permanent)


def _send_apns(token: str, message: dict) -> None:
    if not apns_ready():
        raise ImportError("APNs 未配置（需要 APNS_KEY_PATH / KEY_ID / TEAM_ID / TOPIC）")
    import httpx

    host = "api.sandbox.push.apple.com" if APNS_ENV == "sandbox" else "api.push.apple.com"
    headers = {
        "authorization": "bearer " + _apns_jwt(),
        "apns-topic": APNS_TOPIC,
        "apns-push-type": "alert",
        "apns-priority": "10",
    }
    with httpx.Client(http2=True, timeout=10) as client:
        response = client.post(
            "https://" + host + "/3/device/" + token,
            content=build_apns_payload(message),
            headers=headers,
        )
    if response.status_code != 200:
        try:
            payload = response.json()
        except Exception:
            payload = {}
        reason = str(payload.get("reason") or "")
        permanent = response.status_code in (400, 410) and reason in (
            "BadDeviceToken",
            "DeviceTokenNotForTopic",
            "Unregistered",
            "ExpiredToken",
        )
        raise ProviderError(
            "apns",
            response.status_code,
            reason or "apns_error",
            response.text[:200],
            permanent,
        )


def _fcm_credentials() -> dict:
    with open(FCM_SERVICE_ACCOUNT, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _fcm_access_token() -> str:
    import jwt

    now = int(time.time())
    with _LOCK:
        if _FCM_TOKEN["value"] and _FCM_TOKEN["expires"] > now + 60:
            return _FCM_TOKEN["value"]
    credentials = _fcm_credentials()
    assertion = jwt.encode(
        {
            "iss": credentials["client_email"],
            "scope": "https://www.googleapis.com/auth/firebase.messaging",
            "aud": credentials.get("token_uri") or "https://oauth2.googleapis.com/token",
            "iat": now,
            "exp": now + 3600,
        },
        credentials["private_key"],
        algorithm="RS256",
    )
    body = urllib.parse.urlencode({
        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
        "assertion": assertion,
    }).encode("utf-8")
    request = urllib.request.Request(
        credentials.get("token_uri") or "https://oauth2.googleapis.com/token",
        data=body,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:
        payload = json.loads(response.read().decode("utf-8"))
    token = payload.get("access_token") or ""
    if not token:
        raise RuntimeError("FCM 获取 access_token 失败")
    with _LOCK:
        _FCM_TOKEN["value"] = token
        _FCM_TOKEN["expires"] = now + int(payload.get("expires_in") or 3600)
    return token


def _send_fcm(token: str, message: dict) -> None:
    if not fcm_ready():
        raise ImportError("FCM 未配置（需要 FCM_SERVICE_ACCOUNT）")
    credentials = _fcm_credentials()
    project = FCM_PROJECT_ID or credentials.get("project_id") or ""
    if not project:
        raise ImportError("FCM 服务账号缺少 project_id")
    data = normalize_data(message.get("data"))
    payload = {
        "message": {
            "token": token,
            "notification": {
                "title": str(message.get("title") or "")[:100],
                "body": str(message.get("body") or "")[:500],
            },
        }
    }
    if data:
        payload["message"]["data"] = data
    request = urllib.request.Request(
        "https://fcm.googleapis.com/v1/projects/" + project + "/messages:send",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + _fcm_access_token(),
            "Content-Type": "application/json; charset=utf-8",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            if response.status >= 300:
                raise RuntimeError("FCM 返回 " + str(response.status))
    except urllib.error.HTTPError as exc:
        raw = exc.read(4000).decode("utf-8", "replace")
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {}
        error = payload.get("error") if isinstance(payload.get("error"), dict) else {}
        code = str(error.get("status") or error.get("message") or "fcm_error")
        permanent = exc.code == 404 or (
            exc.code == 400
            and code.upper() in ("INVALID_ARGUMENT", "UNREGISTERED", "NOT_FOUND")
        )
        raise ProviderError("fcm", exc.code, code, raw[:200], permanent) from exc


def deliver(message: dict) -> dict:
    provider = str(message.get("provider") or "").strip().lower()
    token = str(message.get("token") or "").strip()
    if provider not in ("apns", "fcm"):
        raise ValueError("provider 只能是 apns 或 fcm")
    if not (8 <= len(token) <= 512):
        raise ValueError("设备令牌长度不正确")
    if DRY_RUN:
        return {"ok": True, "provider": provider, "dry_run": True}
    if provider == "apns":
        _send_apns(token, message)
    else:
        _send_fcm(token, message)
    return {"ok": True, "provider": provider}


class RelayHandler(BaseHTTPRequestHandler):
    server_version = "ZshuPushRelay/1"

    def log_message(self, fmt, *args):
        sys.stdout.write("[relay] " + (fmt % args) + "\n")

    def _json(self, status: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if urllib.parse.urlparse(self.path).path != "/health":
            self._json(404, {"ok": False, "error": "not found", "code": "not_found"})
            return
        self._json(200, {
            "ok": True,
            "dry_run": DRY_RUN,
            "apns": apns_ready(),
            "fcm": fcm_ready(),
        })

    def do_POST(self):
        if urllib.parse.urlparse(self.path).path != "/push":
            self._json(404, {"ok": False, "error": "not found", "code": "not_found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except (TypeError, ValueError):
            length = 0
        if length <= 0 or length > MAX_BODY:
            self._json(400, {"ok": False, "error": "请求体大小不正确", "code": "bad_request"})
            return
        body = self.rfile.read(length)
        if not verify_signature(self.headers.get("X-Zshu-Signature", ""), body):
            self._json(401, {"ok": False, "error": "签名校验失败", "code": "unauthorized"})
            return
        try:
            message = json.loads(body.decode("utf-8"))
            if not isinstance(message, dict):
                raise ValueError("请求体必须是 JSON 对象")
            result = deliver(message)
        except ValueError as exc:
            self._json(400, {"ok": False, "error": str(exc), "code": "bad_request"})
            return
        except ImportError as exc:
            self._json(503, {"ok": False, "error": str(exc), "code": "service_unavailable"})
            return
        except ProviderError as exc:
            self._json(502, {
                "ok": False,
                "error": str(exc)[:200],
                "code": "upstream_error",
                "provider": exc.provider,
                "provider_status": exc.status,
                "provider_code": exc.code,
                "permanent": exc.permanent,
            })
            return
        except Exception as exc:
            self._json(502, {"ok": False, "error": str(exc)[:200], "code": "upstream_error"})
            return
        print(
            time.strftime("%Y-%m-%d %H:%M:%S"),
            "推送", message.get("provider"), _mask(message.get("token")),
            "dry_run" if result.get("dry_run") else "sent",
        )
        self._json(200, result)


def readiness() -> dict:
    return {
        "secret": bool(SECRET),
        "dry_run": DRY_RUN,
        "apns": apns_ready(),
        "fcm": fcm_ready(),
        "host": HOST,
        "port": PORT,
    }


def main(argv=None) -> int:
    global DRY_RUN, HOST, PORT
    parser = argparse.ArgumentParser(description="天枢推送 relay")
    parser.add_argument("--check", action="store_true", help="只检查配置后退出")
    parser.add_argument("--dry-run", action="store_true", help="只校验，不真正发送")
    parser.add_argument("--host", default=HOST)
    parser.add_argument("--port", type=int, default=PORT)
    args = parser.parse_args(argv)

    if args.dry_run:
        DRY_RUN = True
    HOST, PORT = args.host, args.port

    status = readiness()
    if args.check:
        print(json.dumps(status, ensure_ascii=False, indent=2))
        ready = status["secret"] and (
            status["dry_run"] or status["apns"] or status["fcm"]
        )
        return 0 if ready else 1
    if not SECRET:
        print("× 未设置 RELAY_SECRET，拒绝启动")
        return 1
    if not (DRY_RUN or apns_ready() or fcm_ready()):
        print("× APNs 与 FCM 均未配置；可先加 --dry-run 验证链路")
        return 1

    server = ThreadingHTTPServer((HOST, PORT), RelayHandler)
    print("推送 relay 监听 " + HOST + ":" + str(PORT) + ("（dry-run）" if DRY_RUN else ""))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("已停止")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
