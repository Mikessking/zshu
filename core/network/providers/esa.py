#!/usr/bin/env python3
"""天枢 · ESA 缓存刷新

通过阿里云 ESA OpenAPI（PurgeCaches）清除边缘节点缓存。
只使用标准库；AccessKey 复用证书模块的加密存储。
"""

import hashlib
import hmac
import json
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

from core.network import store
from core.network.providers import cert_renew

SETTING_KEY = "esa_cache"
ENDPOINT = "esa.cn-hangzhou.aliyuncs.com"
API_VERSION = "2024-09-10"
EMPTY_SHA256 = hashlib.sha256(b"").hexdigest()

DEFAULT_CONFIG = {
    "site_id": "",
    "last_purge": 0,
    "last_type": "",
    "last_task_id": "",
    "last_result": "",
}


def load_config():
    config = dict(DEFAULT_CONFIG)
    data = store.load_json("esa_cache", {})
    if isinstance(data, dict):
        config.update(data)
    return config


def save_config(config):
    data = dict(DEFAULT_CONFIG)
    data.update(config or {})
    store.save_json("esa_cache", data, actor="manager")
    return data


def site_id():
    value = str(load_config().get("site_id") or "").strip()
    if not value:
        raise RuntimeError("尚未填写 ESA 站点 ID")
    if not value.isdigit():
        raise RuntimeError("ESA 站点 ID 应为纯数字")
    return value


def credentials():
    try:
        config = cert_renew.load_config()
        key_id = str(config.get("aliyun_key_id") or "").strip()
        secret = cert_renew.decrypt_secret(
            str(config.get("aliyun_secret_enc") or "")
        )
    except Exception as exc:
        raise RuntimeError(
            "无法读取已保存的 AccessKey，请在「证书」页重新填写"
        ) from exc
    if not key_id or not secret:
        raise RuntimeError("尚未配置阿里云 AccessKey，请先在「证书」页填写")
    return key_id, secret


def _quote(value):
    return urllib.parse.quote(str(value), safe="-_.~")


def _canonical_query(params):
    items = sorted((str(k), str(v)) for k, v in params.items() if v is not None)
    return "&".join(_quote(k) + "=" + _quote(v) for k, v in items)


def _sign(method, uri, query, headers, secret):
    signed_headers = ";".join(sorted(headers))
    canonical_headers = "".join(
        name + ":" + str(headers[name]).strip() + "\n"
        for name in sorted(headers)
    )
    canonical_request = "\n".join(
        [
            method.upper(),
            uri,
            query,
            canonical_headers,
            signed_headers,
            EMPTY_SHA256,
        ]
    )
    string_to_sign = "ACS3-HMAC-SHA256\n" + hashlib.sha256(
        canonical_request.encode("utf-8")
    ).hexdigest()
    signature = hmac.new(
        secret.encode("utf-8"),
        string_to_sign.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()
    return signed_headers, signature


def _error_text(status, raw):
    code = ""
    message = ""
    try:
        data = json.loads(raw)
        code = str(data.get("Code") or data.get("code") or "").strip()
        message = str(data.get("Message") or data.get("message") or "").strip()
    except Exception:
        pass
    if not message:
        message = raw.strip()[:300]
    text = "ESA 接口返回 " + str(status)
    if code:
        text += "（" + code + "）"
    if message:
        text += "：" + message
    return text


def call(action, params, timeout=30):
    key_id, secret = credentials()
    query = _canonical_query(params)
    headers = {
        "host": ENDPOINT,
        "x-acs-action": action,
        "x-acs-version": API_VERSION,
        "x-acs-date": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "x-acs-signature-nonce": uuid.uuid4().hex,
        "x-acs-content-sha256": EMPTY_SHA256,
    }
    signed_headers, signature = _sign("POST", "/", query, headers, secret)
    authorization = (
        "ACS3-HMAC-SHA256 Credential="
        + key_id
        + ",SignedHeaders="
        + signed_headers
        + ",Signature="
        + signature
    )
    url = "https://" + ENDPOINT + "/" + ("?" + query if query else "")
    request = urllib.request.Request(
        url,
        data=b"",
        method="POST",
        headers={
            **headers,
            "Authorization": authorization,
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        raise RuntimeError(_error_text(exc.code, raw)) from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("无法连接 ESA 接口：" + str(exc.reason)) from exc
    try:
        return json.loads(raw) if raw.strip() else {}
    except ValueError as exc:
        raise RuntimeError("ESA 接口返回了无法解析的内容") from exc


def _task_id(data):
    value = str(data.get("TaskId") or "").strip()
    if not value:
        raise RuntimeError("ESA 未返回任务 ID，请稍后在控制台确认刷新结果")
    return value


def purge_files(urls):
    urls = [str(item).strip() for item in urls if str(item).strip()]
    if not urls:
        raise ValueError("没有需要刷新的地址")
    site = site_id()
    payload = json.dumps(
        {"Files": urls}, ensure_ascii=False, separators=(",", ":")
    )
    data = call(
        "PurgeCaches",
        {"SiteId": site, "Type": "file", "Content": payload},
    )
    task_id = _task_id(data)
    store.audit(
        "manager",
        "刷新 ESA 缓存",
        site,
        "file · " + ", ".join(urls[:5])[:300] + " · 任务 " + task_id,
    )
    return task_id


def purge_all():
    site = site_id()
    payload = json.dumps(
        {"PurgeAll": True}, ensure_ascii=False, separators=(",", ":")
    )
    data = call(
        "PurgeCaches",
        {
            "SiteId": site,
            "Type": "purgeall",
            "Content": payload,
            "Force": "true",
        },
    )
    task_id = _task_id(data)
    store.audit("manager", "刷新 ESA 全部缓存", site, "任务 " + task_id)
    return task_id


def get_quota(purge_type="file"):
    data = call(
        "GetPurgeQuota",
        {"SiteId": site_id(), "Type": str(purge_type or "file")},
    )
    return {
        "quota": str(data.get("Quota") or ""),
        "usage": str(data.get("Usage") or ""),
    }


def quota_text(purge_type="file"):
    try:
        data = get_quota(purge_type)
    except Exception:
        return ""
    if not data.get("quota"):
        return ""
    return "今日配额：已用 " + (data.get("usage") or "0") + " / " + data["quota"]
