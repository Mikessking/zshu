"""证书页签：扫描、导入、自签名、申请与续期。"""

import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from manager.services import *  # noqa: F401,F403


def copy_cert_sources(paths, source_dir):
    """把用户选择的证书复制到来源目录；同名文件自动改名，绝不覆盖原件。"""
    source_dir = Path(source_dir)
    source_dir.mkdir(parents=True, exist_ok=True)
    copied = []
    for raw in paths:
        source = Path(raw)
        if not source.exists():
            continue
        target = source_dir / source.name
        if os.path.normcase(os.path.abspath(str(source))) == os.path.normcase(
            os.path.abspath(str(target))
        ):
            copied.append(source)
            continue
        index = 1
        while target.exists():
            target = source_dir / (source.stem + "-" + str(index) + source.suffix)
            index += 1
        shutil.copy2(source, target)
        copied.append(target)
    return copied


class CertTab:
    def build_cert(self):
        parent, self.cert_canvas = self.make_scrollable(self.tab_cert)
        ops = self.card(parent, "证书操作（三个入口）")
        ops.pack(fill="x", padx=4, pady=(4, 10))
        ops_row = tk.Frame(ops, bg=CARD)
        ops_row.pack(fill="x", padx=16, pady=(4, 6))
        self.btn_cert_apply_now = make_button(
            ops_row, "① 一键申请证书", self.on_cert_apply_now, "primary"
        )
        self.btn_cert_renew_now = make_button(
            ops_row, "② 一键续费证书", self.on_cert_renew_now
        )
        self.btn_cert_import = make_button(
            ops_row, "③ 导入下载的证书", self.on_cert_import_package
        )
        self.btn_cancel_task = make_button(
            ops_row, "取消当前操作", self.on_cert_cancel, "danger"
        )
        self.btn_cert_download_site = make_button(
            ops_row, "打开证书下载页", self.open_cert_download_site
        )
        for button in (
            self.btn_cert_apply_now, self.btn_cert_renew_now,
            self.btn_cert_import, self.btn_cancel_task,
            self.btn_cert_download_site,
        ):
            button.pack(side="left", padx=(0, 8))
            self.action_buttons.append(button)
        try:
            self.btn_cancel_task.configure(state=tk.DISABLED)
        except Exception:
            pass

        tk.Label(
            ops,
            text="① 一键申请：用 Let's Encrypt 自动签发（需要域名；DNS-01 需阿里云 AccessKey，"
                 "HTTP-01 需 80 端口可被公网访问）。\n"
                 "② 一键续费：对当前正式证书立即续期，结果会写入下方日志。\n"
                 "③ 导入证书：适合一键申请失败时使用。请到证书服务商下载证书，"
                 "选择 PEM 格式（.crt/.key 或 .pem/.key），不要选 IIS（.pfx）或 JKS；"
                 "把压缩包直接放入「" + SOURCE_DIR.name + "」文件夹，"
                 "再点「③ 导入下载的证书」或下方的「扫描文件夹并导入」。\n"
                 "优先级：正式证书（申请/导入）> 备用自签名。"
                 "只有在没有正式证书或临时测试时，才会启用自签名，且需要连续两次确认。\n"
                 "需要重新配置时，可用下方「删除当前证书」清空生效证书；"
                 "会二次确认并自动备份到 runtime/tls/archive。\n"
                 "下载入口：阿里云 https://yundun.console.aliyun.com/?p=cas 、"
                 "腾讯云 https://console.cloud.tencent.com/ssl 、"
                 "或 ESA 控制台 https://esa.console.aliyun.com 的「SSL/TLS → 证书」。",
            bg=CARD, fg=MUTED, font=FONT_SM, anchor="w", justify="left",
            wraplength=1030,
        ).pack(fill="x", padx=16, pady=(0, 6))

        log_box = tk.Frame(ops, bg=CARD)
        log_box.pack(fill="both", expand=True, padx=16, pady=(0, 12))
        self.cert_log = tk.Text(
            log_box, bg=WHITE, fg=INK2, font=FONT_MONO, wrap="word",
            relief="flat", state="disabled", height=6, padx=10, pady=8,
        )
        cert_scroll = tk.Scrollbar(log_box, command=self.cert_log.yview)
        self.cert_log.configure(yscrollcommand=cert_scroll.set)
        self.cert_log.pack(side="left", fill="both", expand=True)
        cert_scroll.pack(side="right", fill="y")

        summary = self.card(parent, "当前生效证书")
        summary.pack(fill="x", padx=4, pady=(4, 10))
        body = tk.Frame(summary, bg=CARD)
        body.pack(fill="x", padx=16, pady=(4, 12))
        body.grid_columnconfigure(1, weight=1)
        for index, (key, label) in enumerate(
            (
                ("subject", "证书名称"),
                ("issuer", "颁发机构"),
                ("valid", "有效期"),
                ("status", "证书状态"),
                ("cover", "覆盖范围"),
                ("source", "来源文件"),
                ("fingerprint", "证书指纹"),
            )
        ):
            tk.Label(
                body, text=label, bg=CARD, fg=MUTED, font=FONT_SM,
                anchor="w", width=10,
            ).grid(row=index, column=0, sticky="nw", pady=3)
            value = tk.Label(
                body, text="—", bg=CARD, fg=INK2, font=FONT_SM,
                anchor="w", justify="left", wraplength=820,
            )
            value.grid(row=index, column=1, sticky="w", pady=3)
            self.cert_fields[key] = value

        tk.Label(
            body, text="自动续期", bg=CARD, fg=MUTED, font=FONT_SM,
            anchor="w", width=10,
        ).grid(row=7, column=0, sticky="nw", pady=3)
        self.cert_auto_label = tk.Label(
            body, text="—", bg=CARD, fg=GOLD, font=FONT_SM,
            anchor="w", justify="left", wraplength=820,
        )
        self.cert_auto_label.grid(row=7, column=1, sticky="w", pady=3)

        trees = tk.Frame(parent, bg=BG)
        trees.pack(fill="x", padx=4)
        trees.grid_columnconfigure(0, weight=1, uniform="cert")
        trees.grid_columnconfigure(1, weight=1, uniform="cert")
        check_card = self.card(trees, "检查清单")
        check_card.grid(row=0, column=0, sticky="nsew", padx=(0, 5))
        source_card = self.card(trees, "证书来源（" + SOURCE_DIR.name + "）")
        source_card.grid(row=0, column=1, sticky="nsew", padx=(5, 0))

        self.cert_check_tree = ttk.Treeview(
            check_card, columns=("state", "item", "detail"),
            show="headings", style="Mgr.Treeview", height=9,
        )
        self.cert_check_tree.heading("state", text="状态")
        self.cert_check_tree.heading("item", text="项目")
        self.cert_check_tree.heading("detail", text="说明")
        self.cert_check_tree.column("state", width=64, anchor="center")
        self.cert_check_tree.column("item", width=130, anchor="w")
        self.cert_check_tree.column("detail", width=280, anchor="w")
        self.cert_check_tree.pack(fill="x", padx=12, pady=(4, 12))
        self.cert_check_tree.tag_configure("ok", foreground=GREEN)
        self.cert_check_tree.tag_configure("warn", foreground=GOLD)
        self.cert_check_tree.tag_configure("fail", foreground=RED)
        self.cert_check_tree.tag_configure("info", foreground=BLUE)

        self.cert_source_tree = ttk.Treeview(
            source_card, columns=("file", "hosts", "expire", "result"),
            show="headings", style="Mgr.Treeview", height=9,
        )
        self.cert_source_tree.heading("file", text="文件")
        self.cert_source_tree.heading("hosts", text="覆盖域名/IP")
        self.cert_source_tree.heading("expire", text="到期")
        self.cert_source_tree.heading("result", text="结果")
        self.cert_source_tree.column("file", width=230, anchor="w")
        self.cert_source_tree.column("hosts", width=190, anchor="w")
        self.cert_source_tree.column("expire", width=105, anchor="w")
        self.cert_source_tree.column("result", width=190, anchor="w")
        self.cert_source_tree.pack(fill="x", padx=12, pady=(4, 12))
        self.cert_source_tree.tag_configure("ok", foreground=GREEN)
        self.cert_source_tree.tag_configure("warn", foreground=GOLD)
        self.cert_source_tree.tag_configure("fail", foreground=RED)
        self.cert_source_tree.tag_configure("info", foreground=BLUE)
        self.cert_source_tree.bind("<Double-1>", lambda _e: self.open_selected_source())

        actions = tk.Frame(parent, bg=BG)
        actions.pack(fill="x", padx=4, pady=(10, 4))
        self.btn_cert_scan = make_button(
            actions, "扫描文件夹并导入", self.on_cert_scan, "primary"
        )
        self.btn_cert_apply = make_button(actions, "应用选中证书", self.on_cert_apply)
        self.btn_cert_self = make_button(
            actions, "恢复自签名（备用）", self.on_cert_self
        )
        self.btn_cert_delete = make_button(
            actions, "删除当前证书", self.on_cert_delete, "danger"
        )
        self.btn_cert_auto = make_button(actions, "自动续期设置", self.on_cert_auto_settings)
        self.btn_cert_log = make_button(actions, "续期日志", self.open_cert_renew_log)
        self.btn_cert_dir = make_button(actions, "打开证书文件夹", self.open_source_dir)
        self.btn_tls_dir = make_button(actions, "打开运行目录", self.open_tls_dir)
        for button in (
            self.btn_cert_scan, self.btn_cert_apply, self.btn_cert_self,
            self.btn_cert_delete, self.btn_cert_auto, self.btn_cert_log,
            self.btn_cert_dir, self.btn_tls_dir,
        ):
            button.pack(side="left", padx=(0, 8))
            self.action_buttons.append(button)
        tk.Frame(parent, bg=BG, height=12).pack(fill="x")
        self.bind_mousewheel(parent, self.cert_canvas)

    def apply_cert(self, report):
        current = report.get("current") or {}
        days = int(current.get("days_left") or 0)
        self.cert_fields["subject"].config(text=current.get("subject") or "—")
        self.cert_fields["issuer"].config(text=current.get("issuer") or "—")
        self.cert_fields["valid"].config(
            text=fmt_time(current.get("not_after")) + "（剩余 " + str(days) + " 天）",
            fg=RED if days <= 0 else (GOLD if days <= 30 else INK2),
        )
        if current.get("available") and not current.get("self_signed"):
            role_text = "主证书（正式）"
            role_color = GREEN
        elif current.get("available") and current.get("self_signed"):
            role_text = "备用自签名（仅回退）"
            role_color = GOLD
        else:
            role_text = "无可用证书"
            role_color = RED
        self.cert_fields["status"].config(
            text=role_text + " · " + (current.get("detail") or "—")
            + (" · 浏览器不会提示" if current.get("available") and not current.get("self_signed") else
               (" · 浏览器会提示不安全" if current.get("available") else "")),
            fg=role_color,
        )
        self.cert_fields["cover"].config(
            text="、".join(current.get("hosts") or []) or "—"
        )
        self.cert_fields["source"].config(text=current.get("source_file") or "内置自签名")
        self.cert_fields["fingerprint"].config(
            text=current.get("fingerprint") or "—"
        )
        auto_text, auto_level = cert_auto_text()
        auto_text += " · 自签名备用：" + (
            "已允许" if current.get("allow_self_signed") else "未允许"
        )
        self.cert_auto_label.config(
            text=auto_text, fg=LEVEL_COLOR.get(auto_level, GOLD)
        )

        self.cert_check_tree.delete(*self.cert_check_tree.get_children())
        for item in report.get("checks") or []:
            ok = bool(item.get("ok"))
            warn = bool(item.get("warn"))
            item_level = "ok" if ok and not warn else ("warn" if warn else "fail")
            self.cert_check_tree.insert(
                "", "end",
                values=(
                    "● " + LEVEL_TEXT.get(item_level, "未知"),
                    item.get("name"),
                    item.get("detail"),
                ),
                tags=(item_level,),
            )

        self.cert_sources = report.get("sources") or []
        selected = self.cert_source_tree.selection()
        self.cert_source_tree.delete(*self.cert_source_tree.get_children())
        for index, item in enumerate(self.cert_sources):
            if item.get("unsupported"):
                result = (item.get("reasons") or ["格式不支持"])[0]
                item_level = "warn"
            elif item.get("usable"):
                result = "可用" + (" · 自签名" if item.get("self_signed") else " · 正式证书")
                item_level = "ok"
            else:
                result = (item.get("reasons") or ["不可用"])[0]
                item_level = "fail"
            self.cert_source_tree.insert(
                "", "end", iid=str(index),
                values=(
                    Path(item.get("source_file") or "").name or "—",
                    "、".join(item.get("hosts") or []) or "—",
                    fmt_time(item.get("not_after")),
                    result,
                ),
                tags=(item_level,),
            )
        for iid in selected:
            if self.cert_source_tree.exists(iid):
                self.cert_source_tree.selection_set(iid)

    def on_cert_scan(self):
        host = str(read_network().get("host") or "")
        all_candidates = tls_cert.collect_candidates(TLS_DIR, SOURCE_DIR)
        candidates = [
            item for item in all_candidates if not item.get("self_signed")
        ]
        best = tls_cert.pick_best_candidate(candidates, host)
        if not best:
            best = tls_cert.pick_best_candidate(candidates, "")
        if not best:
            if not all_candidates:
                messagebox.showinfo(
                    "扫描证书文件夹",
                    "证书文件夹还是空的：「" + str(SOURCE_DIR) + "」\n"
                    "请把下载的证书压缩包（zip）或 .crt/.key 文件放进去后重试。",
                )
                return
            if not candidates:
                messagebox.showinfo(
                    "扫描证书文件夹",
                    "文件夹内只有自签名证书，不会自动启用。\n"
                    "请导入正式证书；如果确实要用自签名，"
                    "请点「恢复自签名」并按提示完成两次确认。",
                )
                return
            reasons = []
            for item in candidates[:6]:
                name = Path(item.get("source_file") or "").name or "未知文件"
                _ok, item_reasons = tls_cert._candidate_state(item, host)
                reason = (item_reasons or [item.get("reason") or "不可用"])[0]
                reasons.append(name + "：" + str(reason))
            messagebox.showerror(
                "没有可用证书",
                "文件夹内没有可用证书：\n" + "\n".join(reasons),
            )
            return

        proceed, target_host = self.ask_certificate_host_switch(
            best, host, "应用"
        )
        if not proceed:
            return

        def task():
            tls_cert.set_mode(TLS_DIR, "auto")
            info = tls_cert.install_candidate(best, TLS_DIR)
            message = (
                (info.get("detail") or "证书已应用")
                + "\n来源：" + str(best.get("source_file") or "")
                + "\n覆盖：" + "、".join(info.get("hosts") or [])
            )
            if target_host and target_host != host:
                config = read_network()
                config["host"] = target_host
                config["enabled"] = True
                save_network(config)
                self.pending_net_refresh = True
                message += "\n\n公网地址已自动改为：" + target_host
                message += (
                    "\n如网站通过 ESA/CDN 访问，请把公网端口改为 443；"
                    "源站回源端口以「网络与公网」当前设置为准。"
                )
            message += (
                "\n\n服务正在使用 HTTPS，证书会在 30 秒内自动热加载，无需重启。"
                if service_tls_active()
                else "\n\n当前服务未运行 HTTPS，启动或重启服务后新证书才会生效。"
            )
            return True, message

        self.run_async(task, "扫描证书文件夹", timeout=240)

    def selected_source(self):
        selection = self.cert_source_tree.selection()
        if not selection:
            return None
        try:
            return self.cert_sources[int(selection[0])]
        except (ValueError, IndexError):
            return None

    def on_cert_apply(self):
        item = self.selected_source()
        if not item:
            messagebox.showinfo("应用证书", "请先在右侧列表选择一个证书来源。")
            return
        if item.get("unsupported"):
            messagebox.showerror(
                "无法应用", (item.get("reasons") or ["格式不受支持"])[0]
            )
            return
        if item.get("self_signed"):
            if not self.confirm_self_signed_fallback("你选择的是自签名证书。"):
                return
        host = str(read_network().get("host") or "")
        proceed, target_host = self.ask_certificate_host_switch(
            item, host, "应用"
        )
        if not proceed:
            return

        def task():
            candidates = tls_cert.collect_candidates(TLS_DIR, SOURCE_DIR)
            chosen = next(
                (c for c in candidates if c.get("fingerprint") == item.get("fingerprint")),
                None,
            )
            if not chosen:
                return False, "未找到对应证书文件，请重新扫描。"
            usable, reasons = tls_cert._candidate_state(chosen, target_host)
            if not usable:
                # 只有“域名不匹配”允许用户强制应用；过期、缺私钥等仍然阻止。
                other_blocking = [
                    reason
                    for reason in reasons
                    if not any(
                        key in str(reason)
                        for key in ("不包含", "将在", "自签名", "证书链不完整")
                    )
                ]
                if other_blocking:
                    return False, (
                        "该证书暂时不能应用：\n" + "\n".join(reasons)
                    )
            info = tls_cert.install_candidate(chosen, TLS_DIR)
            if info.get("self_signed"):
                tls_cert.set_allow_self_signed(TLS_DIR, True)
            message = (
                (info.get("detail") or "证书已应用")
                + "\n覆盖：" + "、".join(info.get("hosts") or [])
            )
            if target_host and target_host != host:
                config = read_network()
                config["host"] = target_host
                config["enabled"] = True
                save_network(config)
                self.pending_net_refresh = True
                message += "\n\n公网地址已自动改为：" + target_host
                message += (
                    "\n如网站通过 ESA/CDN 访问，请把公网端口改为 443；"
                    "源站回源端口以「网络与公网」当前设置为准。"
                )
            elif host and not tls_cert.host_matches(info.get("hosts"), host):
                message += (
                    "\n\n注意：当前公网地址 " + host
                    + " 不在证书覆盖范围内，用 IP 访问会提示证书不匹配。"
                )
            message += (
                "\n\n服务正在使用 HTTPS，证书会在 30 秒内自动热加载。"
                if service_tls_active()
                else "\n\n当前服务未运行 HTTPS，启动或重启服务后新证书才会生效。"
            )
            return True, message

        self.run_async(task, "应用选中证书", timeout=240)

    def on_cert_auto_settings(self):
        config = cert_renew.load_config()
        network = read_network()
        host = str(network.get("host") or "")
        default_domains = config.get("domains") or cert_renew.domains_from_host(host)
        default_webroot = str(config.get("webroot") or "")
        if not default_webroot:
            candidate = Path("D:/sites/wwwroot")
            default_webroot = str(candidate) if candidate.exists() else ""

        win = tk.Toplevel(self.root)
        win.title("自动续期设置（Let's Encrypt）")
        win.configure(bg=BG)
        win.geometry("700x650")
        win.transient(self.root)
        win.grab_set()

        tk.Label(
            win, text="证书申请参数（Let's Encrypt）",
            bg=BG, fg=INK, font=FONT_CARD,
        ).pack(anchor="w", padx=22, pady=(18, 4))
        tk.Label(
            win,
            text="DNS-01：到阿里云 RAM 创建一个只授予 AliyunDNSFullAccess 的用户，"
                 "把 AccessKey 填在下面（域名 NS 必须在阿里云 DNS）。\n"
                 "如果域名 DNS 已交给 ESA（atrustdns），请改用「③ 导入下载的证书」。\n"
                 "保存后每天 03:30 自动检查，证书剩余 30 天时自动续期并热加载。",
            bg=BG, fg=MUTED, font=FONT_SM, justify="left", wraplength=650,
        ).pack(anchor="w", padx=22, pady=(0, 8))

        form = tk.Frame(win, bg=BG)
        form.pack(fill="x", padx=22)
        form.grid_columnconfigure(1, weight=1)

        def add_row(row, label, widget):
            tk.Label(
                form, text=label, bg=BG, fg=INK2, font=FONT, anchor="w", width=13
            ).grid(row=row, column=0, sticky="w", pady=5)
            widget.grid(row=row, column=1, sticky="ew", pady=5)
            return widget

        enabled_var = tk.BooleanVar(value=bool(config.get("enabled")))
        add_row(
            0, "启用自动续期",
            tk.Checkbutton(
                form, text="每天自动检查，到期前自动申请", variable=enabled_var,
                bg=BG, fg=INK2, font=FONT, activebackground=BG, selectcolor=CARD,
            ),
        )
        mode_var = tk.StringVar(
            value="dns" if config.get("mode", "dns") == "dns" else "http"
        )
        mode_box = ttk.Combobox(
            form, textvariable=mode_var,
            values=("dns", "http"), state="readonly", font=FONT, width=12,
        )
        add_row(1, "验证方式", mode_box)
        tk.Label(
            form, text="dns = 阿里云 DNS-01（域名 NS 需在阿里云 DNS）；"
                       "http = HTTP-01（需放行 80 端口）。\n"
                       "如果域名 DNS 已托管在 ESA（atrustdns），DNS-01 无法写入，"
                       "请改用「③ 导入下载的证书」。",
            bg=BG, fg=MUTED, font=FONT_SM, justify="left", wraplength=600,
        ).grid(row=2, column=0, columnspan=2, sticky="w", pady=(0, 6))

        domain_var = tk.StringVar(value="、".join(default_domains))
        add_row(
            3, "域名",
            tk.Entry(form, textvariable=domain_var, font=FONT),
        )
        email_var = tk.StringVar(
            value=str(config.get("email") or ("admin@" + (default_domains[0].replace("www.", "", 1) if default_domains else "")))
        )
        add_row(4, "邮箱", tk.Entry(form, textvariable=email_var, font=FONT))

        webroot_var = tk.StringVar(value=default_webroot)
        add_row(5, "网站根目录", tk.Entry(form, textvariable=webroot_var, font=FONT))
        tk.Label(
            form, text="HTTP 模式需要：云安全组放行 80，且该目录由 IIS 对外提供访问。",
            bg=BG, fg=MUTED, font=FONT_SM,
        ).grid(row=6, column=0, columnspan=2, sticky="w", pady=(0, 6))

        key_var = tk.StringVar(value=str(config.get("aliyun_key_id") or ""))
        add_row(7, "AccessKey ID", tk.Entry(form, textvariable=key_var, font=FONT))
        secret_var = tk.StringVar()
        secret_entry = tk.Entry(form, textvariable=secret_var, font=FONT, show="*")
        add_row(8, "AccessKey Secret", secret_entry)
        if config.get("aliyun_secret_enc"):
            tk.Label(
                form, text="已保存过 Secret；留空表示不修改。",
                bg=BG, fg=MUTED, font=FONT_SM,
            ).grid(row=9, column=0, columnspan=2, sticky="w", pady=(0, 6))

        days_var = tk.StringVar(value=str(config.get("renew_days") or 30))
        add_row(10, "提前续期天数", tk.Entry(form, textvariable=days_var, font=FONT))

        tk.Label(
            win,
            text="注意：如果换了一台机器，已保存的 Secret 无法解密，需要重新填写。",
            bg=BG, fg=GOLD, font=FONT_SM, justify="left", wraplength=650,
        ).pack(anchor="w", padx=22, pady=(10, 8))

        buttons = tk.Frame(win, bg=BG)
        buttons.pack(fill="x", padx=22, pady=(4, 16))

        def save():
            domains = [
                item.strip().strip("。，, ")
                for item in re.split(r"[,\s、，]+", domain_var.get().strip())
                if item.strip()
            ]
            if not domains:
                messagebox.showerror("配置错误", "请填写至少一个域名。", parent=win)
                return
            if any(is_ip(item) for item in domains):
                messagebox.showerror(
                    "配置错误",
                    "Let's Encrypt 不能给 IP 签发证书，请填写域名。",
                    parent=win,
                )
                return
            try:
                renew_days = int(days_var.get().strip() or 30)
            except ValueError:
                messagebox.showerror("配置错误", "提前续期天数必须是数字。", parent=win)
                return
            mode = mode_var.get().strip() or "dns"
            enabled = bool(enabled_var.get())
            key_id = key_var.get().strip()
            secret = secret_var.get().strip()
            existing_secret = str(config.get("aliyun_secret_enc") or "")
            if mode == "dns":
                if enabled and not key_id:
                    messagebox.showerror("配置错误", "DNS 模式需要 AccessKey ID。", parent=win)
                    return
                if enabled and not secret and not existing_secret:
                    messagebox.showerror("配置错误", "DNS 模式需要 AccessKey Secret。", parent=win)
                    return
            if mode == "http" and enabled:
                webroot = webroot_var.get().strip()
                if not webroot or not Path(webroot).exists():
                    messagebox.showerror(
                        "配置错误",
                        "HTTP 模式需要填写存在的 IIS 网站根目录。",
                        parent=win,
                    )
                    return

            new_config = dict(config)
            new_config.update(
                {
                    "enabled": enabled,
                    "mode": mode,
                    "domains": domains,
                    "email": email_var.get().strip(),
                    "webroot": webroot_var.get().strip(),
                    "aliyun_key_id": key_id,
                    "renew_days": max(1, min(renew_days, 80)),
                }
            )
            if secret:
                try:
                    new_config["aliyun_secret_enc"] = cert_renew.encrypt_secret(secret)
                except Exception as exc:
                    messagebox.showerror(
                        "AccessKey 无法安全保存",
                        "当前系统 DPAPI 不可用，已拒绝保存 Secret：\n" + str(exc),
                        parent=win,
                    )
                    return
            elif not key_id:
                new_config["aliyun_secret_enc"] = ""
            try:
                cert_renew.save_config(new_config)
            except Exception as exc:
                messagebox.showerror("保存失败", str(exc), parent=win)
                return
            _CERT_TASK_CACHE["at"] = 0
            win.destroy()
            run_test = enabled and messagebox.askyesno(
                "立即测试", "配置已保存。是否现在申请/续期一次？"
            )

            def task():
                message = "自动续期配置已保存。"
                if enabled:
                    if not cert_renew.install_task(quiet=True):
                        return False, (
                            message + "\n计划任务注册失败，请以管理员身份重新打开"
                            "综合管理器后再保存一次。证书申请未开始。"
                        )
                    message += "\n已注册每天 03:30 自动检查任务。"
                if run_test:
                    ok, apply_message = cert_renew.apply_now(
                        force=True,
                        progress=self.cert_progress,
                        stop_event=self.task_stop,
                    )
                    return ok, message + "\n\n" + apply_message
                return True, message

            self.run_async(task, "自动续期设置", timeout=360 if run_test else 60)

        make_button(buttons, "保存", save, "primary").pack(side="left")
        make_button(buttons, "取消", win.destroy).pack(side="left", padx=(10, 0))

    def on_cert_cancel(self):
        try:
            self.task_stop.set()
        except Exception:
            pass
        self.footer_status.config(text="正在取消当前操作，请稍候…", fg=GOLD)
        self.append_cert_log("用户请求取消当前证书操作")

    def open_cert_download_site(self):
        webbrowser.open("https://yundun.console.aliyun.com/?p=cas")

    def certificate_plan(self, host):
        """快速判断当前应该使用哪种证书（不生成密钥，可在界面线程调用）。"""
        host = str(host or "")
        candidates = [
            item
            for item in tls_cert.collect_candidates(TLS_DIR, SOURCE_DIR)
            if not item.get("self_signed")
        ]
        best = tls_cert.pick_best_candidate(candidates, host)
        current = tls_cert.certificate_info(TLS_DIR)
        if best:
            return "formal_candidate", best, current
        if current.get("available") and not current.get("self_signed"):
            if (
                int(current.get("days_left") or 0) > 0
                and tls_cert.host_matches(current.get("hosts"), host)
            ):
                return "formal_current", None, current
            return "formal_unusable", None, current
        return "need_self_signed", None, current

    def certificate_domains(self, candidate):
        """取证书里的可用域名（排除 IP 和泛域名）。"""
        domains = []
        for value in candidate.get("hosts") or []:
            host = str(value or "").strip().lower().rstrip(".")
            if not host or is_ip(host) or host.startswith("*."):
                continue
            if host not in domains:
                domains.append(host)
        return domains

    def suggest_host_for_candidate(self, candidate, current_host):
        domains = self.certificate_domains(candidate)
        if not domains:
            return ""
        if current_host and tls_cert.host_matches(candidate.get("hosts"), current_host):
            return current_host
        for host in domains:
            if host.startswith("www."):
                return host
        return domains[0]

    def ask_certificate_host_switch(self, candidate, current_host, action="导入"):
        """证书域名与公网地址不一致时，询问是否自动切换公网地址。

        返回 (是否继续, 目标公网地址)，不直接写数据库。
        """
        current_host = str(current_host or "")
        if current_host and tls_cert.host_matches(candidate.get("hosts"), current_host):
            return True, current_host
        domains = self.certificate_domains(candidate)
        if not domains:
            messagebox.showinfo(
                "无法自动匹配证书域名",
                "证书里只有 IP 或泛域名，无法自动对应到一个可用的公网地址。\n"
                "请先在「公网配置」把对外地址改成证书实际覆盖的域名，再重试。",
                parent=self.root,
            )
            return False, current_host
        target = self.suggest_host_for_candidate(candidate, current_host)
        answer = messagebox.askyesnocancel(
            "证书与公网地址不一致",
            "这张证书是为以下域名签发的：\n"
            + "、".join(domains[:6])
            + "\n\n当前公网地址是：" + (current_host or "未填写") + "\n\n"
            "选择「是」：自动把公网地址改为 " + target + " 后" + action + "（推荐）\n"
            "选择「否」：保持当前地址，仍然" + action + "（用 IP 访问会提示证书不匹配）\n"
            "选择「取消」：放弃",
            parent=self.root,
        )
        if answer is None:
            return False, current_host
        if answer:
            return True, target
        return True, current_host

    def confirm_self_signed_fallback(self, reason):
        """自签名是备用方案，必须连续确认两次。"""
        if not messagebox.askyesno(
            "缺少可用的正式证书",
            reason
            + "\n\n继续将使用备用自签名证书，浏览器会提示“不受信任”。\n"
              "是否继续？",
        ):
            return False
        return messagebox.askyesno(
            "二次确认：启用备用自签名",
            "这是第二次确认。\n"
            "确定要在正式网站上使用自签名证书吗？\n\n"
            "建议先使用「① 一键申请证书」或「③ 导入下载的证书」。",
        )

    def prepare_certificate_strategy(self, host, allow_host_switch=True):
        """正式证书优先；域名证书与公网地址不一致时优先建议切换地址。

        返回 (是否继续, 是否使用备用自签名, 说明, 目标公网地址)。
        """
        host = str(host or "")
        plan, _best, current = self.certificate_plan(host)
        if plan in ("formal_candidate", "formal_current"):
            tls_cert.set_mode(TLS_DIR, "auto")
            tls_cert.set_allow_self_signed(TLS_DIR, False)
            return True, False, "将优先使用正式证书。", host
        if plan == "formal_unusable":
            cover = "、".join(current.get("hosts") or []) or "未知"
            domains = self.certificate_domains(current)
            target = self.suggest_host_for_candidate(current, host)
            if (
                allow_host_switch
                and domains
                and target
                and int(current.get("days_left") or 0) > 0
            ):
                answer = messagebox.askyesnocancel(
                    "检测到已导入的域名证书",
                    "当前生效的正式证书是为以下域名签发的：\n"
                    + "、".join(domains[:6])
                    + "\n\n当前公网地址是：" + (host or "未填写") + "\n\n"
                    "选择「是」：自动把公网地址改为 " + target + " 并继续（推荐）\n"
                    "选择「否」：保持当前地址，改用备用自签名（需要两次确认）\n"
                    "选择「取消」：返回修改公网配置",
                    parent=self.root,
                )
                if answer is None:
                    return False, False, "已取消：公网地址未修改。", host
                if answer:
                    tls_cert.set_mode(TLS_DIR, "auto")
                    tls_cert.set_allow_self_signed(TLS_DIR, False)
                    return (
                        True,
                        False,
                        "将把公网地址改为 " + target + " 并使用正式证书。",
                        target,
                    )
            reason = (
                "现有正式证书不可用于 " + (host or "当前地址")
                + "（证书覆盖：" + cover
                + "，剩余 " + str(int(current.get("days_left") or 0)) + " 天）。"
            )
        else:
            reason = "没有找到可用的正式证书（未配置、已过期或格式不支持）。"
        if not self.confirm_self_signed_fallback(reason):
            return False, True, "已取消：请先申请或导入正式证书。", host
        if plan == "formal_unusable":
            # 明确选择用备用自签名覆盖不匹配的正式证书。
            tls_cert.set_mode(TLS_DIR, "self-signed")
        else:
            # 保持 auto：以后出现匹配的正式证书会自动切回。
            tls_cert.set_mode(TLS_DIR, "auto")
        tls_cert.set_allow_self_signed(TLS_DIR, True)
        return True, True, "已二次确认：使用备用自签名证书。", host

    def on_cert_apply_now(self):
        config = read_network()
        domains = config_domains(config)
        if not domains:
            messagebox.showwarning(
                "无法一键申请",
                "当前公网配置是 IP 或未填写域名。\n"
                "Let's Encrypt 不能给 IP 签发证书。\n\n"
                "请改用「③ 导入下载的证书」：把证书压缩包放入「"
                + SOURCE_DIR.name + "」文件夹后点击导入。",
            )
            return
        if not messagebox.askyesno(
            "一键申请证书",
            "将为以下域名申请 Let's Encrypt 证书：\n"
            + "、".join(domains)
            + "\n\nDNS-01 需要已配置阿里云 AccessKey；"
              "HTTP-01 需要 80 端口可被公网访问。\n"
              "操作最多等待 6 分钟，可随时点「取消当前操作」。\n\n继续？",
        ):
            return
        self.append_cert_log("开始一键申请：" + "、".join(domains))

        def task():
            return cert_renew.apply_now(
                force=True,
                progress=self.cert_progress,
                stop_event=self.task_stop,
                verb="申请",
                domains=domains,
            )

        self.run_async(task, "一键申请证书", timeout=360)

    def on_cert_renew_now(self):
        info = tls_cert.certificate_info(TLS_DIR)
        if not info.get("available"):
            messagebox.showwarning(
                "没有可续费的证书",
                "当前还没有可用的正式证书。\n"
                "请先点「① 一键申请证书」，或用「③ 导入下载的证书」。",
            )
            return
        if info.get("self_signed"):
            if not messagebox.askyesno(
                "当前是自签名证书",
                "当前生效的是自签名证书，续费只会得到另一个自签名证书。\n"
                "是否改为一键申请正式证书？",
            ):
                return
            self.on_cert_apply_now()
            return
        days = int(info.get("days_left") or 0)
        if not messagebox.askyesno(
            "一键续费证书",
            "当前证书剩余 " + str(days) + " 天。\n"
            "将立即向 Let's Encrypt 续期，最多等待 6 分钟。\n\n继续？",
        ):
            return
        self.append_cert_log("开始一键续费，当前剩余 " + str(days) + " 天")

        def task():
            ok, message = cert_renew.apply_now(
                force=True,
                progress=self.cert_progress,
                stop_event=self.task_stop,
                verb="续期",
            )
            if ok:
                after = tls_cert.certificate_info(TLS_DIR)
                message += "\n新证书剩余：" + str(int(after.get("days_left") or 0)) + " 天"
            return ok, message

        self.run_async(task, "一键续费证书", timeout=360)

    def on_cert_import_package(self):
        SOURCE_DIR.mkdir(parents=True, exist_ok=True)
        choice = messagebox.askyesnocancel(
            "导入下载的证书",
            "请先把证书压缩包放到：「" + str(SOURCE_DIR) + "」\n\n"
            "格式要求：Nginx / Apache（.crt/.key 或 .pem/.key）。\n"
            "不要使用 IIS 的 .pfx 或 JKS。\n\n"
            "选择「是」：现在选择文件并复制到该文件夹\n"
            "选择「否」：只打开证书文件夹\n"
            "选择「取消」：放弃",
        )
        if choice is None:
            return
        if not choice:
            self.open_source_dir()
            messagebox.showinfo(
                "放入证书后导入",
                "把证书压缩包（zip）或 .crt/.key 文件放入「"
                + str(SOURCE_DIR)
                + "」后，点击下方「扫描文件夹并导入」，或再次点「③ 导入下载的证书」选择文件。",
            )
            return
        paths = filedialog.askopenfilenames(
            title="选择证书压缩包或证书文件",
            filetypes=[
                ("证书文件", "*.zip *.crt *.cer *.pem *.key"),
                ("所有文件", "*.*"),
            ],
        )
        if not paths:
            return
        self.append_cert_log("准备导入 " + str(len(paths)) + " 个文件")
        host = str(read_network().get("host") or "")
        try:
            copied = copy_cert_sources(paths, SOURCE_DIR)
            candidates = tls_cert.collect_candidates(TLS_DIR, SOURCE_DIR)
        except Exception as exc:
            messagebox.showerror(
                "导入失败", "复制或读取证书失败：\n" + str(exc), parent=self.root
            )
            return
        usable = [
            item
            for item in candidates
            if not item.get("unsupported")
            and item.get("cert_text")
            and item.get("key_text")
            and item.get("key_ok")
            and not item.get("self_signed")
        ]
        selected_paths = {
            os.path.normcase(os.path.abspath(str(path))) for path in copied
        }

        def is_new(item):
            origin = str(item.get("origin") or "")
            source_file = str(item.get("source_file") or "")
            return (
                os.path.normcase(os.path.abspath(origin)) in selected_paths
                or os.path.normcase(os.path.abspath(source_file)) in selected_paths
            )

        # 优先使用刚选择的文件；证书域名与当前 IP 不一致时也能找到。
        fresh = [item for item in usable if is_new(item)]
        best = tls_cert.pick_best_candidate(fresh, host) if fresh else None
        if not best:
            best = tls_cert.pick_best_candidate(usable, host)
        if not best:
            best = tls_cert.pick_best_candidate(fresh, "") if fresh else None
        if not best:
            best = tls_cert.pick_best_candidate(usable, "")
        if not best:
            reasons = []
            for item in candidates[:5]:
                name = Path(item.get("source_file") or "").name or "未知文件"
                _ok, item_reasons = tls_cert._candidate_state(item, host)
                reason = (item_reasons or [item.get("reason") or "不可用"])[0]
                reasons.append(name + "：" + str(reason))
            detail = "\n".join(reasons) or "没有读取到证书文件"
            messagebox.showerror(
                "没有可用证书",
                "没有找到可用的证书。\n" + detail
                + "\n\n请确认压缩包是 Nginx/Apache 格式（含 .crt/.key 或 .pem/.key），"
                  "不要使用 IIS 的 .pfx 或 JKS。\n"
                  "自签名证书不会通过这里自动启用；如确实需要，请用「恢复自签名」并完成两次确认。",
                parent=self.root,
            )
            return

        proceed, target_host = self.ask_certificate_host_switch(
            best, host, "导入"
        )
        if not proceed:
            return

        def task():
            info = tls_cert.install_candidate(best, TLS_DIR)
            message = (
                "证书已导入并启用。\n"
                "名称：" + str(info.get("subject") or "—") + "\n"
                "覆盖：" + "、".join(info.get("hosts") or []) + "\n"
                "到期：" + fmt_time(info.get("not_after"))
            )
            if target_host and target_host != host:
                config = read_network()
                config["host"] = target_host
                config["enabled"] = True
                save_network(config)
                self.pending_net_refresh = True
                message += (
                    "\n\n公网地址已自动改为：" + target_host
                    + "\n原地址：" + (host or "未填写")
                    + "\n如网站通过 ESA/CDN 访问，请把公网端口改为 443；"
                      "源站回源端口以「网络与公网」当前设置为准。"
                )
            elif host and not tls_cert.host_matches(info.get("hosts"), host):
                message += (
                    "\n\n注意：当前公网地址 " + host
                    + " 不在证书覆盖范围内，用 IP 访问会提示证书不匹配。"
                )
            message += (
                "\n\n服务正在使用 HTTPS，证书会在 30 秒内自动热加载。"
                if service_tls_active()
                else "\n\n当前服务未运行 HTTPS，启动或重启服务后生效。"
            )
            return True, message

        self.run_async(task, "导入证书", timeout=120)

    def open_cert_renew_log(self):
        path = RUNTIME_DIR / "cert_renew.log"
        if not path.exists():
            messagebox.showinfo("续期日志", "暂无续期日志。")
            return
        try:
            os.startfile(str(path))
        except Exception as exc:
            messagebox.showerror("打开失败", str(exc))

    def on_cert_delete(self):
        info = tls_cert.certificate_info(TLS_DIR)
        if not info.get("available"):
            messagebox.showinfo("删除当前证书", "当前没有生效证书可删除。")
            return
        role = "备用自签名证书" if info.get("self_signed") else "正式证书"
        cover = "、".join(info.get("hosts") or []) or "未知"
        if not messagebox.askyesno(
            "删除当前证书",
            "当前生效：" + role + "\n覆盖：" + cover + "\n\n"
            "删除会把生效证书、私钥、元数据，以及来源目录中与它指纹一致的文件"
            "移动到 runtime/tls/archive 备份。\n"
            "删除后需要重新申请或导入证书才能恢复 HTTPS。\n\n确认继续？",
        ):
            return
        if not messagebox.askyesno(
            "二次确认：删除证书",
            "确定删除当前生效证书吗？\n\n"
            "提示：正在运行的服务会继续使用内存里的旧证书，"
            "直到下次重启或新证书热加载。",
        ):
            return
        host = str(read_network().get("host") or "")

        def task():
            result = tls_cert.remove_applied_certificate(
                TLS_DIR, SOURCE_DIR, host=host
            )
            message = (
                "已删除当前证书：" + (result.get("subject") or "—") + "\n"
                "备份目录：" + str(result.get("archive_dir") or "")
            )
            if result.get("sources"):
                message += "\n同源文件已备份：" + "、".join(result["sources"])
            if result.get("source_errors"):
                message += (
                    "\n以下同源文件未能自动移走，请手动处理："
                    + "、".join(result["source_errors"])
                )
            message += (
                "\n\n来源目录中的其它证书不会被删除。\n"
                "如已启用自动续期，请先在「自动续期设置」中关闭，"
                "避免定时任务重新申请证书。\n"
                "请尽快用「① 一键申请证书」或「③ 导入下载的证书」重新配置。"
            )
            return True, message

        self.run_async(task, "删除当前证书", timeout=120)

    def on_cert_self(self):
        if not messagebox.askyesno(
            "恢复自签名（备用方案）",
            "自签名只应在没有正式证书或临时测试时使用。\n"
            "切换后浏览器会提示证书不受信任，正式证书将暂停使用。\n\n"
            "确认继续？",
        ):
            return
        if not messagebox.askyesno(
            "二次确认：使用备用自签名",
            "这是第二次确认。\n"
            "确定要停用正式证书并改用自签名吗？\n\n"
            "之后申请或导入正式证书即可自动恢复优先使用。",
        ):
            return

        def task():
            config = read_network()
            host = str(config.get("host") or "")
            tls_cert.set_allow_self_signed(TLS_DIR, True)
            info = tls_cert.force_self_signed(TLS_DIR, tls_cert.collect_hosts(host))
            return True, (
                "已切换到备用自签名证书。\n" + (info.get("detail") or "")
            )

        self.run_async(task, "恢复自签名", timeout=240)

    def open_selected_source(self):
        item = self.selected_source()
        if not item:
            return
        path = item.get("source_file") or ""
        try:
            subprocess.Popen(["explorer", "/select,", str(path)])
        except Exception:
            pass

    def open_source_dir(self):
        try:
            SOURCE_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(SOURCE_DIR))
        except Exception as exc:
            messagebox.showerror("打开失败", str(exc))

    def open_tls_dir(self):
        try:
            TLS_DIR.mkdir(parents=True, exist_ok=True)
            os.startfile(str(TLS_DIR))
        except Exception as exc:
            messagebox.showerror("打开失败", str(exc))
