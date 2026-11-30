"""新增能力：Excel 导出、学生改联系方式、批量生成学生账号。"""

import unittest
from pathlib import Path

from common.errors import NotFoundError, ValidationError
from service import auth, exports, sheet
from service import students as student_service
from tests.support import TempDatabase, run_cli, temp_dir


class XlsxExportTest(unittest.TestCase):
    def setUp(self):
        self._db = TempDatabase()
        self.cfg = self._db.__enter__()

    def tearDown(self):
        self._db.__exit__(None, None, None)

    def test_writer_roundtrip(self):
        with temp_dir() as tmp:
            path = sheet.write_xlsx(
                tmp / "t.xlsx",
                ["学号", "成绩", "姓名"],
                [["20240101", 92, "张伟"], ["20240102", 88.5, "李娜"]],
                sheet_name="测试表",
            )
            headers, records = sheet.read_records(path)
        self.assertEqual(headers, ["学号", "成绩", "姓名"])
        self.assertEqual(records[0], {"学号": "20240101", "成绩": "92", "姓名": "张伟"})
        self.assertEqual(records[1]["成绩"], "88.5")

    def test_students_xlsx(self):
        with temp_dir() as tmp:
            path = exports.write_students_xlsx(self.cfg, tmp / "s.xlsx")
            headers, records = sheet.read_records(path)
        self.assertEqual(headers[0], "学号")
        self.assertEqual(len(records), 10)
        self.assertEqual(records[0]["姓名"], "张伟")

    def test_scores_xlsx_filtered(self):
        with temp_dir() as tmp:
            path = exports.write_scores_xlsx(self.cfg, tmp / "c.xlsx", student_id=3)
            _headers, records = sheet.read_records(path)
        self.assertEqual(len(records), 5)
        self.assertTrue(all(row["学号"] == "20240103" for row in records))

    def test_transcript_xlsx(self):
        with temp_dir() as tmp:
            path = exports.write_transcript_xlsx(self.cfg, 1, tmp / "t.xlsx")
            headers, records = sheet.read_records(path)
        self.assertEqual(headers, ["学号", "姓名", "课程", "学期", "学分", "成绩", "状态"])
        self.assertEqual(len(records), 5)
        self.assertEqual(records[0]["课程"], "数据结构")   # 按学期倒序排列
        self.assertEqual(records[0]["成绩"], "88")


class ContactUpdateTest(unittest.TestCase):
    def setUp(self):
        self._db = TempDatabase()
        self.cfg = self._db.__enter__()
        self.student = auth.login(self.cfg, "20240101", "123456")
        self.other = auth.login(self.cfg, "20240201", "123456")
        self.admin = auth.login(self.cfg, "admin", "admin123")

    def tearDown(self):
        self._db.__exit__(None, None, None)

    def test_student_updates_own_contact(self):
        student_service.update_contact(self.cfg, self.student, "13900001111", "new@example.com")
        row = student_service.get(self.cfg, 1)
        self.assertEqual(row["phone"], "13900001111")
        self.assertEqual(row["email"], "new@example.com")

    def test_student_cannot_touch_others(self):
        with self.assertRaises(auth.PermissionDenied):
            student_service.update_contact(self.cfg, self.student, "13900001111", "",
                                          student_id=4)

    def test_invalid_contact(self):
        with self.assertRaises(ValidationError):
            student_service.update_contact(self.cfg, self.student, "123", "")
        with self.assertRaises(ValidationError):
            student_service.update_contact(self.cfg, self.student, "", "not-an-email")

    def test_admin_can_update_any(self):
        student_service.update_contact(self.cfg, self.admin, "13700002222", "",
                                      student_id=10)
        self.assertEqual(student_service.get(self.cfg, 10)["phone"], "13700002222")

    def test_empty_clears_field(self):
        student_service.update_contact(self.cfg, self.student, "", "")
        row = student_service.get(self.cfg, 1)
        self.assertIsNone(row["phone"])
        self.assertIsNone(row["email"])


class BulkAccountTest(unittest.TestCase):
    def setUp(self):
        self._db = TempDatabase()
        self.cfg = self._db.__enter__()
        self.admin = auth.login(self.cfg, "admin", "admin123")

    def tearDown(self):
        self._db.__exit__(None, None, None)

    def test_generates_for_unbound_students(self):
        result = auth.bulk_create_student_accounts(self.cfg, self.admin, "init123")
        # 种子已有 2 个学生账号（学生 1、4），其余 8 人新建
        self.assertEqual(result["created"], 8)
        self.assertEqual(result["skipped"], 2)
        self.assertEqual(result["errors"], [])
        principal = auth.login(self.cfg, "20240102", "init123")
        self.assertEqual(principal.student_id, 2)
        self.assertEqual(principal.display_name, "李娜")

    def test_second_run_is_idempotent(self):
        auth.bulk_create_student_accounts(self.cfg, self.admin, "init123")
        again = auth.bulk_create_student_accounts(self.cfg, self.admin, "init123")
        self.assertEqual(again["created"], 0)
        self.assertEqual(again["skipped"], 10)

    def test_class_filter(self):
        result = auth.bulk_create_student_accounts(self.cfg, self.admin, "init123",
                                                   class_id=2)
        # 2024级软件工程2班 3 人，其中刘洋已有种子账号 -> 新建 2、跳过 1
        self.assertEqual(result["created"], 2)
        self.assertEqual(result["skipped"], 1)

    def test_short_password(self):
        with self.assertRaises(ValidationError):
            auth.bulk_create_student_accounts(self.cfg, self.admin, "123")

    def test_student_cannot_bulk_generate(self):
        student = auth.login(self.cfg, "20240101", "123456")
        with self.assertRaises(auth.PermissionDenied):
            auth.bulk_create_student_accounts(self.cfg, student, "init123")


class CliFeatureTest(unittest.TestCase):
    def setUp(self):
        self._db = TempDatabase()
        self.cfg = self._db.__enter__()

    def tearDown(self):
        self._db.__exit__(None, None, None)

    def test_export_xlsx(self):
        with temp_dir() as tmp:
            target = tmp / "students.xlsx"
            code, out, _ = run_cli(self.cfg, ["export", "--out", str(target),
                                              "--what", "students"])
            self.assertEqual(code, 0)
            self.assertTrue(target.exists())
            _headers, records = sheet.read_records(target)
            self.assertEqual(len(records), 10)

    def test_transcript_xlsx(self):
        with temp_dir() as tmp:
            target = tmp / "t.xlsx"
            code, _, _ = run_cli(self.cfg, ["students", "transcript", "1",
                                            "--out", str(target)])
            self.assertEqual(code, 0)
            _headers, records = sheet.read_records(target)
            self.assertEqual(len(records), 5)

    def test_users_batch(self):
        code, out, _ = run_cli(self.cfg, ["users", "batch", "--password", "bulk123"])
        self.assertEqual(code, 0)
        self.assertIn("新建 8 个账号", out)
        self.assertEqual(auth.login(self.cfg, "20250301", "bulk123").student_id, 8)

    def test_users_list(self):
        code, out, _ = run_cli(self.cfg, ["users", "list"])
        self.assertEqual(code, 0)
        self.assertIn("admin", out)
        self.assertIn("共 3 条", out)


if __name__ == "__main__":
    unittest.main()
