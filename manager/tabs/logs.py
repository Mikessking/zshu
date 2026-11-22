"""日志页签：服务与操作日志。"""

import tkinter as tk

from manager.services import *  # noqa: F401,F403


class LogsTab:
    def build_logs(self):
        parent = self.tab_logs
        card = self.card(parent, "运行日志")
        card.pack(fill="both", expand=True, padx=4, pady=(4, 10))
        body = tk.Frame(card, bg=CARD)
        body.pack(fill="both", expand=True, padx=12, pady=(4, 12))
        self.log_text = tk.Text(
            body, bg=WHITE, fg=INK2, font=FONT_MONO, wrap="none",
            relief="flat", state="disabled", padx=10, pady=8,
        )
        scroll = tk.Scrollbar(body, command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        self.log_text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.log_text.tag_configure("error", foreground=RED)
        self.log_text.tag_configure("warn", foreground=GOLD)
        self.log_text.tag_configure("meta", foreground=MUTED)

        actions = tk.Frame(parent, bg=BG)
        actions.pack(fill="x", padx=4, pady=(0, 4))
        for text, command in (
            ("刷新日志", self.refresh_logs),
            ("打开服务日志", self.open_service_log),
            ("滚动到底部", lambda: self.log_text.see("end")),
        ):
            button = make_button(actions, text, command)
            button.pack(side="left", padx=(0, 8))
            self.action_buttons.append(button)

    def refresh_logs(self):
        if self.closed:
            return
        self.last_log_at = time.time()
        lines = []
        try:
            path = RUNTIME_DIR / "service.log"
            if path.exists():
                text = path.read_text(encoding="utf-8", errors="replace").splitlines()
                lines.append("===== 服务日志（最近 120 行） =====")
                lines.extend(text[-120:])
            else:
                lines.append("===== 暂无服务日志 =====")
        except Exception as exc:
            lines.append("读取服务日志失败：" + str(exc))
        lines.append("")
        lines.append("===== 操作日志（最近 40 条） =====")
        try:
            with sqlite3.connect(JOURNAL_DB, timeout=2) as conn:
                rows = conn.execute(
                    "SELECT ts, level, tag, msg, detail FROM logs ORDER BY id DESC LIMIT 40"
                ).fetchall()
            for ts, level, tag, msg, detail in reversed(rows):
                seconds = ts / 1000 if ts and ts > 10 ** 12 else ts
                when = time.strftime("%m-%d %H:%M:%S", time.localtime(seconds or 0))
                line = f"[{when}] {level:<5} {tag} · {msg}"
                if detail:
                    line += " | " + str(detail)
                lines.append(line)
            if not rows:
                lines.append("暂无操作日志。")
        except Exception as exc:
            lines.append("读取操作日志失败：" + str(exc))

        was_bottom = True
        try:
            was_bottom = self.log_text.yview()[1] >= 0.98
        except Exception:
            pass
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", "end")
        for line in lines:
            tag = "meta" if line.startswith("=====") else (
                "error" if "ERROR" in line else ("warn" if "WARN" in line else "")
            )
            self.log_text.insert("end", line + "\n", tag)
        self.log_text.configure(state="disabled")
        if was_bottom:
            self.log_text.see("end")
