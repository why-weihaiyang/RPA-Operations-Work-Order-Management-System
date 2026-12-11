/** 数据汇算页 */
import { TYPE_NAMES } from './constants.js?v=20261211e';
import { $, toast, escapeHtml, fmtMoney, fmtDays, api } from './utils.js?v=20261211e';
import { state, bridge } from './state.js?v=20261211e';

function fillStats(tbodyId, tfootId, emptyId, obj, nameFn, withCustomer, total) {
  var keys = Object.keys(obj).sort();
  $(emptyId).classList.toggle('hidden', keys.length > 0);
  $(tbodyId).innerHTML = keys.map(function (k) {
    var v = obj[k];
    return '<tr><td>' + nameFn(k, v) + '</td>' +
      (withCustomer ? '<td>' + escapeHtml(v.customer_name || '') + '</td>' : '') +
      '<td class="num">' + v.count + '</td>' +
      '<td class="num">' + fmtDays(v.person_days) + '</td>' +
      '<td class="num">' + fmtMoney(v.amount) + '</td></tr>';
  }).join('');
  $(tfootId).innerHTML = keys.length ? '<tr><td>合计</td>' +
    (withCustomer ? '<td></td>' : '') +
    '<td class="num">' + total.count + '</td>' +
    '<td class="num">' + fmtDays(total.person_days) + '</td>' +
    '<td class="num">' + fmtMoney(total.amount) + '</td></tr>' : '';
}

function collectProjectCustomers(byProject) {
  var set = {};
  Object.keys(byProject).forEach(function (k) {
    var name = (byProject[k].customer_name || '').trim();
    if (name) set[name] = true;
  });
  return Object.keys(set).sort();
}

function fillProjectCustomerSelect(customers) {
  var sel = $('statProjectCustomer');
  if (!sel) return;
  var prev = state.statsProjectCustomer;
  var html = '<option value="">全部客户</option>';
  customers.forEach(function (name) {
    html += '<option value="' + escapeHtml(name) + '">' + escapeHtml(name) + '</option>';
  });
  sel.innerHTML = html;
  if (prev && customers.indexOf(prev) >= 0) {
    state.statsProjectCustomer = prev;
  } else if (customers.length) {
    state.statsProjectCustomer = customers[0];
  } else {
    state.statsProjectCustomer = '';
  }
  sel.value = state.statsProjectCustomer;
}

function renderProjectStats() {
  var byProject = state.statsProjectData || {};
  var filtered = {};
  var total = { count: 0, person_days: 0, amount: 0 };
  var customer = state.statsProjectCustomer;
  Object.keys(byProject).forEach(function (k) {
    var v = byProject[k];
    if (customer && (v.customer_name || '') !== customer) return;
    filtered[k] = v;
    total.count += v.count || 0;
    total.person_days += v.person_days || 0;
    total.amount += v.amount || 0;
  });
  var showCustomerCol = !customer;
  var col = $('statProjectCustomerCol');
  if (col) col.classList.toggle('hidden', !showCustomerCol);
  fillStats('statProjectTbody', 'statProjectTfoot', 'statProjectEmpty', filtered,
    function (k) { return escapeHtml(k); }, showCustomerCol, total);
}

export function renderStats() {
  return api('/api/stats?year=' + encodeURIComponent(bridge.getYear())).then(function (res) {
    var d = res.data;
    fillStats('statTypeTbody', 'statTypeTfoot', 'statTypeEmpty', d.by_type,
      function (k) { return '<span class="tag tag-' + k + '">' + (TYPE_NAMES[k] || k) + '</span>'; }, false, d.total);
    fillStats('statCustomerTbody', 'statCustomerTfoot', 'statCustomerEmpty', d.by_customer,
      function (k) { return escapeHtml(k); }, false, d.total);
    state.statsProjectData = d.by_project || {};
    fillProjectCustomerSelect(collectProjectCustomers(state.statsProjectData));
    renderProjectStats();
  });
}

function exportExcelYear() {
  var y = bridge.getYear();
  window.location.href = '/api/export/excel?year=' + encodeURIComponent(y);
  toast('正在导出 ' + (y === 'all' ? '全部年度' : y + ' 年') + ' Excel…');
}

export function initStatsPage() {
  $('exportExcelBtn2').addEventListener('click', exportExcelYear);
  $('statProjectCustomer').addEventListener('change', function () {
    state.statsProjectCustomer = this.value;
    renderProjectStats();
  });
  renderStats();
}
