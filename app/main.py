# -*- coding: utf-8 -*-
"""
RPA 运维工单管理系统 - FastAPI 后端
三类工单分表存储：original_orders / change_orders / maintenance_orders
"""
import os
import re
import uuid
from typing import Optional
from urllib.parse import quote

from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

try:
    from .database import (
        get_conn, init_db, row_to_dict, fetch_all_orders,
        ORDER_TYPES, TABLE_MAP, TABLE_FIELDS, table_of,
    )
    from .change_quote import parse_change_quote, ChangeQuoteError
    from .entry_ingest import (
        EntryIngestError, clean_entry_text, inspect_entry_file,
    )
    from .entry_pdf import render_pdf_pages
    from .llm_multimodal import analyze_entry_multimodal
except ImportError:
    from database import (
        get_conn, init_db, row_to_dict, fetch_all_orders,
        ORDER_TYPES, TABLE_MAP, TABLE_FIELDS, table_of,
    )
    from change_quote import parse_change_quote, ChangeQuoteError
    from entry_ingest import (
        EntryIngestError, clean_entry_text, inspect_entry_file,
    )
    from entry_pdf import render_pdf_pages
    from llm_multimodal import analyze_entry_multimodal

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(BASE_DIR, "static")
QUOTE_DIR = os.path.join(BASE_DIR, "uploads", "change_quotes")
CHANGE_QUOTE_TEMPLATE = os.path.join(
    BASE_DIR, "变更单模板表", "兴港变更报价单-商务发票打印流程20260817.docx"
)
_QUOTE_STORED_RE = re.compile(r"^\d+_[0-9a-f]{32}\.docx$")

app = FastAPI(title="RPA 运维工单管理系统", version="1.1.0")
init_db()

TYPE_NAMES = {"original": "原始需求", "change": "变更需求", "maintenance": "日常维护"}


# ==================== 数据模型 ====================

class OrderIn(BaseModel):
    """工单提交模型：前端按类型传子集，后端按类型写入对应分表"""
    order_type: str

    project_name: str = ""
    customer_name: str = ""
    process_name: str = ""
    participants: str = ""
    person_days: float = 0
    unit_price: float = 1500
    status: str = ""
    remark: str = ""

    requirement_desc: str = ""
    contract_no: str = ""
    start_date: str = ""
    accept_date: str = ""
    accept_status: str = "未验收"

    change_desc: str = ""
    change_reason: str = ""
    confirm_date: str = ""
    confirm_opinion: str = "同意"
    customer_confirmer: str = ""
    confirm_comment: str = ""
    receive_comment: str = ""
    implement_manager: str = ""

    maintain_type: str = "故障处理"
    issue_category: str = "技术问题"
    issue_desc: str = ""
    resolve_result: str = ""
    maintain_date: str = ""
    resolve_date: str = ""
    issue_status: str = "解决中"
    complexity: str = "中"
    customer_raised: str = "是"
    work_hours: float = 0
    # 仅新增需求允许手改金额；未传时仍按人天 × 单价计算
    amount: Optional[float] = None


def calc_amount(person_days: float, unit_price: float) -> float:
    return round((person_days or 0) * (unit_price or 0), 2)


def normalize_order_data(order: OrderIn) -> dict:
    data = order.model_dump()
    if order.order_type == "maintenance" and (order.work_hours or 0) > 0:
        data["person_days"] = round((order.work_hours or 0) / 8.0, 2)
    # 日常维护已移除 project_name，避免写入分表
    if order.order_type == "maintenance":
        data.pop("project_name", None)

    # 原始/变更：结算状态仅「未结算 / 已结算」
    if order.order_type in ("original", "change"):
        s = (data.get("status") or "").strip()
        data["status"] = "已结算" if s == "已结算" else "未结算"
    else:
        if not (data.get("status") or "").strip():
            data["status"] = "待确认"

    # 原始需求验收状态：待开发 / 未上线 / 已上线 / 未验收 / 已验收
    if order.order_type == "original":
        accept = (data.get("accept_status") or "").strip()
        if accept not in ("待开发", "未上线", "已上线", "未验收", "已验收"):
            data["accept_status"] = "未验收"

    calculated = calc_amount(data.get("person_days") or 0, order.unit_price)
    if order.order_type == "original" and order.amount is not None:
        data["amount"] = round(float(order.amount), 2)
    else:
        data["amount"] = calculated
    return data


def order_title(order: dict) -> str:
    """列表/汇总展示标题：维护用工单业务平台，其它用项目名称"""
    if order.get("order_type") == "maintenance":
        return (order.get("process_name") or "").strip() or "日常运维"
    return (order.get("project_name") or "").strip()


def biz_date_of(order: dict) -> str:
    t = order.get("order_type")
    if t == "original":
        return order.get("start_date") or ""
    if t == "change":
        return order.get("confirm_date") or ""
    if t == "maintenance":
        return order.get("maintain_date") or ""
    return ""


def find_order(cur, order_id: int, order_type: Optional[str] = None):
    """按类型查单条；未指定类型则在三张表中依次查找"""
    types = (order_type,) if order_type in TABLE_MAP else ORDER_TYPES
    for t in types:
        cur.execute(f"SELECT * FROM `{table_of(t)}` WHERE id = %s", (order_id,))
        row = cur.fetchone()
        if row:
            return row_to_dict(row, t)
    return None


# ==================== 录入辅助：取入与传入 ====================

class EntryTextIn(BaseModel):
    """文本识别请求：清洗后交给共用的多模态大模型入口。"""
    order_type: str
    text: str = ""


def _ensure_order_type(order_type: str) -> str:
    value = (order_type or "").strip()
    if value not in ORDER_TYPES:
        raise HTTPException(400, "工单类型不合法")
    return value


@app.post("/api/entry/parse-text")
def parse_entry_text(payload: EntryTextIn):
    """接收粘贴文本。文本与文件共用同一个多模态分析入口。"""
    order_type = _ensure_order_type(payload.order_type)
    try:
        text = clean_entry_text(payload.text)
    except EntryIngestError as exc:
        raise HTTPException(400, str(exc)) from exc
    data = analyze_entry_multimodal(order_type, text=text)
    return {"ok": True, "data": data}


@app.post("/api/entry/parse-file")
async def parse_entry_file(order_type: str = Form(...), file: UploadFile = File(...)):
    """接收图片或 PDF。PDF 先转成页面图片，再与文本共用同一个多模态分析入口。"""
    order_type = _ensure_order_type(order_type)
    blob = await file.read()
    try:
        meta = inspect_entry_file(file.filename or "", file.content_type or "", blob)
        images = None
        page_count = meta["page_count"]
        if meta["file_kind"] == "pdf":
            images = render_pdf_pages(blob)
            page_count = len(images)
    except EntryIngestError as exc:
        raise HTTPException(400, str(exc)) from exc
    data = analyze_entry_multimodal(
        order_type,
        file_bytes=blob,
        filename=meta["filename"],
        content_type=meta["content_type"],
        file_kind=meta["file_kind"],
        page_count=page_count,
        size=meta["size"],
        images=images,
    )
    return {"ok": True, "data": data}


# ==================== 工单 CRUD ====================

@app.post("/api/orders")
def create_order(order: OrderIn):
    if order.order_type not in ORDER_TYPES:
        raise HTTPException(400, "工单类型不合法")
    if not order.customer_name.strip():
        raise HTTPException(400, "客户名称不能为空")
    if order.order_type != "maintenance" and not order.project_name.strip():
        raise HTTPException(400, "项目名称不能为空")

    data = normalize_order_data(order)
    return {"ok": True, "data": _insert_order_row(order, data)}


def _insert_order_row(order: OrderIn, data: dict) -> dict:
    fields = TABLE_FIELDS[order.order_type]
    table = table_of(order.order_type)
    placeholders = ",".join(["%s"] * len(fields))
    sql = f"INSERT INTO `{table}` ({','.join(fields)}) VALUES ({placeholders})"
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, [data.get(f, "") for f in fields])
            conn.commit()
            new_id = cur.lastrowid
            cur.execute(f"SELECT * FROM `{table}` WHERE id = %s", (new_id,))
            row = cur.fetchone()
    return row_to_dict(row, order.order_type)


@app.post("/api/orders/parse-change")
async def parse_change_file(file: UploadFile = File(...)):
    """只解析变更报价单，不入库。编辑已有工单时用来回填表单。"""
    name = (file.filename or "").lower()
    if not name.endswith(".docx"):
        raise HTTPException(400, "请上传 .docx 变更报价单")
    try:
        parsed = parse_change_quote(await file.read())
    except ChangeQuoteError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"ok": True, "data": parsed}


@app.post("/api/orders/import-change")
async def import_change_file(file: UploadFile = File(...)):
    """兼容旧入口：只解析并回填，不写入工单。"""
    return await parse_change_file(file)


def filter_orders(orders, order_type=None, year=None, keyword=None,
                  status=None, customer=None, date_from=None, date_to=None,
                  issue_category=None, issue_status=None, accept_status=None):
    items = orders
    if order_type and order_type in ORDER_TYPES:
        items = [o for o in items if o["order_type"] == order_type]
    if year and year != "all":
        items = [o for o in items if biz_date_of(o).startswith(year)]
    if status:
        items = [o for o in items if o["status"] == status]
    if customer:
        c = customer.strip().lower()
        items = [o for o in items if c in (o["customer_name"] or "").lower()]
    if date_from:
        items = [o for o in items if biz_date_of(o) >= date_from]
    if date_to:
        items = [o for o in items if biz_date_of(o) and biz_date_of(o) <= date_to]
    if issue_category:
        items = [o for o in items if o.get("issue_category") == issue_category]
    if issue_status:
        items = [o for o in items if o.get("issue_status") == issue_status]
    if accept_status:
        items = [o for o in items if o.get("accept_status") == accept_status]
    if keyword:
        kw = keyword.strip().lower()
        fields = ["project_name", "customer_name", "process_name", "participants",
                  "customer_confirmer", "implement_manager",
                  "requirement_desc", "change_desc", "change_reason", "confirm_comment",
                  "receive_comment", "issue_desc", "resolve_result", "contract_no", "remark"]
        items = [o for o in items if any(kw in str(o.get(f) or "").lower() for f in fields)]
    return items


@app.get("/api/orders")
def list_orders(
    order_type: Optional[str] = Query(None),
    year: Optional[str] = Query(None),
    keyword: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    customer: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    issue_category: Optional[str] = Query(None),
    issue_status: Optional[str] = Query(None),
    accept_status: Optional[str] = Query(None),
):
    with get_conn() as conn:
        with conn.cursor() as cur:
            items = fetch_all_orders(cur, order_type if order_type in ORDER_TYPES else None)
    items = filter_orders(items, None, year, keyword, status, customer,
                          date_from, date_to, issue_category, issue_status, accept_status)
    return {"ok": True, "data": items, "total": len(items)}


@app.get("/api/orders/{order_id}")
def get_order(order_id: int, order_type: Optional[str] = Query(None)):
    with get_conn() as conn:
        with conn.cursor() as cur:
            row = find_order(cur, order_id, order_type)
    if not row:
        raise HTTPException(404, "工单不存在")
    return {"ok": True, "data": row}


@app.put("/api/orders/{order_id}")
def update_order(order_id: int, order: OrderIn):
    if order.order_type not in ORDER_TYPES:
        raise HTTPException(400, "工单类型不合法")
    data = normalize_order_data(order)
    fields = TABLE_FIELDS[order.order_type]
    table = table_of(order.order_type)

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT id FROM `{table}` WHERE id = %s", (order_id,))
            if not cur.fetchone():
                raise HTTPException(404, "工单不存在")
            sets = ",".join([f"`{f}` = %s" for f in fields])
            sql = f"UPDATE `{table}` SET {sets}, updated_at = NOW() WHERE id = %s"
            cur.execute(sql, [data.get(f, "") for f in fields] + [order_id])
            conn.commit()
            cur.execute(f"SELECT * FROM `{table}` WHERE id = %s", (order_id,))
            row = cur.fetchone()
    return {"ok": True, "data": row_to_dict(row, order.order_type)}


@app.delete("/api/orders/{order_id}")
def delete_order(order_id: int, order_type: str = Query(..., description="工单类型 original/change/maintenance")):
    if order_type not in ORDER_TYPES:
        raise HTTPException(400, "工单类型不合法")
    table = table_of(order_type)
    stored = ""
    with get_conn() as conn:
        with conn.cursor() as cur:
            if order_type == "change":
                cur.execute(f"SELECT quote_file FROM `{table}` WHERE id = %s", (order_id,))
                found = cur.fetchone()
                stored = (found or {}).get("quote_file") or ""
            cur.execute(f"DELETE FROM `{table}` WHERE id = %s", (order_id,))
            conn.commit()
            if cur.rowcount == 0:
                raise HTTPException(404, "工单不存在")
    if order_type == "change" and stored and _QUOTE_STORED_RE.match(stored):
        old_path = os.path.join(QUOTE_DIR, stored)
        if os.path.isfile(old_path):
            os.remove(old_path)
    return {"ok": True}


def _safe_quote_name(name: str) -> str:
    base = os.path.basename(name or "").replace('"', "").replace("\r", "").replace("\n", "")
    base = base.strip() or "变更报价单.docx"
    if not base.lower().endswith(".docx"):
        base += ".docx"
    return base[:180]


def _quote_disk_path(stored: str) -> str:
    if not stored or not _QUOTE_STORED_RE.match(stored):
        raise HTTPException(404, "没有可下载的报价单")
    path = os.path.join(QUOTE_DIR, stored)
    if not os.path.isfile(path):
        raise HTTPException(404, "报价单文件不存在")
    return path


@app.post("/api/orders/{order_id}/quote-file")
async def save_quote_file(order_id: int, file: UploadFile = File(...),
                          order_type: str = Query("change")):
    """提交录入后保存报价单原件，供之后下载。"""
    if order_type != "change":
        raise HTTPException(400, "仅变更工单可留底报价单")
    if not (file.filename or "").lower().endswith(".docx"):
        raise HTTPException(400, "请上传 .docx 变更报价单")
    blob = await file.read()
    if not blob:
        raise HTTPException(400, "报价单文件是空的")
    table = table_of("change")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(f"SELECT quote_file FROM `{table}` WHERE id = %s", (order_id,))
            row = cur.fetchone()
            if not row:
                raise HTTPException(404, "工单不存在")
            old = row.get("quote_file") or ""
            stored = f"{order_id}_{uuid.uuid4().hex}.docx"
            os.makedirs(QUOTE_DIR, exist_ok=True)
            with open(os.path.join(QUOTE_DIR, stored), "wb") as fh:
                fh.write(blob)
            cur.execute(
                f"UPDATE `{table}` SET quote_file = %s, quote_file_name = %s WHERE id = %s",
                (stored, _safe_quote_name(file.filename), order_id),
            )
            conn.commit()
    if old and old != stored and _QUOTE_STORED_RE.match(old):
        old_path = os.path.join(QUOTE_DIR, old)
        if os.path.isfile(old_path):
            os.remove(old_path)
    return {"ok": True, "data": {"quote_file": stored, "quote_file_name": _safe_quote_name(file.filename)}}


@app.get("/api/orders/{order_id}/quote-file")
def download_quote_file(order_id: int, order_type: str = Query("change")):
    if order_type != "change":
        raise HTTPException(404, "没有可下载的报价单")
    table = table_of("change")
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                f"SELECT quote_file, quote_file_name FROM `{table}` WHERE id = %s",
                (order_id,),
            )
            row = cur.fetchone()
    if not row:
        raise HTTPException(404, "工单不存在")
    path = _quote_disk_path(row.get("quote_file") or "")
    return FileResponse(
        path,
        filename=_safe_quote_name(row.get("quote_file_name") or ""),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@app.get("/api/templates/change-quote")
def download_change_template():
    """下载变更报价单模板（开发需求变更客户确认表）。"""
    if not os.path.isfile(CHANGE_QUOTE_TEMPLATE):
        raise HTTPException(404, "变更报价单模板不存在")
    return FileResponse(
        CHANGE_QUOTE_TEMPLATE,
        filename="变更报价单模板.docx",
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Cache-Control": "no-store"},
    )


# ==================== 统计汇总 ====================

def _aggregate(orders: list, key_fn):
    result = {}
    for o in orders:
        key = key_fn(o) or "（未填写）"
        if key not in result:
            result[key] = {"count": 0, "person_days": 0.0, "amount": 0.0}
        result[key]["count"] += 1
        result[key]["person_days"] += o.get("person_days") or 0
        result[key]["amount"] += o.get("amount") or 0
    for v in result.values():
        v["person_days"] = round(v["person_days"], 2)
        v["amount"] = round(v["amount"], 2)
    return result


@app.get("/api/stats")
def get_stats(year: Optional[str] = Query(None), order_type: Optional[str] = Query(None)):
    with get_conn() as conn:
        with conn.cursor() as cur:
            orders = fetch_all_orders(cur, order_type if order_type in ORDER_TYPES else None)
    if year and year != "all":
        orders = [o for o in orders if biz_date_of(o).startswith(year)]

    by_type = _aggregate(orders, lambda o: o["order_type"])
    by_customer = _aggregate(orders, lambda o: o["customer_name"])
    by_month = _aggregate(orders, lambda o: biz_date_of(o)[:7])

    # 按项目汇总仅统计原始需求 + 变更需求（不含日常维护）
    project_orders = [o for o in orders if o.get("order_type") in ("original", "change")]
    by_project = _aggregate(project_orders, order_title)
    project_customer = {}
    for o in project_orders:
        title = order_title(o)
        if title not in project_customer:
            project_customer[title] = o["customer_name"]
    for k, v in by_project.items():
        v["customer_name"] = project_customer.get(k, "")

    total = {
        "count": len(orders),
        "person_days": round(sum(o.get("person_days") or 0 for o in orders), 2),
        "amount": round(sum(o.get("amount") or 0 for o in orders), 2),
    }
    years = sorted({biz_date_of(o)[:4] for o in orders if biz_date_of(o)}, reverse=True)

    return {
        "ok": True,
        "data": {
            "total": total,
            "by_type": by_type,
            "by_customer": dict(sorted(by_customer.items())),
            "by_project": dict(sorted(by_project.items())),
            "by_month": dict(sorted(by_month.items())),
            "years": years,
        },
    }


# ==================== Excel 导出 ====================

@app.get("/api/export/excel")
def export_excel(
    year: Optional[str] = Query(None),
    order_type: Optional[str] = Query(None),
    keyword: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    customer: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    issue_category: Optional[str] = Query(None),
    issue_status: Optional[str] = Query(None),
    accept_status: Optional[str] = Query(None),
):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from io import BytesIO

    with get_conn() as conn:
        with conn.cursor() as cur:
            orders = fetch_all_orders(cur)
    # 升序方便导出阅读
    orders = sorted(orders, key=lambda o: (o.get("order_type") or "", o.get("id") or 0))
    filtered = filter_orders(orders, order_type, year, keyword, status, customer,
                             date_from, date_to, issue_category, issue_status, accept_status)
    has_filter = bool(order_type or keyword or status or customer or date_from or date_to
                      or issue_category or issue_status or accept_status)
    orders = filtered if has_filter else (
        [o for o in orders if biz_date_of(o).startswith(year)] if year and year != "all" else orders
    )

    wb = Workbook()
    header_font = Font(bold=True, color="FFFFFF")
    header_fill = PatternFill("solid", fgColor="2563EB")
    center = Alignment(horizontal="center", vertical="center", wrap_text=True)

    ws = wb.active
    ws.title = "工单明细"
    headers = ["序号", "工单类型", "项目名称", "客户名称", "业务平台/流程", "参与/处理人",
               "业务日期", "人天", "人天单价(元)", "金额(元)", "结算状态",
               "需求描述", "合同编号", "验收状态",
               "变更功能描述", "变更原因及影响分析", "确认意见",
               "客户确认人", "变更确认意见", "变更接收意见", "实施经理",
               "问题类别", "问题现象描述及频次", "解决方案", "问题状态",
               "解决时间", "问题复杂度", "是否客户主动提出", "工作时长(小时)", "备注"]
    ws.append(headers)
    for c in ws[1]:
        c.font = header_font
        c.fill = header_fill
        c.alignment = center

    for i, o in enumerate(orders, 1):
        is_m = o["order_type"] == "maintenance"
        is_o = o["order_type"] == "original"
        is_c = o["order_type"] == "change"
        ws.append([
            i, TYPE_NAMES.get(o["order_type"], o["order_type"]),
            order_title(o) if not is_m else "", o.get("customer_name", ""),
            o.get("process_name", ""), o.get("participants", ""),
            biz_date_of(o), o.get("person_days", 0), o.get("unit_price", 0),
            o.get("amount", 0), o.get("status", ""),
            o.get("requirement_desc", "") if is_o else "",
            o.get("contract_no", "") if is_o else "",
            o.get("accept_status", "") if is_o else "",
            o.get("change_desc", "") if is_c else "",
            o.get("change_reason", "") if is_c else "",
            o.get("confirm_opinion", "") if is_c else "",
            o.get("customer_confirmer", "") if is_c else "",
            o.get("confirm_comment", "") if is_c else "",
            o.get("receive_comment", "") if is_c else "",
            o.get("implement_manager", "") if is_c else "",
            o.get("issue_category", "") if is_m else "",
            o.get("issue_desc", "") if is_m else "",
            o.get("resolve_result", "") if is_m else "",
            o.get("issue_status", "") if is_m else "",
            o.get("resolve_date", "") if is_m else "",
            o.get("complexity", "") if is_m else "",
            o.get("customer_raised", "") if is_m else "",
            o.get("work_hours", "") if is_m else "",
            o.get("remark", ""),
        ])

    total_days = round(sum(o.get("person_days") or 0 for o in orders), 2)
    total_amount = round(sum(o.get("amount") or 0 for o in orders), 2)
    total_hours = round(sum((o.get("work_hours") or 0) for o in orders if o["order_type"] == "maintenance"), 1)
    ws.append(["合计", "", "", "", "", "", "", total_days, "", total_amount,
               "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", "", total_hours, ""])
    for c in ws[ws.max_row]:
        c.font = Font(bold=True)
    widths = [6, 10, 24, 22, 22, 14, 12, 8, 12, 12, 10, 24, 12, 10, 24, 28, 10,
              14, 22, 22, 12,
              10, 28, 28, 10, 12, 10, 12, 12, 14]
    for idx, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + idx) if idx <= 26 else "A" + chr(64 + idx - 26)].width = w
    ws.freeze_panes = "A2"

    maint = [o for o in orders if o["order_type"] == "maintenance"]
    ws_m = wb.create_sheet("日常运维记录")
    m_headers = ["问题类别", "问题现象描述及频次", "业务平台", "问题反馈时间", "问题处理人",
                 "解决方案", "问题状态", "解决时间", "问题复杂度", "是否客户主动提出", "工作时长",
                 "客户名称", "人天", "金额(元)"]
    ws_m.append(m_headers)
    for c in ws_m[1]:
        c.font = header_font
        c.fill = header_fill
        c.alignment = center
    for o in maint:
        hours = o.get("work_hours") or 0
        ws_m.append([
            o.get("issue_category", ""), o.get("issue_desc", ""), o.get("process_name", ""),
            o.get("maintain_date", ""), o.get("participants", ""), o.get("resolve_result", ""),
            o.get("issue_status", ""), o.get("resolve_date", ""), o.get("complexity", ""),
            o.get("customer_raised", ""), f"{hours}h" if hours else "",
            o.get("customer_name", ""),
            o.get("person_days", 0), o.get("amount", 0),
        ])
    for col, w in zip("ABCDEFGHIJKLMN", [10, 36, 22, 14, 12, 36, 10, 12, 10, 14, 10, 22, 8, 12]):
        ws_m.column_dimensions[col].width = w
    ws_m.freeze_panes = "A2"

    ws2 = wb.create_sheet("客户汇总")
    ws2.append(["客户名称", "工单数", "总人天", "总金额(元)"])
    for c in ws2[1]:
        c.font = header_font
        c.fill = header_fill
    by_customer = _aggregate(orders, lambda o: o["customer_name"])
    for name in sorted(by_customer):
        v = by_customer[name]
        ws2.append([name, v["count"], v["person_days"], v["amount"]])
    ws2.append(["合计", len(orders), total_days, total_amount])
    for c in ws2[ws2.max_row]:
        c.font = Font(bold=True)
    for col, w in zip("ABCD", [30, 10, 10, 14]):
        ws2.column_dimensions[col].width = w

    ws3 = wb.create_sheet("月份汇总")
    ws3.append(["月份", "工单数", "总人天", "总金额(元)"])
    for c in ws3[1]:
        c.font = header_font
        c.fill = header_fill
    by_month = _aggregate(orders, lambda o: biz_date_of(o)[:7])
    for m in sorted(by_month):
        v = by_month[m]
        ws3.append([m, v["count"], v["person_days"], v["amount"]])
    ws3.append(["合计", len(orders), total_days, total_amount])
    for c in ws3[ws3.max_row]:
        c.font = Font(bold=True)
    for col, w in zip("ABCD", [12, 10, 10, 14]):
        ws3.column_dimensions[col].width = w

    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    fname = "RPA运维工单_筛选结果.xlsx" if has_filter else (
        f"RPA运维工单_{year if year and year != 'all' else '全部'}年度.xlsx"
    )
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f"attachment; filename*=utf-8''{quote(fname)}"},
    )


# ==================== 客户管理 ====================

class CustomerIn(BaseModel):
    name: str
    source: str = ""
    demand_unit_price: float = 0
    maintenance_unit_price: float = 0
    level: str = ""


def _normalize_customer(customer: CustomerIn):
    name = customer.name.strip()
    if not name:
        raise HTTPException(400, "客户名称不能为空")
    try:
        demand_price = float(customer.demand_unit_price or 0)
        maint_price = float(customer.maintenance_unit_price or 0)
    except (TypeError, ValueError):
        raise HTTPException(400, "单价必须是数字")
    if demand_price < 0 or maint_price < 0:
        raise HTTPException(400, "单价不能为负数")
    return {
        "name": name,
        "source": (customer.source or "").strip(),
        "demand_unit_price": round(demand_price, 2),
        "maintenance_unit_price": round(maint_price, 2),
        "level": (customer.level or "").strip(),
    }


@app.get("/api/customers")
def list_customers():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT * FROM customers ORDER BY id")
            customers = [row_to_dict(r) for r in cur.fetchall()]
            orders = fetch_all_orders(cur)

    stats = {}
    for o in orders:
        name = o["customer_name"] or ""
        if name not in stats:
            stats[name] = {"count": 0, "person_days": 0.0, "amount": 0.0}
        stats[name]["count"] += 1
        stats[name]["person_days"] += float(o["person_days"] or 0)
        stats[name]["amount"] += float(o["amount"] or 0)

    for c in customers:
        s = stats.get(c["name"], {"count": 0, "person_days": 0.0, "amount": 0.0})
        c["order_count"] = s["count"]
        c["total_days"] = round(s["person_days"], 2)
        c["total_amount"] = round(s["amount"], 2)
        c["demand_unit_price"] = float(c.get("demand_unit_price") or 0)
        c["maintenance_unit_price"] = float(c.get("maintenance_unit_price") or 0)
        c["source"] = c.get("source") or ""
        c["level"] = c.get("level") or ""
    return {"ok": True, "data": customers}


@app.post("/api/customers")
def create_customer(customer: CustomerIn):
    data = _normalize_customer(customer)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM customers WHERE name = %s", (data["name"],))
            if cur.fetchone():
                raise HTTPException(400, "该客户已存在")
            cur.execute(
                "INSERT INTO customers "
                "(name, source, demand_unit_price, maintenance_unit_price, level) "
                "VALUES (%s, %s, %s, %s, %s)",
                (data["name"], data["source"], data["demand_unit_price"],
                 data["maintenance_unit_price"], data["level"]),
            )
            conn.commit()
            cur.execute("SELECT * FROM customers WHERE id = %s", (cur.lastrowid,))
            row = cur.fetchone()
    return {"ok": True, "data": row_to_dict(row)}


@app.put("/api/customers/{customer_id}")
def update_customer(customer_id: int, customer: CustomerIn):
    data = _normalize_customer(customer)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM customers WHERE id = %s", (customer_id,))
            if not cur.fetchone():
                raise HTTPException(404, "客户不存在")
            cur.execute("SELECT id FROM customers WHERE name = %s AND id != %s",
                        (data["name"], customer_id))
            if cur.fetchone():
                raise HTTPException(400, "该客户名称已被使用")
            cur.execute(
                "UPDATE customers SET name = %s, source = %s, "
                "demand_unit_price = %s, maintenance_unit_price = %s, level = %s "
                "WHERE id = %s",
                (data["name"], data["source"], data["demand_unit_price"],
                 data["maintenance_unit_price"], data["level"], customer_id),
            )
            conn.commit()
    return {"ok": True}


@app.delete("/api/customers/{customer_id}")
def delete_customer(customer_id: int):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM customers WHERE id = %s", (customer_id,))
            conn.commit()
            if cur.rowcount == 0:
                raise HTTPException(404, "客户不存在")
    return {"ok": True}


# ==================== 历史值自动补全 ====================

@app.get("/api/meta/options")
def get_options():
    with get_conn() as conn:
        with conn.cursor() as cur:
            orders = fetch_all_orders(cur)
            cur.execute("SELECT name FROM customers ORDER BY name")
            customer_names = {r["name"] for r in cur.fetchall()}
    projects, processes, persons = set(), set(), set()
    for r in orders:
        if r.get("project_name"):
            projects.add(r["project_name"])
        if r.get("process_name"):
            processes.add(r["process_name"])
        for p in (r.get("participants") or "").replace("，", ",").replace("、", ",").split(","):
            p = p.strip()
            if p:
                persons.add(p)
        if r.get("customer_name"):
            customer_names.add(r["customer_name"])
    return {
        "ok": True,
        "data": {
            "projects": sorted(projects),
            "customers": sorted(customer_names),
            "processes": sorted(processes),
            "persons": sorted(persons),
        },
    }


# ==================== 静态页面 ====================

@app.middleware("http")
async def disable_static_cache(request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path == "/" or path.startswith("/static/"):
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate, max-age=0"
        response.headers["Pragma"] = "no-cache"
    return response


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/")
def index():
    return FileResponse(
        os.path.join(STATIC_DIR, "index.html"),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
