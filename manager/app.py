"""综合管理器主程序：窗口、托盘生命周期、后台检测与八页签装配。

关闭窗口固定隐藏到托盘（hide_to_tray），只有托盘右键“彻底退出”才调用
process_control.terminate_all() 结束进程树和四个计划任务。
"""

import sys

import tkinter as tk
from tkinter import messagebox

from manager.services import *  # noqa: F401,F403
from manager.tabs.cert import CertTab
from manager.tabs.deploy import DeployTab
from manager.tabs.env import EnvTab
from manager.tabs.logs import LogsTab
from manager.tabs.mode import ModeTab
from manager.tabs.modules import ModulesTab
from manager.tabs.network import NetworkTab
from manager.tabs.overview import OverviewTab


class ManagerApp(OverviewTab, ModeTab, DeployTab, NetworkTab, CertTab, EnvTab, LogsTab, ModulesTab):
    def __init__(self, root, initial_tab="overview", autostart=False):
        self.root = root
        self.initial_tab = initial_tab
        self.autostart = autostart
        self.lock = threading.Lock()
        self.stop_event = threading.Event()
        self.wake_event = threading.Event()
        self.force_event = threading.Event()
        self.ip_wake = threading.Event()
        self.external_wake = threading.Event()
        self.result_queue = queue.Queue()
        self.state = {
            "at": 0,
            "config": read_network(),
            "snapshot": {},
            "cert": {},
            "public_test": {},
            "env": {},
            "resolved": [],
            "public_ip": "",
            "external": {},
        }
        self.public_ip = ""
        self.public_ip_at = 0
        self.external = {
            "state": "pending",
            "detail": "等待检测",
            "at": 0,
        }
        self.last_state_at = 0
        self.last_log_at = 0
        self.busy = False
        self.active_task = 0
        self.task_stop = threading.Event()
        self.pending_net_refresh = False
        self.pending_mode_switch = None
        self._last_public_display = None
        self.cert_sources = []
        self.action_buttons = []
        self.fields = {}
        self.cert_fields = {}
        self.net_rows = []
        self.env_rows = []
        self.closed = False
        self.shutdown_done = threading.Event()
        self.tray_events = queue.Queue()
        self.tray = None
        self.tray_ready = False
        self.build_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.start_tray_icon()
        self.start_workers()
        self.root.after(200, self.poll)
        self.root.after(800, self.refresh_logs)
        threading.Thread(target=warm_task_cache, daemon=True).start()
        if self.autostart:
            self.root.after(1500, self.autostart_check)

    def on_open_console(self):
        from manager.modules import admin_console

        admin_console.open_console(self.root)

    def build_ui(self):
        self.root.title("天枢 · 综合管理器")
        self.root.configure(bg=BG)
        self.root.geometry("1140x860")
        self.root.minsize(980, 720)

        header = tk.Frame(self.root, bg=INK, height=94)
        header.pack(fill="x")
        header.pack_propagate(False)
        tk.Label(
            header,
            text="枢",
            bg=RED,
            fg="#fdf8ee",
            font=("Microsoft YaHei UI", 22, "bold"),
            width=3,
            height=1,
        ).pack(side="left", padx=(22, 14), pady=20)
        title_box = tk.Frame(header, bg=INK)
        title_box.pack(side="left", pady=20)
        tk.Label(
            title_box,
            text="天枢 · 综合管理器",
            bg=INK,
            fg=PAPER,
            font=FONT_TITLE,
            anchor="w",
        ).pack(anchor="w")
        tk.Label(
            title_box,
            text="一键启动 · 公网检测 · 证书管理 · 本地环境 · 日志",
            bg=INK,
            fg="#b9ae9c",
            font=FONT_SM,
            anchor="w",
        ).pack(anchor="w", pady=(3, 0))

        right = tk.Frame(header, bg=INK)
        right.pack(side="right", padx=22)
        self.header_badge = tk.Label(
            right,
            text="检测中…",
            bg=GOLD,
            fg="#fffaf0",
            font=("Microsoft YaHei UI", 12, "bold"),
            padx=16,
            pady=7,
        )
        self.header_badge.pack(anchor="e")
        self.header_url = tk.Label(
            right, text="", bg=INK, fg="#b9ae9c", font=FONT_SM, anchor="e"
        )
        self.header_url.pack(anchor="e", pady=(5, 0))
        self.btn_console = make_button(
            right, "打开管理端", self.on_open_console, "primary"
        )
        self.btn_console.pack(anchor="e", pady=(6, 0))

        self.style = ttk.Style()
        try:
            self.style.theme_use("clam")
        except Exception:
            pass
        self.style.configure("Mgr.Treeview", background=WHITE,
                             fieldbackground=WHITE, foreground=INK2,
                             rowheight=27, font=FONT_SM, borderwidth=0)
        self.style.configure("Mgr.Treeview.Heading", background=SOFT,
                             foreground=MUTED,
                             font=("Microsoft YaHei UI", 9, "bold"),
                             relief="flat")
        self.style.map("Mgr.Treeview",
                       background=[("selected", "#e8dcc6")],
                       foreground=[("selected", INK)])
        self.style.configure("Mgr.TNotebook", background=BG, borderwidth=0)
        self.style.configure("Mgr.TNotebook.Tab", background=SOFT,
                             foreground=MUTED, padding=(20, 8), font=FONT)
        self.style.map("Mgr.TNotebook.Tab",
                       background=[("selected", CARD)],
                       foreground=[("selected", INK)])

        self.notebook = ttk.Notebook(self.root, style="Mgr.TNotebook")
        self.notebook.pack(fill="both", expand=True, padx=18, pady=(12, 0))
        self.tab_overview = tk.Frame(self.notebook, bg=BG)
        self.tab_mode = tk.Frame(self.notebook, bg=BG)
        self.tab_deploy = tk.Frame(self.notebook, bg=BG)
        self.tab_network = tk.Frame(self.notebook, bg=BG)
        self.tab_cert = tk.Frame(self.notebook, bg=BG)
        self.tab_env = tk.Frame(self.notebook, bg=BG)
        self.tab_logs = tk.Frame(self.notebook, bg=BG)
        self.tab_modules = tk.Frame(self.notebook, bg=BG)
        self.notebook.add(self.tab_overview, text="总览")
        self.notebook.add(self.tab_mode, text="运行模式")
        self.notebook.add(self.tab_deploy, text="部署与账户")
        self.notebook.add(self.tab_network, text="网络与公网")
        self.notebook.add(self.tab_cert, text="证书")
        self.notebook.add(self.tab_env, text="本地环境")
        self.notebook.add(self.tab_logs, text="日志")
        self.notebook.add(self.tab_modules, text="模块管理")
        tabs = {
            "overview": self.tab_overview,
            "mode": self.tab_mode,
            "deploy": self.tab_deploy,
            "network": self.tab_network,
            "cert": self.tab_cert,
            "env": self.tab_env,
            "logs": self.tab_logs,
            "modules": self.tab_modules,
        }
        if self.initial_tab in tabs:
            self.notebook.select(tabs[self.initial_tab])

        self.build_overview()
        self.build_mode()
        self.build_deploy()
        self.build_network()
        self.build_cert()
        self.build_env()
        self.build_logs()
        self.build_modules()

        footer = tk.Frame(self.root, bg=BG)
        footer.pack(fill="x", padx=20, pady=(8, 10))
        self.footer_status = tk.Label(
            footer, text="就绪", bg=BG, fg=MUTED, font=FONT_SM, anchor="w"
        )
        self.footer_status.pack(side="left")
        self.footer_time = tk.Label(
            footer, text="", bg=BG, fg=MUTED, font=FONT_SM, anchor="e"
        )
        self.footer_time.pack(side="right")

    def start_workers(self):
        threading.Thread(target=self.local_worker, daemon=True).start()
        threading.Thread(target=self.ip_worker, daemon=True).start()
        threading.Thread(target=self.external_worker, daemon=True).start()

    def local_worker(self):
        last_cert = last_env = last_public = last_resolve = last_snapshot = 0.0
        while not self.stop_event.is_set():
            try:
                now = time.time()
                if self.force_event.is_set():
                    self.force_event.clear()
                    last_cert = last_env = last_public = last_resolve = last_snapshot = 0.0
                config = read_network()
                host = str(config.get("host") or "")
                snapshot = self.state.get("snapshot") or {}
                if now - last_snapshot >= 5:
                    snapshot = core.local_snapshot()
                    last_snapshot = now
                cert_report = self.state.get("cert") or {}
                if now - last_cert >= 30:
                    try:
                        cert_report = tls_cert.build_report(
                            TLS_DIR, SOURCE_DIR, host=host,
                            listening=bool(snapshot.get("pids")),
                        )
                    except Exception:
                        pass
                    last_cert = now
                env = self.state.get("env") or {}
                if now - last_env >= 60:
                    try:
                        env = build_environment(snapshot)
                    except Exception:
                        pass
                    last_env = now
                public_test = self.state.get("public_test") or {}
                if now - last_public >= 60:
                    if network_mode(config) == "local":
                        public_test = {
                            "state": "local",
                            "detail": "本地模式不检测公网",
                            "latency": None,
                            "tested_at": time.time(),
                        }
                    else:
                        try:
                            with self.lock:
                                resolved_now = list(self.state.get("resolved") or [])
                            if not resolved_now and host:
                                resolved_now = resolve_host(host)
                            proxy_mode = detect_proxy_mode(
                                host, resolved_now, self.public_ip
                            )
                            probe_config = dict(config)
                            probe_config["port"] = visitor_port(config, proxy_mode)
                            public_test = core.test_public(probe_config)
                        except Exception:
                            pass
                    last_public = now
                with self.lock:
                    resolved = self.state.get("resolved") or []
                if now - last_resolve >= 120:
                    resolved = resolve_host(host)
                    last_resolve = now
                with self.lock:
                    self.state.update(
                        {
                            "at": now,
                            "config": config,
                            "snapshot": snapshot,
                            "cert": cert_report,
                            "env": env,
                            "public_test": public_test,
                            "resolved": resolved,
                        }
                    )
            except Exception:
                pass
            self.wake_event.wait(3)
            self.wake_event.clear()

    def ip_worker(self):
        while not self.stop_event.is_set():
            try:
                ip = fetch_public_ip()
                with self.lock:
                    self.public_ip = ip
                    self.public_ip_at = time.time()
                    self.state["public_ip"] = ip
            except Exception:
                pass
            self.ip_wake.wait(300)
            self.ip_wake.clear()

    def external_worker(self):
        time.sleep(4)
        while not self.stop_event.is_set():
            try:
                config = read_network()
                host = str(config.get("host") or "")
                if network_mode(config) == "local":
                    result = {
                        "state": "local",
                        "detail": "本地模式不对外，未检测",
                        "at": int(time.time()),
                    }
                elif config.get("enabled") and host:
                    try:
                        port = int(config.get("port") or service_port())
                    except (TypeError, ValueError):
                        port = service_port()
                    with self.lock:
                        resolved_now = list(self.state.get("resolved") or [])
                    if not resolved_now:
                        resolved_now = resolve_host(host)
                    public_ip = self.public_ip or fetch_public_ip()
                    proxy_mode = detect_proxy_mode(
                        host, resolved_now, public_ip
                    )
                    port = visitor_port(config, proxy_mode)
                    result = external_tcp_check(host, port)
                    if proxy_mode:
                        result["detail"] = (
                            "CDN/ESA " + str(port) + " 端口："
                            + str(result.get("detail") or "")
                        )
                else:
                    result = {
                        "state": "unconfigured",
                        "detail": "未配置公网地址",
                        "at": int(time.time()),
                    }
                with self.lock:
                    self.external = result
                    self.state["external"] = result
            except Exception:
                pass
            self.external_wake.wait(300)
            self.external_wake.clear()

    def poll(self):
        if self.closed:
            return
        self.drain_tray_events()
        with self.lock:
            state = dict(self.state)
            state["external"] = dict(self.external)
            state["public_ip"] = self.public_ip
        if state.get("at") and state.get("at") != self.last_state_at:
            self.last_state_at = state.get("at")
            try:
                self.apply_state(state)
            except Exception as exc:
                self.footer_status.config(text="界面刷新失败：" + str(exc), fg=RED)
        self.drain_results()
        try:
            logs_visible = self.notebook.select() == str(self.tab_logs)
        except Exception:
            logs_visible = False
        if logs_visible and time.time() - self.last_log_at >= 5:
            self.refresh_logs()
        self.root.after(300, self.poll)

    def start_tray_icon(self):
        state, error = tray_icon.start_tray(
            self.tray_events, "天枢 · 综合管理器"
        )
        if state:
            self.tray = state
            self.tray_ready = True
        else:
            self.tray_ready = False
            try:
                self.footer_status.config(
                    text="托盘图标不可用：" + error, fg=RED
                )
            except Exception:
                pass

    def drain_tray_events(self):
        while True:
            try:
                event = self.tray_events.get_nowait()
            except queue.Empty:
                break
            if event == "open":
                self.show_from_tray()
            elif event == "exit":
                self.quit_from_tray()

    def show_from_tray(self):
        if self.closed:
            return
        try:
            self.root.deiconify()
            self.root.state("normal")
            self.root.lift()
            self.root.focus_force()
        except Exception:
            pass

    def hide_to_tray(self):
        if self.closed:
            return
        if not self.tray_ready:
            try:
                self.root.iconify()
                self.footer_status.config(
                    text="托盘不可用，已最小化到任务栏", fg=GOLD
                )
            except Exception:
                pass
            return
        try:
            self.root.withdraw()
            self.footer_status.config(
                text="已最小化到托盘；右键托盘图标可彻底退出", fg=MUTED
            )
        except Exception:
            pass

    def quit_from_tray(self):
        if self.closed:
            return
        self.closed = True
        self.stop_event.set()
        self.wake_event.set()
        self.ip_wake.set()
        self.external_wake.set()
        try:
            self.root.withdraw()
        except Exception:
            pass

        def shutdown():
            try:
                remaining, messages = process_control.terminate_all(
                    exclude_pid=os.getpid()
                )
                try:
                    with open(
                        RUNTIME_DIR / "shutdown.log", "a", encoding="utf-8"
                    ) as handle:
                        handle.write(
                            time.strftime("[%Y-%m-%d %H:%M:%S] 托盘退出\n")
                        )
                        for line in messages:
                            handle.write(line + "\n")
                        for item in remaining:
                            handle.write(
                                "残留: "
                                + str(item.get("pid"))
                                + " "
                                + str(item.get("name"))
                                + "\n"
                            )
                except Exception:
                    pass
            except Exception:
                pass
            try:
                tray_icon.stop_tray(self.tray)
            except Exception:
                pass
            self.shutdown_done.set()

        threading.Thread(target=shutdown, daemon=False).start()
        self.root.after(100, self._finish_quit)

    def _finish_quit(self):
        if not self.shutdown_done.is_set():
            try:
                self.root.after(100, self._finish_quit)
            except Exception:
                os._exit(1)
            return
        try:
            self.root.destroy()
        except Exception:
            pass
        os._exit(0)

    def drain_results(self):
        while True:
            try:
                kind, payload = self.result_queue.get_nowait()
            except queue.Empty:
                break
            if kind == "progress":
                self.append_cert_log(payload)
                continue
            if kind == "action":
                task_id, ok, message, title = payload
                if task_id != self.active_task:
                    # 已超时或已被取消的旧任务，忽略它的迟到结果。
                    continue
                self.busy = False
                self.set_busy(False)
                self.append_cert_log(message.splitlines()[0] if message else title)
                if getattr(self, "pending_net_refresh", False):
                    self.pending_net_refresh = False
                    try:
                        self.refresh_net_form()
                    except Exception:
                        pass
                if ok:
                    messagebox.showinfo(title, message)
                else:
                    messagebox.showerror(title, message)
                self.refresh_now()
                continue
            if kind == "timeout":
                task_id, title, seconds = payload
                if task_id != self.active_task:
                    continue
                self.active_task += 1
                self.busy = False
                self.set_busy(False)
                text = (
                    "操作超过 " + str(seconds) + " 秒仍未返回，已停止等待。"
                    "请查看证书操作日志或 runtime/cert_renew.log。"
                )
                self.append_cert_log(text)
                self.footer_status.config(text=text, fg=RED)
                messagebox.showwarning(title, text)
        self.flush_pending_mode_switch()

    def set_busy(self, busy):
        cancel = getattr(self, "btn_cancel_task", None)
        mode_buttons = {
            getattr(self, "btn_local_switch", None),
            getattr(self, "btn_public_switch", None),
        }
        for button in self.action_buttons:
            if button is cancel or button in mode_buttons:
                continue
            try:
                button.configure(state=tk.DISABLED if busy else tk.NORMAL)
            except Exception:
                pass
        if cancel is not None:
            try:
                cancel.configure(state=tk.NORMAL if busy else tk.DISABLED)
            except Exception:
                pass
        if busy:
            self.footer_status.config(text="正在执行操作，请稍候…", fg=GOLD)

    def cert_progress(self, message):
        """后台线程安全地把进度送到界面日志。"""
        self.result_queue.put(("progress", str(message)))

    def append_cert_log(self, message):
        widget = getattr(self, "cert_log", None)
        if widget is None:
            return
        try:
            widget.configure(state=tk.NORMAL)
            widget.insert(
                "end",
                time.strftime("[%H:%M:%S] ") + str(message)[:500] + "\n",
            )
            widget.see("end")
            widget.configure(state=tk.DISABLED)
        except Exception:
            pass

    def run_async(self, fn, title="操作完成", timeout=180):
        if self.busy:
            self.footer_status.config(text="已有操作正在运行，请稍候…", fg=GOLD)
            return
        self.busy = True
        self.set_busy(True)
        self.task_stop = threading.Event()
        stop_event = self.task_stop
        self.active_task += 1
        task_id = self.active_task
        done = threading.Event()

        def worker():
            ok, message = True, ""
            try:
                result = fn()
                if isinstance(result, tuple) and len(result) == 2:
                    ok, message = result
                else:
                    ok, message = True, str(result)
            except Exception as exc:
                ok, message = False, str(exc)
            finally:
                done.set()
            self.result_queue.put(
                ("action", (task_id, bool(ok), str(message), title))
            )

        threading.Thread(target=worker, daemon=True).start()

        wait_seconds = max(5, int(timeout))

        def watchdog():
            if done.wait(wait_seconds):
                return
            try:
                stop_event.set()
            except Exception:
                pass
            self.result_queue.put(("timeout", (task_id, title, wait_seconds)))

        threading.Thread(target=watchdog, daemon=True).start()

    def refresh_now(self):
        self.force_event.set()
        self.wake_event.set()
        self.ip_wake.set()
        self.external_wake.set()
        try:
            self.footer_status.config(text="正在重新检测…", fg=GOLD)
        except Exception:
            pass

    def exit_for_elevation(self):
        """提权重启成功后退出旧实例，避免两个管理器与两个托盘图标并存。"""
        if self.closed:
            return
        self.closed = True
        self.stop_event.set()
        self.wake_event.set()
        self.ip_wake.set()
        self.external_wake.set()
        try:
            self.root.withdraw()
        except Exception:
            pass
        try:
            tray_icon.stop_tray(self.tray)
        except Exception:
            pass
        try:
            self.root.destroy()
        except Exception:
            pass
        os._exit(0)

    def on_close(self, kill_tree=True):
        # 固定规则，绝对不允许修改：
        # 关闭图形窗口只隐藏到任务栏托盘，不结束任何进程。
        # 只有右键托盘图标选择「彻底退出」才会结束整个进程树。
        self.hide_to_tray()

def show_existing_manager():
    if os.name != "nt":
        return False
    try:
        import ctypes

        hwnd = ctypes.windll.user32.FindWindowW(None, "天枢 · 综合管理器")
        if hwnd:
            ctypes.windll.user32.ShowWindow(hwnd, 9)
            ctypes.windll.user32.ShowWindow(hwnd, 5)
            ctypes.windll.user32.SetForegroundWindow(hwnd)
            return True
    except Exception:
        pass
    return False


def _print_safe(message: str) -> None:
    """pythonw 下 sys.stdout 为 None，避免错误分支再次抛异常。"""
    try:
        if sys.stdout is not None:
            print(message)
    except Exception:
        pass


def main(argv=None):
    argv = list(argv or sys.argv[1:])
    initial_tab = "overview"
    autostart = False
    for index, item in enumerate(argv):
        if item == "--tab" and index + 1 < len(argv):
            initial_tab = argv[index + 1]
        elif item.startswith("--tab="):
            initial_tab = item.split("=", 1)[1]
        elif item == "--autostart":
            autostart = True
    if tk is None:
        _print_safe("当前 Python 未安装 tkinter，无法打开图形界面。")
        return 1
    if not core.acquire_monitor_mutex():
        if show_existing_manager():
            return 0
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showinfo(
                "天枢 · 综合管理器",
                "综合管理器已在另一个窗口运行。\n请切换到已打开的窗口。",
            )
            root.destroy()
        except Exception:
            _print_safe("综合管理器已在另一个窗口运行。")
        return 1
    root = tk.Tk()
    root.withdraw()
    from manager.modules.admin_account import ensure_admin_login

    if not ensure_admin_login(root):
        root.destroy()
        _print_safe("管理端未通过超管密码校验，已退出。")
        return 1
    ManagerApp(root, initial_tab=initial_tab, autostart=autostart)
    root.deiconify()
    root.mainloop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
