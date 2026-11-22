#!/usr/bin/env python3
"""天枢 · 进程树清理

按项目目录查找并结束 python / pythonw / lego 进程，并清理旧版 Nginx 残留（平台已取消 Nginx），
同时停止本项目相关的 Windows 计划任务。
"""

import json
import os
import subprocess
import time

from core import config as core_config

BASE_DIR = core_config.BASE_DIR
TASKS = (
    "TianshuWeb",
    "TianshuCertRenew",
)
LEGACY_NGINX_TASKS = (
    "TianshuNginx",
    "TianshuNginxReload",
)


def _hidden_kwargs():
    if os.name == "nt":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


def _run(args, timeout=10):
    try:
        return subprocess.run(
            [str(item) for item in args],
            capture_output=True,
            text=True,
            encoding="mbcs",
            errors="replace",
            timeout=timeout,
            **_hidden_kwargs(),
        )
    except Exception:
        return None


def project_processes(base_dir=None, exclude_pid=None):
    if os.name != "nt":
        return []
    root = str(base_dir or BASE_DIR).replace("'", "''")
    script = (
        "$root='" + root + "';"
        "Get-CimInstance Win32_Process | Where-Object {"
        "$_.Name -match '^(python|pythonw|lego)\\.exe$' -and "
        "$_.CommandLine -and "
        "$_.CommandLine.IndexOf($root,[System.StringComparison]::OrdinalIgnoreCase) -ge 0"
        "} | Select-Object ProcessId,Name,CommandLine | ConvertTo-Json -Compress"
    )
    result = _run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        timeout=15,
    )
    if result is None:
        return []
    raw = (result.stdout or "").strip()
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except Exception:
        return []
    if isinstance(data, dict):
        data = [data]
    current = int(exclude_pid if exclude_pid is not None else os.getpid())
    processes = []
    for item in data:
        try:
            pid = int(item.get("ProcessId") or 0)
        except Exception:
            continue
        if not pid or pid == current:
            continue
        processes.append(
            {
                "pid": pid,
                "name": str(item.get("Name") or ""),
                "command": str(item.get("CommandLine") or ""),
            }
        )
    return processes


def task_names() -> list:
    """内置任务名 + 部署时可能自定义的任务名。"""
    names = list(TASKS)
    try:
        data = json.loads(
            (core_config.RUNTIME_DIR / "service_config.json").read_text(
                encoding="utf-8-sig"
            )
        )
        custom = str(data.get("task") or "").strip()
        if custom and custom not in names:
            names.append(custom)
    except Exception:
        pass
    return names


def stop_tasks():
    messages = []
    for task in task_names():
        result = _run(["schtasks", "/End", "/TN", task], timeout=12)
        if result is not None and result.returncode == 0:
            messages.append("已停止任务 " + task)
    return messages


def remove_legacy_nginx_tasks():
    """停止并删除旧版 Nginx 计划任务；平台已取消 Nginx。"""
    messages = []
    for task in LEGACY_NGINX_TASKS:
        _run(["schtasks", "/End", "/TN", task], timeout=10)
        result = _run(["schtasks", "/Delete", "/TN", task, "/F"], timeout=10)
        if result is not None and result.returncode == 0:
            messages.append("已删除旧任务 " + task)
    return messages


def stop_legacy_nginx(base_dir=None):
    """只结束项目目录下的旧版 nginx.exe，避免误杀其他 Nginx。"""
    if os.name != "nt":
        return []
    root = str(base_dir or BASE_DIR).replace("'", "''")
    script = (
        "$root='" + root + "';"
        "Get-CimInstance Win32_Process -Filter \"Name='nginx.exe'\" | "
        "Where-Object { $_.CommandLine -and "
        "$_.CommandLine.IndexOf($root,[System.StringComparison]::OrdinalIgnoreCase) -ge 0 } | "
        "Select-Object -ExpandProperty ProcessId"
    )
    result = _run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        timeout=15,
    )
    if result is None:
        return []
    messages = []
    for line in (result.stdout or "").splitlines():
        text = line.strip()
        if not text.isdigit():
            continue
        killed = _run(["taskkill", "/PID", text, "/T", "/F"], timeout=10)
        if killed is not None and killed.returncode == 0:
            messages.append("已结束旧版 Nginx PID " + text)
    return messages


def terminate_all(base_dir=None, exclude_pid=None):
    """结束本项目全部进程；返回 (剩余进程, 执行记录)。"""
    messages = stop_tasks()
    messages.extend(remove_legacy_nginx_tasks())
    messages.extend(stop_legacy_nginx(base_dir))

    for _ in range(2):
        processes = project_processes(base_dir, exclude_pid=exclude_pid)
        if not processes:
            break
        for item in processes:
            result = _run(
                ["taskkill", "/PID", str(item["pid"]), "/T", "/F"],
                timeout=10,
            )
            if result is not None and result.returncode == 0:
                messages.append(
                    "已结束 " + item["name"] + " PID " + str(item["pid"])
                )
        time.sleep(1)

    remaining = project_processes(base_dir, exclude_pid=exclude_pid)
    return remaining, messages


if __name__ == "__main__":
    remaining, messages = terminate_all()
    for line in messages:
        print(line)
    if remaining:
        print("仍残留：")
        for item in remaining:
            print(" ", item["pid"], item["name"], item["command"][:160])
    else:
        print("本项目进程已全部结束。")
