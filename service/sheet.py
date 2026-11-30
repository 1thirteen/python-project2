"""表格读取：CSV 与 Excel（.xlsx）统一入口，只依赖标准库。

.xlsx 本质是一个 zip 包：sharedStrings.xml 存文本，sheet1.xml 存单元格，
这里只解析“第一行表头 + 后续数据行”的常见表格，够导入学生名册和成绩用。
老式 .xls（二进制）无法用标准库解析，会给出明确提示。
"""

from __future__ import annotations

import csv
import io
import posixpath
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

from common.errors import ValidationError

SUPPORTED = (".csv", ".xlsx", ".xlsm")

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
NS_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"


# ---------------------------------------------------------------- 公共 API
def read_records(path) -> tuple[list[str], list[dict[str, str]]]:
    """读取表格，返回 (表头, 记录列表)；每条记录的键是原始表头文本。"""
    target = Path(path)
    suffix = target.suffix.lower()
    if suffix == ".csv":
        matrix = _csv_matrix(target)
    elif suffix in (".xlsx", ".xlsm"):
        matrix = _xlsx_matrix(target)
    elif suffix == ".xls":
        raise ValidationError("暂不支持老式 .xls，请在 Excel 里另存为 .xlsx 或 .csv")
    else:
        raise ValidationError(f"不支持的文件类型：{suffix or '无扩展名'}")
    return _to_records(matrix)


def excel_date(value):
    """把 Excel 的日期序列号（如 43831）转成 YYYY-MM-DD，识别不了就原样返回。"""
    text = str(value or "").strip()
    if not re.fullmatch(r"\d{5}(\.\d+)?", text):
        return text
    try:
        from datetime import datetime, timedelta

        return (datetime(1899, 12, 30) + timedelta(days=float(text))).strftime("%Y-%m-%d")
    except (ValueError, OverflowError):
        return text


# ---------------------------------------------------------------- CSV
def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gbk", "utf-16"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ValidationError("无法识别文件编码，请另存为 UTF-8 的 CSV 或 .xlsx")


def _csv_matrix(path: Path) -> list[list[str]]:
    text = _read_text(path)
    delimiter = ","
    sample = text[:2000]
    if sample.count("\t") > sample.count(","):
        delimiter = "\t"
    return [row for row in csv.reader(io.StringIO(text), delimiter=delimiter)]


# ---------------------------------------------------------------- XLSX
def _shared_strings(archive: zipfile.ZipFile) -> list[str]:
    try:
        data = archive.read("xl/sharedStrings.xml")
    except KeyError:
        return []
    root = ET.fromstring(data)
    return [
        "".join(node.text or "" for node in si.iter(f"{{{NS_MAIN}}}t"))
        for si in root.findall(f"{{{NS_MAIN}}}si")
    ]


def _first_sheet_path(archive: zipfile.ZipFile) -> str:
    """按 workbook.xml + rels 找到第一张工作表的实际路径。"""
    try:
        workbook = ET.fromstring(archive.read("xl/workbook.xml"))
        rels = ET.fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    except KeyError:
        return "xl/worksheets/sheet1.xml"
    sheet = workbook.find(f"{{{NS_MAIN}}}sheets/{{{NS_MAIN}}}sheet")
    if sheet is None:
        return "xl/worksheets/sheet1.xml"
    rel_id = sheet.get(f"{{{NS_REL}}}id")
    for rel in rels.findall(f"{{{NS_PKG_REL}}}Relationship"):
        if rel.get("Id") == rel_id:
            target = rel.get("Target", "worksheets/sheet1.xml")
            if target.startswith("/"):
                return target.lstrip("/")
            return posixpath.normpath(posixpath.join("xl", target))
    return "xl/worksheets/sheet1.xml"


def _column_index(reference: str) -> int:
    letters = "".join(ch for ch in reference if ch.isalpha()).upper()
    index = 0
    for ch in letters:
        index = index * 26 + (ord(ch) - ord("A") + 1)
    return max(index - 1, 0)


def _xlsx_matrix(path: Path) -> list[list[str]]:
    try:
        with zipfile.ZipFile(path) as archive:
            shared = _shared_strings(archive)
            sheet_path = _first_sheet_path(archive)
            data = archive.read(sheet_path)
    except (zipfile.BadZipFile, KeyError) as exc:
        raise ValidationError(f"不是有效的 Excel 文件：{exc}") from None

    root = ET.fromstring(data)
    matrix: list[list[str]] = []
    for row in root.iter(f"{{{NS_MAIN}}}row"):
        cells: dict[int, str] = {}
        for cell in row.findall(f"{{{NS_MAIN}}}c"):
            index = _column_index(cell.get("r", "A1"))
            kind = cell.get("t")
            if kind == "inlineStr":
                text = "".join(node.text or "" for node in cell.iter(f"{{{NS_MAIN}}}t"))
            else:
                value_node = cell.find(f"{{{NS_MAIN}}}v")
                if value_node is None or value_node.text is None:
                    text = ""
                elif kind == "s":
                    try:
                        text = shared[int(value_node.text)]
                    except (ValueError, IndexError):
                        text = ""
                elif kind == "b":
                    text = "TRUE" if value_node.text == "1" else "FALSE"
                else:
                    text = value_node.text
            cells[index] = text.strip()
        width = max(cells) + 1 if cells else 0
        matrix.append([cells.get(i, "") for i in range(width)])
    return matrix


# ---------------------------------------------------------------- 转记录
def _to_records(matrix: list[list[str]]) -> tuple[list[str], list[dict[str, str]]]:
    rows = [row for row in matrix if any(str(cell).strip() for cell in row)]
    if not rows:
        raise ValidationError("表格是空的")
    header = [str(cell).strip() for cell in rows[0]]
    headers = [name if name else f"列{index + 1}" for index, name in enumerate(header)]
    records = []
    for row in rows[1:]:
        values = [str(cell).strip() for cell in row]
        values += [""] * (len(headers) - len(values))
        records.append(dict(zip(headers, values)))
    return headers, records
