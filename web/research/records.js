import {area, badge, button, byId, card, empty, esc, heading, icon, inProject, input,
        link, projectUrl, statusOf, labels, when} from "./common.js";

export function evidence(data, p) {
  const sources = inProject(data.sources, p.id);
  const drafts = inProject(data.assignments, p.id).filter(j => j.agent.role === "writer" && j.attempt);
  const entries = sources.map(row => `<article class="source">
    <div class="tools">${badge(row.confirmed ? "confirmed" : "unchecked")}
      <b>${esc(row.title)}</b></div>
    <p>${esc(row.finding || "尚未登记发现")}</p>
    <small>${esc(row.locator || "尚未定位原文")}</small>
    <div class="tools"><a class="btn" href="${esc(row.link)}" rel="noopener noreferrer" target="_blank">打开原文</a>
    ${button("edit-source", "编辑", row.id, "plain")}
    ${row.confirmed ? "" : button("confirm-source", "核对原文", row.id, "plain")}</div></article>`).join("");
  return `<div class="tools">${button("new-source", icon("plus") + "添加文献", p.id, "primary")}
    ${button("search", icon("search") + "检索文献", p.id)}</div>
    <div class="split">${card("文献与证据", entries || empty("添加原文链接、页码和发现。未经核对的材料不会进入写作。"))}
    ${card("文稿草案", drafts.map(d => `<button class="line" data-cmd="job" data-id="${d.id}">
      <span class="grow"><b>${esc(d.title)}</b><small>${esc(d.agent.name)}</small></span>${badge(d.status)}</button>`).join("")
      || empty("将写作任务交给 Agent，草稿会保存在这里。"), button("assign", "新增委派", p.id, "plain"))}</div>`;
}

export function sourceAction(ctx, cmd, id) {
  const row = byId(ctx.data.sources, id);
  if (cmd === "confirm-source") {
    return ctx.dialog("核对原文", `<b>${esc(row.title)}</b><p>${esc(row.locator || "请先编辑并补充原文位置。")}</p>
      <p>${esc(row.finding)}</p><a class="btn" href="${esc(row.link)}" rel="noopener noreferrer" target="_blank">打开原文核查</a>`,
      () => ctx.save("sources/" + id + "/confirm", {version: row.version}), "确认已核对");
  }
  if (cmd === "search") {
    return ctx.dialog("检索文献", input("公开检索词", "query", "", "请输入关键词，不要填入私有实验数据", false, 300) +
      "<small>只在你点击后，使用新标签页打开 Semantic Scholar 搜索结果。选中论文后可回到本页登记。</small>",
      body => window.open("https://www.semanticscholar.org/search?q=" + encodeURIComponent(body.query.trim()),
                          "_blank", "noopener,noreferrer"), "打开公开检索");
  }
  ctx.dialog(row ? "编辑文献" : "添加文献", input("文献标题", "title", row?.title, "", false, 300) +
    input("原文链接", "link", row?.link, "https://doi.org/…", false, 1000, "url") +
    input("原文位置", "locator", row?.locator, "页码、图表或章节", true, 200) +
    area("发现与局限", "finding", row?.finding, "描述对当前问题的支持、反证或适用范围", true, 2000) +
    (row ? '<p class="hint">保存后需要重新核对本文及受影响的交付物。</p>' : ""),
    async body => {
      await ctx.save(row ? "sources/" + id : `projects/${id}/sources`, {...body, version: row?.version});
      location.hash = projectUrl(row?.project || id, "evidence");
    }, "保存文献");
}

// Markdown is a plain-text export. Escape untrusted markup, including in model replies.
const markdown = value => String(value ?? "").replace(/([\\\u0060*_{}[\]()#!|>~])/g, "\\$1")
  .replace(/</g, "&lt;").replace(/\r?\n/g, "\n  ");

function sections(data, project, days) {
  const start = new Date();
  start.setHours(0, 0, 0, 0);
  start.setDate(start.getDate() - days + 1);
  const id = project.id;
  const events = inProject(data.events, id).filter(event => new Date(event.updated) >= start);
  const rows = inProject(data.experiments, id);
  const jobs = inProject(data.assignments, id);
  const complete = jobs.filter(j => j.status === "accepted");
  const sources = inProject(data.sources, id).filter(r => r.confirmed);
  return [
    ["研究问题", [project.question]],
    ["近期变化", events.map(e => `${when(e.updated)}　${e.message}`)],
    ["当前配对结果", inProject(data.comparisons, id).map(c => {
      const info = `${c.protocol} · ${c.metric} · 已核对 ${c.confirmed}/${c.total} 组`;
      return c.mean === null ? info + "，尚不汇总差值。" :
        info + `。平均差 ${c.mean}，中位差 ${c.median}。${c.positive} 组上升，${c.negative} 组下降。仅描述配对差异。`;
    })],
    ["实验依据", rows.map(r => `${r.protocol} · ${r.group} · ${r.metric} · ${labels[statusOf(r)]} · v${r.version}` +
      (r.confirmed ? ` · 基线 ${r.baseline}，实验值 ${r.result}` : "") + ` · ${r.source}`)],
    ["已核对文献", sources.map(s => `${s.title} · ${s.locator} · v${s.version} · ${s.link}\n${s.finding}`)],
    ["已验收交付", complete.map(j => {
      const attempt = byId(data.attempts, j.attempt);
      return `${j.title} · ${j.agent.name} v${j.agent.version} · ${j.reason}` +
        (j.agent.role === "writer" ? "\n" + attempt.text : "");
    })],
    ["待办与阻塞", jobs.filter(j => !["accepted","cancelled"].includes(j.status)).map(j =>
      `${j.title} · ${j.agent.name} · ${labels[j.status]}${j.reason ? " · " + j.reason : ""}`)
      .concat(rows.filter(r => !r.confirmed).map(r => `${r.group} · ${labels[statusOf(r)]}`))],
  ].filter(([, values]) => values.length);
}

export function report(data, days, exportFile = false) {
  const title = days === 1 ? "科研日报" : "科研周报";
  const dated = title + " · " + new Date().toLocaleDateString("zh-CN");
  const note = `近期变化统计最近 ${days} 个自然日，结果与待办为当前快照。私人草稿，分享前请核实。`;
  const list = data.projects.map(p => [p, sections(data, p, days)]);
  if (exportFile) {
    const lines = ["# " + dated, note];
    for (const [p, groups] of list) {
      lines.push("## " + markdown(p.title));
      for (const [name, values] of groups) {
        lines.push("### " + name, values.map(v => "- " + markdown(v)).join("\n"));
      }
    }
    const file = new Blob([lines.join("\n\n") + "\n"], {type: "text/markdown;charset=utf-8"});
    const a = document.createElement("a");
    a.href = URL.createObjectURL(file);
    a.download = title + ".md";
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
    return;
  }
  const tools = `<div class="switch">${[1, 7].map(n => `<button type="button" data-cmd="range" data-id="${n}"
    aria-pressed="${n === days}">${n === 1 ? "日报" : "周报"}</button>`).join("")}</div>`;
  return heading(dated, note, tools + button("download", icon("down") + "导出 Markdown", "", "primary")) +
    (list.map(([p, groups]) => card(esc(p.title), `<article class="report">${groups.map(([name, values]) =>
      `<section><h3>${name}</h3><ul>${values.map(v => `<li>${esc(v)}</li>`).join("")}</ul></section>`).join("")}</article>`,
    link(projectUrl(p.id), "回到课题" + icon("arrow"), "plain"))).join("") || empty("还没有可以汇报的课题。"));
}
