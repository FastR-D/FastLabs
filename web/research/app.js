import {disposeSelect, enhanceSelect, syncDialog, tabNavigationIndex} from "/fastui/index.js";
import {area, button, byId, checkList, empty, esc, icon, input, labels, projectUrl, when} from "./common.js";
import {inbox, navigation, nav, overview, projectPanel} from "./panels.js";
import {delegation, library, workPanel} from "./delegation.js";
import {experimentAction, monitor, trials} from "./experiments.js";
import {evidence, report, sourceAction} from "./records.js";

const main = document.getElementById("main-content");
const editor = document.getElementById("editor");
let data, previous = "", csrf = "", refreshing, filter = "all";
let editorData;
let archived = false, byRole = false;
let days = 7;

function notice(text) {
  const message = document.createElement("div");
  message.className = "fastui-alert fastui-tone-danger toast";
  message.textContent = text;
  document.getElementById("notices").append(message);
  setTimeout(() => message.remove(), 3600);
}

async function request(path = "", body) {
  const response = await fetch("/api/research" + path, body ? {
    method: "POST", headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf},
    body: JSON.stringify(body),
  } : {cache: "no-store"});
  const value = await response.json();
  if (!response.ok) {
    if (response.status === 401) location.reload();
    throw new Error(value.error || "请求失败，请刷新后重试。");
  }
  return value;
}

function render() {
  if (!data) return;
  const [page = "overview", id, tab = "overview"] = (location.hash.slice(1) || "overview").split("/");
  const project = byId(data.projects, id);
  navigation(data, page, project?.id);
  let content;
  if (page === "project" && project) {
    content = projectPanel(data, project, tab, (key, jobs) => {
      if (key === "work") return workPanel(data, jobs, byRole);
      if (key === "evidence") return evidence(data, project);
      return trials(data, project, key === "summary");
    });
  } else if (page === "overview") content = overview(data, filter);
  else if (page === "agents") content = library(data, archived);
  else if (page === "experiments") content = monitor(data, filter);
  else if (page === "reports") content = report(data, days);
  else if (page === "inbox") content = inbox(data);
  else content = empty("没有找到该页面。");
  document.title = (project?.title || nav[page] || "科研工作台") + " · FastLab";
  main.innerHTML = content;
  main.removeAttribute("aria-busy");
  const add = document.querySelector(".rail-title button");
  if (add) add.setAttribute("aria-label", "快速创建课题");
}

async function refresh(force = false) {
  if (refreshing) {
    if (!force) return;
    await refreshing.catch(() => {});
  }
  const synced = document.querySelector("#synced");
  refreshing = request().then(next => {
    const signature = JSON.stringify(next);
    if (force || signature !== previous) {
      data = next;
      previous = signature;
      render();
    }
    synced.textContent = "已同步 " + new Date().toLocaleTimeString("zh-CN", {hour12: false});
  }).catch(error => {
    synced.textContent = data ? "同步中断 · 保留上次记录" : "未同步";
    throw error;
  }).finally(() => { refreshing = null; });
  return refreshing;
}

// A write may finish after Escape, navigation, or another dialog replacing this form.
const currentForm = () => editor.open ? editor.querySelector("form") : null;

async function save(path, body, onSaved, {beforeRefresh = false} = {}) {
  const form = currentForm();
  const result = await request("/" + path, body);
  const stillOpen = () => form && form === currentForm();
  // A one-time receipt must not depend on a second request succeeding.
  if (beforeRefresh && stillOpen()) onSaved(result);
  try {
    await refresh(true);
  } catch {
    if (stillOpen()) syncDialog(editor, false);
    notice("已保存，但同步中断。请刷新查看最新记录，无需重复提交。");
    return;
  }
  if (!beforeRefresh && stillOpen()) return onSaved?.(result);
}

function clearEditor() {
  editorData = null;
  editor.querySelectorAll(".fastui-select").forEach(disposeSelect);
  editor.replaceChildren();
}

editor.addEventListener("close", () => {
  if (!editor.open) clearEditor();
});

function dialog(snapshot, title, html, submit, label = "保存", {footer = "", danger = false} = {}) {
  clearEditor();
  // Keep every step of a decision on the snapshot that the user actually saw.
  editorData = snapshot;
  editor.innerHTML = `<header><h2 class="fastui-heading" id="dialog-title">${esc(title)}</h2>
      <button class="fastui-button fastui-button--icon" type="button" aria-label="关闭" data-cmd="close">${icon("close")}</button></header>
    <form id="editor-body" class="fastui-modal-body form-stack">${html}<p role="alert" class="fastui-alert fastui-tone-danger error"></p></form>
    <footer>${footer}${submit ? `${button("close", "取消")}
      <button class="fastui-button ${danger ? "fastui-button--danger" : "fastui-button--primary"}"
        type="submit" form="editor-body">${esc(label)}</button>` : ""}</footer>`;
  const form = editor.querySelector("form");
  form.querySelectorAll(".fastui-select").forEach(enhanceSelect);
  form.onsubmit = async event => {
    event.preventDefault();
    if (!submit || form.getAttribute("aria-busy") === "true") return;
    const fields = new FormData(form);
    form.setAttribute("aria-busy", "true");
    // Freeze the submitted values while waiting, without unlocking role-specific fields on error.
    const controls = editor.querySelectorAll(":is(button, input, select, textarea):enabled");
    controls.forEach(control => control.disabled = true);
    try {
      const result = await submit(Object.fromEntries(fields), fields);
      if (form.isConnected && result !== false) syncDialog(editor, false);
    } catch (error) {
      form.querySelector(".error").textContent = error.message;
      form.querySelector(".error").scrollIntoView({block: "nearest"});
    } finally {
      form.removeAttribute("aria-busy");
      controls.forEach(control => control.disabled = false);
    }
  };
  syncDialog(editor, true);
  const first = form.querySelector("input:enabled, select:enabled, textarea:enabled");
  (first || editor.querySelector("header button")).focus({preventScroll: true});
  editor.scrollTop = 0;
  return form;
}

function projectForm(p) {
  dialog(data, p ? "编辑课题" : "新建课题",
    input("课题名称", "title", p?.title, "例如　长文问答", false, 80) +
    area("研究问题", "question", p?.question, "这轮实验想回答什么问题？") +
    (p ? '<p class="hint">更改研究问题会让依赖原问题的成果重新进入复核流程。</p>' : "") +
    checkList("关联代码任务（可选）", "taskIds", data.codeTasks, p?.taskIds),
    (body, form) => save(p ? `projects/${p.id}` : "projects", {
      ...body, taskIds: form.getAll("taskIds"), version: p?.version,
    }, result => { location.hash = projectUrl(result.id); }), p ? "保存" : "创建课题");
}

async function action(cmd, id, snapshot = data) {
  if (cmd === "revision") {
    const form = currentForm();
    const route = location.hash;
    const row = await request("/versions/" + id);
    if (currentForm() !== form || route !== location.hash) return;
    const [kind, itemId] = id.split("@")[0].split("/");
    const latest = byId(data[kind], itemId)?.version || row.version;
    const fields = {question: "研究问题", description: "职责说明", instructions: "工作指令",
      skills: "Skills", protocol: "比较口径", metric: "指标", baseline: "基线", result: "实验值",
      progress: "运行进度", source: "来源", link: "原文", locator: "位置", finding: "发现与局限",
      acceptance: "验收要求", text: "交付物", reason: "说明"};
    const lines = Object.entries(fields).filter(([key]) => key in row && row[key] !== "")
      .map(([key, text]) => `<div><b>${text}</b><pre>${esc(row[key] ?? "缺失")}</pre></div>`);
    const move = (n, text) => button("revision", text, `${kind}/${itemId}@${n}`);
    return dialog(data, (row.name || row.title || row.group || row.agent?.name) + " · v" + row.version,
      `<small>${when(row.updated)}　${row.version === latest ? "当前版本" : "历史快照"}
      ${esc(labels[row.status] || "")} ${row.confirmed ? "已核对" : ""}</small>` + lines.join(""), null, "",
      {footer: (row.version > 1 ? move(row.version - 1, "上一版") : "") +
        (row.version < latest ? move(row.version + 1, "下一版") : "")});
  }
  if (cmd === "refresh") return refresh(true);
  if (cmd === "browse-agents") { archived = false; location.hash = "agents"; return; }
  if (cmd === "close") return syncDialog(editor, false);
  if (cmd === "new-project") return projectForm();
  if (cmd === "edit-project") return projectForm(byId(data.projects, id));
  if (cmd === "filter") { filter = id; render(); return; }
  if (cmd === "toggle-archive") { archived = !archived; render(); return; }
  if (cmd === "group") { byRole = !byRole; render(); return; }
  if (cmd === "range") { days = Number(id); render(); return; }
  if (cmd === "download") return report(data, days, true);
  const ctx = {data: snapshot, dialog: dialog.bind(null, snapshot), save};
  if (["new-source", "edit-source", "confirm-source", "search"].includes(cmd)) {
    return sourceAction(ctx, cmd, id);
  }
  if (["csv", "new-trial", "trial", "edit-trial", "confirm-trial", "grant", "revoke"].includes(cmd)) {
    return experimentAction({...ctx, close: () => syncDialog(editor, false)}, cmd, id);
  }
  return delegation({...ctx, showJob: jobId => action("job", jobId)}, cmd, id);
}

main.addEventListener("keydown", event => {
  if (!event.target.matches(".fastui-tab")) return;
  const tabs = Array.from(main.querySelectorAll(".fastui-tab"));
  const index = tabNavigationIndex(event.key, tabs.indexOf(event.target), tabs, main.matches(":dir(rtl)"));
  if (index < 0) return;
  event.preventDefault();
  tabs[index].click();
});

document.addEventListener("click", async event => {
  const tab = event.target.closest("[data-tab-url]");
  if (tab) {
    tab.focus({preventScroll: true});
    location.hash = tab.dataset.tabUrl;
    return;
  }
  const target = event.target.closest('#editor a[href^="#"]');
  if (target && target.hash === location.hash) syncDialog(editor, false);
  const trigger = event.target.closest("[data-cmd]");
  if (!trigger || trigger.disabled || trigger.hasAttribute("aria-busy")) return;
  const form = currentForm();
  trigger.setAttribute("aria-busy", "true");
  try {
    await action(trigger.dataset.cmd, trigger.dataset.id, editor.contains(trigger) ? editorData : data);
    if (trigger.classList.contains("fastui-segment")) {
      main.querySelector(".fastui-segment[aria-pressed=true]")?.focus({preventScroll: true});
    }
  } catch (error) {
    if (form && form === currentForm()) form.querySelector(".error").textContent = error.message;
    else notice(error.message);
  } finally { trigger.removeAttribute("aria-busy"); }
});
window.addEventListener("hashchange", () => {
  const switchingTabs = document.activeElement?.matches(".fastui-tab");
  syncDialog(editor, false);
  filter = "all";
  render();
  const selected = main.querySelector(".fastui-tab[aria-selected=true]");
  if (switchingTabs && selected) {
    selected.focus({preventScroll: true});
    selected.scrollIntoView({block: "nearest", inline: "nearest"});
  } else {
    main.focus({preventScroll: true});
    window.scrollTo(0, 0);
  }
});

async function start() {
  try {
    if (!await window.fastlabAccountsReady) return;
    csrf = window.fastlabAccount?.csrf || (await (await fetch("/api/fastcas/status")).json()).csrf;
    document.querySelector(".sync button").innerHTML = icon("refresh", 15) + "刷新";
    await refresh(true);
    setInterval(() => {
      if (document.hidden || window.getSelection()?.toString()) return;
      const live = editor.querySelector("form[data-follow-job]");
      if (document.querySelector("dialog[open]") && (!editor.open || !live)) return;
      refresh().then(() => {
        // Never replace an edit form or a decision opened while this request was in flight.
        if (live?.isConnected && editor.open && byId(data.assignments, live.dataset.followJob)?.status !== "running") {
          return action("job", live.dataset.followJob);
        }
      }).catch(() => {});
    }, 15000);
  } catch (error) {
    main.removeAttribute("aria-busy");
    main.innerHTML = empty(error.message);
  }
}
start();
