"""总览页签：状态卡片、健康评估与运行摘要。"""

import tkinter as tk
from tkinter import ttk

from manager.services import *  # noqa: F401,F403


class OverviewTab:
    def card(self, parent, title=None):
        frame = tk.Frame(
            parent, bg=CARD, highlightbackground=LINE, highlightthickness=1
        )
        if title:
            tk.Label(
                frame, text=title, bg=CARD, fg=INK, font=FONT_CARD, anchor="w"
            ).pack(fill="x", padx=16, pady=(12, 2))
        return frame

    def make_scrollable(self, tab):
        """给标签页增加垂直滚动，避免内容超出窗口后无法查看。"""
        canvas = tk.Canvas(tab, bg=BG, highlightthickness=0)
        scrollbar = ttk.Scrollbar(tab, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=scrollbar.set)
        canvas.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")
        body = tk.Frame(canvas, bg=BG)
        window = canvas.create_window((0, 0), window=body, anchor="nw")

        def sync_region(_event=None):
            canvas.configure(scrollregion=canvas.bbox("all"))

        def sync_width(event):
            canvas.itemconfigure(window, width=event.width)

        body.bind("<Configure>", sync_region)
        canvas.bind("<Configure>", sync_width)
        return body, canvas

    def bind_mousewheel(self, root_widget, canvas):
        """滚轮只作用于页面；Text/Treeview 保留自身滚动。"""
        def on_wheel(event):
            step = -1 if event.delta > 0 else 1
            canvas.yview_scroll(step * 3, "units")

        def bind_tree(widget):
            try:
                if not isinstance(widget, (tk.Text, ttk.Treeview)):
                    widget.bind("<MouseWheel>", on_wheel, add="+")
            except Exception:
                pass
            for child in widget.winfo_children():
                bind_tree(child)

        bind_tree(root_widget)
        canvas.bind("<MouseWheel>", on_wheel, add="+")

    def build_overview(self):
        parent = self.tab_overview
        holder = tk.Frame(parent, bg=BG)
        holder.pack(fill="both", expand=True, padx=4, pady=4)

        self.status_card = tk.Frame(
            holder, bg=CARD, highlightbackground=LINE, highlightthickness=1
        )
        self.status_card.pack(fill="x", pady=(0, 10))
        self.status_strip = tk.Frame(self.status_card, bg=GOLD, width=8)
        self.status_strip.pack(side="left", fill="y")
        status_body = tk.Frame(self.status_card, bg=CARD)
        status_body.pack(side="left", fill="both", expand=True, padx=18, pady=14)
        self.big_title = tk.Label(
            status_body, text="正在检测网站状态…", bg=CARD, fg=INK,
            font=FONT_BIG, anchor="w",
        )
        self.big_title.pack(anchor="w")
        self.big_detail = tk.Label(
            status_body, text="请稍候，正在检查服务、证书、域名和公网端口。",
            bg=CARD, fg=INK2, font=FONT, anchor="w", justify="left", wraplength=900,
        )
        self.big_detail.pack(anchor="w", pady=(6, 2))
        self.big_action = tk.Label(
            status_body, text="", bg=CARD, fg=GOLD, font=FONT_SM,
            anchor="w", justify="left", wraplength=900,
        )
        self.big_action.pack(anchor="w")

        url_card = tk.Frame(
            holder, bg=CARD, highlightbackground=LINE, highlightthickness=1
        )
        url_card.pack(fill="x", pady=(0, 10))
        row = tk.Frame(url_card, bg=CARD)
        row.pack(fill="x", padx=16, pady=10)
        tk.Label(
            row, text="网站地址", bg=CARD, fg=MUTED, font=FONT_SM
        ).pack(side="left")
        self.url_label = tk.Label(
            row, text="—", bg=CARD, fg=INK, font=("Consolas", 12, "bold"),
            anchor="w",
        )
        self.url_label.pack(side="left", padx=(12, 16))
        self.btn_open_site = make_button(row, "打开网站", self.on_open_site, "primary")
        self.btn_open_site.pack(side="left", padx=(0, 8))
        self.btn_open_admin = make_button(row, "打开本机后台", self.on_open_admin)
        self.btn_open_admin.pack(side="left", padx=(0, 8))
        self.btn_copy_url = make_button(row, "复制地址", self.on_copy_url)
        self.btn_copy_url.pack(side="left")
        for button in (self.btn_open_site, self.btn_open_admin, self.btn_copy_url):
            self.action_buttons.append(button)

        checks_card = self.card(holder, "能访问吗？逐项检查")
        checks_card.pack(fill="both", expand=True, pady=(0, 10))
        self.overview_tree = ttk.Treeview(
            checks_card, columns=("state", "item", "detail"),
            show="headings", style="Mgr.Treeview", height=8,
        )
        self.overview_tree.heading("state", text="状态")
        self.overview_tree.heading("item", text="检查项")
        self.overview_tree.heading("detail", text="说明")
        self.overview_tree.column("state", width=90, anchor="center")
        self.overview_tree.column("item", width=170, anchor="w")
        self.overview_tree.column("detail", width=730, anchor="w")
        self.overview_tree.pack(fill="both", expand=True, padx=16, pady=(4, 12))
        self.overview_tree.tag_configure("ok", foreground=GREEN)
        self.overview_tree.tag_configure("warn", foreground=GOLD)
        self.overview_tree.tag_configure("fail", foreground=RED)
        self.overview_tree.tag_configure("info", foreground=BLUE)

        actions = tk.Frame(holder, bg=BG)
        actions.pack(fill="x")
        self.btn_one = make_button(actions, "一键启动 / 修复", self.on_one_click, "primary")
        self.btn_restart = make_button(actions, "重启服务", self.on_restart)
        self.btn_stop = make_button(actions, "停止服务", self.on_stop, "danger")
        self.btn_refresh = make_button(actions, "立即检测", self.on_refresh_now)
        for button in (self.btn_one, self.btn_restart, self.btn_stop, self.btn_refresh):
            button.pack(side="left", padx=(0, 8))
            self.action_buttons.append(button)

    def apply_state(self, state):
        if self.closed:
            return
        config = state.get("config") or {}
        snapshot = state.get("snapshot") or {}
        cert_report = state.get("cert") or {}
        cert = cert_report.get("current") or {}
        public = state.get("public_test") or {}
        external = state.get("external") or {}
        env = state.get("env") or {}
        host = str(config.get("host") or "")
        mode = network_mode(config)
        proxy_mode = state_proxy_mode(state)
        url = (
            local_url(config)
            if mode == "local"
            else public_url(config, proxy_mode)
        )
        verdict = self.evaluate(state)

        level = verdict["level"]
        color = LEVEL_COLOR.get(level, GOLD)
        if mode == "local":
            badge_text = {
                "ok": "本地模式", "warn": "本地注意", "fail": "本地异常"
            }.get(level, "本地模式")
        else:
            badge_text = {
                "ok": "网站正常", "warn": "需要注意", "fail": "无法访问"
            }.get(level, "检测中")
        self.header_badge.config(text=badge_text, bg=color)
        self.header_url.config(text=url or "未配置公网地址")
        self.status_strip.config(bg=color)
        self.big_title.config(text=verdict["title"], fg=color)
        self.big_detail.config(text=verdict["detail"])
        self.big_action.config(
            text=verdict["action"], fg=(color if level != "ok" else GREEN)
        )
        self.url_label.config(text=url or "未配置公网地址（仅本机可访问）")
        if self._last_public_display != url:
            self._last_public_display = url
            try:
                self.update_net_summary(config)
            except Exception:
                pass

        self.overview_tree.delete(*self.overview_tree.get_children())
        for item in verdict["checks"]:
            self.overview_tree.insert(
                "", "end",
                values=(
                    "● " + LEVEL_TEXT.get(item["level"], "未知"),
                    item["name"],
                    item["detail"],
                ),
                tags=(item["level"],),
            )

        self.apply_mode(state)
        self.apply_network(state)
        self.apply_cert(cert_report)
        self.apply_deploy(state)
        self.apply_env(env)
        self.footer_status.config(
            text="检测完成 · " + (url or "未配置公网地址"),
            fg=(color if level != "ok" else MUTED),
        )
        self.footer_time.config(text="最近检测 " + time.strftime("%H:%M:%S"))

    def evaluate_local(self, state):
        config = state.get("config") or {}
        snap = state.get("snapshot") or {}
        env = state.get("env") or {}
        checks, reasons, actions = [], [], []
        level = "ok"

        def worse(current, new):
            if new == "info":
                return current
            order = {"ok": 0, "warn": 1, "fail": 2}
            return new if order.get(new, 0) > order.get(current, 0) else current

        def add(name, item_level, detail):
            nonlocal level
            checks.append({"name": name, "level": item_level, "detail": detail})
            level = worse(level, item_level)

        health = snap.get("health") or {}
        health_ok = bool(health.get("ok"))
        pids = sorted(snap.get("pids") or [])
        state_name = str(snap.get("state") or "unknown")
        if state_name == "running" and health_ok:
            detail = "运行中"
            if pids:
                detail += " · PID " + "、".join(str(pid) for pid in pids[:3])
            if snap.get("uptime") is not None:
                detail += " · 已运行 " + fmt_uptime(snap.get("uptime"))
            add("网站服务", "ok", detail)
        elif pids:
            add("网站服务", "fail", "进程存在，但网页没有正常响应")
            reasons.append("本地服务没有正常响应")
            actions.append("点击「重启服务」")
        else:
            add("网站服务", "fail", "没有运行")
            reasons.append("本地服务没有运行")
            actions.append("点击「一键启动 / 修复」")

        addresses = sorted(str(item) for item in (snap.get("addresses") or []))
        local_bound = bool(addresses) and all(
            item.startswith("127.0.0.1") or item.startswith("[::1]")
            for item in addresses
        )
        if local_bound:
            add("本地监听", "ok", "、".join(addresses))
        elif addresses:
            add(
                "本地监听", "fail",
                "当前监听：" + "、".join(addresses)
                + "；本地模式应只监听 127.0.0.1，请点「重启服务」",
            )
            reasons.append("监听地址还没有切换回本机")
            actions.append("点击「重启服务」")
        elif state_name == "stopped":
            add("本地监听", "fail", "服务未运行，端口未监听")
        else:
            add("本地监听", "warn", "未检测到监听地址")

        if health_ok:
            add("本地访问", "ok", "HTTP 200 · " + local_url(config))
        else:
            add("本地访问", "fail", "无法访问 " + local_url(config))

        add("运行模式", "info", "本地测试（只监听本机，公网无法访问）")
        add("公网发布", "info", "未发布；需要对外时切换到公网模式")
        add("HTTPS 证书", "info", "本地 HTTP 模式不需要证书；切到公网模式会自动使用正式证书")

        files_ok = bool(env.get("files_ok", True))
        admin_ok = bool((env.get("admin") or {}).get("configured"))
        if not files_ok:
            add(
                "本机环境", "fail",
                "缺少文件：" + "、".join(env.get("missing_files") or []),
            )
            reasons.append("程序文件不完整")
        elif not admin_ok:
            add("本机环境", "info", "前台可测试；超管账户未设置，后台暂不可用")
        else:
            add(
                "本机环境", "ok",
                "Python " + str(env.get("python") or "?") + " · 超管账户已配置",
            )

        if level == "ok":
            title = "本地模式运行正常，可以在本机测试"
        elif level == "fail":
            title = "本地模式服务没有正常运行"
        else:
            title = "本地模式可以运行，但需要注意"
        detail = "；".join(dict.fromkeys(reasons)) or (
            "只监听 127.0.0.1，公网无法访问；适合本机测试和使用。"
        )
        action = "；".join(dict.fromkeys(actions)) or ("打开 " + local_url(config))
        return {
            "level": level,
            "title": title,
            "detail": detail[:400],
            "action": action[:300],
            "checks": checks,
        }

    def evaluate(self, state):
        config = state.get("config") or {}
        if network_mode(config) == "local":
            return self.evaluate_local(state)
        snap = state.get("snapshot") or {}
        cert_report = state.get("cert") or {}
        cert = cert_report.get("current") or {}
        public = state.get("public_test") or {}
        external = state.get("external") or {}
        env = state.get("env") or {}
        host = str(config.get("host") or "").strip()
        protocol = str(config.get("protocol") or "https").lower()
        try:
            port = int(config.get("port") or service_port())
        except (TypeError, ValueError):
            port = service_port()
        public_ip = str(state.get("public_ip") or "")
        resolved = state.get("resolved") or []
        proxy_mode = detect_proxy_mode(host, resolved, public_ip)
        checks, reasons, actions = [], [], []
        level = "ok"

        def worse(current, new):
            if new == "info":
                return current
            order = {"ok": 0, "warn": 1, "fail": 2}
            return new if order.get(new, 0) > order.get(current, 0) else current

        def add(name, item_level, detail):
            nonlocal level
            checks.append({"name": name, "level": item_level, "detail": detail})
            level = worse(level, item_level)

        health = snap.get("health") or {}
        health_ok = bool(health.get("ok"))
        pids = sorted(snap.get("pids") or [])
        snap_state = str(snap.get("state") or "unknown")
        if snap_state == "running" and health_ok:
            detail = "运行中"
            if pids:
                detail += " · PID " + "、".join(str(pid) for pid in pids[:3])
            if snap.get("uptime") is not None:
                detail += " · 已运行 " + fmt_uptime(snap.get("uptime"))
            add("网站服务", "ok", detail)
        elif snap_state in ("mismatch", "unresponsive") or (pids and not health_ok):
            add("网站服务", "fail", "进程存在，但网页没有正常响应")
            reasons.append("网站服务没有正常响应")
            actions.append("点击「重启服务」")
        elif pids:
            add("网站服务", "warn", "检测到进程，但健康检查未通过")
            reasons.append("网站服务健康检查未通过")
            actions.append("点击「重启服务」")
        else:
            add("网站服务", "fail", "没有运行")
            reasons.append("网站服务没有运行")
            actions.append("点击「一键启动 / 修复」")

        if config.get("enabled"):
            add("入口方式", "ok", "Python 直连 " + str(port))
        else:
            add("入口方式", "info", "未启用公网访问")

        addresses = sorted(str(item) for item in (snap.get("addresses") or []))
        exposed = any(
            item.startswith("0.0.0.0") or item.startswith("[::]") or item.startswith("::")
            for item in addresses
        )
        if snap_state == "stopped":
            add("公网监听", "fail", "服务未运行，端口没有监听")
        elif not config.get("enabled"):
            add("公网监听", "fail", "未启用公网访问，当前只能本机打开")
            reasons.append("还没有启用公网访问")
            actions.append("点击「打开公网配置」")
        elif exposed:
            add("公网监听", "ok", "、".join(addresses) if addresses else "全网卡监听")
        else:
            add("公网监听", "fail", "只监听本机（" + ("、".join(addresses) or "127.0.0.1") + "）")
            reasons.append("服务只监听本机，公网访问不会生效")
            actions.append("点击「重启服务」让配置生效")

        if config.get("enabled") and host:
            if proxy_mode:
                add(
                    "公网配置",
                    "ok",
                    protocol.upper() + " · " + host
                    + "（访客 " + str(visitor_port(config, True))
                    + " → ESA/CDN）",
                )
            else:
                add("公网配置", "ok", protocol.upper() + " · " + host + ":" + str(port))
        else:
            add("公网配置", "fail", "未填写公网域名或 IP")
            if not host:
                reasons.append("还没有填写公网域名或 IP")
                actions.append("点击「打开公网配置」")

        if not config.get("enabled"):
            add("HTTPS 证书", "info", "公网访问未启用，暂不校验证书")
        elif protocol != "https":
            add("HTTPS 证书", "info", "当前为 HTTP 公网模式，不校验证书")
        elif not cert.get("available"):
            add("HTTPS 证书", "fail", "证书文件缺失")
            reasons.append("HTTPS 证书缺失")
            actions.append("点击「证书 → 扫描文件夹并导入」")
        elif not cert.get("key_ok"):
            add("HTTPS 证书", "fail", "证书与私钥不匹配")
            reasons.append("证书与私钥不匹配")
            actions.append("重新导入证书")
        elif cert.get("self_signed"):
            add(
                "HTTPS 证书", "warn",
                "备用自签名 · 浏览器会提示不安全",
            )
            reasons.append("当前使用备用自签名证书，建议改用正式证书")
            actions.append("点击「证书 → ① 一键申请证书」或「③ 导入下载的证书」")
        elif host and not tls_cert.host_matches(cert.get("hosts"), host):
            add(
                "HTTPS 证书", "fail",
                "证书不包含 " + host + " · 覆盖 " + "、".join(cert.get("hosts") or []),
            )
            reasons.append("证书不包含当前域名/IP：" + host)
            actions.append("把匹配的正式证书放入「140证书」目录，或改用证书覆盖的域名")
        else:
            add(
                "HTTPS 证书", "ok",
                (cert.get("detail") or "正式证书")
                + " · 剩余 " + str(cert.get("days_left") or 0) + " 天",
            )

        if host:
            if not resolved:
                add("域名解析", "fail", host + " 解析失败")
                reasons.append("域名解析失败：" + host)
                actions.append("检查 DNS 解析")
            elif proxy_mode:
                add(
                    "域名解析",
                    "warn",
                    host + " → " + "、".join(resolved[:3])
                    + "（仍指向 ESA/CDN，尚未指向本机 " + public_ip + "）",
                )
                reasons.append("域名仍解析到 ESA/CDN，访客没有走本机入口")
                actions.append(
                    "把 NS 改到你的 DNS 提供商，并添加 A 记录 "
                    + host + " → " + (public_ip or "本机公网 IP")
                )
            elif public_ip and is_ip(host) and host != public_ip:
                add(
                    "域名解析", "fail",
                    "配置的 IP 是 " + host + "，本机出口是 " + public_ip,
                )
                reasons.append("配置的公网 IP 与本机实际出口不一致")
                actions.append("点击「使用当前公网 IP」或打开公网配置")
            elif public_ip and not is_ip(host) and public_ip not in resolved:
                add(
                    "域名解析", "warn",
                    host + " → " + "、".join(resolved) + " · 本机出口 " + public_ip,
                )
                reasons.append("域名没有解析到本机公网 IP")
                actions.append("把域名的 A 记录改成 " + (public_ip or "本机公网 IP"))
            else:
                add(
                    "域名解析", "ok",
                    host + " → " + "、".join(resolved[:3]) if resolved else host,
                )

        pub_state = str(public.get("state") or "pending")
        if pub_state == "ok":
            latency = public.get("latency")
            add(
                "公网自检", "ok",
                "HTTP 200" + (f" · {latency} ms" if latency is not None else "")
                + (
                    " · 仍通过 ESA/CDN 访问正常（DNS 尚未切到本机）"
                    if proxy_mode
                    else " · 本机通过公网地址访问正常"
                ),
            )
        elif pub_state == "unconfigured":
            add("公网自检", "fail", "未配置公网地址")
        else:
            detail = str(public.get("detail") or "无法通过公网地址访问")
            add("公网自检", "fail", detail)
            reasons.append("通过公网地址访问失败")
            if "403" in detail and proxy_mode:
                reasons.append("域名仍指向 ESA，ESA 返回 403（站点不存在或未接入）")
                actions.append(
                    "切换 DNS：把 NS 改到你的 DNS 提供商，"
                    "并把 A 记录指向 " + (public_ip or "本机公网 IP")
                )
            elif proxy_mode:
                actions.append(
                    "检查 ESA/CDN 是否回源到本机 " + str(port)
                    + "，以及安全组是否放行该端口"
                )
            else:
                actions.append("检查安全组/防火墙是否放行 TCP " + str(port))

        ext_state = str(external.get("state") or "pending")
        if ext_state == "ok":
            add("外部访问", "ok", str(external.get("detail") or "外部节点连接成功"))
        elif ext_state == "fail":
            add("外部访问", "fail", str(external.get("detail") or "外部节点无法连接"))
            reasons.append("外部网络无法连接公网端口")
            if proxy_mode:
                actions.append(
                    "检查 ESA/CDN 是否回源到本机 " + str(port)
                    + "，以及安全组是否放行该端口"
                )
            else:
                actions.append(
                    "在云服务器安全组和 Windows 防火墙放行 TCP " + str(port)
                )
        elif ext_state == "unavailable":
            add("外部访问", "warn", str(external.get("detail") or "第三方检测不可用"))
            reasons.append("第三方外部检测暂不可用，无法完全确认公网")
            actions.append("可以用手机流量打开网址再确认一次")
        elif ext_state == "unconfigured":
            add("外部访问", "warn", "未配置公网地址")
        else:
            add("外部访问", "info", "正在通过外部节点检测公网端口…")

        if not env:
            add("本机环境", "info", "正在检查本机环境…")
        else:
            files_ok = bool(env.get("files_ok", True))
            task_ok = bool(env.get("task_registered"))
            admin_ok = bool((env.get("admin") or {}).get("configured"))
            env_level = "ok"
            env_detail = "Python " + str(env.get("python") or "?") + " · 文件齐全"
            if not files_ok:
                env_level = "fail"
                env_detail = "缺少文件：" + "、".join(env.get("missing_files") or [])
                reasons.append("程序文件不完整")
            elif not admin_ok:
                env_level = "warn"
                env_detail = "超管账户未初始化"
                reasons.append("超管账户未初始化，无法登录后台")
                actions.append("在项目目录运行 python superadmin.py")
            elif not task_ok:
                env_level = "warn"
                env_detail = "文件齐全 · 开机自启未注册"
                reasons.append("开机自启未注册，重启服务器后需要手动启动")
            elif env.get("is_admin"):
                env_detail = "Python " + str(env.get("python") or "?") + " · 管理员权限 · 文件齐全"
            add("本机环境", env_level, env_detail)

        if level == "ok":
            title = "网站正常，可以公网访问"
        elif level == "warn":
            title = "网站可以打开，但有一个需要注意的问题"
        else:
            title = "网站当前无法正常访问"
        detail = "；".join(dict.fromkeys(reasons)) or (
            "服务、证书、域名和公网端口都正常，可以直接访问。"
        )
        action = "；".join(dict.fromkeys(actions))
        if level == "ok" and not action:
            action = "可以把上面的网址直接发给别人。"
        return {
            "level": level,
            "title": title,
            "detail": detail[:400],
            "action": action[:300],
            "checks": checks,
        }
