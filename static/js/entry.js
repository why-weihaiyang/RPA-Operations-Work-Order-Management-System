/** 工单录入页：原始需求 / 变更需求 / 日常维护 */
import { TYPE_NAMES, DATE_FIELDS } from './constants.js';
import { $, toast, fmtMoney, api } from './utils.js';
import { state, bridge } from './state.js';
import { loadCustomers, fillCustomerSelect } from './customers.js';

function listPageOfType(type) {
  return type ? ('list-' + type) : 'list-original';
}

export function updatePreview(form) {
  var type = form.getAttribute('data-type');
  var p = parseFloat(form.querySelector('[name=unit_price]').value) || 0;
  var days = 0;
  if (type === 'maintenance') {
    var hours = parseFloat(form.querySelector('[name=work_hours]').value) || 0;
    days = Math.round(hours / 8 * 100) / 100;
    var pd = form.querySelector('[name=person_days]');
    if (pd) pd.value = days;
  } else {
    days = parseFloat(form.querySelector('[name=person_days]').value) || 0;
  }
  form.querySelector('.total-preview').textContent = '¥' + fmtMoney(days * p);
}

export function applyCustomerUnitPrice(form) {
  var type = form.getAttribute('data-type');
  var name = (form.querySelector('[name=customer_name]').value || '').trim();
  var c = state.customersByName[name];
  if (!c) return false;
  var price = type === 'maintenance'
    ? Number(c.maintenance_unit_price || 0)
    : Number(c.demand_unit_price || 0);
  form.querySelector('[name=unit_price]').value = price;
  updatePreview(form);
  return true;
}

export function resetForm(form, clearEditing) {
  form.reset();
  form.querySelector('[name=unit_price]').value = '1500';
  var type = form.getAttribute('data-type');
  var dateField = DATE_FIELDS[type];
  form.querySelector('[name=' + dateField + ']').value = new Date().toISOString().slice(0, 10);
  if (type === 'maintenance') {
    var mt = form.querySelector('[name=maintain_type]');
    if (mt) mt.value = '故障处理';
    var pd = form.querySelector('[name=person_days]');
    if (pd) pd.value = '0';
  }
  form.querySelector('.submit-btn').textContent = '提交录入';
  form.querySelector('.cancel-edit-btn').classList.add('hidden');
  form.querySelector('.editing-tip').classList.add('hidden');
  updatePreview(form);
  // 进入编辑页时 initEntryPage 也会调用 resetForm，此时不能清掉 editingId
  if (clearEditing !== false && state.editingType === type) {
    state.editingId = null;
    state.editingType = null;
  }
}

function collectForm(form) {
  var data = { order_type: form.getAttribute('data-type') };
  Array.prototype.forEach.call(form.elements, function (el) {
    if (!el.name) return;
    if (el.name === 'person_days' || el.name === 'unit_price' || el.name === 'work_hours') {
      data[el.name] = parseFloat(el.value) || 0;
    } else {
      data[el.name] = el.value.trim ? el.value.trim() : el.value;
    }
  });
  return data;
}

function onSubmit(e) {
  e.preventDefault();
  var form = e.target;
  updatePreview(form);
  var data = collectForm(form);
  if (!data.customer_name) { toast('请填写客户名称'); return; }
  if (data.order_type === 'maintenance') {
    if (!data.process_name) { toast('请填写业务平台'); return; }
    if (!data.issue_desc) { toast('请填写问题现象描述及频次'); return; }
    if (!data.participants) { toast('请填写问题处理人'); return; }
    if (!(data.work_hours > 0)) { toast('请填写工作时长（小时）'); return; }
    delete data.project_name;
  } else if (!data.project_name) {
    toast('请填写项目名称'); return;
  }
  var dateField = DATE_FIELDS[data.order_type];
  if (!data[dateField]) { toast('请选择业务日期'); return; }

  var isEdit = state.editingId && state.editingType === data.order_type;
  var req = isEdit
    ? api('/api/orders/' + state.editingId, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })
    : api('/api/orders', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });

  req.then(function () {
    toast(isEdit ? '修改已保存' : TYPE_NAMES[data.order_type] + '录入成功');
    resetForm(form);
    var y = data[dateField].slice(0, 4);
    if (bridge.getYear() !== 'all' && bridge.getYear() !== y) $('yearSelect').value = y;
    bridge.refreshData();
    return bridge.loadPage(listPageOfType(data.order_type));
  }).catch(function (err) { toast(err.message); });
}

export function initEntryPage(type) {
  var form = $('form-' + type);
  form.addEventListener('submit', onSubmit);
  form.querySelector('.reset-btn').addEventListener('click', function () { resetForm(form, true); });
  form.querySelector('.cancel-edit-btn').addEventListener('click', function () { resetForm(form, true); });
  var pdEl = form.querySelector('[name=person_days]');
  if (pdEl && pdEl.type !== 'hidden') {
    pdEl.addEventListener('input', function () { updatePreview(form); });
  }
  var whEl = form.querySelector('[name=work_hours]');
  if (whEl) whEl.addEventListener('input', function () { updatePreview(form); });
  form.querySelector('[name=unit_price]').addEventListener('input', function () { updatePreview(form); });
  form.querySelector('[name=customer_name]').addEventListener('change', function () {
    applyCustomerUnitPrice(form);
  });
  // 编辑回填中：不要异步覆盖客户下拉，也不要清掉 editingId
  var editingHere = state.editingId && state.editingType === type;
  loadCustomers().then(function () {
    if (state.editingId && state.editingType === type) return;
    fillCustomerSelect(form.querySelector('[name=customer_name]'), false);
  });
  resetForm(form, false);
  if (!editingHere) {
    // 新建场景保持清空编辑态
    state.editingId = null;
    state.editingType = null;
  }
}

export function editOrder(id, orderType) {
  var url = '/api/orders/' + id + (orderType ? ('?order_type=' + encodeURIComponent(orderType)) : '');
  api(url).then(function (res) {
    var o = res.data;
    state.editingId = id;
    state.editingType = o.order_type;
    loadCustomers().then(function () {
      bridge.loadPage(o.order_type).then(function () {
        // initEntryPage 的 resetForm 之后再次锁定编辑态，确保走 PUT 更新
        state.editingId = id;
        state.editingType = o.order_type;
        var form = $('form-' + o.order_type);
        Array.prototype.forEach.call(form.elements, function (el) {
          if (el.name && el.name !== 'customer_name' && o[el.name] !== undefined && o[el.name] !== null) el.value = o[el.name];
        });
        fillCustomerSelect(form.querySelector('[name=customer_name]'), false, o.customer_name);
        form.querySelector('.submit-btn').textContent = '保存修改';
        form.querySelector('.cancel-edit-btn').classList.remove('hidden');
        form.querySelector('.editing-tip').classList.remove('hidden');
        updatePreview(form);
      });
    });
  });
}

export function deleteOrder(id, projectName, orderType) {
  if (!confirm('确定删除这条工单吗？\n\n项目：' + projectName)) return;
  if (!orderType) { toast('缺少工单类型，无法删除'); return; }
  api('/api/orders/' + id + '?order_type=' + encodeURIComponent(orderType), { method: 'DELETE' }).then(function () {
    toast('已删除');
    bridge.refreshData();
  }).catch(function (err) { toast(err.message); });
}
