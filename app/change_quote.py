# -*- coding: utf-8 -*-
"""解析《开发需求变更客户确认表》docx，供变更需求一键导入。"""
import re
import zipfile
from io import BytesIO
import xml.etree.ElementTree as ET

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_CHECKED = set("☑✓√✔■●▣☒\u2611\u2612\u25a0\u25cf")
_UNCHECKED = set("□☐\u25a1\u2610")


class ChangeQuoteError(ValueError):
    pass


def _cell_text(tc) -> str:
    parts = []
    for node in tc.iter(_W + "t"):
        if node.text:
            parts.append(node.text)
    return re.sub(r"\s+", " ", "".join(parts)).strip()


def _table_rows(blob: bytes):
    try:
        with zipfile.ZipFile(BytesIO(blob)) as zf:
            xml = zf.read("word/document.xml")
    except zipfile.BadZipFile as exc:
        raise ChangeQuoteError("文件不是有效的 Word 文档（.docx）") from exc
    except KeyError as exc:
        raise ChangeQuoteError("文档中没有正文，无法识别变更报价单") from exc
    root = ET.fromstring(xml)
    rows = []
    for tbl in root.iter(_W + "tbl"):
        for tr in tbl.findall(_W + "tr"):
            rows.append([_cell_text(tc) for tc in tr.findall(_W + "tc")])
    if not rows:
        raise ChangeQuoteError("未找到表格，请使用《开发需求变更客户确认表》模板")
    return rows


def _after(text: str, label: str) -> str:
    if text.startswith(label):
        return text[len(label):].lstrip("：: ").strip()
    return text.strip()


def _cut(text: str, markers) -> str:
    indexes = [text.find(mark) for mark in markers if mark in text]
    indexes = [i for i in indexes if i >= 0]
    if not indexes:
        return text.strip()
    return text[:min(indexes)].strip()


def _box_before(text: str, word: str):
    idx = text.find(word)
    if idx < 0:
        return None
    prev = text[:idx].rstrip()
    if not prev:
        return None
    ch = prev[-1]
    if ch in _CHECKED:
        return True
    if ch in _UNCHECKED:
        return False
    return None


def _opinion(text: str) -> str:
    raw = (text or "").strip()
    agree = _box_before(raw, "同意")
    # 「不同意」里也含「同意」，先看不同意
    disagree = _box_before(raw, "不同意")
    if disagree is True:
        return "不同意"
    if agree is True:
        return "同意"
    if raw in ("同意", "不同意", "待定"):
        return raw
    if "不同意" in raw and "□不同意" not in raw and "☐不同意" not in raw and disagree is not False:
        if "同意" not in raw.replace("不同意", ""):
            return "不同意"
    return "待定"


def _date(text: str) -> str:
    raw = (text or "").strip()
    m = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", raw)
    if not m:
        m = re.search(r"(\d{4})[./-](\d{1,2})[./-](\d{1,2})", raw)
    if not m:
        return ""
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    return f"{y:04d}-{mo:02d}-{d:02d}"


def _number_after(text: str, pattern: str):
    m = re.search(pattern, text or "")
    if not m:
        return None
    return float(m.group(1))


def _value_after_label(row, label: str) -> str:
    for i, cell in enumerate(row):
        if cell == label or cell.startswith(label + "：") or cell.startswith(label + ":"):
            if cell == label:
                for nxt in row[i + 1:]:
                    if nxt:
                        return nxt
                return ""
            return _after(cell, label)
    return ""


def parse_change_quote(blob: bytes) -> dict:
    """把变更报价单解析成变更工单字段。缺少项目名称或客户名称时抛出 ChangeQuoteError。"""
    rows = _table_rows(blob)
    data = {
        "order_type": "change",
        "project_name": "",
        "customer_name": "",
        "process_name": "",
        "participants": "",
        "customer_confirmer": "",
        "confirm_date": "",
        "confirm_opinion": "待定",
        "change_desc": "",
        "change_reason": "",
        "confirm_comment": "",
        "receive_comment": "",
        "implement_manager": "",
        "person_days": 0,
        "unit_price": 1500,
        "status": "未结算",
        "remark": "",
    }
    header_seen = False
    for row in rows:
        if not any(row):
            continue
        joined = "".join(row)
        if not data["project_name"]:
            data["project_name"] = _value_after_label(row, "项目名称")
        if not data["customer_name"]:
            data["customer_name"] = _value_after_label(row, "客户名称")
        if not data["confirm_date"]:
            data["confirm_date"] = _date(_value_after_label(row, "确认时间"))
        if not data["customer_confirmer"]:
            data["customer_confirmer"] = _value_after_label(row, "客户单位项目确认人")
        if not data["participants"]:
            data["participants"] = _value_after_label(row, "其他参加确认人员")

        if row and row[0] == "流程名称":
            header_seen = True
            continue
        if header_seen and not data["process_name"]:
            data["process_name"] = row[0] if row else ""
            desc = next((c for c in row[1:-1] if c), "")
            if not desc and len(row) > 1:
                desc = row[1]
            data["change_desc"] = desc
            opinion_cell = row[-1] if len(row) > 1 else ""
            data["confirm_opinion"] = _opinion(opinion_cell)
            header_seen = False
            continue

        if joined.startswith("变更原因及影响分析"):
            data["change_reason"] = _after(joined, "变更原因及影响分析")
        elif joined.startswith("项目计划应对措施"):
            days = _number_after(joined, r"合计\s*([0-9]+(?:\.[0-9]+)?)\s*人天")
            price = _number_after(joined, r"人天单价\s*([0-9]+(?:\.[0-9]+)?)")
            if days is not None:
                data["person_days"] = days
            if price is not None:
                data["unit_price"] = price
        elif joined.startswith("变更确认意见"):
            data["confirm_comment"] = _cut(_after(joined, "变更确认意见"), ("确认人签字", "客户单位签章"))
        elif joined.startswith("变更接收意见"):
            body = _after(joined, "变更接收意见")
            data["receive_comment"] = _cut(body, ("实施经理",))
            mgr = re.search(r"实施经理\s*[\[【]?\s*签字\s*[\]】]?\s*[：:]?\s*([^\s年月]{1,30})", body)
            if mgr:
                data["implement_manager"] = mgr.group(1).strip(" ：:")

    data["project_name"] = (data["project_name"] or "").strip()
    data["customer_name"] = (data["customer_name"] or "").strip()
    if not data["project_name"] or not data["customer_name"]:
        raise ChangeQuoteError("未识别到项目名称或客户名称，请确认是《开发需求变更客户确认表》")
    if not data["confirm_date"]:
        raise ChangeQuoteError("未识别到确认时间，请检查日期格式，如 2026年08月17日")
    return data
