import {area, badge, button, byId, card, checkList, empty, esc, heading, icon, input,
        link, option, projectUrl, roleIcon, select, when} from "./common.js";
import {jobRows} from "./panels.js";

const scope = {
  coordinator: "课题问题、任务标题和状态",
  experiment: "所选实验范围的运行状态、配对数值和来源。前置交付只用于解锁，不读取前置全文",
  analysis: "所选范围内已核对的配对数据，全部核对后可派发。前置交付只用于解锁，不读取前置全文",
  writer: "已定位并核对的文献、已通过的前置分析表",
  literature: "文献候选、原文位置与摘记",
  reviewer: "指定的前置成果与验收要求",
};
const mode = agent => agent.engine === "model" ? "文本模型" : "本地规则";
const candidates = data => data.agents.filter(a => !a.archived && (a.engine !== "model" || data.model));
const modelHint = data => !data.model && data.agents.some(a => !a.archived && a.engine === "model")
  ? "<small>服务端未配置文本模型，当前只能选用本地规则定义。</small>" : "";
const related = (data, id) => data.assignments.filter(j => j.agent.id === id || j.reviewer?.id === id);
const inspector = (title, html, open = false) =>
  `<details class="fastui-inspector-section" ${open ? "open" : ""}><summary>${esc(title)}</summary>
    <div class="fastui-inspector-body">${html}</div></details>`;
const permission = role => `<p class="fastui-alert info"><b>可读</b>　${scope[role]}${["literature", "coordinator"].includes(role) ? "，以及所选前置成果" : ""}。
  <br><b>可交付</b>　仅本次文本草稿。无终端、原始数据写入、资源申请或批准权限。</p>`;
function agentSelect(agents, selected) {
  return select("执行 Agent", "agent", agents.map(a => option(a.id,
    `${a.name} · ${a.role === "coordinator" ? "课题助理" : scopeLabel(a)} · v${a.version}`, selected)).join(""));
}
const scopeLabel = a => ({coordinator: "课题助理", literature: "文献", experiment: "实验",
  writer: "写作", reviewer: "复核", analysis: "分析"})[a.role];

export function library(data, archived) {
  const active = data.agents.filter(a => a.archived === archived);
  const options = button("toggle-archive", archived ? "使用中的定义" : "查看归档") +
    button("new-agent", icon("plus") + "新建 Agent", "", "primary");
  return heading(archived ? "已归档 Agent" : "Agent 库", "管理职责和交付范围。每次委派都会保留当时的版本。", options) +
    `<div class="agent-grid">${active.map(a => {
      const jobs = related(data, a.id).filter(j => !["accepted","cancelled"].includes(j.status));
      return `<article class="fastui-card sheet agent-tile">
        <div class="fastui-card-header agent-title"><span class="line-icon violet">${roleIcon(a.role, 21)}</span>
          <div class="grow"><h2 class="fastui-heading">${esc(a.name)}</h2><small>${scopeLabel(a)}　·　v${a.version}　·　${mode(a)}</small></div></div>
        <div class="fastui-card-body"><p>${esc(a.description)}</p>
        <div class="caps"><div><small>交付物</small><b>${data.roles[a.role][2]}</b></div>
          <div><small>未结束的任务</small><b>${jobs.length} 项</b></div></div></div>
        <div class="fastui-card-footer tools">${button("agent-info", "分工与权限", a.id)}
          ${a.archived ? button("restore", "恢复", a.id, "quiet") :
            button("agent-edit", "编辑", a.id, "quiet") + button("agent-copy", "复制", a.id, "quiet")}
        </div></article>`;
    }).join("")}</div>` + (active.length ? "" : empty("暂时没有符合条件的 Agent。"));
}

export function workPanel(data, jobs, byRole) {
  const toggle = button("group", byRole ? "按任务查看" : "按执行者查看");
  const agents = new Map(jobs.map(job => [job.agent.id, job.agent]));
  const body = byRole ? Array.from(agents.values()).map(a => {
    const rows = jobs.filter(job => job.agent.id === a.id);
    return `<div class="group-title">${esc(a.name)}　·　${rows.length} 项</div>` + jobRows(rows);
  }).join("") : jobs.map(job => {
    const waiting = job.depends.map(id => byId(data.assignments, id))
      .filter(p => p && p.status !== "accepted").map(p => p.title);
    return `<button type="button" class="fastui-list-row grid-row delegation" data-cmd="job" data-id="${job.id}">
      <span><b>${esc(job.title)}</b><small>${esc(waiting.length ? "等待 " + waiting.join("、") : job.reason || job.acceptance)}</small></span>
      <span>${esc(job.agent.name)}<small>v${job.agent.version} · ${mode(job.agent)}</small>
        ${job.reviewer ? `<small>复核　${esc(job.reviewer.name)}</small>` : ""}</span>
      <span>${job.output}</span>${badge(job.status)}</button>`;
  }).join("");
  const titles = !byRole && jobs.length ? '<div class="grid-row delegation titles"><span>任务与前置条件</span><span>执行者</span><span>交付物</span><span>状态</span></div>' : "";
  return card("任务与分工", titles + (body || empty("点击新增委派，为本轮工作选择 Agent 和验收要求。")), toggle) +
    `<p class="hint">每项委派只允许一位当前执行者。前置成果通过后才可派发。所有结论由你确认。</p>`;
}

function agentForm(ctx, agent = {}, copy = false) {
  const {data, dialog, save} = ctx;
  const editing = agent.id && !copy;
  const options = Object.entries(data.roles).map(([key, [name]]) => option(key, name, agent.role)).join("");
  const form = dialog(copy ? "复制 Agent" : editing ? "编辑 Agent" : "新建 Agent",
    input("名称", "name", copy ? agent.name + " 副本" : agent.name, "例如　统计复核员", false, 48) +
    `<div class="pair">${select("适用角色", "role", options)}
      ${select("执行方式", "engine", option("builtin", "本地规则", agent.engine) +
        option("model", "文本模型" + (data.model ? " · " + data.model : " · 未配置"), agent.engine))}</div>` +
    '<div id="scope"></div>' +
    area("职责说明", "description", agent.description, "需要负责什么？", false, 300) +
    inspector("工作指令与 Skills",
      "<small>仅文本模型使用以下指令。本地规则按角色生成固定格式的清单或统计表。</small>" +
      area("工作指令", "instructions", agent.instructions, "仅作为本次模型输入", true, 4000) +
      area("Skills 文本", "skills", agent.skills, "可选，不执行脚本或安装工具", true, 4000), agent.engine === "model"),
    body => save(editing ? "agents/" + agent.id : "agents", {...body, version: editing ? agent.version : undefined}),
    editing ? "保存新版本" : "保存定义");
  const role = form.elements.namedItem("role");
  role.onchange = () => { form.querySelector("#scope").innerHTML = permission(role.value); };
  role.onchange();
}

function assign(ctx, project) {
  const {data, dialog, save} = ctx;
  const agents = candidates(data);
  if (!agents.length) throw new Error("暂无可用执行者，请先在 Agent 库新建或恢复本地规则定义。");
  const parents = data.assignments.filter(j => j.project === project && j.status !== "cancelled");
  const reviewers = agents.filter(a => a.role === "reviewer");
  const comparisons = data.comparisons.filter(c => c.project === project);
  const form = dialog("新增委派", input("任务名称", "title", "", "例如　核对第三组评测") +
    agentSelect(agents) + modelHint(data) + '<div id="assignment-hint"></div>' +
    `<label class="fastui-field" id="comparison-choice">实验范围<select class="fastui-select" aria-label="实验范围" name="comparison">
      <option value="">本课题的所有已登记比较组</option>
      ${comparisons.map(c => option(c.sample, `${c.protocol} · ${c.metric} · ${c.confirmed}/${c.total}`)).join("")}
    </select></label>` +
    `<label class="fastui-field" id="reviewer-choice">通过前复核
      <select class="fastui-select" aria-label="通过前复核" aria-describedby="reviewer-note" name="reviewer">
      <option value="">由我直接复核</option>${reviewers.map(a =>
        option(a.id, `${a.name} · ${mode(a)} · v${a.version}`)).join("")}
    </select><small id="reviewer-note">指定后，必须先取得复核意见才能通过。模型意见仍需你确认。</small></label>` +
    area("验收要求", "acceptance", "", "要交什么，如何确认完整？", false, 600) +
    area("补充说明（可选）", "brief", "", "限定任务范围或说明已知问题", true, 2000) +
    checkList("前置成果（可多选）", "depends", parents),
    (body, fields) => save(`projects/${project}/assignments`, {...body, agentVersion: byId(agents, body.agent).version,
      reviewerVersion: byId(reviewers, body.reviewer)?.version, depends: fields.getAll("depends")},
    () => { location.hash = projectUrl(project, "work"); }), "确认委派");
  const chooser = form.elements.namedItem("agent");
  chooser.onchange = () => {
    const a = byId(agents, chooser.value);
    form.querySelector("#reviewer-choice").hidden = a.role === "reviewer";
    form.elements.namedItem("reviewer").disabled = a.role === "reviewer";
    const scoped = ["analysis", "experiment"].includes(a.role);
    form.querySelector("#comparison-choice").hidden = !scoped;
    form.elements.namedItem("comparison").disabled = !scoped;
    form.querySelector("#assignment-hint").innerHTML = permission(a.role) +
      `<small>${mode(a)}　·　交付${data.roles[a.role][2]}　·　你负责最终复核。保存后等待手动派发。</small>`;
  };
  chooser.onchange();
}

function attemptText(data, row) {
  return `<article class="result-block"><small>${esc(row.agent.name)} v${row.agent.version}
    · ${esc(row.model || "本地规则")} · ${when(row.updated)}</small>
    <pre>${esc(row.text || row.reason || "尚未交付")}</pre>
    ${row.refs.length ? inspector(`输入版本 · ${row.refs.length}`, row.refs.map(ref => {
      const [kind, identifier] = ref.split("/");
      const current = byId(data[kind] || [], identifier.split("@")[0]);
      const label = current?.group || current?.title || current?.agent?.name || kind;
      return button("revision", esc(label) + " · v" + identifier.split("@")[1], ref, "quiet");
    }).join("")) : ""}</article>`;
}

function showJob(ctx, job) {
  const {data, dialog} = ctx;
  const {agent, status, id} = job;
  const latest = byId(data.attempts, job.attempt);
  const old = data.attempts.filter(row => row.job === id && row.id !== job.attempt);
  const parents = job.depends.map(key => byId(data.assignments, key)).filter(Boolean);
  const done = ["accepted", "cancelled"].includes(status);
  const needsReview = status === "review" && job.reviewer && !latest?.check?.text;
  const unavailable = needsReview && job.reviewer.engine === "model" && !data.model;
  const actions = [];
  if (!done) {
    actions.push(button("reassign", "改派", id, "quiet"));
    actions.push(button("cancel", "取消委派", id, "danger"));
    actions.push(status === "paused" ? button("resume", "恢复", id) : button("pause", "暂停", id));
  }
  if (["ready", "returned", "failed"].includes(status)) actions.push(button("run", "派发一次", id, "primary"));
  if (status === "review") {
    actions.push(button("return", "退回", id));
    if (!unavailable) actions.push(needsReview ? button("consult", "请求复核", id, "primary") : button("accept", "通过", id, "primary"));
  }
  const form = dialog(job.title, `<div class="tools">${badge(status)} <b>${esc(agent.name)}</b>
    <small>v${agent.version}　·　${mode(agent)}　·　${job.output}</small></div>
    <div><b>验收要求</b><p>${esc(job.acceptance)}</p>${job.brief ? `<p>${esc(job.brief)}</p>` : ""}</div>
    ${job.comparison ? `<p>限定实验范围　${esc(job.comparison.protocol)} · ${esc(job.comparison.metric)}</p>` : ""}
    ${job.reason ? `<p class="fastui-alert info">${esc(job.reason)}</p>` : ""}
    ${parents.length ? `<section><b>前置任务</b>${jobRows(parents)}</section>` : ""}
    ${latest ? attemptText(data, latest) : ""}
    ${job.reviewer ? `<aside class="fastui-alert info"><b>复核 · ${esc(job.reviewer.name)} v${job.reviewer.version} · ${mode(job.reviewer)}</b>
      <pre>${esc(latest?.check?.text || "复核意见到达后，仍需你作最终确认。")}</pre>
      <small>${unavailable ? "文本模型未配置，请更换为本地规则复核者。无需重新执行原任务。" :
        "不同定义可以使用相同模型。此步骤只提供检查意见。"}</small>
      ${needsReview ? button("replace-reviewer", "更换复核者", id) : ""}</aside>` : ""}
    ${inspector("执行权限与定义快照", permission(agent.role) +
      `<pre>${esc([agent.description, agent.instructions, agent.skills].filter(Boolean).join("\n"))}</pre>`)}
    ${old.length ? inspector(`历史交付 · ${old.length}`, old.map(row =>
      badge(row.status) + attemptText(data, row) +
      (row.check?.text ? `<pre>${esc(row.check.reviewer.name)}　${esc(row.check.text)}</pre>` : "") +
      `<small>${esc(row.reason)}</small>`).join("")) : ""}
    ${link(projectUrl(job.project, "work"), "查看课题分工", "quiet")}`, null, "", {footer: actions.join("")});
  if (job.status === "running") form.dataset.followJob = id;
}

const captions = {pause: "暂停", resume: "恢复", cancel: "取消委派", accept: "通过", return: "退回",
  reassign: "改派", archive: "归档", restore: "恢复"};

export function delegation(ctx, cmd, id) {
  const {data, dialog, save} = ctx;
  const a = byId(data.agents, id);
  if (cmd === "new-agent") return agentForm(ctx);
  if (cmd === "agent-edit" || cmd === "agent-copy") return agentForm(ctx, a, cmd === "agent-copy");
  if (cmd === "assign") return assign(ctx, id);
  if (cmd === "agent-info") {
    const jobs = related(data, id);
    const executions = jobs.filter(j => j.agent.id === id);
    const reviews = jobs.filter(j => j.reviewer?.id === id);
    return dialog(a.name, permission(a.role) + `<pre>${esc([a.description, a.instructions, a.skills].filter(Boolean).join("\n"))}</pre>
      ${button("revision", "查看定义版本", "agents/" + id + "@" + a.version, "quiet")}
      <b>负责执行 · ${executions.length}</b>${jobRows(executions)}
      ${reviews.length ? `<b>指定复核 · ${reviews.length}</b>${jobRows(reviews)}` : ""}`, null, "",
      {footer: a.archived ? button("restore", "恢复", id) : button("archive", "归档", id, "danger") + button("agent-edit", "编辑", id)});
  }
  if (cmd === "archive" || cmd === "restore") {
    return dialog(captions[cmd] + "定义", `<p>${esc(a.name)} · v${a.version}</p>
      <p>归档后不能用于新的委派，已发出的任务仍保留原版本。</p>`,
      () => save(`agents/${id}/${cmd}`, {version: a.version}), "确认" + captions[cmd], {danger: cmd === "archive"});
  }
  const job = byId(data.assignments, id);
  if (!job) return;
  if (cmd === "job") return showJob(ctx, job);
  const path = `assignments/${id}/${cmd}`;
  const update = fields => save(path, {version: job.version, ...fields});
  if (cmd === "run" || cmd === "consult") {
    const actor = cmd === "consult" ? job.reviewer : job.agent;
    const dispatch = allowModel => save(path, {version: job.version, allowModel}, () => ctx.showJob(id));
    if (actor.engine === "builtin") return dispatch(false);
    if (!data.model) throw new Error("服务端尚未启用文本模型。可改派至同一职责的本地规则版本。");
    return dialog("确认发送给文本模型", `<p>模型 · ${esc(data.model)}</p>${permission(actor.role)}
      <p>将发送研究问题、上述材料、任务说明、复核意见与角色指令。只授权一次请求，已发出的请求无法收回。</p>`,
      () => dispatch(true), "发送并派发一次");
  }
  if (cmd === "replace-reviewer") {
    const options = candidates(data).filter(a => a.role === "reviewer" && a.id !== job.agent.id &&
      (a.id !== job.reviewer.id || a.version !== job.reviewer.version));
    if (!options.length) throw new Error("请先在 Agent 库新建或恢复另一份可用的复核定义。");
    return dialog("更换复核者", select("新复核者", "reviewer", options.map(a =>
      option(a.id, `${a.name} · ${mode(a)} · v${a.version}`)).join("")) + modelHint(data) +
      "<p>保留本次交付和历史记录。更换后需请求新复核者给出意见，再由你确认。</p>",
      body => update({...body, reviewerVersion: byId(options, body.reviewer).version}), "确认更换");
  }
  if (cmd === "reassign") {
    const valid = candidates(data).filter(item => item.role === job.agent.role && item.id !== job.reviewer?.id);
    if (!valid.length) throw new Error("请先新建或恢复相同职责的 Agent。");
    return dialog("改派任务", agentSelect(valid, job.agent.id) + modelHint(data) +
      "<p>可选择同一角色的新版本。撤回原交付资格，保留历史，需重新派发。</p>", body =>
      update({...body, agentVersion: byId(valid, body.agent).version}), "确认改派");
  }
  if (!captions[cmd]) return;
  const review = ["return", "accept"].includes(cmd);
  const intro = review ? "仅对当前版本有效，意见会保存在记录中。" :
    "此操作只影响当前委派。已发送的模型请求可能继续运行，撤回后的响应不会写入。";
  return dialog(captions[cmd] + " · " + job.title, `<p>${intro}</p>` +
    (review ? area("复核意见", "reason", "", "写明依据或需要补充的内容") : ""),
    update, "确认" + captions[cmd], {danger: cmd === "cancel"});
}
