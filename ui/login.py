"""登录窗口与启动流程：管理员进管理端，学生进学生端。"""

from __future__ import annotations

import tkinter as tk
from pathlib import Path
from tkinter import ttk

from common.errors import AppError
from service import auth
from store import connection
from ui import theme as theme_mod
from ui.student_app import StudentApp
from ui.tk_app import App, _enable_dpi_awareness


class LoginWindow(tk.Tk):
    """用户名 + 密码；登录成功后把 Principal 交给 run() 决定开哪个界面。"""

    def __init__(self, cfg):
        super().__init__()
        self.cfg = cfg
        self.principal = None
        self.title(f"{cfg.title} · 登录")
        self.resizable(False, False)

        mode = theme_mod.load_mode(cfg) if Path(cfg.db_path).exists() else cfg.theme
        self.theme = theme_mod.Theme(self, cfg, mode)
        self.palette = self.theme.palette
        self.configure(bg=self.palette["bg"])

        card = ttk.Frame(self, padding=26)
        card.pack(fill="both", expand=True, padx=18, pady=18)

        title = ttk.Label(card, text="学生管理系统", style="Title.TLabel")
        title.pack(anchor="w")
        ttk.Label(card, text="课题2 · 数据库编程 · SQLite + Tkinter",
                  style="Muted.TLabel").pack(anchor="w", pady=(2, 18))

        form = ttk.Frame(card)
        form.pack(fill="x")
        ttk.Label(form, text="用户名").grid(row=0, column=0, sticky="e", pady=6)
        self.user = ttk.Entry(form, width=24)
        self.user.grid(row=0, column=1, sticky="we", pady=6, padx=(10, 0))
        ttk.Label(form, text="密　码").grid(row=1, column=0, sticky="e", pady=6)
        self.password = ttk.Entry(form, width=24, show="*")
        self.password.grid(row=1, column=1, sticky="we", pady=6, padx=(10, 0))
        form.columnconfigure(1, weight=1)

        self.error = tk.Label(card, text="", fg=self.palette["danger"],
                              bg=self.palette["bg"], anchor="w", justify="left")
        self.error.pack(fill="x", pady=(10, 0))

        buttons = ttk.Frame(card)
        buttons.pack(fill="x", pady=(14, 0))
        ttk.Button(buttons, text="退 出", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="登 录", style="Accent.TButton",
                   command=self.submit).pack(side="right", padx=(0, 8))

        ttk.Label(card, text="管理员：admin / admin123　　学生：20240101 / 123456",
                  style="Muted.TLabel").pack(anchor="w", pady=(16, 0))

        self.bind("<Return>", lambda _event: self.submit())
        self.bind("<Escape>", lambda _event: self.destroy())
        self.user.focus_set()
        self._center()

    def _center(self):
        self.update_idletasks()
        width, height = max(self.winfo_reqwidth(), 430), max(self.winfo_reqheight(), 360)
        x = (self.winfo_screenwidth() - width) // 2
        y = (self.winfo_screenheight() - height) // 3
        self.geometry(f"{width}x{height}+{max(x, 0)}+{max(y, 0)}")

    def submit(self):
        username = self.user.get().strip()
        password = self.password.get()
        try:
            principal = auth.login(self.cfg, username, password)
        except AppError as exc:
            self.error.configure(text=str(exc))
            self.password.delete(0, "end")
            self.password.focus_set()
            return
        self.principal = principal
        self.destroy()


def run(cfg) -> int:
    """先登录，再按角色打开管理端或学生端；退出登录会回到登录窗口。"""
    _enable_dpi_awareness()
    if not Path(cfg.db_path).exists():
        connection.init_database(cfg.db_path, cfg.schema_path, cfg.seed_path)
    connection.ensure_schema(cfg.db_path)
    auth.ensure_default_admin(cfg)

    while True:
        window = LoginWindow(cfg)
        window.mainloop()
        principal = window.principal
        if principal is None:
            return 0
        app = (App if principal.is_admin else StudentApp)(cfg, principal)
        app.mainloop()
        if not getattr(app, "logout_requested", False):
            return 0
