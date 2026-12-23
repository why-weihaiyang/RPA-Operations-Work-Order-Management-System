# -*- coding: utf-8 -*-
"""组装发给大模型的集中提示词。客户名单和当前页规则在每次请求时动态写入。"""
import os
from typing import List

try:
    from .entry_schema import ENTRY_ENUMS, ENTRY_FIELD_SCHEMAS
except ImportError:
    from entry_schema import ENTRY_ENUMS, ENTRY_FIELD_SCHEMAS

PROMPT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "prompts", "entry_extract.txt")

PAGE_NAMES = {
    "original": "新增需求",
    "change": "变更需求",
    "maintenance": "日常维护",
}

SECTION_MARKERS = {
    "original": "四、新增需求 original",
    "change": "五、变更需求 change",
    "maintenance": "六、日常维护 maintenance",
}

DATE_FIELDS = {
    "original": {"start_date", "accept_date"},
    "change": {"confirm_date"},
    "maintenance": {"maintain_date", "resolve_date"},
}

NUMBER_FIELDS = {
    "original": {"person_days", "unit_price", "amount"},
    "change": {"person_days", "unit_price"},
    "maintenance": {"work_hours", "unit_price"},
}


def load_prompt_template() -> str:
    with open(PROMPT_PATH, "r", encoding="utf-8") as fh:
        return fh.read().strip()


def _extract_section(template: str, title: str) -> str:
    start = template.find(title)
    if start < 0:
        return ""
    head = template.rfind("====================", 0, start)
    if head < 0:
        head = start
    next_heads = []
    for marker in list(SECTION_MARKERS.values()) + ["七、禁止事项"]:
        pos = template.find(marker, start + len(title))
        if pos >= 0:
            cut = template.rfind("====================", 0, pos)
            next_heads.append(cut if cut >= 0 else pos)
    end = min(next_heads) if next_heads else len(template)
    return template[head:end].strip()


def _common_prompt(template: str) -> str:
    first = template.find("====================\n四、")
    forbid = template.find("====================\n七、禁止事项")
    head = template[:first].strip() if first >= 0 else template
    tail = template[forbid:].strip() if forbid >= 0 else ""
    return (head + "\n\n" + tail).strip()


def build_system_prompt(order_type: str) -> str:
    template = load_prompt_template()
    common = _common_prompt(template)
    section = _extract_section(template, SECTION_MARKERS.get(order_type, ""))
    prompt = common
    if section:
        prompt = common.replace(
            "====================\n七、禁止事项",
            section + "\n\n====================\n七、禁止事项",
        )
    prompt = prompt.replace(
        "直接阅读图中或 PDF 中的文字、表格、印章旁注和手写可辨内容。",
        "直接阅读图片中的文字、表格、印章旁注和手写可辨内容。若原始材料是 PDF，系统已先把各页转成图片，请按页序阅读这些图片。",
    )
    return prompt


def build_user_prompt(
    order_type: str,
    customers: List[dict],
    source_type: str,
    text: str = "",
    image_count: int = 0,
    filename: str = "",
) -> str:
    schema = ENTRY_FIELD_SCHEMAS.get(order_type) or []
    enums = ENTRY_ENUMS.get(order_type) or {}
    lines = [
        "请根据以下材料抽取工单字段，并只输出标准 JSON。",
        "",
        "当前工单类型 order_type: %s" % order_type,
        "当前页面: %s" % PAGE_NAMES.get(order_type, order_type),
        "",
        "系统已有客户名单：",
    ]
    if customers:
        for item in customers:
            name = item.get("name") or ""
            demand = item.get("demand_unit_price")
            maint = item.get("maintenance_unit_price")
            extra = []
            if demand not in (None, ""):
                extra.append("需求单价 %s" % demand)
            if maint not in (None, ""):
                extra.append("维保单价 %s" % maint)
            if extra:
                lines.append("- %s（%s）" % (name, "，".join(extra)))
            else:
                lines.append("- %s" % name)
    else:
        lines.append("- （当前没有客户档案）")

    lines.extend(["", "当前页字段："])
    for item in schema:
        required = "必填" if item["required"] else "可空"
        lines.append("- %s（%s，%s）" % (item["name"], item["label"], required))

    lines.extend(["", "当前页枚举："])
    if enums:
        for key, values in enums.items():
            lines.append("- %s 只能是：%s" % (key, " / ".join(values)))
    else:
        lines.append("- 无")

    if source_type == "text":
        lines.extend(["", "原始材料类型: text", "原始材料内容:", text or ""])
    elif source_type == "pdf":
        lines.extend([
            "",
            "原始材料类型: pdf",
            "文件名: %s" % (filename or "upload.pdf"),
            "说明: PDF 已按页转换为 %d 张图片，请按顺序阅读后续图片，不要假设已经 OCR。" % image_count,
        ])
    else:
        lines.extend([
            "",
            "原始材料类型: image",
            "文件名: %s" % (filename or "upload.png"),
            "说明: 请直接阅读后续图片，不要假设已经 OCR。",
        ])
    return "\n".join(lines)
