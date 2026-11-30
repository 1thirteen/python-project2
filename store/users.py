"""账号表 SQL。"""

from __future__ import annotations

import sqlite3

BASE_SQL = """
SELECT u.user_id, u.username, u.password_hash, u.role, u.student_id,
       u.display_name, u.created_at, u.last_login,
       s.sno AS sno, s.name AS student_name
  FROM users u
  LEFT JOIN students s ON s.student_id = u.student_id
"""

ORDER_COLUMNS = {
    "username": "u.username",
    "role": "u.role",
    "created_at": "u.created_at",
}


def list_users(conn: sqlite3.Connection, keyword: str = "", order: str = "username",
               descending: bool = False) -> list[sqlite3.Row]:
    if order not in ORDER_COLUMNS:
        raise ValueError(f"不支持的排序字段：{order}")
    sql = BASE_SQL + " WHERE 1 = 1"
    params: list = []
    if keyword:
        sql += " AND (u.username LIKE ? OR u.display_name LIKE ? OR s.sno LIKE ? OR s.name LIKE ?)"
        like = f"%{keyword}%"
        params += [like] * 4
    direction = "DESC" if descending else "ASC"
    sql += f" ORDER BY {ORDER_COLUMNS[order]} {direction}"
    return conn.execute(sql, params).fetchall()


def find_by_username(conn: sqlite3.Connection, username: str):
    return conn.execute(BASE_SQL + " WHERE u.username = ?", (username,)).fetchone()


def get_user(conn: sqlite3.Connection, user_id: int):
    return conn.execute(BASE_SQL + " WHERE u.user_id = ?", (user_id,)).fetchone()


def create_user(conn: sqlite3.Connection, data: dict) -> int:
    cur = conn.execute(
        """INSERT INTO users (username, password_hash, role, student_id, display_name)
           VALUES (:username, :password_hash, :role, :student_id, :display_name)""",
        data,
    )
    return int(cur.lastrowid)


def update_password(conn: sqlite3.Connection, user_id: int, password_hash: str) -> int:
    cur = conn.execute(
        "UPDATE users SET password_hash = ? WHERE user_id = ?", (password_hash, user_id)
    )
    return cur.rowcount


def update_profile(conn: sqlite3.Connection, user_id: int, changes: dict) -> int:
    allowed = ("display_name", "student_id")
    fields = [key for key in changes if key in allowed]
    if not fields:
        return 0
    sql = "UPDATE users SET " + ", ".join(f"{key} = ?" for key in fields) + " WHERE user_id = ?"
    cur = conn.execute(sql, [changes[key] for key in fields] + [user_id])
    return cur.rowcount


def delete_user(conn: sqlite3.Connection, user_id: int) -> int:
    cur = conn.execute("DELETE FROM users WHERE user_id = ?", (user_id,))
    return cur.rowcount


def touch_login(conn: sqlite3.Connection, user_id: int) -> None:
    conn.execute(
        "UPDATE users SET last_login = datetime('now', 'localtime') WHERE user_id = ?",
        (user_id,),
    )


def count_admins(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM users WHERE role = 'admin'").fetchone()[0]


def count_users(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
