# -*- coding: utf-8 -*-
"""
将「日常维护数据表」目录下的 Excel 运维记录导入 maintenance_orders。
可重复执行：相同（客户+反馈时间+业务平台+问题描述）会跳过，避免重复入库。
"""
import os
import re
from datetime import datetime, date

from openpyxl import load_workbook

from app.database import get_conn, init_db, PRESET_CUSTOMERS

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
FOLDER = os.path.join(BASE_DIR, "日常维护数据表")
UNIT_PRICE = 1500.0

# 文件名关键字 → 客户名称
FILE_CUSTOMER_MAP = [
    ("东明不锈钢", "浙江东明不锈钢制品股份有限公司"),
    ("兴港", "宁波兴港国际船舶代理有限公司"),
    ("华夏银行", "华夏银行杭州分行"),
    ("宁波远洋", "宁波远洋运输股份有限公司国际货运分公司"),
]


def resolve_customer(filename: str) -> str:
    for key, name in FILE_CUSTOMER_MAP:
        if key in filename:
            return name
    raise ValueError(f"无法从文件名识别客户: {filename}")


def to_date_str(v) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, date):
        return v.strftime("%Y-%m-%d")
    s = str(v).strip()
    # 常见：2025-01-07 00:00:00 / 2025/1/7
    m = re.match(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", s)
    if m:
        return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return s[:10]


def to_hours(v) -> float:
    if v is None or v == "":
        return 0.0
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().lower().replace("小时", "h").replace("Ｈ", "h")
    m = re.search(r"([\d.]+)", s)
    return float(m.group(1)) if m else 0.0


def norm_text(v) -> str:
    if v is None:
        return ""
    return str(v).strip()


def ensure_customer(cur, name: str):
    cur.execute("SELECT id FROM customers WHERE name = %s", (name,))
    if cur.fetchone():
        return
    cur.execute(
        "INSERT INTO customers "
        "(name, source, demand_unit_price, maintenance_unit_price, level) "
        "VALUES (%s, %s, %s, %s, %s)",
        (name, "Excel 运维记录导入", 0, 0, ""),
    )
    print(f"  + 新增客户: {name}")


def row_exists(cur, customer, maintain_date, process_name, issue_desc) -> bool:
    cur.execute(
        "SELECT id FROM maintenance_orders "
        "WHERE customer_name=%s AND maintain_date=%s AND process_name=%s AND issue_desc=%s "
        "LIMIT 1",
        (customer, maintain_date, process_name, issue_desc),
    )
    return cur.fetchone() is not None


def import_file(cur, path: str):
    filename = os.path.basename(path)
    customer = resolve_customer(filename)
    ensure_customer(cur, customer)

    wb = load_workbook(path, data_only=True)
    ws = wb[wb.sheetnames[0]]

    # 表头定位
    headers = [norm_text(ws.cell(1, c).value) for c in range(1, ws.max_column + 1)]
    # 允许表头略有差异
    def col(name_candidates):
        for i, h in enumerate(headers):
            for n in name_candidates:
                if n in h:
                    return i + 1
        return None

    c_cat = col(["问题类别"])
    c_desc = col(["问题现象", "问题描述"])
    c_plat = col(["业务平台"])
    c_fb = col(["问题反馈时间", "反馈时间"])
    c_handler = col(["问题处理人", "处理人"])
    c_sol = col(["解决方案"])
    c_status = col(["问题状态"])
    c_resolve = col(["解决时间"])
    c_cx = col(["问题复杂度", "复杂度"])
    c_raised = col(["是否客户主动提出", "客户主动"])
    c_hours = col(["工作时长"])

    required = [c_cat, c_desc, c_plat, c_fb, c_handler, c_status, c_hours]
    if any(x is None for x in required):
        raise ValueError(f"{filename} 表头不完整: {headers}")

    inserted = skipped = empty = 0
    for r in range(2, ws.max_row + 1):
        issue_desc = norm_text(ws.cell(r, c_desc).value)
        process_name = norm_text(ws.cell(r, c_plat).value)
        maintain_date = to_date_str(ws.cell(r, c_fb).value)
        if not issue_desc and not process_name and not maintain_date:
            empty += 1
            continue

        issue_category = norm_text(ws.cell(r, c_cat).value) or "其他"
        participants = norm_text(ws.cell(r, c_handler).value)
        resolve_result = norm_text(ws.cell(r, c_sol).value) if c_sol else ""
        issue_status = norm_text(ws.cell(r, c_status).value) or "解决中"
        resolve_date = to_date_str(ws.cell(r, c_resolve).value) if c_resolve else ""
        complexity = norm_text(ws.cell(r, c_cx).value) if c_cx else "中"
        customer_raised = norm_text(ws.cell(r, c_raised).value) if c_raised else "是"
        if customer_raised not in ("是", "否"):
            customer_raised = "是" if "是" in customer_raised else ("否" if "否" in customer_raised else "是")
        work_hours = to_hours(ws.cell(r, c_hours).value)
        person_days = round(work_hours / 8.0, 2) if work_hours else 0.0
        amount = round(person_days * UNIT_PRICE, 2)
        if row_exists(cur, customer, maintain_date, process_name, issue_desc):
            skipped += 1
            continue

        cur.execute(
            """
            INSERT INTO maintenance_orders (
                customer_name, process_name, participants,
                person_days, unit_price, amount, status, remark,
                maintain_type, issue_category, issue_desc, resolve_result,
                maintain_date, resolve_date, issue_status, complexity,
                customer_raised, work_hours
            ) VALUES (
                %s,%s,%s,
                %s,%s,%s,%s,%s,
                %s,%s,%s,%s,
                %s,%s,%s,%s,
                %s,%s
            )
            """,
            (
                customer, process_name, participants,
                person_days, UNIT_PRICE, amount, "已确认", f"导入自:{filename}",
                "故障处理", issue_category, issue_desc, resolve_result,
                maintain_date, resolve_date, issue_status, complexity or "中",
                customer_raised, work_hours,
            ),
        )
        inserted += 1

    print(f"[{filename}] 客户={customer} 新增={inserted} 跳过重复={skipped} 空行={empty}")
    return inserted, skipped


def main():
    init_db()
    files = sorted(
        f for f in os.listdir(FOLDER)
        if f.endswith(".xlsx") and not f.startswith("~$")
    )
    if not files:
        print("未找到 Excel 文件")
        return

    total_ins = total_skip = 0
    with get_conn() as conn:
        with conn.cursor() as cur:
            # 确保预设客户存在
            for name in PRESET_CUSTOMERS:
                ensure_customer(cur, name)
            for f in files:
                ins, skip = import_file(cur, os.path.join(FOLDER, f))
                total_ins += ins
                total_skip += skip
            cur.execute("SELECT COUNT(*) AS c FROM maintenance_orders")
            count = cur.fetchone()["c"]
        conn.commit()

    print("-" * 50)
    print(f"导入完成：新增 {total_ins} 条，跳过重复 {total_skip} 条")
    print(f"maintenance_orders 当前共 {count} 条")


if __name__ == "__main__":
    main()
