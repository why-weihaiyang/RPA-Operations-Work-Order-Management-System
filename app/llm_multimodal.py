# -*- coding: utf-8 -*-
"""
文本与图片/PDF 共用的多模态大模型接口。
PDF 会先转成页面图片，再与文本、图片一起走同一次调用。
"""
import base64
import json
import os
import urllib.error
import urllib.request
from typing import List, Optional

from fastapi import HTTPException

try:
    from .database import get_conn, row_to_dict
    from .entry_analyze import normalize_fields, parse_model_payload
    from .entry_prompt import build_system_prompt, build_user_prompt
except ImportError:
    from database import get_conn, row_to_dict
    from entry_analyze import normalize_fields, parse_model_payload
    from entry_prompt import build_system_prompt, build_user_prompt


def _load_dotenv() -> None:
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    path = os.path.join(base_dir, ".env")
    if not os.path.isfile(path):
        return
    with open(path, "r", encoding="utf-8") as fh:
        for raw in fh:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = value


_load_dotenv()


def _cfg(name: str, default: str = "") -> str:
    return (os.getenv(name, default) or "").strip()


def llm_settings() -> dict:
    timeout_raw = _cfg("LLM_TIMEOUT", "90") or "90"
    temp_raw = _cfg("LLM_TEMPERATURE", "0") or "0"
    try:
        timeout = int(timeout_raw)
    except ValueError:
        timeout = 90
    try:
        temperature = float(temp_raw)
    except ValueError:
        temperature = 0.0
    return {
        "enabled": _cfg("LLM_ENABLED").lower() in {"1", "true", "yes"},
        "base_url": _cfg("LLM_BASE_URL", "https://qianfan.baidubce.com/v2").rstrip("/"),
        "api_key": _cfg("LLM_API_KEY"),
        "model": _cfg("LLM_MODEL", "deepseek-v4.1-flash-1214"),
        "timeout": timeout,
        "temperature": temperature,
    }


def is_llm_ready() -> bool:
    cfg = llm_settings()
    return bool(cfg["enabled"] and cfg["base_url"] and cfg["api_key"] and cfg["model"])


def load_customer_archive() -> List[dict]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT name, demand_unit_price, maintenance_unit_price "
                "FROM customers ORDER BY name"
            )
            rows = [row_to_dict(r) for r in cur.fetchall()]
    for item in rows:
        item["demand_unit_price"] = float(item.get("demand_unit_price") or 0)
        item["maintenance_unit_price"] = float(item.get("maintenance_unit_price") or 0)
        item["name"] = item.get("name") or ""
    return rows


def _image_part(image_bytes: bytes, mime: str) -> dict:
    return {
        "type": "image_url",
        "image_url": {
            "url": "data:%s;base64,%s" % (mime or "image/png", base64.b64encode(image_bytes).decode("ascii")),
        },
    }


def build_multimodal_messages(
    order_type: str,
    customers: List[dict],
    text: str = "",
    images: Optional[List[dict]] = None,
    filename: str = "",
    source_type: str = "text",
) -> list:
    images = images or []
    system_prompt = build_system_prompt(order_type)
    user_prompt = build_user_prompt(
        order_type=order_type,
        customers=customers,
        source_type=source_type,
        text=text,
        image_count=len(images),
        filename=filename,
    )
    content = [{"type": "text", "text": user_prompt}]
    for item in images:
        content.append(_image_part(item["bytes"], item.get("mime") or "image/png"))
    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": content},
    ]


def format_prompt_for_display(messages: list, images: Optional[List[dict]] = None) -> str:
    images = images or []
    parts = ["===== 传递给大模型的全部提示词 ====="]
    for msg in messages:
        role = msg.get("role") or ""
        parts.append("")
        parts.append("[%s]" % role)
        content = msg.get("content")
        if isinstance(content, str):
            parts.append(content)
            continue
        if isinstance(content, list):
            for block in content:
                if block.get("type") == "text":
                    parts.append(block.get("text") or "")
                elif block.get("type") == "image_url":
                    parts.append("[图片附件已随本次请求发送，下方仅列出检查信息，不展示图片编码]")
    if images:
        parts.append("")
        parts.append("本次附带图片：")
        for item in images:
            parts.append(
                "- 第%s张，类型 %s，大小 %s 字节"
                % (item.get("page") or "", item.get("mime") or "image/png", len(item.get("bytes") or b""))
            )
    return "\n".join(parts).strip()


def call_multimodal_llm(messages: list) -> str:
    cfg = llm_settings()
    if not is_llm_ready():
        raise HTTPException(501, "多模态大模型尚未配置完成，请继续手工填写。")

    payload = {
        "model": cfg["model"],
        "messages": messages,
        "temperature": cfg["temperature"],
        "stream": False,
        "thinking": {"type": "disabled"},
    }
    req = urllib.request.Request(
        cfg["base_url"] + "/chat/completions",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": "Bearer " + cfg["api_key"],
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=cfg["timeout"]) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="ignore")[:300]
        raise HTTPException(502, "大模型调用失败：%s" % (detail or exc.reason)) from exc
    except Exception as exc:
        raise HTTPException(502, "大模型调用失败：%s" % exc) from exc

    choices = body.get("choices") or []
    message = (choices[0].get("message") if choices else {}) or {}
    content = message.get("content") or ""
    if isinstance(content, list):
        texts = [item.get("text") or "" for item in content if isinstance(item, dict)]
        content = "\n".join(texts)
    content = str(content).strip()
    if not content:
        raise HTTPException(502, "大模型没有返回可用内容")
    return content


def analyze_entry_multimodal(
    order_type: str,
    text: str = "",
    file_bytes: Optional[bytes] = None,
    filename: str = "",
    content_type: str = "",
    file_kind: str = "",
    page_count: Optional[int] = None,
    size: Optional[int] = None,
    images: Optional[List[dict]] = None,
) -> dict:
    customers = load_customer_archive()
    images = list(images or [])
    if file_bytes and file_kind == "image" and not images:
        images = [{
            "page": 1,
            "mime": content_type or "image/png",
            "bytes": file_bytes,
        }]

    source_type = "text"
    if file_kind == "pdf":
        source_type = "pdf"
    elif file_bytes or images:
        source_type = "image"

    messages = build_multimodal_messages(
        order_type=order_type,
        customers=customers,
        text=text,
        images=images,
        filename=filename,
        source_type=source_type,
    )
    prompt_display = format_prompt_for_display(messages, images)
    raw_content = call_multimodal_llm(messages)
    parsed = parse_model_payload(raw_content, order_type)
    normalized = normalize_fields(order_type, parsed.get("fields") or {}, customers)

    message = "识别完成，已回填表单，请核对后提交"
    if normalized["warnings"]:
        message += "。" + "；".join(normalized["warnings"])

    return {
        "stage": "analyze",
        "order_type": order_type,
        "source_type": source_type,
        "filename": filename or "",
        "content_type": content_type or "",
        "size": size if size is not None else (len(file_bytes) if file_bytes else len((text or "").encode("utf-8"))),
        "page_count": page_count if page_count is not None else (len(images) if images else 0),
        "file_kind": file_kind or "",
        "fields": normalized["fields"],
        "filled_fields": normalized["filled_fields"],
        "missing_fields": normalized["missing_fields"],
        "warnings": normalized["warnings"],
        "customer_match": normalized["customer_match"],
        "llm_ready": True,
        "llm_shared_endpoint": True,
        "temperature": llm_settings()["temperature"],
        "model": llm_settings()["model"],
        "prompt_display": prompt_display,
        "model_raw": raw_content,
        "model_json": {
            "order_type": order_type,
            "fields": parsed.get("fields") or {},
        },
        "message": message,
    }
