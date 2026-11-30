"""登录、口令哈希与账号管理。

口令使用标准库 hashlib.pbkdf2_hmac（SHA-256，12 万次迭代）加盐派生，
存储格式：pbkdf2_sha256$迭代次数$盐(hex)$派生密钥(hex)。库里不保存明文。
"""

from __future__ import annotations

import hashlib
import hmac
import os
import re
import sqlite3
from dataclasses import dataclass

from common.errors import AppError, ConflictError, NotFoundError, ValidationError
from common.log import get as get_logger
from store import connection, students as student_store, users as user_store

ALGORITHM = "pbkdf2_sha256"
ITERATIONS = 120_000
ROLES = ("admin", "student")
USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{3,20}$")
PASSWORD_MIN = 6


class PermissionDenied(AppError):
    """当前登录账号没有执行该操作的权限。"""


@dataclass(frozen=True)
class Principal:
    """登录成功后得到的身份：界面层拿它决定显示什么、能不能写。"""

    user_id: int
    username: str
    role: str
    student_id: int | None = None
    display_name: str | None = None

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def label(self) -> str:
        return self.display_name or self.username


# ---------------------------------------------------------------- 口令
def hash_password(password: str) -> str:
    if password is None or len(str(password)) < PASSWORD_MIN:
        raise ValidationError(f"密码至少 {PASSWORD_MIN} 位")
    salt = os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", str(password).encode("utf-8"), salt, ITERATIONS)
    return f"{ALGORITHM}${ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        algorithm, iterations, salt_hex, expected = str(stored).split("$")
        if algorithm != ALGORITHM:
            return False
        digest = hashlib.pbkdf2_hmac(
            "sha256", str(password or "").encode("utf-8"),
            bytes.fromhex(salt_hex), int(iterations),
        )
        return hmac.compare_digest(digest.hex(), expected)
    except (ValueError, TypeError):
        return False


# ---------------------------------------------------------------- 登录
def login(cfg, username: str, password: str) -> Principal:
    username = (username or "").strip()
    if not username or not password:
        raise ValidationError("请输入用户名和密码")
    with connection.session(cfg.db_path) as conn:
        row = user_store.find_by_username(conn, username)
        if row is None or not verify_password(password, row["password_hash"]):
            get_logger().warning("登录失败：%s", username)
            raise ValidationError("用户名或密码错误")
        user_store.touch_login(conn, row["user_id"])
    get_logger().info("登录成功：%s（%s）", username, row["role"])
    return Principal(
        user_id=row["user_id"], username=row["username"], role=row["role"],
        student_id=row["student_id"], display_name=row["display_name"],
    )


def ensure_default_admin(cfg) -> None:
    """旧库升级或误删管理员时，补一个默认管理员（admin / admin123）。"""
    with connection.session(cfg.db_path) as conn:
        if user_store.count_admins(conn) > 0:
            return
        exists = user_store.find_by_username(conn, "admin")
        password_hash = hash_password("admin123")
        if exists is not None:
            conn.execute(
                "UPDATE users SET password_hash = ?, role = 'admin' WHERE user_id = ?",
                (password_hash, exists["user_id"]),
            )
        else:
            user_store.create_user(conn, {
                "username": "admin", "password_hash": password_hash,
                "role": "admin", "student_id": None, "display_name": "系统管理员",
            })
    get_logger().warning("已创建默认管理员 admin / admin123，请尽快修改密码")


# ---------------------------------------------------------------- 权限
def ensure_admin(principal) -> None:
    """principal 为 None 表示命令行/系统调用，视为管理员；否则必须是 admin。"""
    if principal is not None and not principal.is_admin:
        raise PermissionDenied("需要管理员权限才能执行该操作")


def ensure_self_or_admin(principal, student_id: int) -> None:
    if principal is None or principal.is_admin:
        return
    if principal.student_id != int(student_id):
        raise PermissionDenied("只能查看自己的数据")


# ---------------------------------------------------------------- 账号管理
def list_users(cfg, principal, keyword: str = "", order: str = "username",
               descending: bool = False) -> list[dict]:
    ensure_admin(principal)
    with connection.session(cfg.db_path) as conn:
        rows = user_store.list_users(conn, keyword, order, descending)
        return [dict(row) for row in rows]


def create_user(cfg, principal, username, password, role="student",
                student_id=None, display_name=None) -> int:
    ensure_admin(principal)
    username = (username or "").strip()
    if not USERNAME_RE.fullmatch(username):
        raise ValidationError("用户名只能是 3–20 位字母、数字或下划线")
    if role not in ROLES:
        raise ValidationError("角色只能是 admin 或 student")
    password_hash = hash_password(password)
    student_id = _optional_student_id(student_id)
    if role == "admin":
        student_id = None
    data = {
        "username": username, "password_hash": password_hash, "role": role,
        "student_id": student_id,
        "display_name": (display_name or "").strip() or None,
    }
    try:
        with connection.session(cfg.db_path) as conn:
            return user_store.create_user(conn, data)
    except sqlite3.IntegrityError as exc:
        message = str(exc)
        if "users.username" in message:
            raise ConflictError("用户名已存在") from None
        if "users.student_id" in message:
            raise ConflictError("该学生已经绑定过账号") from None
        raise ConflictError(f"账号保存失败：{message}") from None


def _optional_student_id(value):
    if value is None or str(value).strip() == "":
        return None
    try:
        student_id = int(value)
    except (TypeError, ValueError):
        raise ValidationError("绑定的学生不合法") from None
    return student_id


def reset_password(cfg, principal, user_id, new_password) -> None:
    ensure_admin(principal)
    password_hash = hash_password(new_password)
    with connection.session(cfg.db_path) as conn:
        if user_store.update_password(conn, int(user_id), password_hash) == 0:
            raise NotFoundError("账号不存在")


def delete_user(cfg, principal, user_id) -> None:
    ensure_admin(principal)
    if principal is not None and principal.user_id == int(user_id):
        raise ValidationError("不能删除当前登录的账号")
    with connection.session(cfg.db_path) as conn:
        if user_store.delete_user(conn, int(user_id)) == 0:
            raise NotFoundError("账号不存在")


def bulk_create_student_accounts(cfg, principal, password: str = "123456",
                                 class_id=None) -> dict:
    """按学号批量生成学生账号；已有账号的学生跳过。

    一批账号共用同一个初始口令哈希（同一随机盐），这样 1 万名学生也只需算一次；
    初始口令属于一次性口令，学生首次登录后应自行修改。
    """
    ensure_admin(principal)
    if len(str(password or "")) < PASSWORD_MIN:
        raise ValidationError(f"初始密码至少 {PASSWORD_MIN} 位")
    target_class = None
    if class_id not in (None, "", "全部班级"):
        try:
            target_class = int(class_id)
        except (TypeError, ValueError):
            raise ValidationError("班级不合法") from None

    created, skipped, errors = 0, 0, []
    password_hash = hash_password(password)
    with connection.session(cfg.db_path) as conn:
        rows = student_store.list_students(conn)
        if target_class is not None:
            rows = [row for row in rows if row["class_id"] == target_class]
        linked = {row[0] for row in conn.execute(
            "SELECT student_id FROM users WHERE student_id IS NOT NULL"
        )}
        usernames = {row[0] for row in conn.execute("SELECT username FROM users")}
        for student in rows:
            if student["student_id"] in linked:
                skipped += 1
                continue
            if student["sno"] in usernames:
                errors.append((student["sno"], "用户名已被其他账号占用"))
                continue
            try:
                user_store.create_user(conn, {
                    "username": student["sno"],
                    "password_hash": password_hash,
                    "role": "student",
                    "student_id": student["student_id"],
                    "display_name": student["name"],
                })
                usernames.add(student["sno"])
                created += 1
            except sqlite3.IntegrityError as exc:
                errors.append((student["sno"], str(exc)))
    get_logger().info("批量生成学生账号：新建 %s，跳过 %s，失败 %s",
                      created, skipped, len(errors))
    return {"created": created, "skipped": skipped, "errors": errors}


def change_password(cfg, principal, old_password, new_password) -> None:
    if principal is None:
        raise ValidationError("未登录，无法修改密码")
    with connection.session(cfg.db_path) as conn:
        row = user_store.get_user(conn, principal.user_id)
        if row is None:
            raise NotFoundError("账号不存在")
        if not verify_password(old_password, row["password_hash"]):
            raise ValidationError("原密码不正确")
        user_store.update_password(conn, principal.user_id, hash_password(new_password))


def student_profile(cfg, principal) -> dict:
    """学生端首页信息：自己的学号、姓名、班级与账号。"""
    if principal is None or principal.student_id is None:
        raise PermissionDenied("当前账号没有绑定学生")
    with connection.session(cfg.db_path) as conn:
        row = student_store.get_student(conn, principal.student_id)
        if row is None:
            raise NotFoundError("绑定的学生不存在")
        return dict(row)
