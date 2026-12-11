/** 通用工具：DOM / 提示 / 格式化 / API */
export function $(id) { return document.getElementById(id); }

export function toast(msg) {
  var t = $('toast');
  t.textContent = msg;
  t.classList.add('show');
  setTimeout(function () { t.classList.remove('show'); }, 2200);
}

export function escapeHtml(s) {
  if (s == null) return '';
  return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

export function fmtMoney(n) {
  return (Number(n) || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

export function fmtDays(n) {
  var v = Number(n) || 0;
  return v % 1 === 0 ? String(v) : String(Math.round(v * 10) / 10);
}

export function api(url, options) {
  return fetch(url, options).then(function (res) {
    return res.json().then(function (body) {
      if (!res.ok) throw new Error(body.detail || '请求失败');
      return body;
    });
  });
}
