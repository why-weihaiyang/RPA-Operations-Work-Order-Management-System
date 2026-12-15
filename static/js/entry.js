/** 工单录入页：原始需求 / 变更需求 / 日常维护 */
import { TYPE_NAMES, DATE_FIELDS, ACCEPT_STATUSES } from './constants.js?v=20261211e';
import { $, toast, escapeHtml, fmtMoney, api } from './utils.js?v=20261211e';
import { state, bridge } from './state.js?v=20261211e';
import { loadCustomers, fillCustomerSelect } from './customers.js?v=20261211e';

var pendingQuoteFile = null;
var QUOTE_TIP = '导入报价单只填入表单，不会直接入库。原件在点击「提交录入」后留底，之后可下载。';

function showQuoteTip(message, downloadHref) {
  var tip = document.querySelector('#form-change .quote-file-tip');
  if (!tip) return;
  if (downloadHref) {
    tip.innerHTML = escapeHtml(message) + ' <a href="' + downloadHref + '">下载原件</a>';
  } else {
    tip.textContent = message;
  }
}

function fillAcceptStatusSelect(select, selected) {
  if (!select) return;
  var cur = selected != null ? selected : (select.value || '');
  select.innerHTML = ACCEPT_STATUSES.map(function (s) {
    return '<option value="' + escapeHtml(s) + '">' + escapeHtml(s) + '</option>';
  }).join('');
  if (cur && ACCEPT_STATUSES.indexOf(cur) >= 0) select.value = cur;
  else select.value = '未验收';
}

export function updatePreview(form, syncAmount) {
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
  var amount = Math.round(days * p * 100) / 100;
  var preview = form.querySelector('.total-preview');
  if (preview) preview.textContent = '¥' + fmtMoney(amount);
  var plan = form.querySelector('.plan-preview');
  if (plan) {
    plan.textContent = '项目计划应对措施：项目合计' + days + '人天，人天单价' + p + '元/人天，总计' + fmtMoney(amount) + '元';
  }
  // 仅新增需求有可编辑金额；改人天或单价时重算，提交和回填时保留手改值
  if (syncAmount) {
    var amountInput = form.querySelector('[name=amount]');
    if (amountInput) amountInput.value = amount.toFixed(2);
  }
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
  updatePreview(form, true);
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
  if (type === 'change') {
    pendingQuoteFile = null;
    showQuoteTip(QUOTE_TIP);
  }
  updatePreview(form, true);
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
    if (el.name === 'person_days' || el.name === 'unit_price' || el.name === 'work_hours' || el.name === 'amount') {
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
  var quoteFile = data.order_type === 'change' ? pendingQuoteFile : null;
  var req = isEdit
    ? api('/api/orders/' + state.editingId, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) })
    : api('/api/orders', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) });

  req.then(function (res) {
    var savedId = (res.data && res.data.id) || (isEdit ? state.editingId : null);
    if (!(quoteFile && savedId)) return res;
    return attachQuoteFile(savedId, quoteFile).then(function () {
      pendingQuoteFile = null;
      return res;
    }).catch(function (err) {
      if (!isEdit && savedId) {
        state.editingId = savedId;
        state.editingType = 'change';
        var btn = form.querySelector('.submit-btn');
        if (btn) btn.textContent = '保存修改';
      }
      throw err;
    });
  }).then(function () {
    toast(isEdit ? '修改已保存' : TYPE_NAMES[data.order_type] + '录入成功');
    resetForm(form);
    var y = data[dateField].slice(0, 4);
    if (bridge.getYear() !== 'all' && bridge.getYear() !== y) $('yearSelect').value = y;
    if (bridge.closeEntryModal) bridge.closeEntryModal();
    bridge.refreshData();
  }).catch(function (err) { toast(err.message); });
}

function fillChangeForm(form, data) {
  Object.keys(data).forEach(function (key) {
    if (key === 'customer_name' || key === 'order_type') return;
    var el = form.querySelector('[name="' + key + '"]');
    if (!el || data[key] == null) return;
    el.value = data[key];
  });
  fillCustomerSelect(form.querySelector('[name=customer_name]'), false, data.customer_name || '');
  updatePreview(form);
}

function attachQuoteFile(id, file) {
  var fd = new FormData();
  fd.append('file', file);
  return fetch('/api/orders/' + id + '/quote-file?order_type=change', { method: 'POST', body: fd }).then(function (res) {
    return res.json().then(function (body) {
      if (!res.ok) {
        var detail = body && body.detail;
        throw new Error(typeof detail === 'string' ? detail : '报价单原件保存失败');
      }
      return body;
    });
  });
}

function uploadChangeQuote(file) {
  var ready = $('form-change')
    ? Promise.resolve()
    : (bridge.openEntryModal ? bridge.openEntryModal('change') : Promise.reject(new Error('请先打开变更需求录入')));
  return ready.then(function () {
    var form = $('form-change');
    if (!form) throw new Error('请先打开变更需求录入');
    var fd = new FormData();
    fd.append('file', file);
    return fetch('/api/orders/parse-change', { method: 'POST', body: fd }).then(function (res) {
      return res.json().then(function (body) {
        if (!res.ok) {
          var detail = body && body.detail;
          throw new Error(typeof detail === 'string' ? detail : '导入失败');
        }
        return body;
      });
    }).then(function (body) {
      fillChangeForm(form, body.data || {});
      pendingQuoteFile = file;
      showQuoteTip('已选择「' + file.name + '」，请核对后点击提交录入。提交后原件留底并可下载。');
      toast('已填入报价单内容，请核对后点击提交录入');
    });
  }).catch(function (err) { toast(err.message || '导入失败'); });
}

export function pickChangeQuote() {
  var input = document.createElement('input');
  input.type = 'file';
  input.accept = '.docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document';
  input.addEventListener('change', function () {
    var file = input.files && input.files[0];
    if (file) uploadChangeQuote(file);
  });
  input.click();
}

export function initEntryPage(type) {
  var form = $('form-' + type);
  if (type === 'original') {
    fillAcceptStatusSelect(form.querySelector('[name=accept_status]'));
  }
  form.addEventListener('submit', onSubmit);
  form.querySelector('.reset-btn').addEventListener('click', function () { resetForm(form, true); });
  var importBtn = form.querySelector('.import-quote-btn');
  if (importBtn) importBtn.addEventListener('click', function () { pickChangeQuote(); });
  form.querySelector('.cancel-edit-btn').addEventListener('click', function () {
    if (bridge.closeEntryModal) bridge.closeEntryModal();
    else resetForm(form, true);
  });
  var pdEl = form.querySelector('[name=person_days]');
  if (pdEl && pdEl.type !== 'hidden') {
    pdEl.addEventListener('input', function () { updatePreview(form, true); });
  }
  var whEl = form.querySelector('[name=work_hours]');
  if (whEl) whEl.addEventListener('input', function () { updatePreview(form); });
  form.querySelector('[name=unit_price]').addEventListener('input', function () { updatePreview(form, true); });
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

export function openEntryModal(type) {
  var mask = $('entryModal');
  var body = $('entryModalBody');
  return fetch('/static/pages/' + type + '.html?v=' + Date.now(), { cache: 'no-store' })
    .then(function (r) {
      if (!r.ok) throw new Error('录入页面加载失败');
      return r.text();
    })
    .then(function (html) {
      body.innerHTML = html;
      var title = body.querySelector('.panel-title');
      if (title) title.id = 'entryModalTitle';
      mask.classList.remove('hidden');
      mask.setAttribute('aria-hidden', 'false');
      document.body.classList.add('modal-open');
      initEntryPage(type);
    })
    .catch(function (err) { toast(err.message); });
}

export function closeEntryModal() {
  var mask = $('entryModal');
  if (!mask || mask.classList.contains('hidden')) return;
  mask.classList.add('hidden');
  mask.setAttribute('aria-hidden', 'true');
  document.body.classList.remove('modal-open');
  $('entryModalBody').innerHTML = '';
  pendingQuoteFile = null;
  state.editingId = null;
  state.editingType = null;
}

export function editOrder(id, orderType) {
  var url = '/api/orders/' + id + (orderType ? ('?order_type=' + encodeURIComponent(orderType)) : '');
  api(url).then(function (res) {
    var o = res.data;
    state.editingId = id;
    state.editingType = o.order_type;
    loadCustomers().then(function () {
      openEntryModal(o.order_type).then(function () {
        // initEntryPage 的 resetForm 之后再次锁定编辑态，确保走 PUT 更新
        state.editingId = id;
        state.editingType = o.order_type;
        var form = $('form-' + o.order_type);
        if (!form) return;
        if (o.order_type === 'original') {
          fillAcceptStatusSelect(form.querySelector('[name=accept_status]'), o.accept_status);
        }
        Array.prototype.forEach.call(form.elements, function (el) {
          if (el.name && el.name !== 'customer_name' && o[el.name] !== undefined && o[el.name] !== null) el.value = o[el.name];
        });
        fillCustomerSelect(form.querySelector('[name=customer_name]'), false, o.customer_name);
        form.querySelector('.submit-btn').textContent = '保存修改';
        form.querySelector('.cancel-edit-btn').classList.remove('hidden');
        form.querySelector('.editing-tip').classList.remove('hidden');
        updatePreview(form);
        if (o.order_type === 'change' && o.quote_file) {
          showQuoteTip(
            '已留底：' + (o.quote_file_name || '报价单.docx'),
            '/api/orders/' + o.id + '/quote-file?order_type=change'
          );
        }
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
