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

var ENTRY_FIELD_NAMES = {
  original: [
    'project_name', 'customer_name', 'process_name', 'participants', 'contract_no',
    'start_date', 'requirement_desc', 'person_days', 'unit_price', 'accept_status',
    'accept_date', 'status', 'amount', 'remark'
  ],
  change: [
    'project_name', 'customer_name', 'confirm_date', 'customer_confirmer', 'participants',
    'process_name', 'change_desc', 'confirm_opinion', 'implement_manager', 'change_reason',
    'person_days', 'unit_price', 'status', 'confirm_comment', 'receive_comment', 'remark'
  ],
  maintenance: [
    'customer_name', 'process_name', 'issue_category', 'maintain_date', 'issue_desc',
    'participants', 'issue_status', 'resolve_result', 'resolve_date', 'complexity',
    'customer_raised', 'work_hours', 'unit_price', 'status', 'remark'
  ]
};

var ENTRY_ENUMS = {
  original: {
    accept_status: ['待开发', '未上线', '已上线', '未验收', '已验收'],
    status: ['未结算', '已结算']
  },
  change: {
    confirm_opinion: ['同意', '不同意', '待定'],
    status: ['未结算', '已结算']
  },
  maintenance: {
    issue_category: ['技术问题', '业务问题', '其他'],
    issue_status: ['解决中', '已解决', '无法解决'],
    complexity: ['高', '中', '低'],
    customer_raised: ['是', '否'],
    status: ['待确认', '已确认', '已结算']
  }
};

var ENTRY_DATE_FIELDS = {
  original: ['start_date', 'accept_date'],
  change: ['confirm_date'],
  maintenance: ['maintain_date', 'resolve_date']
};

var ENTRY_NUMBER_FIELDS = {
  original: ['person_days', 'unit_price', 'amount'],
  change: ['person_days', 'unit_price'],
  maintenance: ['work_hours', 'unit_price']
};

function smartIngestHtml() {
  return '' +
    '<div class="smart-ingest" id="smartIngestPanel">' +
      '<div class="smart-ingest-title">智能识别</div>' +
      '<div class="field-hint">粘贴文本，或上传图片/PDF。识别成功后会直接写入下方输入框，不会自动入库。</div>' +
      '<textarea id="smartIngestText" rows="4" placeholder="粘贴需求描述、聊天记录、邮件正文或问题记录"></textarea>' +
      '<div class="smart-ingest-actions">' +
        '<button type="button" class="btn btn-primary" id="smartIngestTextBtn">传入文本</button>' +
        '<button type="button" class="btn btn-outline" id="smartIngestFileBtn">上传图片或 PDF</button>' +
        '<input type="file" id="smartIngestFile" accept=".jpg,.jpeg,.png,.webp,.pdf,image/jpeg,image/png,image/webp,application/pdf" hidden>' +
      '</div>' +
      '<div class="smart-ingest-status" id="smartIngestStatus">等待传入文本或文件。</div>' +
      '<pre class="smart-ingest-result hidden" id="smartIngestResult"></pre>' +
    '</div>';
}

function setSmartIngestBusy(busy) {
  var textBtn = $('smartIngestTextBtn');
  var fileBtn = $('smartIngestFileBtn');
  if (textBtn) textBtn.disabled = !!busy;
  if (fileBtn) fileBtn.disabled = !!busy;
}

function showSmartIngestResult(ok, message, detail) {
  var status = $('smartIngestStatus');
  var result = $('smartIngestResult');
  if (status) {
    status.textContent = message || '';
    status.classList.toggle('is-error', !ok);
    status.classList.toggle('is-ok', !!ok);
  }
  if (!result) return;
  if (detail) {
    result.textContent = detail;
    result.classList.remove('hidden');
  } else {
    result.textContent = '';
    result.classList.add('hidden');
  }
}

function formatIngestDetail(data) {
  if (!data) return '';
  var lines = [
    '阶段：' + (data.stage || ''),
    '工单类型：' + (data.order_type || ''),
    '来源：' + (data.source_type || ''),
    '共用多模态接口：' + (data.llm_shared_endpoint ? '是' : '否'),
    '大模型已接入：' + (data.llm_ready ? '是' : '否')
  ];
  if (data.source_type === 'text') {
    lines.push('接收文本：');
    lines.push(data.received_text || '');
  } else {
    lines.push('文件名：' + (data.filename || ''));
    lines.push('类型：' + (data.content_type || ''));
    lines.push('大小：' + (data.size || 0) + ' 字节');
    lines.push('页数：' + (data.page_count || 0));
  }
  return lines.join('\n');
}

function parseEntryResponse(res) {
  return res.json().then(function (body) {
    if (!res.ok) {
      var detail = body && body.detail;
      throw new Error(typeof detail === 'string' ? detail : '传入失败');
    }
    return body;
  });
}

function applyAnalyzeResult(orderType, data) {
  var form = $('form-' + orderType);
  if (!form) throw new Error('当前录入表单未打开');
  return loadCustomers().then(function () {
    var result = applyStandardFields(form, (data && data.fields) || {});
    if (!result.filled.length) {
      showSmartIngestResult(true, data.message || '识别完成，但没有可写入的字段');
      toast(data.message || '识别完成，但没有可写入的字段');
      return;
    }
    var message = data.message || ('已写入 ' + result.filled.length + ' 个字段，请核对后提交');
    if (result.warnings.length) message += '。' + result.warnings.join('；');
    showSmartIngestResult(true, message);
    toast('识别结果已填入表单，请核对');
  });
}

function submitSmartText(orderType) {
  var text = (($('smartIngestText') && $('smartIngestText').value) || '').trim();
  if (!text) {
    showSmartIngestResult(false, '请粘贴需要传入的文本');
    toast('请粘贴需要传入的文本');
    return;
  }
  setSmartIngestBusy(true);
  showSmartIngestResult(true, '正在识别文本…');
  fetch('/api/entry/parse-text', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ order_type: orderType, text: text })
  }).then(parseEntryResponse).then(function (body) {
    return applyAnalyzeResult(orderType, body.data || {});
  }).catch(function (err) {
    showSmartIngestResult(false, err.message || '文本识别失败');
    toast(err.message || '文本识别失败');
  }).then(function () {
    setSmartIngestBusy(false);
  });
}

function submitSmartFile(orderType, file) {
  if (!file) return;
  setSmartIngestBusy(true);
  showSmartIngestResult(true, '正在识别文件…');
  var fd = new FormData();
  fd.append('order_type', orderType);
  fd.append('file', file);
  fetch('/api/entry/parse-file', { method: 'POST', body: fd })
    .then(parseEntryResponse)
    .then(function (body) {
      return applyAnalyzeResult(orderType, body.data || {});
    })
    .catch(function (err) {
      showSmartIngestResult(false, err.message || '文件识别失败');
      toast(err.message || '文件识别失败');
    })
    .then(function () {
      setSmartIngestBusy(false);
      var input = $('smartIngestFile');
      if (input) input.value = '';
    });
}

function bindSmartIngest(orderType) {
  var textBtn = $('smartIngestTextBtn');
  var fileBtn = $('smartIngestFileBtn');
  var fileInput = $('smartIngestFile');
  if (textBtn) {
    textBtn.addEventListener('click', function () { submitSmartText(orderType); });
  }
  if (fileBtn && fileInput) {
    fileBtn.addEventListener('click', function () { fileInput.click(); });
    fileInput.addEventListener('change', function () {
      var file = fileInput.files && fileInput.files[0];
      if (file) submitSmartFile(orderType, file);
    });
  }
}

function normalizeDateValue(value) {
  var text = String(value == null ? '' : value).trim();
  if (!text) return '';
  var iso = text.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/);
  var slash = text.match(/^(\d{4})[\/.](\d{1,2})[\/.](\d{1,2})$/);
  var cn = text.match(/^(\d{4})年(\d{1,2})月(\d{1,2})日$/);
  var parts = iso || slash || cn;
  if (!parts) return '';
  var y = parts[1];
  var m = ('0' + parts[2]).slice(-2);
  var d = ('0' + parts[3]).slice(-2);
  var stamp = y + '-' + m + '-' + d;
  var dt = new Date(stamp + 'T00:00:00');
  if (isNaN(dt.getTime())) return '';
  if (dt.getFullYear() !== Number(y) || dt.getMonth() + 1 !== Number(m) || dt.getDate() !== Number(d)) return '';
  return stamp;
}

function matchCustomerName(rawName) {
  var name = String(rawName || '').trim();
  var list = state.customerOptions || [];
  if (!name) return { matched: '', candidates: [] };
  if (list.indexOf(name) >= 0) return { matched: name, candidates: [name] };
  var hits = list.filter(function (item) {
    return item.indexOf(name) >= 0 || name.indexOf(item) >= 0;
  });
  if (hits.length === 1) return { matched: hits[0], candidates: hits };
  return { matched: '', candidates: hits };
}

function applyStandardFields(form, fields) {
  var type = form.getAttribute('data-type');
  var names = ENTRY_FIELD_NAMES[type] || [];
  var enums = ENTRY_ENUMS[type] || {};
  var dateFields = ENTRY_DATE_FIELDS[type] || [];
  var numberFields = ENTRY_NUMBER_FIELDS[type] || [];
  var filled = [];
  var warnings = [];
  var hasUnitPrice = false;
  var hasAmount = false;

  names.forEach(function (name) {
    if (name === 'customer_name') return;
    if (!Object.prototype.hasOwnProperty.call(fields, name)) return;
    var raw = fields[name];
    if (raw == null || raw === '') return;
    var el = form.querySelector('[name="' + name + '"]');
    if (!el) return;
    var value = raw;
    if (dateFields.indexOf(name) >= 0) {
      value = normalizeDateValue(raw);
      if (!value) {
        warnings.push(name + ' 日期无法识别，已跳过');
        return;
      }
    } else if (enums[name]) {
      value = String(raw).trim();
      if (enums[name].indexOf(value) < 0) {
        warnings.push(name + ' 不在允许范围内，已跳过');
        return;
      }
    } else if (numberFields.indexOf(name) >= 0) {
      var num = parseFloat(raw);
      if (isNaN(num)) {
        warnings.push(name + ' 不是有效数字，已跳过');
        return;
      }
      value = num;
      if (name === 'unit_price') hasUnitPrice = true;
      if (name === 'amount') hasAmount = true;
    } else {
      value = String(raw).trim();
    }
    el.value = value;
    filled.push(name);
  });

  if (Object.prototype.hasOwnProperty.call(fields, 'customer_name') && fields.customer_name) {
    var match = matchCustomerName(fields.customer_name);
    var customerEl = form.querySelector('[name=customer_name]');
    if (match.matched && customerEl) {
      fillCustomerSelect(customerEl, false, match.matched);
      filled.push('customer_name');
      if (!hasUnitPrice) applyCustomerUnitPrice(form);
    } else if (match.candidates.length > 1) {
      warnings.push('客户名称匹配到多个候选，请手工选择');
    } else {
      warnings.push('客户名称未匹配到已有客户，请手工选择');
    }
  }

  updatePreview(form, type === 'original' && !hasAmount);
  return { filled: filled, warnings: warnings };
}

export function initEntryPage(type) {
  var form = $('form-' + type);
  if (type === 'original') {
    fillAcceptStatusSelect(form.querySelector('[name=accept_status]'));
  }
  bindSmartIngest(type);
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
      var form = body.querySelector('form');
      if (form) form.insertAdjacentHTML('beforebegin', smartIngestHtml());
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
