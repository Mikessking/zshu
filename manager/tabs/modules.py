"""模块管理页签：展示管理器模块与业务模块的文件/运行状态。"""

import tkinter as tk
import webbrowser
from tkinter import messagebox, ttk

from core.modules import registry as core_module_registry
from manager.modules import module_registry
from manager.services import *  # noqa: F401,F403


class ModulesTab:
    def build_modules(self):
        parent = self.tab_modules
        card = self.card(parent, "管理端模块")
        card.pack(fill="both", expand=True, padx=4, pady=4)
        tk.Label(
            card,
            text="每个功能独立文件；文件缺失或业务模块被禁用会在此标出。",
            bg=CARD,
            fg=MUTED,
            font=FONT_SM,
            anchor="w",
        ).pack(fill="x", padx=16, pady=(2, 8))

        self.modules_tree = ttk.Treeview(
            card,
            columns=("name", "type", "file", "status"),
            show="headings",
            style="Mgr.Treeview",
            height=16,
        )
        self.modules_tree.heading("name", text="模块")
        self.modules_tree.heading("type", text="类型")
        self.modules_tree.heading("file", text="文件 / 路径")
        self.modules_tree.heading("status", text="状态")
        self.modules_tree.column("name", width=150, anchor="w")
        self.modules_tree.column("type", width=100, anchor="center")
        self.modules_tree.column("file", width=520, anchor="w")
        self.modules_tree.column("status", width=90, anchor="center")
        self.modules_tree.pack(fill="both", expand=True, padx=16, pady=(0, 10))
        self.modules_tree.tag_configure("ok", foreground=GREEN)
        self.modules_tree.tag_configure("fail", foreground=RED)

        actions = tk.Frame(parent, bg=BG)
        actions.pack(fill="x", padx=8, pady=(8, 4))
        self.btn_modules_refresh = make_button(actions, "刷新模块状态", self.refresh_modules)
        self.btn_modules_open = make_button(actions, "打开选中模块", self.on_module_open, "primary")
        self.btn_modules_enable = make_button(actions, "启用模块", self.on_module_enable)
        self.btn_modules_disable = make_button(actions, "禁用模块", self.on_module_disable)
        self.btn_modules_uninstall = make_button(
            actions, "卸载模块", self.on_module_uninstall, "danger"
        )
        for button in (
            self.btn_modules_refresh, self.btn_modules_open,
            self.btn_modules_enable, self.btn_modules_disable,
            self.btn_modules_uninstall,
        ):
            button.pack(side="left", padx=(0, 8))
            self.action_buttons.append(button)

        self.modules_status = tk.Label(
            parent, text="", bg=BG, fg=MUTED, font=FONT_SM, anchor="w"
        )
        self.modules_status.pack(fill="x", padx=10, pady=(4, 8))
        self.refresh_modules()

    def refresh_modules(self):
        if not hasattr(self, "modules_tree"):
            return
        self.modules_tree.delete(*self.modules_tree.get_children())
        rows = module_registry.all_rows()
        for row in rows:
            tag = "ok" if row.get("exists") else "fail"
            self.modules_tree.insert(
                "",
                "end",
                iid=str(row["type"]) + ":" + str(row["id"]),
                values=(
                    row.get("name", ""),
                    row.get("type", ""),
                    row.get("file", ""),
                    row.get("status", ""),
                ),
                tags=(tag,),
            )
        available = sum(1 for row in rows if row.get("exists"))
        self.modules_status.config(
            text="共 " + str(len(rows)) + " 个模块，文件可用 " + str(available) + " 个。"
        )

    def _selected_module(self):
        selection = self.modules_tree.selection()
        if not selection:
            messagebox.showinfo("模块管理", "请先在列表中选择一个业务模块。")
            return None
        iid = selection[0]
        kind, module_id = iid.split(":", 1)
        if kind != "业务模块":
            messagebox.showinfo("模块管理", "只能启用、禁用或卸载业务模块。")
            return None
        rows = module_registry.all_rows()
        return next(
            (
                item for item in rows
                if item["type"] == kind and item["id"] == module_id
            ),
            None,
        )

    def on_module_enable(self):
        self._set_module_status(True)

    def on_module_disable(self):
        self._set_module_status(False)

    def _set_module_status(self, enabled):
        row = self._selected_module()
        if not row:
            return
        action = "启用" if enabled else "禁用"
        if not messagebox.askyesno(
            action + "模块",
            "确定要" + action + "模块「" + str(row.get("name") or row["id"]) + "」吗？\n"
            "禁用后前端与 API 会立即返回 404，数据保留。",
        ):
            return
        try:
            result = core_module_registry.set_module_status(row["id"], enabled)
        except Exception as exc:
            messagebox.showerror(action + "失败", str(exc))
            return
        self.refresh_modules()
        messagebox.showinfo(
            "模块已" + action,
            str(row["id"]) + " 已" + action + "。\n备份清单：" + str(result.get("backup")),
        )

    def on_module_uninstall(self):
        row = self._selected_module()
        if not row:
            return
        name = str(row.get("name") or row["id"])
        if not messagebox.askyesno(
            "卸载模块",
            "确定要卸载模块「" + name + "」吗？\n"
            "会先完整备份模块目录到 _backup/modules-uninstalled，再删除目录。\n"
            "卸载后前端与 API 立即消失，可通过备份恢复。",
        ):
            return
        try:
            result = core_module_registry.uninstall_module(row["id"])
        except Exception as exc:
            messagebox.showerror("卸载失败", str(exc))
            return
        self.refresh_modules()
        messagebox.showinfo(
            "模块已卸载",
            name + " 已卸载。\n备份位置：" + str(result.get("backup")),
        )

    def on_module_open(self):
        selection = self.modules_tree.selection()
        if not selection:
            messagebox.showinfo("打开模块", "请先在列表中选择一个模块。")
            return
        iid = selection[0]
        kind, module_id = iid.split(":", 1)
        rows = module_registry.all_rows()
        row = next(
            (item for item in rows if item["type"] == kind and item["id"] == module_id),
            None,
        )
        if not row:
            return
        if kind == "管理器模块":
            tab = getattr(self, "tab_" + str(row.get("tab") or ""), None)
            if tab is not None:
                self.notebook.select(tab)
            else:
                messagebox.showinfo("打开模块", "该模块没有独立页签。")
            return
        if str(row.get("status") or "") != "启用":
            messagebox.showinfo("打开模块", "该业务模块当前已禁用，请先启用。")
            return
        entry = str(row.get("entry") or "")
        if not entry:
            messagebox.showinfo("打开模块", "该业务模块没有配置入口。")
            return
        webbrowser.open(local_url().rstrip("/") + entry)
