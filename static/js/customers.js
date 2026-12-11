/** 客户缓存 + 客户管理页 */
import { $, toast, escapeHtml, fmtMoney, api } from './utils.js?v=20261211e';
import { state } from './state.js?v=20261211e';

export function syncCustomerCache(list) {
  state.customersCache = list || [];
  state.customersByName = {};
  state.customerOptions = state.customersCache.map(function (c) {
    state.customersByName[c.name] = c;
    return c.name;
  });
  return state.customerOptions;
}

export function loadCustomers(force) {
  if (state.customerOptions && !force) return Promise.resolve(state.customerOptions);
  return api('/api/customers').then(function (res) {
    return syncCustomerCache(res.data);
  });
}

export function fillCustomerSelect(sel, withAll, currentValue) {
  var html = withAll ? '<option value="">全部客户</option>' : '<option value="">请选择客户</option>';
  var list = state.customerOptions || [];
  if (currentValue && list.indexOf(currentValue) === -1) {
    html += '<option value="' + escapeHtml(currentValue) + '">' + escapeHtml(currentValue) + '（历史客户）</option>';
  }
  html += list.map(function (n) {
    return '<option value="' + escapeHtml(n) + '">' + escapeHtml(n) + '</option>';
  }).join('');
  sel.innerHTML = html;
  if (currentValue) sel.value = currentValue;
}

export function resetCustomerForm() {
  state.customerEditId = null;
  $('c-name').value = '';
  $('c-source').value = '';
  $('c-demandPrice').value = '';
  $('c-maintPrice').value = '';
  $('c-level').value = '';
  $('c-submitBtn').textContent = '新增客户';
  $('c-cancelBtn').classList.add('hidden');
}

export function submitCustomer() {
  var name = $('c-name').value.trim();
  if (!name) { toast('请填写客户名称'); return; }
  var data = {
    name: name,
    source: $('c-source').value.trim(),
    demand_unit_price: Number($('c-demandPrice').value || 0),
    maintenance_unit_price: Number($('c-maintPrice').value || 0),
    level: $('c-level').value
  };
  var req = state.customerEditId
    ? api('/api/customers/' + state.customerEditId, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })
    : api('/api/customers', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });
  req.then(function () {
    toast(state.customerEditId ? '客户已更新' : '客户新增成功');
    resetCustomerForm();
    loadCustomers(true);
    renderCustomers();
  }).catch(function (err) { toast(err.message); });
}

export function renderCustomers() {
  return api('/api/customers').then(function (res) {
    var list = res.data;
    syncCustomerCache(list);
    $('customerEmpty').classList.toggle('hidden', list.length > 0);
    $('customerTbody').innerHTML = list.map(function (c) {
      var jsName = escapeHtml(c.name).replace(/'/g, "\\'");
      return '<tr>' +
        '<td>' + c.id + '</td>' +
        '<td>' + escapeHtml(c.name) + '</td>' +
        '<td>' + escapeHtml(c.source || '-') + '</td>' +
        '<td class="num">' + fmtMoney(c.demand_unit_price || 0) + '</td>' +
        '<td class="num">' + fmtMoney(c.maintenance_unit_price || 0) + '</td>' +
        '<td>' + escapeHtml(c.level || '-') + '</td>' +
          '<td><div class="row-actions">' +
              '<button class="btn btn-outline btn-sm" onclick="App.editCustomer(' + c.id + ')">编辑</button>' +
              '<button class="btn btn-danger btn-sm" onclick="App.deleteCustomer(' + c.id + ', \'' + jsName + '\', ' + (c.order_count || 0) + ')">删除</button>' +
            '</div></td>' +
        '</tr>';
    }).join('');
  });
}

export function initCustomersPage() {
  $('c-submitBtn').addEventListener('click', submitCustomer);
  $('c-cancelBtn').addEventListener('click', resetCustomerForm);
  renderCustomers();
}

export function editCustomer(id) {
  var c = null;
  for (var i = 0; i < state.customersCache.length; i++) {
    if (state.customersCache[i].id === id) { c = state.customersCache[i]; break; }
  }
  if (!c) { toast('未找到该客户'); return; }
  state.customerEditId = id;
  $('c-name').value = c.name || '';
  $('c-source').value = c.source || '';
  $('c-demandPrice').value = c.demand_unit_price || '';
  $('c-maintPrice').value = c.maintenance_unit_price || '';
  $('c-level').value = c.level || '';
  $('c-submitBtn').textContent = '保存修改';
  $('c-cancelBtn').classList.remove('hidden');
  window.scrollTo(0, 0);
}

export function deleteCustomer(id, name, orderCount) {
  var tip = '确定删除客户「' + name + '」吗？';
  if (orderCount > 0) {
    tip += '\n\n注意：该客户名下有 ' + orderCount + ' 条工单。删除客户不会删除工单，历史工单中的客户名称将保留原文。';
  }
  if (!confirm(tip)) return;
  api('/api/customers/' + id, { method: 'DELETE' }).then(function () {
    toast('客户已删除');
    loadCustomers(true);
    renderCustomers();
  }).catch(function (err) { toast(err.message); });
}
