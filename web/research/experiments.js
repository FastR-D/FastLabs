import {area, badge, button, byId, card, empty, esc, heading, icon, inProject,
        input, labels, link, option, projectUrl, segments, select, statusOf, when} from "./common.js";

const csvHeader = "protocol,metric,group,baseline,result,status,source";
const states = ["queued", "running", "finished", "failed", "unknown"];
const matches = (a, b) => a.protocol === b.protocol && a.metric === b.metric;
const metric = value => value === null ? '<span class="missing">缺失</span>' : esc(value);

function comparison(data, item, rows) {
  const title = esc(item.protocol) + "　·　" + esc(item.metric);
  const summary = item.mean === null ?
    `<div class="fastui-alert fastui-tone-warning footnote">还缺 ${item.total - item.confirmed} 组核对结果，暂不计算总均值。</div>` :
    `<div class="metrics">
      <div><small>平均差</small><strong>${item.mean}</strong></div>
      <div><small>中位差</small><strong>${item.median}</strong></div>
      <div><small>上升 / 下降</small><strong>${item.positive} / ${item.negative}</strong></div>
      <small>差值为实验值减基线，仅做描述性统计。</small></div>`;
  const header = '<div class="grid-row result-row titles"><span>组别 / 最近观测</span><span>基线</span><span>实验值</span><span>差值</span><span>状态</span></div>';
  return card(title, header + rows.filter(r => matches(r, item)).sort((a, b) =>
    a.group.localeCompare(b.group, "zh-CN", {numeric: true})).map(row =>
    `<button type="button" class="fastui-list-row grid-row result-row" data-cmd="trial" data-id="${row.id}">
      <span><b>${esc(row.group)}</b><small>${when(row.observed || row.updated)} · ${row.observed ? "自动" : "手动"}</small></span>
      <span>${metric(row.baseline)}</span><span>${metric(row.result)}</span>
      <span class="delta">${row.difference === null ? "—" : esc(row.difference)}</span>
      ${badge(statusOf(row))}
    </button>`).join("") + summary,
    `<small>已核对 ${item.confirmed} / ${item.total} 组</small>`);
}

export function trials(data, project, compact = false) {
  const rows = inProject(data.experiments, project.id);
  const groups = inProject(data.comparisons, project.id);
  const controls = `<div class="tools">
    ${button("new-trial", icon("plus") + "登记实验", project.id, "primary")}
    ${button("csv", "导入 CSV", project.id)}</div>`;
  if (compact && !groups.length) return "";
  const tables = groups.map(group => comparison(data, group, rows));
  return compact ? tables[0] : controls + (tables.join("") || card("配对结果", empty("按口径、指标、组别登记基线和实验值。未结束的任务可先留空。")));
}

export function monitor(data, filter) {
  const items = data.experiments.filter(row => {
    const status = statusOf(row);
    if (filter === "active") return ["running", "queued"].includes(status);
    if (filter === "check") return !["running", "queued", "confirmed"].includes(status);
    return true;
  });
  const filters = segments("实验筛选", "filter", [["all", "全部"], ["active", "进行中"], ["check", "需核对"]], filter);
  const rows = items.map(row => `<button type="button" class="fastui-list-row line observe" data-cmd="trial" data-id="${row.id}">
    <span class="line-icon">${icon("experiments")}</span>
    <span class="grow"><b>${esc(row.group)}　·　${esc(byId(data.projects, row.project).title)}</b>
      <small>${esc(row.protocol)} · ${esc(row.metric)}　/　${esc(row.progress || row.source)}</small></span>
    <span class="observe-meta">${when(row.observed || row.updated)}
      <small>${data.reporters[row.id] ? "已启用回传" : row.observed ? "最近回传" : "手工记录"}</small></span>
    ${badge(statusOf(row))}</button>`).join("");
  return heading("实验监控", "按最近观测显示进展。回传超时只提醒核查，保留上次运行状态。", data.projects.length ?
    button("new-trial", icon("plus") + "登记实验", "", "primary") : button("new-project", "新建课题", "", "primary")) +
    card("运行记录", rows || empty("暂无符合条件的实验。登记后可查看单组回传方式。"), filters);
}

function trialForm(ctx, project, row) {
  const {data, dialog, save} = ctx;
  const last = inProject(data.experiments, project)[0] || {};
  const initial = row || (project ? {metric: last.metric, protocol: last.protocol} : {});
  const scope = project ? "" : select("所属课题", "project", data.projects.map(p => option(p.id, p.title)).join(""));
  const contents = scope + (row ?
    `<p>${esc(row.protocol)} · ${esc(row.metric)} · ${esc(row.group)}</p>
     <p class="fastui-alert info">保存会保留原版本，撤销现有回传凭据，重新核对本组及相关成果。</p>` :
    input("比较口径", "protocol", initial.protocol, "数据切分、模型与评分版本", false, 80) +
    `<div class="pair">${input("指标与单位", "metric", initial.metric, "F1 (%)", false, 80)}
    ${input("组别", "group", "", "例如 R03", false, 80)}</div>`) +
    select("运行状态", "status", states.map(s => option(s, labels[s], initial.status)).join("")) +
    `<div class="pair">${input("基线", "baseline", initial.baseline, "缺失留空", true)}
      ${input("实验值", "result", initial.result, "已结束时填写", true)}</div>` +
    '<small>仅已结束的实验保留实验值。重新运行后请填写新结果，历史数值可在旧版本中查看。</small>' +
    input("结果来源", "source", initial.source, "运行编号、文件位置或结果链接", false, 500) +
    input("进度说明（可选）", "progress", initial.progress, "例如 epoch 18/50", true, 400);
  const form = dialog(row ? "更新实验记录" : "登记实验", contents, async body => {
    const projectId = body.project || project;
    delete body.project;
    await save(row ? "experiments/" + row.id : `projects/${projectId}/experiments`,
      {...body, version: row?.version});
    if (project) location.hash = projectUrl(project, "trials");
  }, "保存记录");
  const status = form.elements.namedItem("status");
  const result = form.elements.namedItem("result");
  status.onchange = () => {
    result.disabled = status.value !== "finished";
    if (result.disabled) result.value = "";
  };
  status.onchange();
}

function importCSV(ctx, id) {
  const form = ctx.dialog("导入 CSV", `<p class="fastui-alert info">一行一组，缺失数值留空。比较口径、指标、组别必须唯一。单次最多 300 组，状态可填 ${states.join("、")}。</p>
    <label class="fastui-field">读取本机文件（可选）<input class="fastui-input" type="file" accept=".csv,text/csv" id="upload"></label>
    ${area("CSV 内容", "csv", csvHeader + "\n", "", false, 500000)}
    <small>请保留首行字段顺序。遇到重复组或不合法的数据，整批都不会写入。</small>`,
    body => ctx.save(`projects/${id}/import`, body), "导入记录");
  form.querySelector("#upload").onchange = async event => {
    const file = event.target.files[0];
    if (!file) return;
    if (file.size > 900000) {
      form.querySelector(".error").textContent = "文件过大，请拆分后再导入。";
      return;
    }
    form.elements.namedItem("csv").value = await file.text();
  };
}

function trialDetail(ctx, row) {
  const expires = ctx.data.reporters[row.id];
  const showToken = !["finished", "failed"].includes(row.status);
  const actions = button("edit-trial", "更新记录", row.id) +
    (statusOf(row) === "unchecked" ? button("confirm-trial", "核对结果", row.id, "primary") : "") +
    (showToken ? button("grant", expires ? "重新签发" : "启用回传", row.id, "quiet") : "") +
    (expires ? button("revoke", "撤销回传", row.id, "danger") : "");
  ctx.dialog(row.group + " · " + row.metric, `<div class="tools">${badge(statusOf(row))}${esc(row.protocol)}</div>
    ${row.attention ? `<p class="fastui-alert fastui-tone-warning info">最后状态为${labels[row.status]}。请核实执行端和网络，确认是否需要重新签发凭据。</p>` : ""}
    <div class="caps"><div><small>基线</small><b>${metric(row.baseline)}</b></div><div><small>实验值</small><b>${metric(row.result)}</b></div></div>
    <div><b>结果来源</b><p>${esc(row.source)}</p><small>${esc(row.progress)}</small></div>
    <small>${row.observed ? "最近回传" : "手工记录"}　${when(row.observed || row.updated)}</small>
    ${button("revision", "查看历史版本", "experiments/" + row.id + "@" + row.version, "quiet")}
    ${expires ? `<p>回传凭据有效至 ${when(expires * 1000)}。超过 ${row.silenceMinutes || 30} 分钟没有新观测时提醒。</p>` : ""}
    ${statusOf(row) === "missing" ? '<p class="fastui-alert fastui-tone-warning info">作业已结束，但配对数据不完整。请先核实运行及输出，避免重复提交。</p>' : ""}
    ${link(projectUrl(row.project, "trials"), "查看全部配对结果", "quiet")}`, null, "", {footer: actions});
}

export function experimentAction(ctx, cmd, id) {
  const row = byId(ctx.data.experiments, id);
  if (cmd === "csv") return importCSV(ctx, id);
  if (cmd === "new-trial") return trialForm(ctx, id);
  if (cmd === "trial") return trialDetail(ctx, row);
  if (cmd === "edit-trial") return trialForm(ctx, row.project, row);
  if (cmd === "confirm-trial") return ctx.save("experiments/" + id + "/confirm",
    {version: row.version}).then(() => document.querySelector("#editor").close());
  if (cmd === "grant" || cmd === "revoke") {
    const revoke = cmd === "revoke";
    const message = revoke ? "原凭据立即失效，已保存的结果保留。" :
      "只允许回传本组的状态、进度和最终数值。有效期七天，任务结束后失效。新凭据将替换旧凭据。";
    const interval = revoke ? "" : `<label class="fastui-field">无新观测提醒（分钟）
      <input class="fastui-input" type="number" name="silenceMinutes" min="1" max="10080" required value="${row.silenceMinutes || 30}">
      <small>请按实际更新频率设置。超时后会在面板的“待我处理”中提示。</small></label>`;
    ctx.dialog(revoke ? "撤销回传" : "签发回传凭据", `<p>${message}</p>` + interval, async body => {
      const result = await ctx.save("experiments/" + id + "/reporter",
        {version: row.version, revoke, silenceMinutes: Number(body.silenceMinutes)});
      if (!revoke) {
        ctx.dialog("回传凭据 · 仅显示一次", `<p>将凭据保存为执行端的 FASTLAB_REPORT_TOKEN 环境变量，避免放入代码或日志。</p>
          <textarea class="fastui-textarea" aria-label="回传凭据" readonly>${esc(result.token)}</textarea>
          <p class="hint">回传地址</p><pre>${esc(location.origin)}/api/experiment-observations</pre>
          <p>在执行端设置 FASTLAB_REPORT_URL。远程服务器需能访问该地址，回环地址仅适用于本机。</p>
          <a class="fastui-button" href="/api/research/report-client" download>下载回传工具</a>
          <pre>python report_experiment.py --watch progress.json</pre>`);
      }
    }, revoke ? "确认撤销" : "确认签发", {danger: revoke});
  }
}
