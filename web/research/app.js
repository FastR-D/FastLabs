import {area, button, byId, checkList, empty, esc, icon, input, labels, projectUrl, when} from "./common.js";
import {inbox, navigation, nav, overview, projectPanel} from "./panels.js";
import {delegation, library, workPanel} from "./delegation.js";
import {experimentAction, monitor, trials} from "./experiments.js";
import {evidence, report, sourceAction} from "./records.js";

const main = document.getElementById("main-content");
const editor = document.getElementById("editor");
let data, previous = "", csrf = "", refreshing, filter = "all";
let archived = false, byRole = false;
let days = 7;

function notice(text) {
  const message = document.createElement("div");
  message.className = "toast";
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

async function save(path, body) {
  const result = await request("/" + path, body);
  await refresh(true);
  return result;
}

function dialog(title, html, submit, label = "保存", footer = "") {
  editor.innerHTML = `<form>
    <header><h2 id="dialog-title">${esc(title)}</h2><button class="btn plain" type="button" aria-label="关闭" data-cmd="close">${icon("close")}</button></header>
    <section class="form-stack">${html}<p role="alert" class="error"></p></section>
    <footer>${footer}${submit ? `<button type="button" data-cmd="close" class="btn">取消</button>
      <button class="btn primary" type="submit">${esc(label)}</button>` : ""}</footer>
    </form>`;
  const form = editor.querySelector("form");
  form.onsubmit = async event => {
    event.preventDefault();
    if (!submit || form.getAttribute("aria-busy") === "true") return;
    const fields = new FormData(form);
    form.setAttribute("aria-busy", "true");
    form.querySelectorAll("button").forEach(b => b.disabled = true);
    try {
      const result = await submit(Object.fromEntries(fields), fields);
      if (form.isConnected && result !== false) editor.close();
    } catch (error) {
      form.querySelector(".error").textContent = error.message;
      form.querySelector(".error").scrollIntoView({block: "nearest"});
    } finally {
      form.removeAttribute("aria-busy");
      form.querySelectorAll("button").forEach(b => b.disabled = false);
    }
  };
  if (!editor.open) editor.showModal();
  editor.scrollTop = 0;
  return form;
}

function projectForm(p) {
  dialog(p ? "编辑课题" : "新建课题",
    input("课题名称", "title", p?.title, "例如　长文问答", false, 80) +
    area("研究问题", "question", p?.question, "这轮实验想回答什么问题？") +
    (p ? '<p class="hint">更改研究问题会让依赖原问题的成果重新进入复核流程。</p>' : "") +
    checkList("关联代码任务（可选）", "taskIds", data.codeTasks, p?.taskIds),
    async (body, form) => {
      const result = await save(p ? `projects/${p.id}` : "projects", {
        ...body, taskIds: form.getAll("taskIds"), version: p?.version,
      });
      location.hash = projectUrl(result.id);
    }, p ? "保存" : "创建课题");
}

async function action(cmd, id) {
  if (cmd === "revision") {
    const row = await request("/versions/" + id);
    const [kind, itemId] = id.split("@")[0].split("/");
    const latest = byId(data[kind], itemId)?.version || row.version;
    const fields = {question: "研究问题", description: "职责说明", instructions: "工作指令",
      skills: "Skills", protocol: "比较口径", metric: "指标", baseline: "基线", result: "实验值",
      progress: "运行进度", source: "来源", link: "原文", locator: "位置", finding: "发现与局限",
      acceptance: "验收要求", text: "交付物", reason: "说明"};
    const lines = Object.entries(fields).filter(([key]) => key in row && row[key] !== "")
      .map(([key, text]) => `<div><b>${text}</b><pre>${esc(row[key] ?? "缺失")}</pre></div>`);
    const move = (n, text) => button("revision", text, `${kind}/${itemId}@${n}`);
    return dialog((row.name || row.title || row.group || row.agent?.name) + " · v" + row.version,
      `<small>${when(row.updated)}　${row.version === latest ? "当前版本" : "历史快照"}
      ${esc(labels[row.status] || "")} ${row.confirmed ? "已核对" : ""}</small>` + lines.join(""), null, "",
      (row.version > 1 ? move(row.version - 1, "上一版") : "") +
      (row.version < latest ? move(row.version + 1, "下一版") : ""));
  }
  if (cmd === "refresh") return refresh(true);
  if (cmd === "close") return editor.close();
  if (cmd === "new-project") return projectForm();
  if (cmd === "edit-project") return projectForm(byId(data.projects, id));
  if (cmd === "filter") { filter = id; render(); return; }
  if (cmd === "toggle-archive") { archived = !archived; render(); return; }
  if (cmd === "group") { byRole = !byRole; render(); return; }
  if (cmd === "range") { days = Number(id); render(); return; }
  if (cmd === "download") return report(data, days, true);
  if (["new-source", "edit-source", "confirm-source", "search"].includes(cmd)) {
    return sourceAction({data, dialog, save}, cmd, id);
  }
  if (["csv", "new-trial", "trial", "edit-trial", "confirm-trial", "grant", "revoke"].includes(cmd)) {
    return experimentAction({data, dialog, save}, cmd, id);
  }
  const run = async (jobId, promise) => {
    await promise;
    await action("job", jobId);
  };
  return delegation({data, dialog, save, run}, cmd, id);
}

document.addEventListener("click", async event => {
  const target = event.target.closest('#editor a[href^="#"]');
  if (target && target.hash === location.hash) editor.close();
  const trigger = event.target.closest("[data-cmd]");
  if (!trigger || trigger.disabled) return;
  trigger.disabled = true;
  try {
    await action(trigger.dataset.cmd, trigger.dataset.id);
  } catch (error) {
    if (editor.open) editor.querySelector(".error").textContent = error.message;
    else notice(error.message);
  } finally { trigger.disabled = false; }
});
window.addEventListener("hashchange", () => {
  editor.close();
  filter = "all";
  render();
  main.focus({preventScroll: true});
  window.scrollTo(0, 0);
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
  } catch (error) { main.innerHTML = empty(error.message); }
}
start();
