/** 工单列表页：三类工单各自独立列结构展示 */
import { TYPE_NAMES, DATE_FIELDS, ACCEPT_STATUSES } from './constants.js?v=20261211e';
import { $, toast, escapeHtml, fmtMoney, fmtDays, api } from './utils.js?v=20261211e';
import { state, bridge } from './state.js?v=20261211e';
import { loadCustomers, fillCustomerSelect } from './customers.js?v=20261211e';
import { pickChangeQuote } from './entry.js?v=20261223d';

function bizDate(o) { return o[DATE_FIELDS[o.order_type]] || ''; }

function pageSize() {
  var v = $('pageSize').value;
  return v === 'all' ? Math.max(1, state.listState.data.length) : parseInt(v, 10);
}

function ellipsis(text, max) {
  var t = text == null || text === '' ? '-' : String(text);
  var w = max || 180;
  return '<span class="ellipsis" style="max-width:' + w + 'px" title="' + escapeHtml(t) + '">' + escapeHtml(t) + '</span>';
}

function statusTag(status) {
  var done = status === '已结算' || status === '已确认';
  return '<span class="tag ' + (done ? 'tag-status done' : 'tag-status') + '">' + escapeHtml(status || '-') + '</span>';
}

function acceptTag(status) {
  var cls = 'tag-status';
  if (status === '已验收') cls = 'tag-status done';
  else if (status === '已上线') cls = 'tag-cat-biz';
  else if (status === '待开发') cls = 'tag-cat-other';
  else if (status === '未上线') cls = 'tag-cx-mid';
  return '<span class="tag ' + cls + '">' + escapeHtml(status || '-') + '</span>';
}

function issueCatTag(cat) {
  var cls = cat === '技术问题' ? 'tag-cat-tech'
    : (cat === '业务问题' ? 'tag-cat-biz' : 'tag-cat-other');
  return '<span class="tag ' + cls + '">' + escapeHtml(cat || '-') + '</span>';
}

function issueStatusTag(s) {
  var cls = s === '已解决' ? 'tag-issue-done'
    : (s === '无法解决' ? 'tag-issue-fail' : 'tag-issue-doing');
  return '<span class="tag ' + cls + '">' + escapeHtml(s || '-') + '</span>';
}

function complexityTag(c) {
  var cls = c === '高' ? 'tag-cx-high' : (c === '低' ? 'tag-cx-low' : 'tag-cx-mid');
  return '<span class="tag ' + cls + '">' + escapeHtml(c || '-') + '</span>';
}

function actionButtons(o, title) {
  return '<div class="row-actions">' +
    '<button class="btn btn-outline btn-sm" onclick="App.editOrder(' + o.id + ', \'' + o.order_type + '\')">编辑</button>' +
    '<button class="btn btn-danger btn-sm" onclick="App.deleteOrder(' + o.id + ', \'' + escapeHtml(title).replace(/'/g, "\\'") + '\', \'' + o.order_type + '\')">删除</button>' +
  '</div>';
}

var LIST_VIEWS = {
  original: {
    sub: '展示立项、验收、结算等原始需求专属字段',
    dateLabel: '立项日期',
    searchPh: '搜索：项目 / 客户 / 流程 / 人员 / 描述 / 合同号',
    headers: [
      '序号', '项目名称', '客户名称', '流程名称', '立项日期', '合同编号',
      { text: '开发人天', cls: 'num' }, { text: '金额(元)', cls: 'num' },
      '验收状态', '结算状态', '操作'
    ],
    footLead: 6,
    row: function (o, seq) {
      var title = o.project_name || '';
      return '<tr>' +
        '<td>' + seq + '</td>' +
        '<td><span class="cell-main">' + ellipsis(title, 200) + '</span></td>' +
        '<td>' + ellipsis(o.customer_name, 160) + '</td>' +
        '<td>' + ellipsis(o.process_name, 160) + '</td>' +
        '<td>' + escapeHtml(o.start_date || '-') + '</td>' +
        '<td>' + ellipsis(o.contract_no || '-', 120) + '</td>' +
        '<td class="num">' + fmtDays(o.person_days) + '</td>' +
        '<td class="num amount">' + fmtMoney(o.amount) + '</td>' +
        '<td>' + acceptTag(o.accept_status) + '</td>' +
        '<td>' + statusTag(o.status) + '</td>' +
        '<td>' + actionButtons(o, title) + '</td>' +
      '</tr>';
    }
  },
  change: {
    sub: '展示确认意见、变更说明与结算状态等变更专属字段',
    dateLabel: '确认时间',
    searchPh: '搜索：项目 / 客户 / 流程 / 确认人 / 变更描述 / 变更原因',
    headers: [
      '序号', '项目名称', '客户名称', '流程名称', '确认时间', '确认意见',
      '变更说明', { text: '变更人天', cls: 'num' }, { text: '金额(元)', cls: 'num' },
      '结算状态', '操作'
    ],
    footLead: 7,
    row: function (o, seq) {
      var title = o.project_name || '';
      var desc = o.change_desc || o.change_reason || '-';
      return '<tr>' +
        '<td>' + seq + '</td>' +
        '<td><span class="cell-main">' + ellipsis(title, 180) + '</span></td>' +
        '<td>' + ellipsis(o.customer_name, 150) + '</td>' +
        '<td>' + ellipsis(o.process_name, 140) + '</td>' +
        '<td>' + escapeHtml(o.confirm_date || '-') + '</td>' +
        '<td>' + escapeHtml(o.confirm_opinion || '-') + '</td>' +
        '<td>' + ellipsis(desc, 200) + '</td>' +
        '<td class="num">' + fmtDays(o.person_days) + '</td>' +
        '<td class="num amount">' + fmtMoney(o.amount) + '</td>' +
        '<td>' + statusTag(o.status) + '</td>' +
        '<td>' + actionButtons(o, title) + '</td>' +
      '</tr>';
    }
  },
  maintenance: {
    sub: '展示业务平台、问题类别、处理与结算等运维专属字段',
    dateLabel: '问题反馈时间',
    searchPh: '搜索：客户 / 业务平台 / 处理人 / 问题描述 / 解决方案',
    headers: [
      '序号', '业务平台', '客户名称', '问题类别', '反馈时间', '处理人',
      '问题状态', '复杂度', { text: '时长/人天', cls: 'num' }, { text: '金额(元)', cls: 'num' },
      '结算状态', '操作'
    ],
    footLead: 8,
    row: function (o, seq) {
      var title = o.process_name || '日常运维';
      var daysCell = fmtDays(o.work_hours || 0) + 'h / ' + fmtDays(o.person_days);
      return '<tr>' +
        '<td>' + seq + '</td>' +
        '<td><span class="cell-main">' + ellipsis(title, 180) + '</span></td>' +
        '<td>' + ellipsis(o.customer_name, 150) + '</td>' +
        '<td>' + issueCatTag(o.issue_category) + '</td>' +
        '<td>' + escapeHtml(o.maintain_date || '-') + '</td>' +
        '<td>' + ellipsis(o.participants, 120) + '</td>' +
        '<td>' + issueStatusTag(o.issue_status) + '</td>' +
        '<td>' + complexityTag(o.complexity) + '</td>' +
        '<td class="num">' + daysCell + '</td>' +
        '<td class="num amount">' + fmtMoney(o.amount) + '</td>' +
        '<td>' + statusTag(o.status) + '</td>' +
        '<td>' + actionButtons(o, title) + '</td>' +
      '</tr>';
    }
  }
};

function currentView() {
  return LIST_VIEWS[state.listPageType] || LIST_VIEWS.original;
}

function renderHeaders() {
  var view = currentView();
  $('recordThead').innerHTML = '<tr>' + view.headers.map(function (h) {
    if (typeof h === 'string') return '<th>' + h + '</th>';
    return '<th class="' + (h.cls || '') + '">' + h.text + '</th>';
  }).join('') + '</tr>';
}

export function buildQueryParams() {
  var params = ['year=' + encodeURIComponent(bridge.getYear())];
  var type = state.listPageType || state.queryState.type || '';
  var status = $('q-status').value;
  var customer = $('q-customer').value.trim();
  var df = $('q-dateFrom').value;
  var dt = $('q-dateTo').value;
  var kw = $('searchInput').value.trim();
  var issueCategory = (type === 'maintenance' && $('q-issueCategory')) ? $('q-issueCategory').value : '';
  var issueStatus = (type === 'maintenance' && $('q-issueStatus')) ? $('q-issueStatus').value : '';
  var acceptStatus = (type === 'original' && $('q-acceptStatus')) ? $('q-acceptStatus').value : '';
  state.queryState = {
    type: type, status: status, customer: customer, dateFrom: df, dateTo: dt,
    keyword: kw, issueCategory: issueCategory, issueStatus: issueStatus,
    acceptStatus: acceptStatus
  };
  if (type) params.push('order_type=' + type);
  if (status) params.push('status=' + encodeURIComponent(status));
  if (customer) params.push('customer=' + encodeURIComponent(customer));
  if (df) params.push('date_from=' + df);
  if (dt) params.push('date_to=' + dt);
  if (kw) params.push('keyword=' + encodeURIComponent(kw));
  if (issueCategory) params.push('issue_category=' + encodeURIComponent(issueCategory));
  if (issueStatus) params.push('issue_status=' + encodeURIComponent(issueStatus));
  if (acceptStatus) params.push('accept_status=' + encodeURIComponent(acceptStatus));
  return params.join('&');
}

export function renderPage() {
  var data = state.listState.data;
  var ps = pageSize();
  var totalPages = Math.max(1, Math.ceil(data.length / ps));
  var start = (state.listState.page - 1) * ps;
  var pageData = data.slice(start, start + ps);
  var view = currentView();

  renderHeaders();
  $('listEmpty').classList.toggle('hidden', data.length > 0);
  $('recordTbody').innerHTML = pageData.map(function (o, i) {
    return view.row(o, start + i + 1);
  }).join('');

  var days = 0, amount = 0, hours = 0;
  data.forEach(function (o) {
    days += Number(o.person_days) || 0;
    amount += Number(o.amount) || 0;
    hours += Number(o.work_hours) || 0;
  });

  var colCount = view.headers.length;
  var lead = view.footLead;
  var mid = '';
  if (state.listPageType === 'maintenance') {
    mid = '<td class="num">' + fmtDays(hours) + 'h / ' + fmtDays(Math.round(days * 10) / 10) + '</td>';
  } else {
    mid = '<td class="num">' + fmtDays(Math.round(days * 10) / 10) + '</td>';
  }
  var tailCols = colCount - lead - 2; // days + amount already placed; rest are status/ops
  $('recordTfoot').innerHTML = data.length ?
    '<tr><td colspan="' + lead + '">合计（全部查询结果，共 ' + data.length + ' 条）</td>' +
    mid +
    '<td class="num">' + fmtMoney(amount) + '</td>' +
    (tailCols > 0 ? '<td colspan="' + tailCols + '"></td>' : '') +
    '</tr>' : '';

  $('pageInfo').textContent = '共 ' + data.length + ' 条';
  $('pageNum').textContent = state.listState.page + ' / ' + totalPages;
  $('prevPage').disabled = state.listState.page <= 1;
  $('nextPage').disabled = state.listState.page >= totalPages;
}

export function renderList() {
  return api('/api/orders?' + buildQueryParams()).then(function (res) {
    state.listState.data = res.data;
    var totalPages = Math.max(1, Math.ceil(state.listState.data.length / pageSize()));
    if (state.listState.page > totalPages) state.listState.page = totalPages;
    renderPage();
  });
}

function resetQuery() {
  $('q-status').value = '';
  $('q-customer').value = '';
  $('q-dateFrom').value = '';
  $('q-dateTo').value = '';
  $('searchInput').value = '';
  if ($('q-issueCategory')) $('q-issueCategory').value = '';
  if ($('q-issueStatus')) $('q-issueStatus').value = '';
  if ($('q-acceptStatus')) $('q-acceptStatus').value = '';
  state.listState.page = 1;
  renderList();
}

function exportExcel() {
  window.location.href = '/api/export/excel?' + buildQueryParams();
  toast('正在导出筛选结果 Excel…');
}

function fillStatusFilter(listType, currentValue) {
  var sel = $('q-status');
  var label = $('q-statusLabel');
  var opts;
  if (listType === 'maintenance') {
    if (label) label.textContent = '结算状态';
    opts = [
      ['', '全部状态'],
      ['待确认', '待确认'],
      ['已确认', '已确认'],
      ['已结算', '已结算']
    ];
  } else {
    if (label) label.textContent = '结算状态';
    opts = [
      ['', '全部状态'],
      ['未结算', '未结算'],
      ['已结算', '已结算']
    ];
  }
  sel.innerHTML = opts.map(function (o) {
    return '<option value="' + o[0] + '">' + o[1] + '</option>';
  }).join('');
  var values = opts.map(function (o) { return o[0]; });
  sel.value = values.indexOf(currentValue) >= 0 ? currentValue : '';
  return sel.value;
}

function applyTypeChrome(listType) {
  var view = LIST_VIEWS[listType] || LIST_VIEWS.original;
  if ($('listPageTitle')) $('listPageTitle').textContent = (TYPE_NAMES[listType] || '') + '工单列表';
  if ($('listPageSub')) $('listPageSub').textContent = view.sub;
  if ($('q-dateLabel')) $('q-dateLabel').textContent = view.dateLabel;
  if ($('searchInput')) $('searchInput').placeholder = view.searchPh;

  Array.prototype.forEach.call(document.querySelectorAll('.maint-only'), function (el) {
    el.classList.toggle('hidden', listType !== 'maintenance');
  });
  Array.prototype.forEach.call(document.querySelectorAll('.original-only'), function (el) {
    el.classList.toggle('hidden', listType !== 'original');
  });
  Array.prototype.forEach.call(document.querySelectorAll('.change-only'), function (el) {
    el.classList.toggle('hidden', listType !== 'change');
  });
  var acceptSel = $('q-acceptStatus');
  if (acceptSel) {
    var prev = acceptSel.value || state.queryState.acceptStatus || '';
    acceptSel.innerHTML = '<option value="">全部验收状态</option>' + ACCEPT_STATUSES.map(function (s) {
      return '<option value="' + escapeHtml(s) + '">' + escapeHtml(s) + '</option>';
    }).join('');
    acceptSel.value = ACCEPT_STATUSES.indexOf(prev) >= 0 ? prev : '';
  }
  renderHeaders();
}

export function initListPage(fixedType) {
  state.listPageType = fixedType || state.listPageType || 'original';
  state.queryState.type = state.listPageType;
  if (!state.queryState.acceptStatus) state.queryState.acceptStatus = '';

  applyTypeChrome(state.listPageType);
  state.queryState.status = fillStatusFilter(state.listPageType, state.queryState.status);

  $('q-dateFrom').value = state.queryState.dateFrom;
  $('q-dateTo').value = state.queryState.dateTo;
  $('searchInput').value = state.queryState.keyword;
  if ($('q-issueCategory')) $('q-issueCategory').value = state.queryState.issueCategory;
  if ($('q-issueStatus')) $('q-issueStatus').value = state.queryState.issueStatus;
  if ($('q-acceptStatus')) $('q-acceptStatus').value = state.queryState.acceptStatus || '';
  loadCustomers().then(function () {
    fillCustomerSelect($('q-customer'), true, state.queryState.customer);
  });

  $('queryBtn').addEventListener('click', function () { state.listState.page = 1; renderList(); });
  $('resetQueryBtn').addEventListener('click', resetQuery);
  ['q-status', 'q-dateFrom', 'q-dateTo', 'q-customer', 'q-issueCategory', 'q-issueStatus', 'q-acceptStatus'].forEach(function (id) {
    if ($(id)) $(id).addEventListener('change', function () { state.listState.page = 1; renderList(); });
  });
  var searchTimer = null;
  $('searchInput').addEventListener('input', function () {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(function () { state.listState.page = 1; renderList(); }, 300);
  });
  $('prevPage').addEventListener('click', function () {
    if (state.listState.page > 1) { state.listState.page--; renderPage(); }
  });
  $('nextPage').addEventListener('click', function () {
    var totalPages = Math.max(1, Math.ceil(state.listState.data.length / pageSize()));
    if (state.listState.page < totalPages) { state.listState.page++; renderPage(); }
  });
  $('pageSize').addEventListener('change', function () { state.listState.page = 1; renderPage(); });
  $('exportExcelBtn').addEventListener('click', exportExcel);
  var openEntryBtn = $('openEntryBtn');
  if (openEntryBtn) {
    openEntryBtn.addEventListener('click', function () {
      bridge.openEntryModal(state.listPageType);
    });
  }
  var importChangeBtn = $('importChangeBtn');
  if (importChangeBtn) {
    importChangeBtn.addEventListener('click', function () { pickChangeQuote(); });
  }

  renderList();
}
