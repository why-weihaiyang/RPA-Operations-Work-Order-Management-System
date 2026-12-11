/** 工单类型与业务日期字段常量 */
export const TYPE_NAMES = { original: '新增需求', change: '变更需求', maintenance: '日常维护' };
export const DATE_FIELDS = { original: 'start_date', change: 'confirm_date', maintenance: 'maintain_date' };
/** 原始需求验收状态（录入/筛选统一来源） */
export const ACCEPT_STATUSES = ['待开发', '未上线', '已上线', '未验收', '已验收'];
