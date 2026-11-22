"""本地环境页签：依赖文件、磁盘与运行环境。"""

import tkinter as tk
from tkinter import messagebox, ttk

from manager.services import *  # noqa: F401,F403


class EnvTab:
    def build_env(self):
        parent = self.tab_env
        card = self.card(parent, "本机环境与运行状态")
        card.pack(fill="both", expand=True, padx=4, pady=(4, 10))
        self.env_tree = ttk.Treeview(
            card, columns=("item", "state", "detail"),
            show="headings", style="Mgr.Treeview", height=14,
        )
        self.env_tree.heading("item", text="项目")
        self.env_tree.heading("state", text="状态")
        self.env_tree.heading("detail", text="说明")
        self.env_tree.column("item", width=170, anchor="w")
        self.env_tree.column("state", width=90, anchor="center")
        self.env_tree.column("detail", width=700, anchor="w")
        self.env_tree.pack(fill="both", expand=True, padx=16, pady=(4, 12))
        self.env_tree.tag_configure("ok", foreground=GREEN)
        self.env_tree.tag_configure("warn", foreground=GOLD)
        self.env_tree.tag_configure("fail", foreground=RED)
        self.env_tree.tag_configure("info", foreground=BLUE)

        actions = tk.Frame(parent, bg=BG)
        actions.pack(fill="x", padx=4, pady=(0, 4))
        for text, command in (
            ("刷新", self.on_refresh_now),
            ("放行入口端口", self.on_firewall_fix),
            ("打开项目目录", self.open_project_dir),
            ("打开运行目录", self.open_tls_dir),
            ("打开服务日志", self.open_service_log),
        ):
            button = make_button(actions, text, command)
            button.pack(side="left", padx=(0, 8))
            self.action_buttons.append(button)

    def apply_env(self, env):
        if not env:
            return
        counts = env.get("counts") or {}
        admin = env.get("admin") or {}
        sizes = env.get("db_sizes") or {}
        rows = []

        def add(name, level, detail):
            rows.append((name, level, detail))

        add(
            "Python 版本", "ok",
            str(env.get("python") or "?") + " · " + str(env.get("executable") or ""),
        )
        add("项目目录", "ok", str(env.get("base_dir") or BASE_DIR))
        if env.get("files_ok"):
            add("必需文件", "ok", "齐全")
        else:
            add(
                "必需文件", "fail",
                "缺少：" + "、".join(env.get("missing_files") or []),
            )
        add(
            "管理员权限", "ok" if env.get("is_admin") else "warn",
            "是" if env.get("is_admin") else "否（停止计划任务可能失败）",
        )
        add(
            "超管账户", "ok" if admin.get("configured") else "warn",
            (admin.get("username", "") + " · " + admin.get("protection", ""))
            if admin.get("configured")
            else (admin.get("error") or "未初始化"),
        )
        add(
            "大模型 API", "ok" if env.get("llm") else "warn",
            "已配置" if env.get("llm") else "未配置（AI 解卦不可用）",
        )
        add(
            "开机自启", "ok" if env.get("task_registered") else "warn",
            TASK_NAME + (" 已注册" if env.get("task_registered") else " 未注册"),
        )
        add(
            "防火墙", "ok" if env.get("firewall_rule") else "warn",
            "Tianshu Web " + str(service_port())
            + (" 已放行" if env.get("firewall_rule") else " 未找到规则"),
        )
        add(
            "数据统计", "ok",
            "超管 " + str(counts.get("admins", "?"))
            + " · 普通用户 " + str(counts.get("users", "?"))
            + " · 会话 " + str(counts.get("sessions", "?"))
            + " · 问卦记录 " + str(counts.get("records", "?"))
            + " · 操作日志 " + str(counts.get("logs", "?"))
            + " · 访问 " + str(counts.get("views", "?")),
        )
        add(
            "数据库大小", "ok",
            " · ".join(
                name + " " + f"{size / 1024:.0f} KB" for name, size in sizes.items()
            ),
        )
        add("磁盘空间", "ok", str(env.get("disk") or "—"))
        add(
            "主机 / 局域网", "ok",
            str(env.get("hostname") or "—") + " · " + str(env.get("lan_ip") or "—"),
        )
        add(
            "证书来源目录", "ok" if SOURCE_DIR.exists() else "warn",
            str(SOURCE_DIR),
        )
        self.env_rows = rows
        self.env_tree.delete(*self.env_tree.get_children())
        for name, level, detail in rows:
            self.env_tree.insert(
                "", "end",
                values=(name, "● " + LEVEL_TEXT.get(level, "未知"), detail),
                tags=(level,),
            )

    def on_firewall_fix(self):
        """只放行当前服务端口；端口改到 8080 后这里同样跟随。"""
        ok, message = add_firewall_rule(service_port())
        if ok:
            messagebox.showinfo("已放行", message)
            self.refresh_now()
        else:
            messagebox.showerror("放行失败", message)

    def open_project_dir(self):
        try:
            os.startfile(str(BASE_DIR))
        except Exception as exc:
            messagebox.showerror("打开失败", str(exc))

    def open_service_log(self):
        path = RUNTIME_DIR / "service.log"
        if not path.exists():
            messagebox.showinfo("服务日志", "暂无服务日志。")
            return
        try:
            os.startfile(str(path))
        except Exception as exc:
            messagebox.showerror("打开失败", str(exc))
