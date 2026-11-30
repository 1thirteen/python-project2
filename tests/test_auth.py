"""登录、口令哈希、角色权限与账号管理。"""

import unittest

from common.errors import ConflictError, NotFoundError, ValidationError
from service import auth
from store import connection
from tests.support import TempDatabase


class PasswordTest(unittest.TestCase):
    def test_hash_and_verify(self):
        hashed = auth.hash_password("secret123")
        self.assertTrue(hashed.startswith("pbkdf2_sha256$"))
        self.assertTrue(auth.verify_password("secret123", hashed))
        self.assertFalse(auth.verify_password("secret124", hashed))

    def test_malformed_hash(self):
        for bad in ("", "plain", "md5$1$aa$bb", "pbkdf2_sha256$x$y$z"):
            self.assertFalse(auth.verify_password("secret123", bad))

    def test_short_password_rejected(self):
        with self.assertRaises(ValidationError):
            auth.hash_password("123")


class LoginTest(unittest.TestCase):
    def setUp(self):
        self._db = TempDatabase()
        self.cfg = self._db.__enter__()

    def tearDown(self):
        self._db.__exit__(None, None, None)

    def test_admin_login(self):
        principal = auth.login(self.cfg, "admin", "admin123")
        self.assertTrue(principal.is_admin)
        self.assertEqual(principal.role, "admin")

    def test_student_login(self):
        principal = auth.login(self.cfg, "20240101", "123456")
        self.assertFalse(principal.is_admin)
        self.assertEqual(principal.student_id, 1)
        profile = auth.student_profile(self.cfg, principal)
        self.assertEqual(profile["name"], "张伟")

    def test_wrong_password(self):
        with self.assertRaises(ValidationError):
            auth.login(self.cfg, "admin", "bad")
        with self.assertRaises(ValidationError):
            auth.login(self.cfg, "nobody", "whatever")

    def test_empty_input(self):
        with self.assertRaises(ValidationError):
            auth.login(self.cfg, "", "")

    def test_last_login_updated(self):
        auth.login(self.cfg, "admin", "admin123")
        conn = connection.connect(self.cfg.db_path)
        try:
            row = conn.execute("SELECT last_login FROM users WHERE username = 'admin'").fetchone()
        finally:
            conn.close()
        self.assertIsNotNone(row["last_login"])


class PermissionTest(unittest.TestCase):
    def setUp(self):
        self._db = TempDatabase()
        self.cfg = self._db.__enter__()
        self.admin = auth.login(self.cfg, "admin", "admin123")
        self.student = auth.login(self.cfg, "20240101", "123456")

    def tearDown(self):
        self._db.__exit__(None, None, None)

    def test_student_cannot_manage_accounts(self):
        with self.assertRaises(auth.PermissionDenied):
            auth.list_users(self.cfg, self.student)
        with self.assertRaises(auth.PermissionDenied):
            auth.create_user(self.cfg, self.student, "x1", "123456")

    def test_student_cannot_delete_or_reset(self):
        users = auth.list_users(self.cfg, self.admin)
        with self.assertRaises(auth.PermissionDenied):
            auth.delete_user(self.cfg, self.student, users[0]["user_id"])
        with self.assertRaises(auth.PermissionDenied):
            auth.reset_password(self.cfg, self.student, users[0]["user_id"], "abcdef")

    def test_self_or_admin(self):
        auth.ensure_self_or_admin(self.student, 1)
        with self.assertRaises(auth.PermissionDenied):
            auth.ensure_self_or_admin(self.student, 2)
        auth.ensure_self_or_admin(self.admin, 2)   # 管理员不受限


class UserManagementTest(unittest.TestCase):
    def setUp(self):
        self._db = TempDatabase()
        self.cfg = self._db.__enter__()
        self.admin = auth.login(self.cfg, "admin", "admin123")

    def tearDown(self):
        self._db.__exit__(None, None, None)

    def test_seed_users(self):
        rows = auth.list_users(self.cfg, self.admin)
        self.assertEqual(len(rows), 3)
        roles = sorted(row["role"] for row in rows)
        self.assertEqual(roles, ["admin", "student", "student"])

    def test_create_and_login(self):
        user_id = auth.create_user(self.cfg, self.admin, "20240102", "abc123",
                                   role="student", student_id=2, display_name="李娜")
        self.assertGreater(user_id, 0)
        principal = auth.login(self.cfg, "20240102", "abc123")
        self.assertEqual(principal.student_id, 2)
        self.assertEqual(auth.student_profile(self.cfg, principal)["name"], "李娜")

    def test_duplicate_username(self):
        with self.assertRaises(ConflictError):
            auth.create_user(self.cfg, self.admin, "admin", "abc123", role="admin")

    def test_student_bound_twice(self):
        with self.assertRaises(ConflictError):
            auth.create_user(self.cfg, self.admin, "20240103", "abc123",
                             role="student", student_id=1)

    def test_invalid_username_and_role(self):
        with self.assertRaises(ValidationError):
            auth.create_user(self.cfg, self.admin, "带中文", "abc123")
        with self.assertRaises(ValidationError):
            auth.create_user(self.cfg, self.admin, "okname", "abc123", role="boss")

    def test_reset_password(self):
        rows = [row for row in auth.list_users(self.cfg, self.admin)
                if row["username"] == "20240101"]
        auth.reset_password(self.cfg, self.admin, rows[0]["user_id"], "newpass1")
        self.assertEqual(auth.login(self.cfg, "20240101", "newpass1").username, "20240101")
        with self.assertRaises(ValidationError):
            auth.login(self.cfg, "20240101", "123456")

    def test_delete_user(self):
        rows = [row for row in auth.list_users(self.cfg, self.admin)
                if row["username"] == "20240101"]
        auth.delete_user(self.cfg, self.admin, rows[0]["user_id"])
        with self.assertRaises(ValidationError):
            auth.login(self.cfg, "20240101", "123456")

    def test_cannot_delete_self(self):
        with self.assertRaises(ValidationError):
            auth.delete_user(self.cfg, self.admin, self.admin.user_id)

    def test_change_password(self):
        auth.change_password(self.cfg, self.admin, "admin123", "newadmin1")
        self.assertTrue(auth.login(self.cfg, "admin", "newadmin1").is_admin)
        with self.assertRaises(ValidationError):
            auth.change_password(self.cfg, self.admin, "wrong", "another1")

    def test_ensure_default_admin(self):
        conn = connection.connect(self.cfg.db_path)
        try:
            conn.execute("DELETE FROM users")
            conn.commit()
        finally:
            conn.close()
        auth.ensure_default_admin(self.cfg)
        self.assertTrue(auth.login(self.cfg, "admin", "admin123").is_admin)


if __name__ == "__main__":
    unittest.main()
