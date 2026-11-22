#!/usr/bin/env python3
"""公网部署模块：校验公网信息并完成防火墙、开机任务与启动。

必须填写公网域名/IP、端口与协议；HTTPS 还必须能准备证书。
"""

import contextlib
import io
from tkinter import messagebox

from manager import services


def validate(app):
    """返回 (ok, message, config, use_self_signed, host_note)。"""
    config = services.read_network()
    missing = []
    host = str(config.get("host") or "").strip()
    if not host:
        missing.append("公网域名/IP")
    try:
        port = int(config.get("port") or services.service_port())
    except (TypeError, ValueError):
        missing.append("公网端口")
        port = services.service_port()
    if port <= 0 or port > 65535:
        missing.append("公网端口")
    protocol = str(config.get("protocol") or "https").lower()
    if protocol not in ("http", "https"):
        missing.append("访问协议")
    if missing:
        return False, "公网部署需要填写：" + "、".join(missing), config, False, ""

    use_self_signed = False
    host_note = ""
    if protocol == "https":
        ok_strategy, use_self_signed, note, target_host = app.prepare_certificate_strategy(host)
        if not ok_strategy:
            return False, note, config, False, ""
        if target_host and target_host != host:
            config["host"] = target_host
            host_note = "\n公网地址已按证书改为：" + target_host
    config["mode"] = "public"
    config["enabled"] = True
    return True, "", config, use_self_signed, host_note


def deploy(app):
    ok, message, config, use_self_signed, host_note = validate(app)
    if not ok:
        messagebox.showinfo("公网部署校验", message, parent=app.root)
        if "需要填写" in message:
            app.on_edit_network()
        return False

    if not services.is_admin():
        if messagebox.askyesno(
            "需要管理员权限",
            "公网部署需要管理员权限（放行防火墙、注册开机自启）。\n"
            "是否以管理员身份重新打开综合管理器？",
            parent=app.root,
        ):
            app.relaunch_as_admin("deploy")
        return False

    old_port = services.service_port()
    old_pids = services.running_service_pids(old_port)
    try:
        services.save_network(config)
        app.pending_net_refresh = True
    except Exception as exc:
        messagebox.showerror("保存公网配置失败", str(exc), parent=app.root)
        return False

    def task():
        messages = []
        ok_stop, stop_message = services.stop_service_for_reconfigure(old_port, old_pids)
        if not ok_stop:
            return False, "旧服务停止失败：" + stop_message
        ports = [services.service_port()]
        try:
            public_port = int(config.get("port") or services.service_port())
            if public_port not in ports:
                ports.append(public_port)
        except (TypeError, ValueError):
            pass
        for port in ports:
            rule_ok, rule_message = services.add_firewall_rule(port)
            messages.append(
                ("防火墙 " + str(port) + "：" + rule_message)
                if rule_ok
                else ("防火墙 " + str(port) + " 失败：" + rule_message)
            )

        if str(config.get("protocol") or "https").lower() == "https":
            try:
                services.tls_cert.ensure_certificate(
                    services.TLS_DIR,
                    services.tls_cert.collect_hosts(config.get("host", "")),
                    source_dir=services.SOURCE_DIR,
                    host=config.get("host", ""),
                    allow_self_signed=use_self_signed,
                )
            except Exception as exc:
                return False, "证书准备失败：" + str(exc)

        scheme = (
            "https"
            if str(config.get("protocol") or "https").lower() == "https"
            else "http"
        )
        buffer = io.StringIO()
        ok_task = False
        try:
            with contextlib.redirect_stdout(buffer), contextlib.redirect_stderr(buffer):
                ok_task = services.deploy.register_task(services.TASK_NAME, scheme)
        except Exception as exc:
            messages.append("注册任务异常：" + str(exc))
        if ok_task:
            messages.append("开机自启任务已注册，网站服务已启动。")
        else:
            tail = [line for line in buffer.getvalue().splitlines() if line.strip()][-6:]
            if tail:
                messages.append("部署输出：\n" + "\n".join(tail))
            messages.append("开机自启注册未完成，正在尝试直接启动服务…")
            ok_direct, direct_message = services.start_service_best()
            messages.append(direct_message)
            ok_task = ok_direct

        proxy_mode = services.state_proxy_mode(app.state)
        messages.append(
            "网站地址："
            + (services.public_url(config, proxy_mode) or "未配置")
        )
        return ok_task, "\n".join(messages) + host_note

    app.run_async(task, "公网部署")
    return True
