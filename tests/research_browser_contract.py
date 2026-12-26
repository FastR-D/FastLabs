"""Optional Playwright contract. Run explicitly against a fresh, temporary FastLab."""

import os

from playwright.sync_api import expect, sync_playwright
from test_research_http import serve


def test_research_workspace(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with serve(tmp_path, monkeypatch) as (origin, _), sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("FASTLAB_TEST_CHROMIUM"),
                                             args=["--disable-logging"])
        page = browser.new_page(viewport={"width": 1440, "height": 960})
        page.set_default_timeout(4000)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(origin)
        page.get_by_role("link", name="科研工作台").click()
        page.get_by_role("button", name="新建课题").first.click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_label("课题名称").fill("长文问答")
        dialog.get_by_label("研究问题").fill("检索增强能否改善长文问答？")
        dialog.get_by_role("button", name="创建课题").click()
        expect(page.get_by_role("heading", name="检索增强能否改善长文问答？")).to_be_visible()
        page.reload()
        expect(page.get_by_role("heading", name="检索增强能否改善长文问答？")).to_be_visible()
        page.get_by_role("link", name="Agent 库", exact=True).first.click()
        page.get_by_role("button", name="新建 Agent").click()
        dialog.get_by_label("名称", exact=True).fill("课题专员")
        dialog.get_by_label("职责说明").fill("核对进展与缺口")
        dialog.get_by_role("button", name="保存定义").click()
        expect(page.get_by_role("heading", name="课题专员")).to_be_visible()
        page.get_by_role("link", name="长文问答").click()
        page.get_by_role("button", name="新增委派").click()
        dialog.get_by_label("任务名称").fill("整理现有进度")
        dialog.get_by_label("通过前复核").select_option(index=1)
        dialog.get_by_label("执行 Agent").select_option(label="课题专员 · 课题助理 · v1")
        dialog.get_by_label("验收要求").fill("指出缺少的材料")
        dialog.get_by_role("button", name="确认委派").click()
        page.get_by_role("link", name="Agent 库", exact=True).first.click()
        review_card = page.locator(".agent-tile").filter(has_text="复核 Agent")
        expect(review_card.get_by_text("1 项", exact=True)).to_be_visible()
        review_card.get_by_role("button", name="分工与权限").click()
        dialog.get_by_role("button", name="整理现有进度").click()
        dialog.get_by_role("link", name="查看课题分工").click()
        page.get_by_role("button", name="整理现有进度").first.click()
        dialog.get_by_role("link", name="查看课题分工").click()
        expect(dialog).to_have_count(0)
        page.get_by_role("button", name="整理现有进度").first.click()
        dialog.get_by_role("button", name="派发一次").click()
        dialog.get_by_role("button", name="退回", exact=True).click()
        dialog.get_by_label("复核意见").fill("补上对照组")
        dialog.get_by_role("button", name="确认退回").click()
        page.get_by_role("button", name="整理现有进度").first.click()
        dialog.get_by_role("button", name="派发一次").click()
        expect(dialog.get_by_role("button", name="通过", exact=True)).to_have_count(0)
        dialog.get_by_role("button", name="请求复核").click()
        expect(dialog.get_by_text("执行者 课题专员", exact=False)).to_be_visible()
        dialog.get_by_role("button", name="通过", exact=True).click()
        dialog.get_by_label("复核意见").fill("确认收悉")
        dialog.get_by_role("button", name="确认通过").click()
        expect(page.get_by_text("已通过", exact=True).first).to_be_visible()
        page.get_by_role("link", name="实验", exact=True).click()
        page.get_by_role("button", name="导入 CSV").click()
        dialog.get_by_label("CSV 内容").fill(
            "protocol,metric,group,baseline,result,status,source\n"
            "v1,F1 (%),R01,71.4,72.2,finished,output/r01\n"
            "v1,F1 (%),R02,71.9,72.5,finished,output/r02\n"
            "v1,F1 (%),R03,71.6,,finished,output/r03"
        )
        dialog.get_by_role("button", name="导入记录").click()
        page.get_by_role("button", name="R03").first.click()
        dialog.get_by_role("button", name="更新记录").click()
        dialog.get_by_label("实验值").fill("70.7")
        dialog.get_by_role("button", name="保存记录").click()
        for key in ["R01", "R02", "R03"]:
            page.get_by_role("button", name=key).first.click()
            dialog.get_by_role("button", name="核对结果").click()
        expect(page.get_by_text("0.17", exact=True).first).to_be_visible()
        page.get_by_role("button", name="R03").first.click()
        dialog.get_by_role("button", name="查看历史版本").click()
        dialog.get_by_role("button", name="上一版").click()
        dialog.get_by_role("button", name="上一版").click()
        expect(dialog.get_by_text("缺失", exact=True)).to_be_visible()
        dialog.get_by_role("button", name="关闭").click()
        page.get_by_role("button", name="R03").first.click()
        dialog.get_by_role("button", name="更新记录").click()
        dialog.get_by_label("运行状态").select_option("running")
        expect(dialog.get_by_label("实验值")).to_be_disabled()
        dialog.get_by_label("运行状态").select_option("finished")
        expect(dialog.get_by_label("实验值")).to_have_value("")
        dialog.get_by_role("button", name="取消", exact=True).click()
        page.get_by_role("link", name="证据与文稿").click()
        searches = []

        def search(route):
            searches.append(route.request.url)
            route.fulfill(json={"message": {"items": [
                {"DOI": "10.1234/context", "title": ["Long context"]},
                {"DOI": "javascript:bad", "title": ["Ignored"]},
            ]}}, headers={"Access-Control-Allow-Origin": "*"})

        page.route("https://api.crossref.org/**", search)
        page.get_by_role("button", name="检索文献").click()
        dialog.get_by_label("公开检索词").fill("context")
        dialog.get_by_role("button", name="查询 Crossref").click()
        dialog.get_by_role("button", name="选用此条").click()
        expect(dialog.get_by_label("原文链接")).to_have_value("https://doi.org/10.1234/context")
        assert len(searches) == 1 and "context" in searches[0]
        dialog.get_by_role("button", name="取消").click()
        page.get_by_role("button", name="添加文献").click()
        dialog.get_by_label("文献标题").fill("Long context")
        dialog.get_by_label("原文链接").fill("https://example.org/paper")
        dialog.get_by_label("原文位置").fill("p. 5")
        dialog.get_by_label("发现与局限").fill("评测长度有差异。")
        dialog.get_by_role("button", name="保存文献").click()
        page.get_by_role("button", name="核对原文").click()
        dialog.get_by_role("button", name="确认已核对").click()
        page.get_by_role("link", name="进展报告").click()
        expect(page.get_by_text("0.17", exact=False).first).to_be_visible()
        with page.expect_download() as download:
            page.get_by_role("button", name="导出 Markdown").click()
        report = download.value.path().read_text(encoding="utf-8")
        assert "0.17" in report and "output/r03" in report and "p. 5" in report
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({"width": width, "height": 850})
            for label in ("研究总览", "待我处理", "Agent 库", "实验监控", "进展报告"):
                page.locator("#nav").get_by_role("link", name=label).click()
                assert page.evaluate("document.documentElement.scrollWidth") <= width
        assert not errors
        browser.close()
