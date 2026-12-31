export const esc = value => String(value ?? "").replace(/[&<>"']/g, character =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[character]);

const paths = {
  overview: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
  inbox: "M3 14l4-10h10l4 10v6H3zM3 14h5l2 3h4l2-3h5",
  experiments: "M8 3h8m-6 0v7L4 19q-1 2 2 2h12q3 0 2-2l-6-9V3M7 15h10",
  agents: "M5 7h14q2 0 2 2v9q0 2-2 2H5q-2 0-2-2V9q0-2 2-2M12 7V3H9M8 12v3m8-3v3M1 12v4m22-4v4",
  reports: "M5 3h10l4 4v14H5zM14 3v5h5M9 12h6M9 16h5",
  folder: "M3 19V5h7l2 3h9v11z",
  refresh: "M20 6v5h-5M4 18v-5h5M4.4 9A8 8 0 0 1 20 11M4 13a8 8 0 0 0 15.6 2",
  plus: "M5 12h14M12 5v14", arrow: "M5 12h14m-6-6 6 6-6 6", code: "m8 6-6 6 6 6m8-12 6 6-6 6",
  time: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l4 2",
  check: "m5 12 4 4L19 6", close: "m6 6 12 12M6 18 18 6",
  alert: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v6m0 3v1",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6",
  down: "M12 3v12m-5-5 5 5 5-5M4 17v4h16v-4",
};

export function icon(name, size = 17) {
  return `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" aria-hidden="true"
    stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round">
    <path d="${paths[name]}"/></svg>`;
}

const roleIcons = {coordinator: "agents", literature: "search", experiment: "experiments",
  analysis: "overview", writer: "reports", reviewer: "check"};
export const roleIcon = (role, size) => icon(roleIcons[role] || "agents", size);

export const labels = {
  ready: "待派发", waiting: "等前置任务", paused: "已暂停", running: "运行中",
  review: "待我复核", accepted: "已通过", returned: "已退回", failed: "失败",
  cancelled: "已取消", superseded: "已撤回", queued: "排队中", finished: "已结束",
  unknown: "待确认", confirmed: "已核对", missing: "结果缺失", unchecked: "待核对",
  silent: "回传超时", expired: "凭据过期", checking: "复核中",
  planning: "规划中", awaiting_approval: "等待确认", completed: "已完成",
  verifying: "验收中", needs_attention: "需处理", pending: "待安排",
};

export const byId = (rows, id) => rows.find(row => row.id === id);
export const inProject = (rows, id) => rows.filter(row => !id || row.project === id);
export function badge(status) {
  let tone = "";
  if (["accepted", "confirmed", "completed"].includes(status)) tone = " fastui-tone-success";
  if (["failed", "missing"].includes(status)) tone = " fastui-tone-danger";
  if (["review", "unchecked", "unknown", "returned", "needs_attention", "silent", "expired"].includes(status)) {
    tone = " fastui-tone-warning";
  }
  return `<span class="fastui-badge${tone} chip is-${esc(status)}">${esc(labels[status] || status)}</span>`;
}
export const when = value => value ? new Date(value).toLocaleString("zh-CN", {
  month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
}) : "—";
const variants = {
  primary: "fastui-button--primary", danger: "fastui-button--danger",
  quiet: "fastui-button--quiet", icon: "fastui-button--icon",
};
const buttonClass = kind => kind ? "fastui-button " + variants[kind] : "fastui-button";
export const link = (url, text, kind = "") => `<a class="${buttonClass(kind)}" href="${esc(url)}">${text}</a>`;
export const button = (cmd, text, id = "", kind = "") =>
  `<button type="button" data-cmd="${cmd}" data-id="${esc(id)}" class="${buttonClass(kind)}">${text}</button>`;
export const segments = (title, cmd, items, selected) =>
  `<div class="fastui-segments switch" role="group" aria-label="${esc(title)}">${items.map(([key, text]) =>
    `<button class="fastui-segment" type="button" data-cmd="${cmd}" data-id="${esc(key)}"
      aria-pressed="${key === selected}">${esc(text)}</button>`).join("")}</div>`;
export const empty = text => `<p class="fastui-empty nothing">${esc(text)}</p>`;
export const card = (label, body, action = "", cls = "") =>
  `<section class="fastui-section sheet ${cls}"><header class="sheet-head"><h2 class="fastui-heading">${label}</h2>${action}</header>${body}</section>`;
export const heading = (title, details, actions) =>
  `<header class="headline"><div><h1 class="fastui-heading">${esc(title)}</h1>${details ? `<p>${esc(details)}</p>` : ""}</div>
    <div class="tools">${actions}</div></header>`;
export const projectUrl = (id, tab = "overview") => `#project/${id}/${tab}`;

export function statusOf(row) {
  if (row.attention) return row.attention;
  if (row.status !== "finished") return row.status;
  if (row.baseline === null || row.result === null) return "missing";
  return row.confirmed ? "confirmed" : "unchecked";
}

export const input = (title, name, value = "", hint = "", optional = false, max = 100, type = "text") =>
  `<label class="fastui-field">${title}<input class="fastui-input" name="${name}" value="${esc(value)}" type="${type}" placeholder="${esc(hint)}"
    maxlength="${max}" ${optional ? "" : "required"}></label>`;
export const area = (title, name, value = "", hint = "", optional = false, max = 800) =>
  `<label class="fastui-field">${title}<textarea class="fastui-textarea" rows="3" name="${name}" placeholder="${esc(hint)}" maxlength="${max}"
    ${optional ? "" : "required"}>${esc(value)}</textarea></label>`;
export const option = (value, title, selected) =>
  `<option value="${esc(value)}" ${value === selected ? "selected" : ""}>${esc(title)}</option>`;
export const select = (title, name, options) =>
  `<label class="fastui-field">${esc(title)}<select class="fastui-select" aria-label="${esc(title)}"
    required name="${name}">${options}</select></label>`;
export const checkList = (title, name, rows, ids = []) => rows.length ? `<fieldset class="fastui-fieldset"><legend class="fastui-legend">${title}</legend>
   ${rows.map(row => `<label class="fastui-field pick"><input class="fastui-input" type="checkbox" name="${name}" value="${esc(row.id)}"
    ${ids.includes(row.id) ? "checked" : ""}>${esc(row.title)} ${badge(row.status)}</label>`).join("")}</fieldset>` : "";
