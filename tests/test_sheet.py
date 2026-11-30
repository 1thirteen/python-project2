"""表格读取：.xlsx（标准库解析）与 CSV，以及基于表格的导入。"""

import unittest
import zipfile
from pathlib import Path

from common.errors import ValidationError
from service import auth, imports, sheet
from service import scores as score_service
from service import students as student_service
from tests.support import TempDatabase, temp_dir

CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>"""

WORKBOOK = """<?xml version="1.0" encoding="UTF-8"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
  <sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets>
</workbook>"""

RELS = """<?xml version="1.0" encoding="UTF-8"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1"
    Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet"
    Target="worksheets/sheet1.xml"/>
</Relationships>"""


def column(index: int) -> str:
    letters = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        letters = chr(ord("A") + remainder) + letters
    return letters


def make_xlsx(path: Path, rows) -> Path:
    """用标准库拼一个最小可读的 .xlsx（inlineStr，无共享字符串）。"""
    body = []
    for row_index, values in enumerate(rows, start=1):
        cells = []
        for col_index, value in enumerate(values, start=1):
            ref = f"{column(col_index)}{row_index}"
            text = str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            cells.append(f'<c r="{ref}" t="inlineStr"><is><t>{text}</t></is></c>')
        body.append(f'<row r="{row_index}">{"".join(cells)}</row>')
    worksheet = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        f'<sheetData>{"".join(body)}</sheetData></worksheet>'
    )
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("[Content_Types].xml", CONTENT_TYPES)
        archive.writestr("xl/workbook.xml", WORKBOOK)
        archive.writestr("xl/_rels/workbook.xml.rels", RELS)
        archive.writestr("xl/worksheets/sheet1.xml", worksheet)
    return path


class SheetReaderTest(unittest.TestCase):
    def test_read_xlsx(self):
        with temp_dir() as tmp:
            path = make_xlsx(tmp / "t.xlsx", [
                ["学号", "姓名", "成绩"], ["20240101", "张伟", "92"],
            ])
            headers, records = sheet.read_records(path)
        self.assertEqual(headers, ["学号", "姓名", "成绩"])
        self.assertEqual(records, [{"学号": "20240101", "姓名": "张伟", "成绩": "92"}])

    def test_read_csv_gbk(self):
        with temp_dir() as tmp:
            path = tmp / "gbk.csv"
            path.write_bytes("学号,姓名\n20240101,张伟\n".encode("gbk"))
            headers, records = sheet.read_records(path)
        self.assertEqual(headers, ["学号", "姓名"])
        self.assertEqual(records[0]["姓名"], "张伟")

    def test_read_csv_tab_separated(self):
        with temp_dir() as tmp:
            path = tmp / "t.tsv.csv"
            path.write_text("学号\t姓名\n20240101\t张伟\n", encoding="utf-8")
            _headers, records = sheet.read_records(path)
        self.assertEqual(records[0]["姓名"], "张伟")

    def test_excel_date(self):
        self.assertEqual(sheet.excel_date("43831"), "2020-01-01")
        self.assertEqual(sheet.excel_date("2008-01-01"), "2008-01-01")
        self.assertEqual(sheet.excel_date(""), "")

    def test_unsupported_suffixes(self):
        with temp_dir() as tmp:
            old = tmp / "old.xls"
            old.write_bytes(b"not a real xls")
            with self.assertRaises(ValidationError) as ctx:
                sheet.read_records(old)
            self.assertIn("xlsx", str(ctx.exception))

            other = tmp / "t.txt"
            other.write_text("x", encoding="utf-8")
            with self.assertRaises(ValidationError):
                sheet.read_records(other)

    def test_broken_xlsx(self):
        with temp_dir() as tmp:
            bad = tmp / "bad.xlsx"
            bad.write_bytes(b"not a zip")
            with self.assertRaises(ValidationError):
                sheet.read_records(bad)


class XlsxImportTest(unittest.TestCase):
    def setUp(self):
        self._db = TempDatabase()
        self.cfg = self._db.__enter__()
        self.admin = auth.login(self.cfg, "admin", "admin123")

    def tearDown(self):
        self._db.__exit__(None, None, None)

    def test_import_students_from_xlsx(self):
        with temp_dir() as tmp:
            path = make_xlsx(tmp / "students.xlsx", [
                ["学号", "姓名", "性别", "班级", "电话", "出生日期"],
                ["20260301", "林小满", "女", "2024级软件工程2班", "13800000010", "43831"],
                ["20240101", "重名", "男", "", "", ""],
            ])
            result = imports.import_students(self.cfg, path, principal=self.admin)
        self.assertEqual(result["inserted"], 1)
        self.assertEqual(result["errors"][0][0], 3)
        student = student_service.list_students(self.cfg, keyword="林小满")[0]
        self.assertEqual(student["birthday"], "2020-01-01")
        self.assertEqual(student["class_name"], "2024级软件工程2班")

    def test_import_scores_from_xlsx(self):
        with temp_dir() as tmp:
            path = make_xlsx(tmp / "scores.xlsx", [
                ["学号", "课程号", "学期", "成绩"],
                ["20240101", "C001", "2024-2025-1", "85"],
                ["99999999", "C001", "2024-2025-1", "90"],
            ])
            result = imports.import_scores(self.cfg, path, principal=self.admin)
        self.assertEqual(result["saved"], 1)
        self.assertEqual(result["errors"][0][0], 3)
        rows = score_service.list_scores(self.cfg, student_id=1, course_id=1,
                                         term="2024-2025-1")
        self.assertEqual(rows[0]["score"], 85.0)

    def test_student_cannot_import(self):
        student = auth.login(self.cfg, "20240101", "123456")
        with temp_dir() as tmp:
            path = make_xlsx(tmp / "s.xlsx", [["学号", "姓名", "性别"],
                                              ["20260302", "测试", "男"]])
            with self.assertRaises(auth.PermissionDenied):
                imports.import_students(self.cfg, path, principal=student)


if __name__ == "__main__":
    unittest.main()
