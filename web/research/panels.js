import {badge, button, byId, card, empty, esc, heading, icon, inProject, link, projectUrl,
        roleIcon, segments, statusOf, when} from "./common.js";

export const nav = {overview: "研究总览", inbox: "待我处理", agents: "Agent 库", experiments: "实验监控", reports: "进展报告"};
const tabs = {overview: "概览", work: "任务与分工", trials: "实验", evidence: "证据与文稿", history: "记录"};

function pending(data, id = "") {
  const todo = [];
  for (const job of inProject(data.assignments, id)) {
    const needsCheck = job.reviewer && !byId(data.attempts, job.attempt)?.check?.text;
    const label = {review: needsCheck ? "请求指定复核" : "复核交付物",
      failed: "处理执行失败", returned: "处理退回意见"}[job.status];
    if (label) todo.push({...job, cmd: "job", detail: job.agent.name, label});
  }
  for (const row of inProject(data.experiments, id)) {
    const status = statusOf(row);
    const label = {unchecked: "核对配对结果", missing: "确认缺失项", failed: "查看失败原因",
      unknown: "核对运行状态", silent: "检查实验回传", expired: "重新签发回传凭据"}[status];
    if (label) todo.push({...row, status, label, title: `${row.group} · ${row.metric}`, detail: row.protocol, cmd: "trial"});
  }
  return todo.sort((a, b) => a.updated.localeCompare(b.updated));
}

export function navigation(data, page, id) {
  const count = pending(data).length;
  const items = Object.entries(nav).map(([key, name]) =>
    `<a class="fastui-list-row nav-item" href="#${key}" ${key === page ? 'aria-current="page"' : ""}>
      ${icon(key)}<span>${name}</span>${key === "inbox" && count ? `<small class="fastui-badge">${count}</small>` : ""}</a>`);
  document.querySelector("#nav").innerHTML = items.join("");
  document.querySelector("#projects").innerHTML =
    `<div class="rail-title">我的课题 ${button("new-project", icon("plus"), "", "icon")}</div>` +
    data.projects.map((p, index) => `<a class="fastui-list-row nav-item hue-${index % 4}" href="${projectUrl(p.id)}"
    ${p.id === id ? 'aria-current="page"' : ""}>${icon("folder")}<span>${esc(p.title)}</span></a>`).join("");
  document.querySelector(".rail .back").innerHTML = icon("code") + "代码任务";
  document.querySelector("#crumb").innerHTML = page === "project"
    ? `<a class="fastui-link" href="#overview">我的课题</a>　/　${esc(byId(data.projects, id)?.title)}`
    : `科研工作台　/　<strong>${esc(nav[page])}</strong>`;
}

function inboxRows(data, items, compact = false) {
  return items.map(item => `<button type="button" class="fastui-list-row line" data-cmd="${item.cmd}" data-id="${item.id}">
      <span class="line-icon">${icon(item.cmd === "trial" ? "experiments" : "agents")}</span>
      <span class="grow"><b>${esc(item.title)}</b>
      <small>${esc(compact ? item.detail : byId(data.projects, item.project)?.title)} · ${item.label}</small></span>
      ${compact ? icon("arrow") : badge(item.status)}</button>`).join("") || empty("目前没有需要你决定的事项。");
}

export function inbox(data) {
  const items = pending(data);
  return heading("待我处理", `${items.length} 项待决定，按等待时间排列`, "") + card("需要你的决定", inboxRows(data, items));
}

function timeline(data, id, limit) {
  const events = inProject(data.events, id).slice(0, limit);
  return events.map(row => `<div class="fastui-list-row line event">
    <time>${when(row.updated)}</time><span>${esc(id ? "" : (byId(data.projects, row.project)?.title || "Agent 库") + " · ")}${esc(row.message)}</span>
    </div>`).join("") || empty("后续的分工和结果会记录在这里。");
}

function nextMove(data, project) {
  const jobs = inProject(data.assignments, project.id);
  const trials = inProject(data.experiments, project.id);
  const item = pending(data, project.id)[0];
  if (item) return [item.label, "我", item.status];
  const running = jobs.find(row => row.status === "running");
  if (running) {
    const checking = byId(data.attempts, running.attempt)?.status === "checking";
    return [running.title, checking ? running.reviewer.name : running.agent.name, checking ? "checking" : "running"];
  }
  const active = trials.find(row => ["running", "queued"].includes(row.status));
  if (active) return [`跟踪 ${active.group}`, data.reporters[active.id] ? "回传程序" : "我", active.status];
  const ready = jobs.find(row => row.status === "ready");
  if (ready) return [`派发 · ${ready.title}`, "我", "ready"];
  if (jobs.some(j => j.status === "paused")) return ["核对暂停原因", "我", "paused"];
  if (jobs.some(j => j.status === "waiting")) return ["核对前置任务", "我", "waiting"];
  if (jobs.some(j => j.status === "accepted")) return ["整理进展", "我", "accepted"];
  return ["安排下一步", "我", "pending"];
}

function overviewTable(data, filter) {
  return data.projects.map((p, index) => {
    const [next, who, status] = nextMove(data, p);
    if (filter === "inbox" && !pending(data, p.id).length) return "";
    if (filter === "running" && !inProject([...data.assignments, ...data.experiments], p.id)
      .some(row => ["queued", "running"].includes(statusOf(row)))) return "";
    const last = data.events.find(event => event.project === p.id);
    const trials = inProject(data.experiments, p.id);
    const progress = trials.find(row => statusOf(row) === "running" && row.progress);
    const change = progress?.progress || (trials.length ? `${trials.filter(row => row.confirmed).length} / ${trials.length} 组已核对` : last?.message);
    return `<a href="${projectUrl(p.id)}" class="fastui-list-row grid-row project-row hue-${index % 4}">
      <b>${icon("folder", 19)}<span>${esc(p.title)}</span></b><span>${esc(change || p.question)}
      <small>${when(progress?.observed || progress?.updated || last?.updated || p.updated)}</small></span><span>${esc(next)}</span>
      <span>${esc(who)}</span>${badge(status)}</a>`;
  }).join("");
}

export function overview(data, filter) {
  const items = pending(data);
  const first = items[0];
  const add = button("new-project", icon("plus") + "新建课题", "", "primary");
  const top = heading("研究总览", `${data.projects.length} 个课题　·　${items.length} 项待你决定`,
    link("#reports", icon("reports") + "预览周报") + add);
  if (!data.projects.length) {
    return top + `<section class="fastui-card welcome"><div class="fastui-card-body">
      <div class="welcome-icon">${icon("experiments", 33)}</div>
      <h2 class="fastui-heading">从一个研究问题开始</h2><p>建好课题，就能分配任务、登记实验、核对证据。无需关联代码仓库。</p>
      ${button("new-project", "创建第一个课题", "", "primary")}</div></section>` +
      card("准备好的研究角色", `<div class="role-strip">${Object.entries(data.roles).map(([id, [role,, output]]) =>
        `<button type="button" class="fastui-asset-card" data-cmd="browse-agents">
        <span class="fastui-asset-preview" aria-hidden="true">${roleIcon(id, 22)}</span>
        <b class="fastui-asset-label">${esc(role)}</b><small class="fastui-asset-description">${esc(output)}</small></button>`).join("")}</div>`);
  }
  const alert = first ? `<section class="fastui-alert fastui-tone-warning decision">${icon("alert", 22)}
    <div class="grow"><b>${esc(byId(data.projects, first.project)?.title)} · ${first.label}</b>
    <small>${esc(first.title)}　·　${esc(first.detail)}</small></div>
    ${button(first.cmd, "查看依据" + icon("arrow"), first.id, "quiet")}</section>` : "";
  const headers = ["课题", "最近进展", "下一步", "由谁处理", "状态"];
  const filters = segments("课题筛选", "filter", [["all", "全部"], ["inbox", "待处理"], ["running", "进行中"]], filter);
  const table = card("我的课题", `<div class="grid-row project-row titles">${headers.map(t => `<span>${t}</span>`).join("")}</div>` +
    (overviewTable(data, filter) || empty("当前筛选下没有课题。")), filters);
  return top + alert + table + `<div class="split">
    ${card("近期进展", timeline(data, "", 6))}
    ${card("分工动态", jobRows(data.assignments.slice(0, 5)), link("#agents", "Agent 库" + icon("arrow"), "quiet"))}</div>`;
}

export function jobRows(jobs) {
  return jobs.map(row => `<button type="button" class="fastui-list-row line" data-cmd="job" data-id="${row.id}">
    <span class="line-icon violet">${roleIcon(row.agent.role)}</span>
    <span class="grow"><b>${esc(row.title)}</b><small>${esc(row.agent.name)} · ${esc(row.output)}</small></span>${badge(row.status)}
    </button>`).join("") || empty("还没有委派。可按需要分给不同的 Agent。");
}

export function projectPanel(data, p, tab, detail) {
  const top = heading(p.question, p.title, button("edit-project", "编辑课题", p.id) +
    button("assign", icon("plus") + "新增委派", p.id, "primary"));
  if (!Object.hasOwn(tabs, tab)) tab = "overview";
  const links = `<div class="fastui-tabs tabs" role="tablist" aria-label="课题页签">${Object.entries(tabs).map(([key, title]) =>
    `<span class="fastui-tab-item" role="presentation">
       <button type="button" class="fastui-tab" role="tab" id="tab-${key}" data-tab-url="${projectUrl(p.id, key)}"
         aria-controls="panel-${key}" aria-selected="${key === tab}" tabindex="${key === tab ? 0 : -1}">
         <span class="fastui-tab-label">${title}</span></button></span>`).join("")}</div>`;
  const view = body => top + links + Object.keys(tabs).map(key =>
    `<div role="tabpanel" class="tab-panel" id="panel-${key}" aria-labelledby="tab-${key}"
      tabindex="0" ${key === tab ? "" : "hidden"}>${key === tab ? body : ""}</div>`).join("");
  const jobs = inProject(data.assignments, p.id);
  if (tab === "history") return view(card("课题记录", timeline(data, p.id, 200)));
  if (tab !== "overview") return view(detail(tab, jobs));
  const trials = inProject(data.experiments, p.id);
  const total = trials.length || jobs.length;
  const checked = trials.length ? trials.filter(row => row.confirmed).length : jobs.filter(row => row.status === "accepted").length;
  const progress = trials.length ? `已核对 ${checked} / ${total} 组配对结果` : `已通过 ${checked} / ${total} 项委派`;
  const next = nextMove(data, p);
  const code = p.taskIds.map(key => byId(data.codeTasks, key)).filter(Boolean);
  const codeCard = !code.length ? "" : card("关联代码任务", code.map(row =>
    `<a class="fastui-list-row line" href="/?task=${row.id}"><span class="grow">${esc(row.title)}</span>${badge(row.status)}${icon("arrow")}</a>`).join(""));
  return view(`<div class="split">
      <div class="stack">
        <section class="fastui-card sheet focus"><div class="fastui-card-body">
          <small>本轮进展</small><h2 class="fastui-heading" id="progress-label">${progress}</h2>
          ${total ? `<progress class="fastui-progress" aria-labelledby="progress-label" max="${total}" value="${checked}"></progress>` : ""}
          <p>下一步　${esc(next[0])}　·　${esc(next[1])}</p></div>
          <div class="fastui-card-footer tools">${button("new-trial", "登记实验", p.id)}${button("new-source", "添加文献", p.id)}
          ${link(projectUrl(p.id, "trials"), "查看结果" + icon("arrow"), "quiet")}</div></section>
        ${card("任务与分工", jobRows(jobs.slice(0, 6)), link(projectUrl(p.id, "work"), "全部分工" + icon("arrow"), "quiet"))}
        ${codeCard}${detail("summary", jobs)}
      </div>
      <div class="stack">${card("待我处理", inboxRows(data, pending(data, p.id), true))}${card("最近动态", timeline(data, p.id, 6))}</div>
    </div>`);
}
