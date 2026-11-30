"""学生端界面：只看自己的信息与成绩，可导出/打印成绩单、修改密码。"""

from __future__ import annotations

import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from common.errors import AppError, ValidationError
from service import auth, exports
from service import scores as score_service
from service import students as student_service
from ui import theme as theme_mod
from ui.tk_app import DataTable, FormDialog, PAD


class StudentApp(tk.Tk):
    """学生登录后的主窗口：不提供任何写数据的入口。"""

    def __init__(self, cfg, principal):
        super().__init__()
        self.cfg = cfg
        self.principal = principal
        self.logout_requested = False
        self.profile = auth.student_profile(cfg, principal)

        self.title(f"{cfg.title} · 学生端 · {self.profile['name']}")
        self.geometry("980x640")
        self.minsize(900, 580)

        mode = theme_mod.load_mode(cfg) if Path(cfg.db_path).exists() else cfg.theme
        self.theme = theme_mod.Theme(self, cfg, mode)
        self.palette = self.theme.palette

        self._build_header()
        self.status = ttk.Label(self, text="就绪", style="Status.TLabel", anchor="w")
        self.status.pack(side="bottom", fill="x")

        notebook = self.notebook = ttk.Notebook(self)
        notebook.pack(fill="both", expand=True, padx=10, pady=(6, 6))
        self.grades_tab = GradesTab(notebook, self)
        self.profile_tab = ProfileTab(notebook, self)
        notebook.add(self.grades_tab, text="  我的成绩  ")
        notebook.add(self.profile_tab, text="  个人信息  ")
        notebook.bind("<<NotebookTabChanged>>", self._on_tab_changed)
        self._build_menu()

    # ------------------------------------------------------------ 头部
    def _build_header(self):
        header = ttk.Frame(self, padding=(14, 12, 14, 6))
        header.pack(fill="x")
        ttk.Label(header, text=f"{self.profile['name']}　同学",
                  style="Title.TLabel").pack(side="left")
        ttk.Label(
            header,
            text=f"学号 {self.profile['sno']}　·　{self.profile['class_name']}",
            style="Muted.TLabel",
        ).pack(side="left", padx=14)
        ttk.Button(header, text="修改密码",
                   command=self.change_password).pack(side="right", padx=(14, 0))
        ttk.Button(header, text="退出登录", command=self.logout).pack(
            side="right", padx=(8, 0)
        )

    def _on_tab_changed(self, _event=None):
        try:
            self.grades_tab.reload()
        except Exception:  # noqa: BLE001 - 窗口销毁过程中的事件，忽略
            pass

    def _build_menu(self):
        menubar = tk.Menu(self)
        file_menu = tk.Menu(menubar, tearoff=0)
        file_menu.add_command(label="刷新", command=self.grades_tab.reload)
        file_menu.add_separator()
        file_menu.add_command(label="退出登录", command=self.logout)
        file_menu.add_command(label="退出", command=self.destroy)
        menubar.add_cascade(label="文件", menu=file_menu)

        view_menu = tk.Menu(menubar, tearoff=0)
        self._theme_var = tk.IntVar(value=0 if self.theme.mode == "light" else 1)
        view_menu.add_radiobutton(label="浅色主题", variable=self._theme_var, value=0,
                                  command=lambda: self.set_theme("light"))
        view_menu.add_radiobutton(label="深色主题", variable=self._theme_var, value=1,
                                  command=lambda: self.set_theme("dark"))
        menubar.add_cascade(label="视图", menu=view_menu)

        help_menu = tk.Menu(menubar, tearoff=0)
        help_menu.add_command(label="关于", command=lambda: messagebox.showinfo(
            "关于",
            f"{self.cfg.title} {self.cfg.version}\n学生端：只能查看本人信息与成绩",
            parent=self,
        ))
        menubar.add_cascade(label="帮助", menu=help_menu)
        self.configure(menu=menubar)

    # ------------------------------------------------------------ 动作
    def set_theme(self, mode: str):
        self.theme.apply(mode)
        self.palette = self.theme.palette
        theme_mod.save_mode(self.cfg, mode)
        for tab in (self.grades_tab, self.profile_tab):
            tab.apply_theme()
        self._theme_var.set(0 if mode == "light" else 1)
        self.set_status("已切换为" + ("浅色主题" if mode == "light" else "深色主题"))

    def set_status(self, text: str):
        self.status.configure(text=text)

    def change_password(self):
        fields = [
            ("old", "原密码", "text", None),
            ("new", "新密码", "text", None),
            ("confirm", "确认新密码", "text", None),
        ]

        def submit(data):
            if data["new"] != data["confirm"]:
                raise ValidationError("两次输入的新密码不一致")
            auth.change_password(self.cfg, self.principal, data["old"], data["new"])
            messagebox.showinfo("已修改", "密码已更新，下次请用新密码登录", parent=self)

        return FormDialog(self, "修改密码", fields, submit,
                          secret=("old", "new", "confirm"))

    def logout(self):
        self.logout_requested = True
        self.destroy()


class GradesTab(ttk.Frame):
    """我的成绩：只读，可按学期筛选，导出 CSV 或打印。"""

    def __init__(self, master, app: StudentApp):
        super().__init__(master, padding=PAD)
        self.app = app
        self.cfg = app.cfg
        self.student_id = app.profile["student_id"]
        self._rows = []

        bar = ttk.Frame(self)
        bar.pack(fill="x", pady=(0, PAD))
        ttk.Label(bar, text="学期").pack(side="left")
        self.term_box = ttk.Combobox(bar, state="readonly", width=14)
        self.term_box.pack(side="left", padx=(4, 10))
        self.term_box.bind("<<ComboboxSelected>>", lambda _e: self.reload())
        ttk.Button(bar, text="刷新", style="Accent.TButton",
                   command=self.reload).pack(side="left")
        ttk.Button(bar, text="导出 CSV", command=self.export_csv).pack(side="right")
        ttk.Button(bar, text="导出 Excel", command=self.export_xlsx).pack(
            side="right", padx=(0, 8)
        )
        ttk.Button(bar, text="打印 / 预览", command=self.print_preview).pack(
            side="right", padx=(0, 8)
        )

        self.summary = ttk.Label(self, text="", style="Muted.TLabel")
        self.summary.pack(anchor="w", pady=(0, 6))

        self.table = DataTable(
            self,
            [("course", "课程", 200, "w"), ("term", "学期", 120, "center"),
             ("credit", "学分", 70, "center"), ("score", "成绩", 70, "center"),
             ("pass_state", "状态", 80, "center")],
            placeholder="还没有成绩记录",
        )
        self.table.pack(fill="both", expand=True)
        self.table.apply_theme(app.theme)
        self.reload()

    def apply_theme(self):
        self.table.apply_theme(self.app.theme)

    def _terms(self):
        return ["全部学期"] + score_service.terms(self.cfg)

    def reload(self):
        try:
            rows = score_service.transcript(self.cfg, self.student_id)
        except AppError as exc:
            messagebox.showerror("读取失败", str(exc), parent=self)
            return
        terms = self._terms()
        current = self.term_box.get() or "全部学期"
        self.term_box.configure(values=terms)
        self.term_box.set(current if current in terms else "全部学期")
        if self.term_box.get() != "全部学期":
            rows = [row for row in rows if row["term"] == self.term_box.get()]
        self._rows = rows
        self.table.fill(
            rows, id_of=lambda r: f"{r['course_id']}",
            values_of=lambda r: (r["course"], r["term"], f"{r['credit']:g}",
                                 "" if r["score"] is None else f"{r['score']:g}",
                                 r["pass_state"]),
            tags_of=lambda r: ("missing",) if r["score"] is None else (
                ("fail",) if r["score"] < 60 else ()),
        )
        graded = [row for row in rows if row["score"] is not None]
        credits = sum(row["credit"] for row in graded)
        weighted = (round(sum(row["score"] * row["credit"] for row in graded) / credits, 2)
                    if credits else None)
        self.summary.configure(
            text=f"已出分 {len(graded)} 门，共 {credits:g} 学分；"
                 f"加权平均 {'—' if weighted is None else f'{weighted:.2f}'}"
        )
        self.app.set_status(f"成绩 {len(rows)} 条")

    def export_csv(self):
        path = filedialog.asksaveasfilename(
            parent=self, title="导出成绩单", defaultextension=".csv",
            initialfile="我的成绩单.csv", filetypes=[("CSV 文件", "*.csv")],
        )
        if not path:
            return
        try:
            target = exports.write_transcript_csv(self.cfg, self.student_id, path)
        except OSError as exc:
            messagebox.showerror("导出失败", str(exc), parent=self)
            return
        messagebox.showinfo("导出完成", f"已写入 {target}", parent=self)

    def export_xlsx(self):
        path = filedialog.asksaveasfilename(
            parent=self, title="导出成绩单（Excel）", defaultextension=".xlsx",
            initialfile="我的成绩单.xlsx", filetypes=[("Excel 工作簿", "*.xlsx")],
        )
        if not path:
            return
        try:
            target = exports.write_transcript_xlsx(self.cfg, self.student_id, path)
        except OSError as exc:
            messagebox.showerror("导出失败", str(exc), parent=self)
            return
        messagebox.showinfo("导出完成", f"已写入 {target}", parent=self)

    def print_preview(self):
        try:
            target = exports.write_transcript_html(
                self.cfg, self.student_id,
                Path(self.cfg.db_path).parent / f"成绩单-{self.student_id}.html",
            )
        except OSError as exc:
            messagebox.showerror("生成失败", str(exc), parent=self)
            return
        webbrowser.open(target.resolve().as_uri())


class ProfileTab(ttk.Frame):
    """个人信息：只读展示，联系方式可自己修改。"""

    def __init__(self, master, app: StudentApp):
        super().__init__(master, padding=PAD)
        self.app = app
        self.cfg = app.cfg
        self._labels = {}
        box = ttk.Frame(self)
        box.pack(anchor="nw", pady=(6, 0))
        for index, (key, label) in enumerate([
            ("sno", "学号"), ("name", "姓名"), ("gender", "性别"),
            ("class_name", "班级"), ("birthday", "出生日期"),
            ("phone", "电话"), ("email", "邮箱"),
            ("enroll_date", "入学日期"), ("username", "登录账号"),
        ]):
            ttk.Label(box, text=label, style="Muted.TLabel", width=10).grid(
                row=index, column=0, sticky="e", pady=3, padx=(0, 12)
            )
            widget = ttk.Label(box, text="", style="TLabel")
            widget.grid(row=index, column=1, sticky="w", pady=3)
            self._labels[key] = widget

        ttk.Button(self, text="修改联系方式", style="Accent.TButton",
                   command=self.edit_contact).pack(anchor="w", pady=(10, 0))
        ttk.Label(self, text="电话和邮箱可以自己维护，其它信息请联系管理员。",
                  style="Muted.TLabel").pack(anchor="w", pady=(6, 0))
        self.refresh()

    def refresh(self):
        profile = self.app.profile
        values = {
            "sno": profile["sno"], "name": profile["name"],
            "gender": profile["gender"], "class_name": profile["class_name"],
            "birthday": profile["birthday"] or "—",
            "phone": profile["phone"] or "—", "email": profile["email"] or "—",
            "enroll_date": profile["enroll_date"],
            "username": self.app.principal.username,
        }
        for key, widget in self._labels.items():
            widget.configure(text=str(values.get(key, "")))

    def edit_contact(self):
        profile = self.app.profile
        fields = [
            ("phone", "电话", "text", None),
            ("email", "邮箱", "text", None),
        ]
        values = {"phone": profile["phone"] or "", "email": profile["email"] or ""}

        def submit(data):
            student_service.update_contact(
                self.cfg, self.app.principal, data["phone"], data["email"]
            )
            self.app.profile = student_service.get(self.cfg, profile["student_id"])
            self.refresh()
            messagebox.showinfo("已保存", "联系方式已更新", parent=self)

        return FormDialog(self, "修改联系方式", fields, submit, values,
                          subtitle="留空表示不填写")

    def apply_theme(self):
        return
