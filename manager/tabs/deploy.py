"""部署与账户页签：一键部署、服务启停与超管账户。"""

import tkinter as tk
from tkinter import messagebox, ttk

from manager.services import *  # noqa: F401,F403


class DeployTab:
    def build_deploy(self):
        parent = self.tab_deploy
        guide = self.card(parent, "首次使用四步")
        guide.pack(fill="x", padx=4, pady=(4, 10))
        tk.Label(
            guide,
            text="1. 点击「一键启动」选择本地或公网部署    2. 公网部署需先填写公网配置    3. 设置超管账户    4. 打开管理端",
            bg=CARD, fg=INK, font=("Microsoft YaHei UI", 12, "bold"),
            anchor="w",
        ).pack(fill="x", padx=16, pady=(0, 4))
        tk.Label(
            guide,
            text="公网地址和端口必须由你填写，程序不会内置任何域名或 IP。"
                 "填写后，公网测试、端口代理、访问地址都会跟随这份配置实时更新。"
                 "一键启动会先让你选择本地部署或公网部署；公网部署必须填写完整公网信息并校验证书；"
                 "部署和注册任务需要管理员权限。",
            bg=CARD, fg=MUTED, font=FONT_SM, anchor="w", justify="left",
            wraplength=980,
        ).pack(fill="x", padx=16, pady=(0, 12))

        status_card = self.card(parent, "部署状态")
        status_card.pack(fill="both", expand=True, padx=4)
        self.deploy_tree = ttk.Treeview(
            status_card, columns=("item", "state", "detail"),
            show="headings", style="Mgr.Treeview", height=9,
        )
        self.deploy_tree.heading("item", text="项目")
        self.deploy_tree.heading("state", text="状态")
        self.deploy_tree.heading("detail", text="说明")
        self.deploy_tree.column("item", width=160, anchor="w")
        self.deploy_tree.column("state", width=90, anchor="center")
        self.deploy_tree.column("detail", width=720, anchor="w")
        self.deploy_tree.pack(fill="both", expand=True, padx=16, pady=(4, 12))
        self.deploy_tree.tag_configure("ok", foreground=GREEN)
        self.deploy_tree.tag_configure("warn", foreground=GOLD)
        self.deploy_tree.tag_configure("fail", foreground=RED)
        self.deploy_tree.tag_configure("info", foreground=BLUE)

        actions = tk.Frame(parent, bg=BG)
        actions.pack(fill="x", padx=4, pady=(10, 4))
        self.btn_deploy = make_button(actions, "一键启动 / 部署", self.on_one_click, "primary")
        self.btn_deploy_network = make_button(
            actions, "打开公网配置", self.on_edit_network
        )
        self.btn_admin_set = make_button(actions, "设置超管账户", self.on_admin_set)
        self.btn_admin_delete = make_button(actions, "删除超管账户", self.on_admin_delete, "danger")
        self.btn_elevate = make_button(actions, "以管理员身份重新打开", self.on_elevate)
        self.btn_deploy_refresh = make_button(actions, "刷新", self.on_refresh_now)
        self.btn_project_dir = make_button(actions, "打开项目目录", self.open_project_dir)
        for button in (
            self.btn_deploy, self.btn_deploy_network, self.btn_admin_set,
            self.btn_admin_delete, self.btn_elevate, self.btn_deploy_refresh,
            self.btn_project_dir,
        ):
            button.pack(side="left", padx=(0, 8))
            self.action_buttons.append(button)

        self.deploy_status = tk.Label(
            parent, text="", bg=BG, fg=MUTED, font=FONT_SM,
            anchor="w", justify="left", wraplength=1050,
        )
        self.deploy_status.pack(fill="x", padx=8, pady=(6, 8))

    def apply_deploy(self, state):
        if not hasattr(self, "deploy_tree"):
            return
        env = state.get("env") or {}
        snapshot = state.get("snapshot") or {}
        config = state.get("config") or {}
        cert_report = state.get("cert") or {}
        cert = cert_report.get("current") or {}
        cert_sources = cert_report.get("sources") or []
        admin = env.get("admin") or {}
        proxy_mode = state_proxy_mode(state)
        mode = network_mode(config)
        rows = []

        def add(name, level, detail):
            rows.append((name, level, detail))

        add(
            "运行模式",
            "info" if mode == "local" else "ok",
            "本地测试（不对外）" if mode == "local" else "公网发布",
        )
        add(
            "管理员权限", "ok" if env.get("is_admin") else "fail",
            "是" if env.get("is_admin") else "否；部署、放行防火墙、注册任务需要管理员",
        )
        add(
            "必需文件", "ok" if env.get("files_ok", True) else "fail",
            "齐全" if env.get("files_ok", True)
            else "缺少：" + "、".join(env.get("missing_files") or []),
        )
        add(
            "超管账户", "ok" if admin.get("configured") else "warn",
            (str(admin.get("username") or "") + " · " + str(admin.get("protection") or ""))
            if admin.get("configured")
            else (
                "凭证库不可用：" + str(admin.get("error"))
                if admin.get("error")
                else "未初始化，请先设置超管账户"
            ),
        )
        add(
            "开机自启任务", "ok" if env.get("task_registered") else "warn",
            TASK_NAME + (" 已注册" if env.get("task_registered") else " 未注册；一键部署会注册"),
        )
        add(
            "Windows 防火墙", "ok" if env.get("firewall_rule") else "warn",
            "Tianshu Web " + str(service_port())
            + (" 已放行" if env.get("firewall_rule") else " 未放行；一键部署会放行"),
        )
        state_name = str(snapshot.get("state") or "unknown")
        health_ok = bool((snapshot.get("health") or {}).get("ok"))
        add(
            "网站服务",
            "ok" if state_name == "running" and health_ok else "fail",
            ("运行中" if state_name == "running" and health_ok else "未运行或响应异常")
            + ((" · PID " + "、".join(str(pid) for pid in (snapshot.get("pids") or [])))
               if snapshot.get("pids") else ""),
        )
        host = str(config.get("host") or "")
        add(
            "公网配置",
            "ok" if config.get("enabled") and host else "fail",
            (
                public_url(config, proxy_mode)
                if config.get("enabled") and host
                else "未配置公网地址"
            )
            + (
                "（CDN/ESA 代理）"
                if proxy_mode and config.get("enabled") and host
                else ""
            ),
        )
        protocol = str(config.get("protocol") or "https").lower()
        if mode == "local" or not config.get("enabled"):
            add("HTTPS 证书", "info", "当前模式不校验证书")
        elif protocol != "https":
            add("HTTPS 证书", "info", "HTTP 公网模式，不校验证书")
        elif cert.get("available"):
            cert_level = "ok" if cert.get("key_ok") and (cert.get("self_signed") or not host or tls_cert.host_matches(cert.get("hosts"), host)) else "warn"
            add(
                "HTTPS 证书", cert_level,
                str(cert.get("detail") or "证书") + " · 剩余 "
                + str(cert.get("days_left") or 0) + " 天",
            )
        else:
            usable_cert = any(item.get("usable") for item in cert_sources)
            if usable_cert:
                add(
                    "HTTPS 证书", "warn",
                    "尚未安装；「140证书」中有可用正式证书，启动服务时会自动导入",
                )
            else:
                add(
                    "HTTPS 证书", "fail",
                    "未找到可用证书；首次启动会自动生成自签名证书",
                )
        base = str(env.get("base_dir") or BASE_DIR)
        add(
            "项目目录", "warn" if base.lower().startswith("c:\\users\\") else "ok",
            base + ("（建议移到 C:\\zshu，SYSTEM 任务更稳）" if base.lower().startswith("c:\\users\\") else ""),
        )

        self.deploy_tree.delete(*self.deploy_tree.get_children())
        for name, level, detail in rows:
            self.deploy_tree.insert(
                "", "end",
                values=(name, "● " + LEVEL_TEXT.get(level, "未知"), detail),
                tags=(level,),
            )

        if mode == "local":
            if state_name == "running" and health_ok:
                text = "当前为本地模式，网站只监听 127.0.0.1；需要公网发布时到「运行模式」切换。"
                color = GREEN
            else:
                text = "当前为本地模式：点击「一键部署 / 修复」启动本地服务。"
                color = RED
        elif not str(config.get("host") or "").strip() or not config.get("enabled"):
            text = "下一步：点击「填写公网地址 / 端口」，填写域名或 IP 和端口。"
            color = GOLD
        elif not admin.get("configured"):
            text = "下一步：点击「设置超管账户」，创建后台管理员。"
            color = GOLD
        elif not env.get("task_registered") or not env.get("firewall_rule"):
            text = "下一步：点击「一键部署 / 修复」，注册开机自启并放行防火墙。"
            color = GOLD
        elif state_name != "running" or not health_ok:
            text = "下一步：点击「一键部署 / 修复」启动网站。"
            color = RED
        else:
            text = "部署完成，网站服务正在运行。"
            color = GREEN
        try:
            self.deploy_status.config(text=text, fg=color)
        except Exception:
            pass

    def autostart_check(self):
        """一键启动入口：首次使用时引导到部署页，正常运行时直接启动。"""
        config = read_network()
        if network_mode(config) == "local":
            snapshot = core.local_snapshot()
            if snapshot.get("state") != "running":
                self.on_one_click()
            else:
                try:
                    self.footer_status.config(
                        text="本地模式已运行：" + local_url(config), fg=GREEN
                    )
                except Exception:
                    pass
                self.refresh_now()
            return
        if not config.get("enabled") or not str(config.get("host") or "").strip():
            self.notebook.select(self.tab_deploy)
            try:
                self.footer_status.config(
                    text="首次使用：请先在「部署与账户」填写公网地址 / 端口，再设置超管账户并一键部署。",
                    fg=GOLD,
                )
            except Exception:
                pass
            return
        if not admin_vault.status().get("configured"):
            self.notebook.select(self.tab_deploy)
            try:
                self.footer_status.config(
                    text="首次使用：请先在「部署与账户」设置超管账户，再点「一键部署 / 修复」。",
                    fg=GOLD,
                )
            except Exception:
                pass
            return
        registered = task_registered_cached()
        if registered is None:
            self.root.after(1000, self.autostart_check)
            return
        if not registered:
            self.notebook.select(self.tab_deploy)
            try:
                self.footer_status.config(
                    text="尚未注册开机自启：请点击「一键部署 / 修复」完成部署。",
                    fg=GOLD,
                )
            except Exception:
                pass
            return
        snapshot = core.local_snapshot()
        addresses = snapshot.get("addresses") or set()
        exposed = any(str(item).startswith("0.0.0.0") for item in addresses)
        needs_restart = snapshot.get("state") != "running"
        if not needs_restart and config.get("enabled") and not exposed:
            needs_restart = True
        if needs_restart:
            self.on_one_click()
        else:
            try:
                self.footer_status.config(text="服务已在运行，证书已检查。", fg=GREEN)
            except Exception:
                pass
            self.refresh_now()

    def on_one_click(self):
        from manager.modules import deploy_choice, local_deploy, public_deploy

        mode = deploy_choice.ask(self.root)
        if mode == "local":
            local_deploy.deploy(self)
        elif mode == "public":
            public_deploy.deploy(self)

    def on_restart(self):
        from manager.modules import server_control

        self.run_async(server_control.restart, "重启服务")

    def on_stop(self):
        if not messagebox.askyesno(
            "停止服务",
            "确定要停止网站服务吗？\n停止后网站将无法访问，直到再次启动。",
        ):
            return
        from manager.modules import server_control

        self.run_async(server_control.stop, "停止服务")

    def on_elevate(self):
        if is_admin():
            messagebox.showinfo("管理员权限", "当前已经是管理员权限。")
            return
        self.relaunch_as_admin("deploy")

    def relaunch_as_admin(self, tab="deploy"):
        if os.name != "nt":
            messagebox.showinfo("管理员权限", "仅 Windows 支持自动提权。")
            return
        # 先让出单实例锁，否则新进程可能抢在旧进程退出前启动而被判定为重复。
        released = core.release_monitor_mutex()
        try:
            import ctypes

            executable = sys.executable
            pythonw = Path(executable).with_name("pythonw.exe")
            if pythonw.exists():
                executable = str(pythonw)
            script = str(BASE_DIR / "manager_gui.py")
            parameters = '"' + script + '" --tab ' + str(tab)
            result = ctypes.windll.shell32.ShellExecuteW(
                None, "runas", executable, parameters, str(BASE_DIR), 1
            )
        except Exception as exc:
            if released:
                core.acquire_monitor_mutex()
            messagebox.showerror("提权失败", str(exc))
            return
        if result and result > 32:
            # 提权重启只是为了换新窗口，旧实例必须退出且不能停止网站服务。
            self.exit_for_elevation()
        else:
            if released:
                core.acquire_monitor_mutex()
            messagebox.showerror(
                "提权失败", "用户取消或系统拒绝（代码 " + str(result) + "）。"
            )

    def on_admin_set(self):
        auth.init_db()
        auth.purge_admin_rows()
        info = admin_vault.status()
        win = tk.Toplevel(self.root)
        win.title("设置 / 重置超管账户")
        win.configure(bg=BG)
        win.geometry("560x430")
        win.transient(self.root)
        win.grab_set()

        tk.Label(
            win, text="设置超管账户", bg=BG, fg=INK,
            font=("Microsoft YaHei UI", 14, "bold"),
        ).pack(anchor="w", padx=24, pady=(20, 4))
        tk.Label(
            win,
            text="超管密码只保存 PBKDF2 单向哈希，不绑定本机，也不写入用户库。",
            bg=BG, fg=MUTED, font=FONT_SM, justify="left", wraplength=510,
        ).pack(anchor="w", padx=24, pady=(0, 10))
        if info.get("configured"):
            tk.Label(
                win,
                text="当前已配置：" + str(info.get("username") or "")
                + "。继续保存会覆盖现有凭证。",
                bg=BG, fg=GOLD, font=FONT_SM, justify="left", wraplength=510,
            ).pack(anchor="w", padx=24, pady=(0, 8))

        form = tk.Frame(win, bg=BG)
        form.pack(fill="x", padx=24)
        form.grid_columnconfigure(1, weight=1)

        def add_row(row, label, widget):
            tk.Label(
                form, text=label, bg=BG, fg=INK2, font=FONT,
                anchor="w", width=10,
            ).grid(row=row, column=0, sticky="w", pady=6)
            widget.grid(row=row, column=1, sticky="ew", pady=6)

        username_var = tk.StringVar(value=str(info.get("username") or "admin"))
        add_row(0, "用户名", tk.Entry(form, textvariable=username_var, font=FONT))
        password_var = tk.StringVar()
        add_row(
            1, "密码",
            tk.Entry(form, textvariable=password_var, font=FONT, show="*"),
        )
        confirm_var = tk.StringVar()
        add_row(
            2, "确认密码",
            tk.Entry(form, textvariable=confirm_var, font=FONT, show="*"),
        )
        tk.Label(
            win,
            text="用户名 4-20 位，字母开头；密码 8-32 位，含大写、小写和数字，不能有空格。",
            bg=BG, fg=MUTED, font=FONT_SM, justify="left", wraplength=510,
        ).pack(anchor="w", padx=24, pady=(8, 10))

        buttons = tk.Frame(win, bg=BG)
        buttons.pack(fill="x", padx=24, pady=(4, 16))

        def save():
            username = username_var.get().strip()
            password = password_var.get()
            try:
                auth.validate_username(username)
            except Exception as exc:
                messagebox.showerror(
                    "用户名不正确",
                    getattr(exc, "message", str(exc)),
                    parent=win,
                )
                return
            if auth.username_taken_by_user(username):
                messagebox.showerror(
                    "用户名已被占用",
                    "该用户名已被普通用户使用，请换一个。",
                    parent=win,
                )
                return
            try:
                auth.validate_password(password)
            except Exception as exc:
                messagebox.showerror(
                    "密码不符合要求",
                    getattr(exc, "message", str(exc)),
                    parent=win,
                )
                return
            if password != confirm_var.get():
                messagebox.showerror("两次密码不一致", "请重新输入。", parent=win)
                return
            try:
                admin_vault.save_credentials(username, password)
                if not admin_vault.verify(username, password):
                    messagebox.showerror("保存失败", "凭证写入后校验失败。", parent=win)
                    return
                auth.purge_admin_rows()
                admin_sessions.clear_all()
            except Exception as exc:
                messagebox.showerror("设置失败", str(exc), parent=win)
                return
            win.destroy()
            messagebox.showinfo(
                "超管账户已设置",
                "超管用户名：" + username
                + "\n旧的超管会话已失效。\n请重新打开综合管理器，并点击「打开管理端」。",
            )
            with self.lock:
                env = dict(self.state.get("env") or {})
                env["admin"] = admin_vault.status()
                self.state["env"] = env
                self.state["at"] = time.time()
            self.refresh_now()

        make_button(buttons, "保存", save, "primary").pack(side="left")
        make_button(buttons, "取消", win.destroy).pack(side="left", padx=(10, 0))

    def on_admin_delete(self):
        rows = delete_superadmin.admin_rows()
        if not admin_vault.status().get("configured") and not rows:
            messagebox.showinfo("删除超管账户", "当前没有超管账户。")
            return
        win = tk.Toplevel(self.root)
        win.title("删除超管账户")
        win.configure(bg=BG)
        win.geometry("560x340")
        win.transient(self.root)
        win.grab_set()
        tk.Label(
            win, text="删除超管账户", bg=BG, fg=RED,
            font=("Microsoft YaHei UI", 14, "bold"),
        ).pack(anchor="w", padx=24, pady=(20, 6))
        tk.Label(
            win,
            text="将删除：超管凭证库、旧版本机密钥（如有）、超管账户行、全部后台会话。\n"
                 "普通用户、问卦记录、日志、设置和大模型配置不会删除。\n"
                 "删除后后台将无法登录，直到重新设置超管账户。",
            bg=BG, fg=INK2, font=FONT_SM, justify="left", wraplength=510,
        ).pack(anchor="w", padx=24, pady=(0, 12))
        tk.Label(
            win, text="请输入 DELETE 确认删除：", bg=BG, fg=INK2, font=FONT,
        ).pack(anchor="w", padx=24)
        confirm_var = tk.StringVar()
        tk.Entry(win, textvariable=confirm_var, font=FONT).pack(
            fill="x", padx=24, pady=(4, 12)
        )
        buttons = tk.Frame(win, bg=BG)
        buttons.pack(fill="x", padx=24, pady=(4, 16))

        def do_delete():
            if confirm_var.get().strip() != "DELETE":
                messagebox.showerror("未确认", "请输入 DELETE（大写）。", parent=win)
                return
            try:
                with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                    for path in delete_superadmin.credential_paths():
                        delete_superadmin.secure_delete(path)
                    if (
                        delete_superadmin.VAULT_PATH.exists()
                        or delete_superadmin.KEY_PATH.exists()
                    ):
                        raise RuntimeError("凭证文件仍被占用，请先停止网站服务后重试")
                    deleted_users = delete_superadmin.delete_admin_accounts()
            except Exception as exc:
                messagebox.showerror("删除失败", str(exc), parent=win)
                return
            win.destroy()
            messagebox.showinfo(
                "已删除",
                "超管凭证、超管账户和后台会话已删除。\n"
                "共清理超管账户行：" + str(len(deleted_users)) + " 个。\n"
                "普通用户、记录、日志和设置不受影响。",
            )
            with self.lock:
                env = dict(self.state.get("env") or {})
                env["admin"] = admin_vault.status()
                self.state["env"] = env
                self.state["at"] = time.time()
            self.refresh_now()

        make_button(buttons, "确认删除", do_delete, "danger").pack(side="left")
        make_button(buttons, "取消", win.destroy).pack(side="left", padx=(10, 0))
