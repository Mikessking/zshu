"""网络与公网页签：公网配置、ESA 与连通状态。"""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from manager.services import *  # noqa: F401,F403


class NetworkTab:
    def build_network(self):
        parent = self.tab_network
        config_card = self.card(parent, "公网配置（唯一修改入口，后台网页只读）")
        config_card.pack(fill="x", padx=4, pady=(4, 8))

        cache_card = self.card(parent, "CDN 缓存（ESA，可选）")
        cache_card.pack(fill="x", padx=4, pady=(0, 8))
        cache_row = tk.Frame(cache_card, bg=CARD)
        cache_row.pack(fill="x", padx=16, pady=(4, 2))
        tk.Label(
            cache_row, text="站点 ID", bg=CARD, fg=MUTED, font=FONT_SM
        ).pack(side="left")
        self.esa_site_var = tk.StringVar()
        self.esa_site_entry = tk.Entry(
            cache_row, textvariable=self.esa_site_var, font=FONT, width=16
        )
        self.esa_site_entry.pack(side="left", padx=(8, 12))
        self.btn_esa_save = make_button(
            cache_row, "保存站点 ID", self.on_save_esa_site
        )
        self.btn_esa_purge_home = make_button(
            cache_row, "清除首页缓存", self.on_purge_home, "primary"
        )
        self.btn_esa_purge_all = make_button(
            cache_row, "清除全部缓存", self.on_purge_all, "danger"
        )
        for button in (
            self.btn_esa_save, self.btn_esa_purge_home, self.btn_esa_purge_all
        ):
            button.pack(side="left", padx=(0, 8))
            self.action_buttons.append(button)
        self.esa_cache_status = tk.Label(
            cache_card, text="", bg=CARD, fg=MUTED, font=FONT_SM,
            anchor="w", justify="left", wraplength=1000,
        )
        self.esa_cache_status.pack(fill="x", padx=16, pady=(0, 4))
        tk.Label(
            cache_card,
            text="站点 ID 在 ESA 控制台「站点管理 → 站点概览」查看；"
                 "AccessKey 复用「证书」页已保存的值，需要 esa:PurgeCaches 权限。"
                 "不使用 ESA 时可忽略本区。",
            bg=CARD, fg=MUTED, font=FONT_SM, anchor="w", justify="left",
            wraplength=1000,
        ).pack(fill="x", padx=16, pady=(0, 8))
        form = tk.Frame(config_card, bg=CARD)
        form.pack(fill="x", padx=16, pady=(4, 6))
        form.grid_columnconfigure(1, weight=1)
        form.grid_columnconfigure(3, weight=1)

        self.net_enabled_var = tk.BooleanVar(value=True)
        self.net_host_var = tk.StringVar()
        self.net_port_var = tk.StringVar(value=str(service_port()))
        self.net_protocol_var = tk.StringVar(value="https")
        self.net_note_var = tk.StringVar()

        def form_label(row, column, text):
            tk.Label(
                form, text=text, bg=CARD, fg=MUTED, font=FONT_SM,
                anchor="w", width=10,
            ).grid(row=row, column=column, sticky="w", pady=4)

        form_label(0, 0, "运行模式")
        self.net_mode_label = tk.Label(
            form, text="—", bg=CARD, fg=INK, font=FONT,
            anchor="w",
        )
        self.net_mode_label.grid(row=0, column=1, sticky="w", padx=(0, 18), pady=4)
        tk.Checkbutton(
            form, text="启用公网访问", variable=self.net_enabled_var,
            bg=CARD, fg=INK2, font=FONT, activebackground=CARD,
            selectcolor=CARD,
        ).grid(row=0, column=2, columnspan=2, sticky="w", pady=4)

        form_label(1, 0, "对外域名/IP")
        tk.Entry(form, textvariable=self.net_host_var, font=FONT).grid(
            row=1, column=1, columnspan=3, sticky="ew", pady=4
        )
        form_label(2, 0, "公网端口")
        tk.Entry(form, textvariable=self.net_port_var, font=FONT, width=12).grid(
            row=2, column=1, sticky="w", padx=(0, 18), pady=4
        )
        tk.Label(form, text="协议", bg=CARD, fg=MUTED, font=FONT_SM).grid(
            row=2, column=2, sticky="e", padx=(0, 6), pady=4
        )
        ttk.Combobox(
            form, textvariable=self.net_protocol_var, values=("https", "http"),
            state="readonly", width=10, font=FONT,
        ).grid(row=2, column=3, sticky="w", pady=4)
        form_label(3, 0, "备注")
        tk.Entry(form, textvariable=self.net_note_var, font=FONT).grid(
            row=3, column=1, columnspan=3, sticky="ew", pady=4
        )
        tk.Label(
            form,
            text="运行模式只在「运行模式」页切换（本地测试 / 公网发布），"
                 "这里不再重复提供切换控件。端口填对外访问端口；保存后会自动重启服务。",
            bg=CARD, fg=MUTED, font=FONT_SM, anchor="w", justify="left",
            wraplength=980,
        ).grid(row=4, column=0, columnspan=4, sticky="w", pady=(2, 0))

        actions = tk.Frame(parent, bg=BG)
        actions.pack(fill="x", padx=4, pady=(0, 4))
        self.btn_net_save = make_button(
            actions, "保存并应用", self.on_save_network, "primary"
        )
        self.btn_net_export = make_button(
            actions, "导出配置（INI）", self.on_export_config
        )
        self.btn_net_import = make_button(
            actions, "导入配置（INI）", self.on_import_config
        )
        self.btn_net_view = make_button(
            actions, "查看完整配置", self.show_full_config
        )
        self.btn_net_mode = make_button(
            actions, "去切换运行模式", self.open_mode_tab
        )
        self.btn_net_refresh = make_button(actions, "重新检测公网", self.on_refresh_now)
        self.btn_use_ip = make_button(actions, "使用当前公网 IP", self.on_use_public_ip)
        self.btn_admin_net = make_button(
            actions, "打开本机后台（只读）", self.on_open_admin
        )
        for button in (
            self.btn_net_save, self.btn_net_export, self.btn_net_import,
            self.btn_net_view, self.btn_net_mode, self.btn_net_refresh,
            self.btn_use_ip, self.btn_admin_net,
        ):
            button.pack(side="left", padx=(0, 8))
            self.action_buttons.append(button)

        self.net_summary = tk.Label(
            parent, text="", bg=BG, fg=MUTED, font=FONT_SM,
            anchor="w", justify="left", wraplength=1050,
        )
        self.net_summary.pack(fill="x", padx=8, pady=(0, 6))

        info_card = self.card(parent, "公网连接检测")
        info_card.pack(fill="both", expand=True, padx=4, pady=(0, 8))
        self.net_tree = ttk.Treeview(
            info_card, columns=("item", "value", "state"),
            show="headings", style="Mgr.Treeview", height=8,
        )
        self.net_tree.heading("item", text="项目")
        self.net_tree.heading("value", text="当前情况")
        self.net_tree.heading("state", text="判断")
        self.net_tree.column("item", width=170, anchor="w")
        self.net_tree.column("value", width=690, anchor="w")
        self.net_tree.column("state", width=110, anchor="center")
        self.net_tree.pack(fill="both", expand=True, padx=16, pady=(4, 12))
        self.net_tree.tag_configure("ok", foreground=GREEN)
        self.net_tree.tag_configure("warn", foreground=GOLD)
        self.net_tree.tag_configure("fail", foreground=RED)
        self.net_tree.tag_configure("info", foreground=BLUE)

        tk.Label(
            parent,
            text="说明：公网配置只在这里修改；网页后台仅展示，不再提供保存入口。"
                 "导入/导出为 INI，包含公网入口和证书申请参数，"
                 "不包含 AccessKey、超管密码和大模型 API Key。",
            bg=BG, fg=MUTED, font=FONT_SM, anchor="w", justify="left",
            wraplength=1050,
        ).pack(fill="x", padx=8, pady=(0, 8))
        self.refresh_net_form()
        self.refresh_esa_cache_status()

    def apply_network(self, state):
        config = state.get("config") or {}
        snap = state.get("snapshot") or {}
        cert = (state.get("cert") or {}).get("current") or {}
        public = state.get("public_test") or {}
        external = state.get("external") or {}
        env = state.get("env") or {}
        host = str(config.get("host") or "")
        public_ip = str(state.get("public_ip") or "")
        resolved = state.get("resolved") or []
        proxy_mode = detect_proxy_mode(host, resolved, public_ip)
        rows = []

        def add(name, value, level):
            rows.append((name, value, level))

        mode = network_mode(config)
        add(
            "运行模式",
            "本地测试（只监听本机）" if mode == "local" else "公网发布",
            "info" if mode == "local" else "ok",
        )
        if mode == "local":
            add("入口方式", "Python 本地 " + str(service_port()), "info")
        else:
            add("入口方式", "Python 直连 " + str(config.get("port") or service_port()), "ok")
        if mode == "local":
            add("公网访问", "未发布（本地模式）", "info")
            add("对外地址", "本地：" + local_url(config), "ok")
            add("协议 / 端口", "HTTP · " + str(service_port()) + "（本地）", "info")
        else:
            add(
                "公网访问",
                "已启用" if config.get("enabled") else "未启用",
                "ok" if config.get("enabled") else "fail",
            )
            add(
                "对外地址",
                public_url(config, proxy_mode) or "未配置",
                "ok" if public_url(config, proxy_mode) else "fail",
            )
            add(
                "协议 / 端口",
                str(config.get("protocol") or "https").upper()
                + (
                    " · 访客 " + str(visitor_port(config, True))
                    + " → ESA/CDN"
                    if proxy_mode
                    else " · " + str(config.get("port") or service_port())
                ),
                "ok" if config.get("enabled") else "warn",
            )
        if public_ip:
            add("公网出口 IP", public_ip, "ok")
        else:
            add("公网出口 IP", "检测中或无法获取", "warn")
        if host:
            if not resolved:
                add("域名解析", host + " 解析失败", "fail")
            elif proxy_mode:
                add(
                    "域名解析",
                    host + " → " + "、".join(resolved[:3])
                    + "（仍指向 ESA/CDN，尚未指向本机 "
                    + (public_ip or "?") + "）",
                    "warn",
                )
            else:
                matched = (not public_ip) or (
                    public_ip in resolved if not is_ip(host) else host == public_ip
                )
                add(
                    "域名解析",
                    host + " → " + "、".join(resolved[:3]),
                    "ok" if matched else "warn",
                )
        else:
            add("域名解析", "未配置", "warn")
        if mode == "local":
            add("本机访问", "仅 127.0.0.1 · " + local_url(config), "ok")
        else:
            add(
                "本机局域网",
                (str(config.get("protocol") or "https") + "://" + str(snap.get("lan") or str(env.get("lan_ip") or "127.0.0.1"))
                 + ":" + str(config.get("port") or service_port()) + "/"),
                "ok",
            )
        addresses = sorted(str(item) for item in (snap.get("addresses") or []))
        if mode == "local":
            local_bound = bool(addresses) and all(
                item.startswith("127.0.0.1") or item.startswith("[::1]")
                for item in addresses
            )
            if snap.get("state") == "stopped":
                listen_level = "fail"
            elif local_bound:
                listen_level = "ok"
            else:
                listen_level = "fail"
        elif snap.get("state") == "stopped":
            listen_level = "fail"
        elif any(item.startswith("0.0.0.0") for item in addresses):
            listen_level = "ok"
        else:
            listen_level = "warn"
        add(
            "监听状态",
            "、".join(addresses) or ("服务未运行" if snap.get("state") == "stopped" else "无法读取"),
            listen_level,
        )
        if mode == "local":
            health_ok = bool((snap.get("health") or {}).get("ok"))
            add(
                "本机自检",
                ("HTTP 200 · " + local_url(config)) if health_ok else "本地地址无法访问",
                "ok" if health_ok else "fail",
            )
        else:
            add(
                "本机自检",
                (str(public.get("detail") or "未检测")
                 + (f" · {public.get('latency')} ms" if public.get("latency") is not None else "")),
                "ok" if public.get("state") == "ok" else "fail",
            )
        if mode == "local":
            add("外部节点检测", "本地模式不对外，未检测", "info")
        else:
            ext_state = str(external.get("state") or "pending")
            add(
                "外部节点检测",
                str(external.get("detail") or "等待检测"),
                "ok" if ext_state == "ok" else (
                    "info" if ext_state in ("pending", "unconfigured") else
                    ("warn" if ext_state == "unavailable" else "fail")
                ),
            )
        if mode == "local":
            add("证书覆盖", "本地 HTTP 模式不需要证书；公网模式会自动使用正式证书", "info")
        elif str(config.get("protocol") or "https").lower() != "https":
            add("证书覆盖", "HTTP 公网模式不校验证书", "info")
        else:
            add(
                "证书覆盖",
                ("正式证书" if cert and not cert.get("self_signed") else
                 ("备用自签名" if cert.get("self_signed") else "证书缺失"))
                + (" · 已覆盖 " + host if host and tls_cert.host_matches(cert.get("hosts"), host) else ""),
                "ok" if host and tls_cert.host_matches(cert.get("hosts"), host) else "warn",
            )
        add(
            "防火墙规则",
            "Tianshu Web " + str(service_port())
            + (" 已存在" if env.get("firewall_rule") else " 未找到"),
            "ok" if env.get("firewall_rule") else "warn",
        )
        add(
            "开机自启",
            TASK_NAME + (" 已注册" if env.get("task_registered") else " 未注册"),
            "ok" if env.get("task_registered") else "warn",
        )
        self.net_rows = rows
        self.net_tree.delete(*self.net_tree.get_children())
        for name, value, level in rows:
            self.net_tree.insert(
                "", "end",
                values=(name, value, "● " + LEVEL_TEXT.get(level, "未知")),
                tags=(level,),
            )

    def on_refresh_now(self):
        self.refresh_now()

    def refresh_net_form(self):
        config = read_network()
        mode = network_mode(config)
        self.net_mode_label.config(
            text="公网发布（public）" if mode == "public" else "本地测试（local）",
            fg=INK if mode == "public" else GOLD,
        )
        self.net_enabled_var.set(bool(config.get("enabled")))
        self.net_host_var.set(str(config.get("host") or ""))
        self.net_port_var.set(str(config.get("port") or service_port()))
        self.net_protocol_var.set(str(config.get("protocol") or "https"))
        self.net_note_var.set(str(config.get("note") or ""))
        self.update_net_summary(config)

    def update_net_summary(self, config=None):
        config = config if config is not None else read_network()
        proxy_mode = self.current_proxy_mode()
        url = public_url(config, proxy_mode) or "未配置"
        cert = tls_cert.certificate_info(TLS_DIR)
        text = (
            "当前：" + ("本地测试" if network_mode(config) == "local" else "公网发布")
            + " · " + url
            + ("（域名仍指向 ESA/CDN）" if proxy_mode else "")
            + " · 入口 Python " + str(config.get("port") or service_port())
            + " · 证书 " + str(cert.get("detail") or "—")
            + "（剩余 " + str(int(cert.get("days_left") or 0)) + " 天）"
        )
        if proxy_mode:
            text += (
                "\n提示：域名仍指向 ESA/CDN。请把 NS 改到你的 DNS 提供商，"
                "并把 A 记录指向本机公网 IP。"
            )
        self.net_summary.config(text=text)

    def collect_net_form(self):
        current = read_network()
        return normalize_network(
            {
                "mode": current.get("mode") or "public",
                "enabled": self.net_enabled_var.get(),
                "host": self.net_host_var.get(),
                "port": self.net_port_var.get(),
                "protocol": self.net_protocol_var.get(),
                "note": self.net_note_var.get(),
            }
        )

    def on_edit_network(self):
        """从其它页面跳转到唯一的公网配置面板。"""
        self.notebook.select(self.tab_network)
        self.refresh_net_form()

    def on_save_network(self):
        try:
            config = self.collect_net_form()
        except ValueError as exc:
            messagebox.showerror("配置错误", str(exc))
            return
        if (
            config["enabled"]
            and config["protocol"] == "http"
            and config["mode"] != "local"
        ):
            if not messagebox.askyesno(
                "HTTP 公网模式",
                "HTTP 公网模式下，登录、注册、AI 解卦与后台管理会被服务端拒绝。\n"
                "仍要保存吗？建议选择 HTTPS。",
            ):
                return

        use_self_signed = False
        if (
            config["mode"] != "local"
            and config["enabled"]
            and config["protocol"] == "https"
        ):
            ok, use_self_signed, note, target_host = (
                self.prepare_certificate_strategy(config.get("host", ""))
            )
            if not ok:
                messagebox.showinfo("已取消保存", note)
                return
            if target_host and target_host != config.get("host"):
                config["host"] = target_host

        def task():
            old_port = service_port()
            old_pids = running_service_pids(old_port)
            ok_config, config_message, saved = reconfigure_network(
                config, old_port, old_pids
            )
            if not ok_config:
                return False, config_message
            config.update(saved or {})
            message = "公网配置已保存。"
            if int(config.get("port") or old_port) != old_port:
                message += (
                    "\n服务端口已从 " + str(old_port) + " 改为 "
                    + str(config.get("port")) + "，正在重启服务。"
                )
            if (
                config.get("mode") != "local"
                and config.get("enabled")
                and config.get("protocol") == "https"
            ):
                try:
                    info = tls_cert.ensure_certificate(
                        TLS_DIR,
                        tls_cert.collect_hosts(config.get("host", "")),
                        source_dir=SOURCE_DIR,
                        host=config.get("host", ""),
                        allow_self_signed=use_self_signed,
                    )
                    message += "\n证书：" + str(info.get("detail") or "已就绪")
                except Exception as exc:
                    message += "\n证书准备失败：" + str(exc)
            ok, start_message = start_service_best()
            self.pending_net_refresh = True
            return ok, message + "\n" + start_message

        self.run_async(task, "保存公网配置", timeout=300)

    def on_export_config(self):
        path = filedialog.asksaveasfilename(
            title="导出公网配置",
            defaultextension=".ini",
            initialfile="tianshu-public-" + time.strftime("%Y%m%d") + ".ini",
            filetypes=[("INI 配置", "*.ini"), ("所有文件", "*.*")],
        )
        if not path:
            return
        try:
            text = build_config_ini()
            Path(path).write_text(text, encoding="utf-8-sig")
        except Exception as exc:
            messagebox.showerror("导出失败", str(exc))
            return
        messagebox.showinfo(
            "导出成功",
            "完整公网配置已导出：\n" + path
            + "\n\n包含公网入口和证书申请参数；"
              "不包含 AccessKey、超管密码和大模型 API Key。",
        )

    def on_import_config(self):
        path = filedialog.askopenfilename(
            title="导入公网配置",
            filetypes=[("INI 配置", "*.ini"), ("所有文件", "*.*")],
        )
        if not path:
            return
        try:
            network, cert_updates, summary = parse_config_ini(path)
        except ValueError as exc:
            messagebox.showerror("导入失败", str(exc))
            return
        if not messagebox.askyesno(
            "确认导入",
            summary
            + "\n\n将覆盖当前公网配置和证书申请参数。"
              "AccessKey 与已保存的 Secret 会保留。\n\n确认导入？",
        ):
            return
        use_self_signed = False
        if (
            network.get("mode") != "local"
            and network.get("enabled")
            and network.get("protocol") == "https"
        ):
            ok_strategy, use_self_signed, note, target_host = (
                self.prepare_certificate_strategy(network.get("host", ""))
            )
            if not ok_strategy:
                messagebox.showinfo("已取消导入", note)
                return
            if target_host and target_host != network.get("host"):
                network["host"] = target_host

        def task():
            old_port = service_port()
            old_pids = running_service_pids(old_port)
            ok_config, config_message, saved = reconfigure_network(
                network, old_port, old_pids
            )
            if not ok_config:
                return False, config_message
            network.update(saved or {})
            cert_config = cert_renew.load_config()
            cert_config.update(cert_updates)
            cert_renew.save_config(cert_config)
            auto_task_ok = True
            if cert_updates.get("enabled"):
                auto_task_ok = cert_renew.install_task(quiet=True)
            message = "公网配置已导入。\n" + summary
            if not auto_task_ok:
                message += "\n自动续期任务注册失败，请检查 Python 与管理员权限。"
            if (
                network.get("mode") != "local"
                and network.get("enabled")
                and network.get("protocol") == "https"
            ):
                try:
                    info = tls_cert.ensure_certificate(
                        TLS_DIR,
                        tls_cert.collect_hosts(network.get("host", "")),
                        source_dir=SOURCE_DIR,
                        host=network.get("host", ""),
                        allow_self_signed=use_self_signed,
                    )
                    message += "\n证书：" + str(info.get("detail") or "已就绪")
                except Exception as exc:
                    message += "\n证书准备失败：" + str(exc)
            ok, start_message = start_service_best()
            self.pending_net_refresh = True
            return ok, message + "\n" + start_message

        self.run_async(task, "导入公网配置", timeout=300)

    def show_full_config(self):
        win = tk.Toplevel(self.root)
        win.title("完整公网配置（INI）")
        win.configure(bg=BG)
        win.geometry("840x640")
        win.transient(self.root)

        tk.Label(
            win,
            text="以下是当前公网配置的完整导出内容（可直接保存或再次导入）。",
            bg=BG, fg=INK2, font=FONT, anchor="w",
        ).pack(fill="x", padx=20, pady=(16, 6))
        body = tk.Frame(win, bg=BG)
        body.pack(fill="both", expand=True, padx=20)
        text = tk.Text(
            body, bg=WHITE, fg=INK2, font=FONT_MONO, wrap="none",
            relief="flat", padx=10, pady=8, state="normal",
        )
        scroll_y = tk.Scrollbar(body, command=text.yview)
        text.configure(yscrollcommand=scroll_y.set)
        text.pack(side="left", fill="both", expand=True)
        scroll_y.pack(side="right", fill="y")
        text.insert("1.0", build_config_ini())
        text.configure(state="disabled")

        actions = tk.Frame(win, bg=BG)
        actions.pack(fill="x", padx=20, pady=(10, 16))
        make_button(actions, "导出为文件", self.on_export_config, "primary").pack(
            side="left", padx=(0, 8)
        )
        make_button(actions, "从文件导入", self.on_import_config).pack(
            side="left", padx=(0, 8)
        )
        make_button(actions, "关闭", win.destroy).pack(side="left")

    def on_use_public_ip(self):
        ip = self.public_ip or fetch_public_ip()
        if not ip:
            messagebox.showinfo("公网 IP", "暂时无法检测公网出口 IP，请稍后重试。")
            return
        if not messagebox.askyesno(
            "改用当前公网 IP",
            "将把公网地址改为 " + ip + "。\n"
            "使用 IP 访问会改用自签名证书，浏览器会提示不安全。\n"
            "如果您用的是域名 + 正式证书，请不要这样改。\n\n确认继续？",
        ):
            return
        config = read_network()
        config["host"] = ip
        config["enabled"] = True
        config["protocol"] = "https"
        config["port"] = config.get("port") or service_port()
        ok_strategy, use_self_signed, note, _target_host = (
            self.prepare_certificate_strategy(ip, allow_host_switch=False)
        )
        if not ok_strategy:
            messagebox.showinfo("已取消", note)
            return

        def task():
            old_port = service_port()
            old_pids = running_service_pids(old_port)
            ok_config, config_message, saved = reconfigure_network(
                config, old_port, old_pids
            )
            if not ok_config:
                return False, config_message
            config.update(saved or {})
            message = "公网地址已改为 " + ip + "。"
            if use_self_signed:
                message += (
                    "\n使用 IP 访问会使用备用自签名证书，"
                    "浏览器会提示不安全，选择继续访问即可。"
                )
            try:
                info = tls_cert.ensure_certificate(
                    TLS_DIR, tls_cert.collect_hosts(ip),
                    source_dir=SOURCE_DIR, host=ip,
                    allow_self_signed=use_self_signed,
                )
                message += "\n证书：" + str(info.get("detail") or "已就绪")
            except Exception as exc:
                message += "\n证书准备失败：" + str(exc)
            ok, start_message = start_service_best()
            self.pending_net_refresh = True
            return ok, message + "\n" + start_message

        self.run_async(task, "改用当前公网 IP", timeout=300)

    def on_open_site(self):
        config = read_network()
        if network_mode(config) == "local":
            webbrowser.open(local_url(config))
            return
        url = public_url(
            config, self.current_proxy_mode()
        )
        webbrowser.open(url or core.local_urls()[0])

    def on_open_local(self):
        webbrowser.open(local_url(read_network()))

    def on_open_public(self):
        config = read_network()
        if network_mode(config) == "local":
            messagebox.showinfo(
                "公网模式未启用",
                "当前为本地测试模式，公网未发布。\n"
                "请先在「运行模式」切换到公网模式。",
            )
            return
        url = public_url(
            config, self.current_proxy_mode()
        )
        if not url:
            messagebox.showinfo("公网地址", "尚未配置公网域名或 IP。")
            return
        webbrowser.open(url)

    def on_open_admin(self):
        # 网页后台只接受本机管理器签发的一次性票据。
        from manager.modules import admin_console

        admin_console.open_console(self.root)

    def on_copy_url(self):
        config = read_network()
        if network_mode(config) == "local":
            url = local_url(config)
        else:
            url = public_url(
                config, self.current_proxy_mode()
            )
        if not url:
            messagebox.showinfo("网站地址", "尚未配置公网地址。")
            return
        self.root.clipboard_clear()
        self.root.clipboard_append(url)
        self.footer_status.config(text="已复制：" + url, fg=GREEN)

    def refresh_esa_cache_status(self):
        config = esa_cache.load_config()
        site = str(config.get("site_id") or "").strip()
        self.esa_site_var.set(site)
        color = MUTED
        if not site:
            text = "尚未配置 ESA 站点 ID（不使用 ESA 可忽略）。"
        else:
            parts = ["站点 ID：" + site]
            last_purge = config.get("last_purge") or 0
            if last_purge:
                parts.append("上次：" + fmt_time(last_purge))
            last_type = str(config.get("last_type") or "").strip()
            if last_type:
                parts.append(last_type)
            last_task = str(config.get("last_task_id") or "").strip()
            if last_task:
                parts.append("任务 " + last_task)
            last_result = str(config.get("last_result") or "").strip()
            if last_result.startswith("失败"):
                parts.append(last_result)
                color = RED
            text = " · ".join(parts)
        self.esa_cache_status.config(text=text, fg=color)

    def on_save_esa_site(self):
        value = self.esa_site_var.get().strip()
        if value and not value.isdigit():
            messagebox.showerror(
                "ESA 站点 ID",
                "站点 ID 应为纯数字，可在 ESA 控制台「站点管理 → 站点概览」查看。",
                parent=self.root,
            )
            return
        config = esa_cache.load_config()
        config["site_id"] = value
        esa_cache.save_config(config)
        self.refresh_esa_cache_status()
        self.footer_status.config(
            text="ESA 站点 ID 已保存" if value else "已清空 ESA 站点 ID",
            fg=GREEN,
        )

    def on_purge_home(self):
        self.start_esa_purge("home")

    def on_purge_all(self):
        self.start_esa_purge("all")

    def esa_public_urls(self):
        config = read_network()
        domains = config_domains(config)
        if not domains:
            raise RuntimeError("当前公网配置不是域名，ESA 缓存只对域名生效")
        protocol = str(config.get("protocol") or "https").lower()
        if protocol not in ("http", "https"):
            protocol = "https"
        urls = []
        for domain in domains:
            base = protocol + "://" + domain + "/"
            urls.append(base)
            urls.append(base + "index.html")
        return urls

    def start_esa_purge(self, scope):
        if self.busy:
            self.footer_status.config(text="已有操作正在运行，请稍候…", fg=GOLD)
            return
        site = self.esa_site_var.get().strip()
        if not site:
            messagebox.showinfo(
                "ESA 站点 ID",
                "请先填写 ESA 站点 ID。\n"
                "可在 ESA 控制台「站点管理 → 站点概览」查看。",
                parent=self.root,
            )
            self.esa_site_entry.focus_set()
            return
        if not site.isdigit():
            messagebox.showerror(
                "ESA 站点 ID", "站点 ID 应为纯数字。", parent=self.root
            )
            return
        try:
            esa_cache.credentials()
        except Exception as exc:
            messagebox.showerror(
                "缺少阿里云 AccessKey",
                str(exc) + "\n\n请在「证书」页填写 AccessKey 后再试。",
                parent=self.root,
            )
            self.notebook.select(self.tab_cert)
            return
        try:
            urls = self.esa_public_urls() if scope == "home" else []
        except Exception as exc:
            messagebox.showerror("公网配置", str(exc), parent=self.root)
            return
        if scope == "home":
            title = "清除首页缓存"
            prompt = (
                "将刷新以下地址的 ESA 边缘缓存：\n\n"
                + "\n".join(urls)
                + "\n\n该操作不会删除源站文件。确定继续？"
            )
        else:
            title = "清除全部缓存"
            prompt = (
                "将刷新 ESA 站点下的全部缓存，可能消耗较多每日配额。\n"
                "该操作不会删除源站文件。\n\n确定继续？"
            )
        if not messagebox.askyesno(title, prompt, parent=self.root):
            return

        config = esa_cache.load_config()
        config["site_id"] = site
        config["last_result"] = ""
        esa_cache.save_config(config)

        self.busy = True
        self.set_busy(True)
        self.esa_cache_status.config(text="正在提交 ESA 刷新任务…", fg=GOLD)

        def worker():
            try:
                quota = esa_cache.quota_text(
                    "purgeall" if scope == "all" else "file"
                )
                if scope == "all":
                    task_id = esa_cache.purge_all()
                    label = "清除全部缓存"
                else:
                    task_id = esa_cache.purge_files(urls)
                    label = "清除首页缓存"
                config = esa_cache.load_config()
                config.update(
                    {
                        "site_id": site,
                        "last_purge": int(time.time()),
                        "last_type": label,
                        "last_task_id": str(task_id),
                        "last_result": "已提交",
                    }
                )
                esa_cache.save_config(config)
                message = label + "已提交。\n任务 ID：" + str(task_id)
                if quota:
                    message += "\n" + quota
                try:
                    self.root.after(
                        0,
                        lambda message=message: self.finish_esa_purge(True, message),
                    )
                except Exception:
                    pass
            except Exception as exc:
                text = str(exc)
                config = esa_cache.load_config()
                config["last_result"] = "失败：" + text
                esa_cache.save_config(config)
                try:
                    self.root.after(
                        0, lambda text=text: self.finish_esa_purge(False, text)
                    )
                except Exception:
                    pass

        threading.Thread(target=worker, daemon=True).start()

    def finish_esa_purge(self, ok, message):
        self.busy = False
        self.set_busy(False)
        self.refresh_esa_cache_status()
        self.esa_cache_status.config(
            text=message.replace("\n", " · "),
            fg=GREEN if ok else RED,
        )
        first_line = message.splitlines()[0] if message else "清除缓存"
        self.footer_status.config(text=first_line, fg=GREEN if ok else RED)
        if ok:
            messagebox.showinfo("CDN 缓存", message, parent=self.root)
        else:
            messagebox.showerror("CDN 缓存", message, parent=self.root)
