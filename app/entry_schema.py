# -*- coding: utf-8 -*-
"""三类工单智能识别的目标字段清单，供后期多模态分析直接复用。"""

ENTRY_FIELD_SCHEMAS = {
    "original": [
        {"name": "project_name", "label": "项目名称", "required": True},
        {"name": "customer_name", "label": "客户名称", "required": True},
        {"name": "process_name", "label": "流程名称", "required": False},
        {"name": "participants", "label": "参与人员", "required": False},
        {"name": "contract_no", "label": "合同编号", "required": False},
        {"name": "start_date", "label": "立项日期", "required": True},
        {"name": "requirement_desc", "label": "需求描述", "required": False},
        {"name": "person_days", "label": "开发人天", "required": True},
        {"name": "unit_price", "label": "人天单价", "required": False},
        {"name": "accept_status", "label": "验收状态", "required": False},
        {"name": "accept_date", "label": "验收日期", "required": False},
        {"name": "status", "label": "结算状态", "required": False},
        {"name": "amount", "label": "金额", "required": False},
        {"name": "remark", "label": "备注", "required": False},
    ],
    "change": [
        {"name": "project_name", "label": "项目名称", "required": True},
        {"name": "customer_name", "label": "客户名称", "required": True},
        {"name": "confirm_date", "label": "确认时间", "required": True},
        {"name": "customer_confirmer", "label": "客户单位项目确认人", "required": False},
        {"name": "participants", "label": "其他参加确认人员", "required": False},
        {"name": "process_name", "label": "流程名称", "required": False},
        {"name": "change_desc", "label": "变更模块功能描述", "required": False},
        {"name": "confirm_opinion", "label": "确认意见", "required": False},
        {"name": "implement_manager", "label": "实施经理", "required": False},
        {"name": "change_reason", "label": "变更原因及影响分析", "required": False},
        {"name": "person_days", "label": "变更人天", "required": True},
        {"name": "unit_price", "label": "人天单价", "required": False},
        {"name": "status", "label": "结算状态", "required": False},
        {"name": "confirm_comment", "label": "变更确认意见", "required": False},
        {"name": "receive_comment", "label": "变更接收意见", "required": False},
        {"name": "remark", "label": "备注", "required": False},
    ],
    "maintenance": [
        {"name": "customer_name", "label": "客户名称", "required": True},
        {"name": "process_name", "label": "业务平台", "required": True},
        {"name": "issue_category", "label": "问题类别", "required": False},
        {"name": "maintain_date", "label": "问题反馈时间", "required": True},
        {"name": "issue_desc", "label": "问题现象描述及频次", "required": True},
        {"name": "participants", "label": "问题处理人", "required": True},
        {"name": "issue_status", "label": "问题状态", "required": False},
        {"name": "resolve_result", "label": "解决方案", "required": False},
        {"name": "resolve_date", "label": "解决时间", "required": False},
        {"name": "complexity", "label": "问题复杂度", "required": False},
        {"name": "customer_raised", "label": "是否客户主动提出", "required": False},
        {"name": "work_hours", "label": "工作时长", "required": True},
        {"name": "unit_price", "label": "人天单价", "required": False},
        {"name": "status", "label": "工单结算状态", "required": False},
        {"name": "remark", "label": "备注", "required": False},
    ],
}

ENTRY_ENUMS = {
    "original": {
        "accept_status": ["待开发", "未上线", "已上线", "未验收", "已验收"],
        "status": ["未结算", "已结算"],
    },
    "change": {
        "confirm_opinion": ["同意", "不同意", "待定"],
        "status": ["未结算", "已结算"],
    },
    "maintenance": {
        "issue_category": ["技术问题", "业务问题", "其他"],
        "issue_status": ["解决中", "已解决", "无法解决"],
        "complexity": ["高", "中", "低"],
        "customer_raised": ["是", "否"],
        "status": ["待确认", "已确认", "已结算"],
    },
}


def field_names(order_type: str):
    return [item["name"] for item in ENTRY_FIELD_SCHEMAS.get(order_type, [])]
