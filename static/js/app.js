/**
 * RPA 运维工单管理系统 - 前端入口
 * 模块：constants / utils / state / customers / entry / list / stats
 */
import { $, toast, escapeHtml, fmtMoney, fmtDays, api } from './utils.js?v=20261211e';
import { state, bridge } from './state.js?v=20261211e';
import {
  loadCustomers, initCustomersPage, renderCustomers,
  editCustomer, deleteCustomer
} from './customers.js?v=20261211e';
import { editOrder, deleteOrder, openEntryModal, closeEntryModal } from './entry.js?v=20261215b';
import { initListPage, renderList } from './list.js?v=20261215c';
import { initStatsPage, renderStats } from './stats.js?v=20261211f';

function isListPage(name) {
  return /^list-/.test(name || '');
}

function listTypeFromPage(name) {
  if (name === 'list-original') return 'original';
  if (name === 'list-change') return 'change';
  if (name === 'list-maintenance') return 'maintenance';
  return '';
}

function getYear() { return $('yearSelect').value; }

function refreshYears() {
  return api('/api/stats?year=all').then(function (res) {
    var sel = $('yearSelect');
    var prev = sel.value || String(new Date().getFullYear());
    var years = res.data.years;
    var thisYear = String(new Date().getFullYear());
    if (years.indexOf(thisYear) === -1) years.unshift(thisYear);
    sel.innerHTML = '<option value="all">全部年度</option>' + years.map(function (y) {
      return '<option value="' + y + '">' + y + ' 年</option>';
    }).join('');
    sel.value = (prev === 'all' || years.indexOf(prev) !== -1) ? prev : thisYear;
  });
}

function renderSummary() {
  return api('/api/stats?year=' + encodeURIComponent(getYear())).then(function (res) {
    var d = res.data;
    $('statCount').textContent = d.total.count;
    $('statDays').textContent = fmtDays(d.total.person_days);
    $('statAmount').textContent = '¥' + fmtMoney(d.total.amount);
    var m = d.by_type.maintenance;
    $('statMaintCount').textContent = m ? m.count : 0;
  });
}

function renderOptions() {
  return api('/api/meta/options').then(function (res) {
    var d = res.data;
    function fill(id, arr) {
      $(id).innerHTML = arr.map(function (v) {
        return '<option value="' + escapeHtml(v) + '"></option>';
      }).join('');
    }
    fill('dl-projects', d.projects);
    fill('dl-customers', d.customers);
    fill('dl-processes', d.processes);
    fill('dl-persons', d.persons);
  });
}

function refreshData() {
  renderSummary();
  renderOptions();
  refreshYears();
  if (isListPage(state.currentPage)) renderList();
  if (state.currentPage === 'stats') renderStats();
  if (state.currentPage === 'customers') renderCustomers();
}

function loadPage(name) {
  if (name === 'original' || name === 'change' || name === 'maintenance') {
    return openEntryModal(name);
  }
  closeEntryModal();
  if (name !== state.editingType) { state.editingId = null; state.editingType = null; }
  state.currentPage = name;
  state.listPageType = listTypeFromPage(name);

  document.querySelectorAll('.tabs button').forEach(function (b) {
    b.classList.toggle('active', b.getAttribute('data-tab') === name);
  });

  var pageFile = isListPage(name) ? 'list' : name;
  return fetch('/static/pages/' + pageFile + '.html?v=' + Date.now(), { cache: 'no-store' })
    .then(function (r) {
      if (!r.ok) throw new Error('页面加载失败');
      return r.text();
    })
    .then(function (html) {
      var box = $('content');
      box.classList.remove('content-enter');
      box.innerHTML = html;
      void box.offsetWidth;
      box.classList.add('content-enter');
      if (isListPage(name)) initListPage(state.listPageType);
      else if (name === 'stats') initStatsPage();
      else if (name === 'customers') initCustomersPage();
      window.scrollTo(0, 0);
    })
    .catch(function (err) { toast(err.message); });
}

// 注入桥接，供其它模块调用
bridge.loadPage = loadPage;
bridge.refreshData = refreshData;
bridge.getYear = getYear;
bridge.openEntryModal = openEntryModal;
bridge.closeEntryModal = closeEntryModal;

window.App = {
  editOrder: editOrder,
  deleteOrder: deleteOrder,
  editCustomer: editCustomer,
  deleteCustomer: deleteCustomer
};

function bindGlobalEvents() {
  document.querySelectorAll('.tabs button').forEach(function (b) {
    b.addEventListener('click', function () { loadPage(b.getAttribute('data-tab')); });
  });
  $('yearSelect').addEventListener('change', function () {
    state.listState.page = 1;
    refreshData();
  });
  $('entryModal').addEventListener('click', function (e) {
    if (e.target === $('entryModal')) closeEntryModal();
  });
  $('entryModalClose').addEventListener('click', closeEntryModal);
  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') closeEntryModal();
  });
}

bindGlobalEvents();
loadCustomers();
refreshYears().then(function () {
  renderSummary();
  renderOptions();
  loadPage('list-original');
});
