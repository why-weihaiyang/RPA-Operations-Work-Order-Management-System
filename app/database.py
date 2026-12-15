# -*- coding: utf-8 -*-
"""
MySQL 数据库初始化与连接管理

三类工单独立分表：
  original_orders     — 原始需求
  change_orders       — 变更需求
  maintenance_orders  — 日常维护（对齐《日常运维记录表》）

数据库连接：127.0.0.1  root/root  库名：rpa_management system（含空格，全程反引号）
"""
import datetime
from decimal import Decimal

import pymysql
from contextlib import contextmanager

DB_CONFIG = {
    "host": "127.0.0.1",
    "user": "root",
    "password": "root",
    "charset": "utf8mb4",
}
DB_NAME = "rpa_management system"  # 库名含空格，SQL 中必须用反引号包裹

# 工单类型 → 物理表名
ORDER_TYPES = ("original", "change", "maintenance")
TABLE_MAP = {
    "original": "original_orders",
    "change": "change_orders",
    "maintenance": "maintenance_orders",
}

# 预置客户（首次初始化时写入，表非空则不重复插入）
PRESET_CUSTOMERS = [
    "华夏银行杭州分行",
    "宁波港信息通信有限公司",
    "杭州国网经办项目",
    "宁波远洋运输股份有限公司国际货运分公司",
    "宁波兴港国际船舶代理有限公司",
]

# 各表可写字段（不含 id / created_at / updated_at）
TABLE_FIELDS = {
    "original": [
        "project_name", "customer_name", "process_name", "participants",
        "person_days", "unit_price", "amount", "status", "remark",
        "requirement_desc", "contract_no", "start_date", "accept_date", "accept_status",
    ],
    "change": [
        "project_name", "customer_name", "process_name", "participants",
        "person_days", "unit_price", "amount", "status", "remark",
        "change_desc", "change_reason", "confirm_date", "confirm_opinion",
        "customer_confirmer", "confirm_comment", "receive_comment", "implement_manager",
    ],
    "maintenance": [
        "customer_name", "process_name", "participants",
        "person_days", "unit_price", "amount", "status", "remark",
        "maintain_type", "issue_category", "issue_desc", "resolve_result",
        "maintain_date", "resolve_date", "issue_status", "complexity",
        "customer_raised", "work_hours",
    ],
}

COMMON_COLS = """
    id              INT          NOT NULL AUTO_INCREMENT,
    project_name    VARCHAR(255) NOT NULL DEFAULT '',
    customer_name   VARCHAR(255) NOT NULL DEFAULT '',
    process_name    VARCHAR(255) NOT NULL DEFAULT '',
    participants    VARCHAR(255) NOT NULL DEFAULT '',
    person_days     DECIMAL(8,2) NOT NULL DEFAULT 0,
    unit_price      DECIMAL(12,2) NOT NULL DEFAULT 1500,
    amount          DECIMAL(12,2) NOT NULL DEFAULT 0,
    status          VARCHAR(20)  NOT NULL DEFAULT '待确认',
    remark          VARCHAR(500) NOT NULL DEFAULT '',
"""

# 日常维护不再使用 project_name
MAINT_COMMON_COLS = """
    id              INT          NOT NULL AUTO_INCREMENT,
    customer_name   VARCHAR(255) NOT NULL DEFAULT '',
    process_name    VARCHAR(255) NOT NULL DEFAULT '',
    participants    VARCHAR(255) NOT NULL DEFAULT '',
    person_days     DECIMAL(8,2) NOT NULL DEFAULT 0,
    unit_price      DECIMAL(12,2) NOT NULL DEFAULT 1500,
    amount          DECIMAL(12,2) NOT NULL DEFAULT 0,
    status          VARCHAR(20)  NOT NULL DEFAULT '待确认',
    remark          VARCHAR(500) NOT NULL DEFAULT '',
"""

SYSTEM_COLS = """
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    INDEX idx_customer (customer_name),
    INDEX idx_project (project_name)
"""

MAINT_SYSTEM_COLS = """
    created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    INDEX idx_customer (customer_name),
    INDEX idx_process (process_name)
"""

CREATE_ORIGINAL_SQL = f"""
CREATE TABLE IF NOT EXISTS `{DB_NAME}`.`original_orders` (
    {COMMON_COLS}
    requirement_desc TEXT         NULL,
    contract_no     VARCHAR(100) NOT NULL DEFAULT '',
    start_date      VARCHAR(20)  NOT NULL DEFAULT '',
    accept_date     VARCHAR(20)  NOT NULL DEFAULT '',
    accept_status   VARCHAR(20)  NOT NULL DEFAULT '未验收',
    {SYSTEM_COLS},
    INDEX idx_start_date (start_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

CREATE_CHANGE_SQL = f"""
CREATE TABLE IF NOT EXISTS `{DB_NAME}`.`change_orders` (
    {COMMON_COLS}
    change_desc     TEXT         NULL,
    change_reason   TEXT         NULL,
    confirm_date    VARCHAR(20)  NOT NULL DEFAULT '',
    confirm_opinion VARCHAR(20)  NOT NULL DEFAULT '同意',
    customer_confirmer VARCHAR(100) NOT NULL DEFAULT '',
    confirm_comment TEXT         NULL,
    receive_comment TEXT         NULL,
    implement_manager VARCHAR(100) NOT NULL DEFAULT '',
    quote_file      VARCHAR(80)  NOT NULL DEFAULT '',
    quote_file_name VARCHAR(255) NOT NULL DEFAULT '',
    {SYSTEM_COLS},
    INDEX idx_confirm_date (confirm_date)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

CREATE_MAINTENANCE_SQL = f"""
CREATE TABLE IF NOT EXISTS `{DB_NAME}`.`maintenance_orders` (
    {MAINT_COMMON_COLS}
    maintain_type   VARCHAR(20)  NOT NULL DEFAULT '故障处理',
    issue_category  VARCHAR(20)  NOT NULL DEFAULT '技术问题',
    issue_desc      TEXT         NULL,
    resolve_result  TEXT         NULL,
    maintain_date   VARCHAR(20)  NOT NULL DEFAULT '',
    resolve_date    VARCHAR(20)  NOT NULL DEFAULT '',
    issue_status    VARCHAR(20)  NOT NULL DEFAULT '解决中',
    complexity      VARCHAR(10)  NOT NULL DEFAULT '中',
    customer_raised VARCHAR(10)  NOT NULL DEFAULT '是',
    work_hours      DECIMAL(8,2) NOT NULL DEFAULT 0,
    {MAINT_SYSTEM_COLS},
    INDEX idx_maintain_date (maintain_date),
    INDEX idx_issue_category (issue_category),
    INDEX idx_issue_status (issue_status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""

CREATE_CUSTOMER_TABLE_SQL = f"""
CREATE TABLE IF NOT EXISTS `{DB_NAME}`.`customers` (
    id                      INT            NOT NULL AUTO_INCREMENT,
    name                    VARCHAR(255)   NOT NULL,
    source                  VARCHAR(255)   NOT NULL DEFAULT '',
    demand_unit_price       DECIMAL(12, 2) NOT NULL DEFAULT 0,
    maintenance_unit_price  DECIMAL(12, 2) NOT NULL DEFAULT 0,
    level                   VARCHAR(50)    NOT NULL DEFAULT '',
    created_at              DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (id),
    UNIQUE KEY uk_customer_name (name)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
"""


def _column_exists(cur, table: str, column: str) -> bool:
    cur.execute(
        "SELECT COUNT(*) AS c FROM information_schema.COLUMNS "
        "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND COLUMN_NAME = %s",
        (DB_NAME, table, column),
    )
    return cur.fetchone()["c"] > 0


def _ensure_customer_columns(cur):
    """兼容旧库：补齐客户字段，移除不再使用的 remark"""
    alters = [
        ("source", "ADD COLUMN source VARCHAR(255) NOT NULL DEFAULT '' AFTER name"),
        ("demand_unit_price", "ADD COLUMN demand_unit_price DECIMAL(12,2) NOT NULL DEFAULT 0 AFTER source"),
        ("maintenance_unit_price", "ADD COLUMN maintenance_unit_price DECIMAL(12,2) NOT NULL DEFAULT 0 AFTER demand_unit_price"),
        ("level", "ADD COLUMN `level` VARCHAR(50) NOT NULL DEFAULT '' AFTER maintenance_unit_price"),
    ]
    for col, ddl in alters:
        if not _column_exists(cur, "customers", col):
            cur.execute(f"ALTER TABLE customers {ddl}")
            print(f"[migrate] customers 新增字段: {col}")
    if _column_exists(cur, "customers", "remark"):
        cur.execute("ALTER TABLE customers DROP COLUMN remark")
        print("[migrate] customers 移除字段: remark")


def table_of(order_type: str) -> str:
    if order_type not in TABLE_MAP:
        raise ValueError(f"未知工单类型: {order_type}")
    return TABLE_MAP[order_type]


def _table_exists(cur, name: str) -> bool:
    cur.execute(
        "SELECT COUNT(*) AS c FROM information_schema.TABLES "
        "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s",
        (DB_NAME, name),
    )
    return cur.fetchone()["c"] > 0


def _migrate_from_work_orders(cur):
    """若旧宽表 work_orders 仍有数据，迁移到三张分表（仅当分表为空时执行一次）"""
    if not _table_exists(cur, "work_orders"):
        return

    for order_type, table in TABLE_MAP.items():
        cur.execute(f"SELECT COUNT(*) AS c FROM `{table}`")
        if cur.fetchone()["c"] > 0:
            continue  # 分表已有数据，跳过，避免重复迁移
        fields = TABLE_FIELDS[order_type]
        cols = ", ".join(f"`{f}`" for f in fields)
        # 按类型从宽表拷贝；旧 id 不保留，重新自增（避免跨表 id 冲突语义混乱）
        cur.execute(
            f"INSERT INTO `{table}` ({cols}) "
            f"SELECT {cols} FROM work_orders WHERE order_type = %s",
            (order_type,),
        )
        print(f"[migrate] work_orders → {table}: {cur.rowcount} 条")


def _migrate_settle_status(cur):
    """原始/变更工单旧状态（待确认/已确认）统一映射为结算状态「未结算」"""
    for table in ("original_orders", "change_orders"):
        if not _table_exists(cur, table):
            continue
        cur.execute(
            f"UPDATE `{table}` SET status = '未结算' "
            "WHERE status IN ('待确认', '已确认', '')"
        )
        if cur.rowcount:
            print(f"[migrate] {table} 结算状态 → 未结算: {cur.rowcount} 条")


def _index_exists(cur, table: str, index_name: str) -> bool:
    cur.execute(
        "SELECT COUNT(*) AS c FROM information_schema.STATISTICS "
        "WHERE TABLE_SCHEMA = %s AND TABLE_NAME = %s AND INDEX_NAME = %s",
        (DB_NAME, table, index_name),
    )
    return cur.fetchone()["c"] > 0


def _ensure_change_columns(cur):
    """变更报价单模板字段：客户确认人、确认/接收意见、实施经理"""
    if not _table_exists(cur, "change_orders"):
        return
    alters = [
        ("customer_confirmer", "ADD COLUMN customer_confirmer VARCHAR(100) NOT NULL DEFAULT '' AFTER confirm_opinion"),
        ("confirm_comment", "ADD COLUMN confirm_comment TEXT NULL AFTER customer_confirmer"),
        ("receive_comment", "ADD COLUMN receive_comment TEXT NULL AFTER confirm_comment"),
        ("implement_manager", "ADD COLUMN implement_manager VARCHAR(100) NOT NULL DEFAULT '' AFTER receive_comment"),
        ("quote_file", "ADD COLUMN quote_file VARCHAR(80) NOT NULL DEFAULT '' AFTER implement_manager"),
        ("quote_file_name", "ADD COLUMN quote_file_name VARCHAR(255) NOT NULL DEFAULT '' AFTER quote_file"),
    ]
    for col, ddl in alters:
        if not _column_exists(cur, "change_orders", col):
            cur.execute(f"ALTER TABLE change_orders {ddl}")
            print(f"[migrate] change_orders 新增字段: {col}")


def _drop_maintenance_project_name(cur):
    """日常维护表移除 project_name（展示改用业务平台 process_name）"""
    if not _table_exists(cur, "maintenance_orders"):
        return
    if _index_exists(cur, "maintenance_orders", "idx_project"):
        cur.execute("ALTER TABLE maintenance_orders DROP INDEX idx_project")
        print("[migrate] maintenance_orders 移除索引: idx_project")
    if _column_exists(cur, "maintenance_orders", "project_name"):
        cur.execute("ALTER TABLE maintenance_orders DROP COLUMN project_name")
        print("[migrate] maintenance_orders 移除字段: project_name")
    if not _index_exists(cur, "maintenance_orders", "idx_process"):
        cur.execute("ALTER TABLE maintenance_orders ADD INDEX idx_process (process_name)")
        print("[migrate] maintenance_orders 新增索引: idx_process")


def init_db():
    """初始化数据库与三张分表、客户表；必要时从旧宽表迁移"""
    conn = pymysql.connect(**DB_CONFIG)
    try:
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS `{DB_NAME}` "
                "DEFAULT CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        conn.commit()
    finally:
        conn.close()

    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(CREATE_ORIGINAL_SQL)
            cur.execute(CREATE_CHANGE_SQL)
            cur.execute(CREATE_MAINTENANCE_SQL)
            cur.execute(CREATE_CUSTOMER_TABLE_SQL)
            _ensure_customer_columns(cur)
            _migrate_from_work_orders(cur)
            _migrate_settle_status(cur)
            _drop_maintenance_project_name(cur)
            _ensure_change_columns(cur)
            cur.execute("SELECT COUNT(*) AS c FROM customers")
            if cur.fetchone()["c"] == 0:
                for name in PRESET_CUSTOMERS:
                    cur.execute("INSERT IGNORE INTO customers (name) VALUES (%s)", (name,))
        conn.commit()


@contextmanager
def get_conn():
    """获取数据库连接（字典游标，用完自动关闭）"""
    conn = pymysql.connect(cursorclass=pymysql.cursors.DictCursor, database=DB_NAME, **DB_CONFIG)
    try:
        yield conn
    finally:
        conn.close()


def row_to_dict(row, order_type=None):
    """DictCursor 返回 dict；Decimal/datetime 转可序列化类型；可注入 order_type"""
    d = dict(row)
    for k, v in d.items():
        if isinstance(v, Decimal):
            d[k] = float(v)
        elif isinstance(v, datetime.datetime):
            d[k] = v.strftime("%Y-%m-%d %H:%M:%S")
        elif isinstance(v, datetime.date):
            d[k] = v.strftime("%Y-%m-%d")
    if order_type:
        d["order_type"] = order_type
    return d


def fetch_all_orders(cur, order_type=None):
    """读取一类或全部工单，统一附带 order_type 字段，按 id 倒序合并"""
    types = (order_type,) if order_type in TABLE_MAP else ORDER_TYPES
    items = []
    for t in types:
        table = TABLE_MAP[t]
        cur.execute(f"SELECT * FROM `{table}` ORDER BY id DESC")
        for r in cur.fetchall():
            items.append(row_to_dict(r, t))
    # 跨表按创建时间再排一次（无 created_at 时回退 id）
    items.sort(key=lambda o: (o.get("created_at") or "", o.get("id") or 0), reverse=True)
    return items
