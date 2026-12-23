# -*- coding: utf-8 -*-
"""解析大模型返回的标准 JSON，并做本地校验。"""
import json
import re
from datetime import datetime
from typing import List, Optional

from fastapi import HTTPException

try:
    from .entry_schema import ENTRY_ENUMS, ENTRY_FIELD_SCHEMAS
except ImportError:
    from entry_schema import ENTRY_ENUMS, ENTRY_FIELD_SCHEMAS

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


def strip_json_fence(text: str) -> str:
    raw = (text or "").strip()
    fenced = re.match(r"^```(?:json)?\s*([\s\S]*?)\s*```$", raw, re.I)
    return fenced.group(1).strip() if fenced else raw


def parse_model_payload(text: str, order_type: str) -> dict:
    raw = strip_json_fence(text)
    if not raw:
        raise HTTPException(502, "大模型没有返回内容")
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise HTTPException(502, "大模型返回的不是合法 JSON") from exc
    if not isinstance(obj, dict):
        raise HTTPException(502, "大模型返回的标准格式必须是 JSON 对象")
    if isinstance(obj.get("data"), dict):
        obj = obj["data"]
    fields = obj.get("fields") if isinstance(obj.get("fields"), dict) else obj
    model_type = str(obj.get("order_type") or "").strip()
    if model_type and model_type != order_type:
        raise HTTPException(502, "大模型返回的工单类型与当前页面不一致")
    return {"order_type": order_type, "fields": fields}


def _normalize_date(value) -> str:
    text = "" if value is None else str(value).strip()
    if not text:
        return ""
    for fmt in ("%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            pass
    matched = re.match(r"^(\d{4})年(\d{1,2})月(\d{1,2})日$", text)
    if matched:
        try:
            return datetime(int(matched.group(1)), int(matched.group(2)), int(matched.group(3))).strftime("%Y-%m-%d")
        except ValueError:
            return ""
    return ""


def match_customer_name(raw_name: str, customers: List[dict]) -> dict:
    name = (raw_name or "").strip()
    names = [item.get("name") or "" for item in customers if item.get("name")]
    if not name:
        return {"raw_name": "", "matched_name": "", "candidates": []}
    if name in names:
        return {"raw_name": name, "matched_name": name, "candidates": [name]}
    hits = [item for item in names if name in item or item in name]
    if len(hits) == 1:
        return {"raw_name": name, "matched_name": hits[0], "candidates": hits}
    return {"raw_name": name, "matched_name": "", "candidates": hits}


def normalize_fields(order_type: str, fields: dict, customers: List[dict]) -> dict:
    schema = ENTRY_FIELD_SCHEMAS.get(order_type) or []
    enums = ENTRY_ENUMS.get(order_type) or {}
    date_fields = DATE_FIELDS.get(order_type) or set()
    number_fields = NUMBER_FIELDS.get(order_type) or set()
    allowed = [item["name"] for item in schema]

    cleaned = {}
    filled = []
    missing = []
    warnings = []
    customer_match = {"raw_name": "", "matched_name": "", "candidates": []}

    source = fields if isinstance(fields, dict) else {}
    for name in allowed:
        raw = source.get(name, None)
        if name == "amount" and order_type == "original":
            cleaned[name] = None
            continue
        if raw is None or raw == "":
            cleaned[name] = None if name in number_fields else ""
            missing.append(name)
            continue
        if name in date_fields:
            value = _normalize_date(raw)
            if not value:
                cleaned[name] = ""
                missing.append(name)
                warnings.append("%s 日期无法识别，已留空" % name)
                continue
            cleaned[name] = value
            filled.append(name)
            continue
        if name in enums:
            value = str(raw).strip()
            if value not in enums[name]:
                cleaned[name] = ""
                missing.append(name)
                warnings.append("%s 不在允许范围内，已留空" % name)
                continue
            cleaned[name] = value
            filled.append(name)
            continue
        if name in number_fields:
            try:
                cleaned[name] = float(raw)
            except (TypeError, ValueError):
                cleaned[name] = None
                missing.append(name)
                warnings.append("%s 不是有效数字，已留空" % name)
                continue
            filled.append(name)
            continue
        if name == "customer_name":
            customer_match = match_customer_name(str(raw), customers)
            if customer_match["matched_name"]:
                cleaned[name] = customer_match["matched_name"]
                filled.append(name)
            else:
                cleaned[name] = str(raw).strip()
                missing.append(name)
                if len(customer_match["candidates"]) > 1:
                    warnings.append("客户名称匹配到多个候选，请手工选择")
                else:
                    warnings.append("客户名称未匹配到已有客户，请手工选择")
            continue
        cleaned[name] = str(raw).strip()
        filled.append(name)

    return {
        "fields": cleaned,
        "filled_fields": filled,
        "missing_fields": missing,
        "warnings": warnings,
        "customer_match": customer_match,
    }
