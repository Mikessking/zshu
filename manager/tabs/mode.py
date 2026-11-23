"""运行模式页签：本地/公网切换与重启提示。"""

import tkinter as tk
from tkinter import messagebox

from manager.services import *  # noqa: F401,F403


class ModeTab:
    def build_mode(self):
        parent = self.tab_mode
        card = self.card(parent, "运行模式（同一时间只运行一种）")
        card.pack(fill="both", expand=True, padx=4, pady=(4, 10))
        top = tk.Frame(card, bg=CARD)
        top.pack(fill="both", expand=True, padx=14, pady=(4, 12))
        top.grid_columnconfigure(0, weight=1, uniform="mode")
        top.grid_columnconfigure(1, weight=1, uniform="mode")

        def build_panel(column, title, subtitle, prefix):
            panel = tk.Frame(
                top, bg=SOFT, highlightbackground=LINE, highlightthickness=2
            )
            panel.grid(row=0, column=column, sticky="nsew",
                       padx=(0, 7) if column == 0 else (7, 0))
            head = tk.Frame(panel, bg=SOFT)
            head.pack(fill="x", padx=16, pady=(14, 2))
            tk.Label(
                head, text=title, bg=SOFT, fg=INK,
                font=("Microsoft YaHei UI", 13, "bold"),
            ).pack(side="left")
            badge = tk.Label(
                head, text="未使用", bg=LINE, fg=WHITE,
                font=("Microsoft YaHei UI", 9, "bold"), padx=10, pady=3,
            )
            badge.pack(side="right")
            tk.Label(
                panel, text=subtitle, bg=SOFT, fg=MUTED, font=FONT_SM,
                anchor="w", justify="left", wraplength=420,
            ).pack(fill="x", padx=16, pady=(0, 8))
            url_label = tk.Label(
                panel, text="—", bg=SOFT, fg=INK,
                font=("Consolas", 11, "bold"), anchor="w",
            )
            url_label.pack(fill="x", padx=16)
            status = tk.Label(
                panel, text="检测中…", bg=SOFT, fg=INK2,
                font=("Microsoft YaHei UI", 11, "bold"), anchor="w",
            )
            status.pack(fill="x", padx=16, pady=(8, 2))
            detail = tk.Label(
                panel, text="", bg=SOFT, fg=MUTED, font=FONT_SM,
                anchor="w", justify="left", wraplength=430,
            )
            detail.pack(fill="x", padx=16, pady=(0, 10))
            actions = tk.Frame(panel, bg=SOFT)
            actions.pack(fill="x", padx=16, pady=(0, 14))
            return panel, badge, url_label, status, detail, actions

        local_panel, self.mode_local_badge, self.mode_local_url, \
            self.mode_local_status, self.mode_local_detail, local_actions = build_panel(
                0, "本地测试模式",
                "只监听 127.0.0.1，使用 HTTP，不对公网开放；适合本机测试和调试。",
                "local",
            )
        public_panel, self.mode_public_badge, self.mode_public_url, \
            self.mode_public_status, self.mode_public_detail, public_actions = build_panel(
                1, "公网发布模式",
                "监听 0.0.0.0，使用 HTTPS 和正式证书；适合对外发布。",
                "public",
            )
        self.mode_local_card = local_panel
        self.mode_public_card = public_panel

        self.btn_local_switch = make_button(
            local_actions, "切换到本地模式", self.on_switch_local, "primary"
        )
        self.btn_local_switch.pack(side="left", padx=(0, 8))
        self.btn_local_open = make_button(
            local_actions, "打开本地网站", self.on_open_local
        )
        self.btn_local_open.pack(side="left")
        self.btn_public_switch = make_button(
            public_actions, "切换到公网模式", self.on_switch_public, "primary"
        )
        self.btn_public_switch.pack(side="left", padx=(0, 8))
        self.btn_public_open = make_button(
            public_actions, "打开公网网站", self.on_open_public
        )
        self.btn_public_open.pack(side="left", padx=(0, 8))
        self.btn_public_edit = make_button(
            public_actions, "打开公网配置", self.on_edit_network
        )
        self.btn_public_edit.pack(side="left")

        for button in (
            self.btn_local_switch, self.btn_local_open,
            self.btn_public_switch, self.btn_public_open, self.btn_public_edit,
        ):
            self.action_buttons.append(button)

        tk.Label(
            card,
            text="切换模式会自动重启网站服务。本地模式不会对外开放任何端口；"
                 "公网模式需要公网配置、证书和防火墙/安全组放行。"
                 "两种模式的状态都会在这里和「总览」中显示。",
            bg=CARD, fg=MUTED, font=FONT_SM, anchor="w", justify="left",
            wraplength=1040,
        ).pack(fill="x", padx=18, pady=(0, 12))

    def apply_mode(self, state):
        if not hasattr(self, "mode_local_status"):
            return
        config = state.get("config") or {}
        snapshot = state.get("snapshot") or {}
        cert = (state.get("cert") or {}).get("current") or {}
        public = state.get("public_test") or {}
        external = state.get("external") or {}
        proxy_mode = state_proxy_mode(state)
        mode = network_mode(config)
        local_active = mode == "local"
        public_active = not local_active

        self.mode_local_card.config(
            highlightbackground=GREEN if local_active else LINE
        )
        self.mode_public_card.config(
            highlightbackground=GREEN if public_active else LINE
        )
        if local_active:
            self.mode_local_badge.config(text="正在使用", bg=GREEN, fg=WHITE)
            self.mode_public_badge.config(text="未发布", bg=LINE, fg=WHITE)
        else:
            self.mode_local_badge.config(text="未使用", bg=LINE, fg=WHITE)
            self.mode_public_badge.config(text="正在使用", bg=GREEN, fg=WHITE)

        self.mode_local_url.config(text=local_url(config))
        addresses = sorted(str(item) for item in (snapshot.get("addresses") or []))
        health_ok = bool((snapshot.get("health") or {}).get("ok"))
        if local_active:
            if health_ok:
                local_status = "本地服务运行中"
                local_color = GREEN
            elif snapshot.get("pids"):
                local_status = "本地服务进程在，但网页未响应"
                local_color = RED
            else:
                local_status = "本地服务未运行"
                local_color = RED
            local_detail = "监听：" + ("、".join(addresses) or "—")
            if any(item.startswith("0.0.0.0") for item in addresses):
                local_detail += "；当前仍是全网卡监听，请点「重启服务」让本地模式生效。"
            else:
                local_detail += "；只允许本机访问。"
        else:
            local_status = "当前为公网模式，本地模式未使用"
            local_color = MUTED
            local_detail = "切换到本地模式后，网站只监听 127.0.0.1，不对公网开放。"
        self.mode_local_status.config(text=local_status, fg=local_color)
        self.mode_local_detail.config(text=local_detail)

        public_text = (
            public_url(config, proxy_mode) or "未配置"
        )
        self.mode_public_url.config(text=public_text)
        if public_active:
            if not str(config.get("host") or "").strip():
                public_status = "公网未配置"
                public_color = GOLD
                public_detail = (
                    "首次使用请填写公网域名/IP 和端口；点「打开公网配置」开始。"
                )
            elif public.get("state") == "ok":
                public_status = "公网访问正常"
                public_color = GREEN
            elif snapshot.get("state") != "running":
                public_status = "网站服务未运行"
                public_color = RED
            else:
                public_status = "公网自检未通过"
                public_color = GOLD
            detail_parts = []
            if cert.get("available"):
                detail_parts.append(
                    str(cert.get("detail") or "证书")
                    + " · 剩余 " + str(cert.get("days_left") or 0) + " 天"
                )
            else:
                detail_parts.append("证书未安装")
            if public.get("detail"):
                detail_parts.append(str(public.get("detail")))
            if external.get("state") == "fail":
                detail_parts.append("外部节点无法连接")
            elif external.get("state") == "ok":
                detail_parts.append("外部节点已连接")
            public_detail = "；".join(detail_parts) or "等待检测"
        else:
            public_status = "当前为本地模式，公网未发布"
            public_color = MUTED
            public_detail = (
                "公网配置已保留：" + public_text
                + "；切换到公网模式后才会对外监听 0.0.0.0 并使用 HTTPS。"
            )
        self.mode_public_status.config(text=public_status, fg=public_color)
        self.mode_public_detail.config(text=public_detail)

    def on_switch_local(self):
        self.request_mode_switch("local")

    def on_switch_public(self):
        self.request_mode_switch("public")

    def request_mode_switch(self, mode):
        """统一入口：忙时排队，保证切换动作最终一定执行。"""
        if mode not in ("local", "public"):
            return
        if self.busy:
            self.pending_mode_switch = mode
            self.footer_status.config(
                text="当前操作完成后会自动切换运行模式…", fg=GOLD
            )
            return
        self.perform_mode_switch(mode)

    def flush_pending_mode_switch(self):
        if self.busy or not self.pending_mode_switch:
            return
        mode = self.pending_mode_switch
        self.pending_mode_switch = None
        self.root.after(300, lambda m=mode: self.perform_mode_switch(m))

    def perform_mode_switch(self, mode):
        if self.busy:
            self.pending_mode_switch = mode
            return
        config = read_network()
        host = str(config.get("host") or "").strip()
        use_self_signed = False

        if mode == "public":
            if not host:
                messagebox.showinfo(
                    "先配置公网地址",
                    "切换公网模式前，请先在「公网配置」填写公网域名或 IP。",
                )
                self.on_edit_network()
                return
            if str(config.get("protocol") or "https").lower() != "https":
                if not messagebox.askyesno(
                    "HTTP 公网模式",
                    "当前公网协议是 HTTP，登录和后台管理会被服务端拒绝。\n"
                    "仍要切换到公网模式吗？建议先改为 HTTPS。",
                ):
                    return
            else:
                ok_strategy, use_self_signed, note, target_host = (
                    self.prepare_certificate_strategy(host)
                )
                if not ok_strategy:
                    messagebox.showinfo("已取消切换", note)
                    return
                if target_host and target_host != host:
                    host = target_host
                    config["host"] = target_host
            config["mode"] = "public"
            config["enabled"] = True
            title = "切换到公网模式"
        else:
            config["mode"] = "local"
            config["enabled"] = False
            title = "切换到本地模式"

        old_port = service_port()
        old_pids = running_service_pids(old_port)

        def task():
            ok_config, config_message, saved = reconfigure_network(
                config, old_port, old_pids
            )
            if not ok_config:
                return False, config_message
            config.update(saved or {})
            if mode == "local":
                try:
                    process_control.remove_legacy_nginx_tasks()
                    process_control.stop_legacy_nginx()
                except Exception:
                    pass
            if mode == "public":
                message = "已切换到公网发布模式。\n服务将监听 0.0.0.0 并使用 HTTPS。"
                if str(config.get("protocol")) == "https":
                    try:
                        info = tls_cert.ensure_certificate(
                            TLS_DIR,
                            tls_cert.collect_hosts(host),
                            source_dir=SOURCE_DIR,
                            host=host,
                            allow_self_signed=use_self_signed,
                        )
                        message += "\n证书：" + str(info.get("detail") or "已就绪")
                    except Exception as exc:
                        message += "\n证书准备失败：" + str(exc)
            else:
                message = (
                    "已切换到本地测试模式。\n"
                    "服务只监听 127.0.0.1，使用 HTTP，不对公网开放。"
                )
            ok, start_message = start_service_best()
            self.pending_net_refresh = True
            return ok, message + "\n" + start_message

        self.run_async(task, title, timeout=300)

    def current_proxy_mode(self):
        with self.lock:
            state = dict(self.state)
            state["public_ip"] = self.public_ip
        return state_proxy_mode(state)

    # Nginx 与内置反向代理已移除，入口固定为 Python 直连。

    def open_mode_tab(self):
        self.notebook.select(self.tab_mode)
