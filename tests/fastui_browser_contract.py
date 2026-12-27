"""Run explicitly with Playwright. Use isolated FastLab HTTP servers and real browser styles."""

import os

import pytest
from playwright.sync_api import expect, sync_playwright

from test_fastlab import initialize_repo
from test_research_http import serve


@pytest.fixture
def browser(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch(executable_path=os.getenv("FASTLAB_TEST_CHROMIUM"),
                                               args=["--disable-logging"])
        yield chromium
        chromium.close()


def check_controls(page):
    # Look at rendered nodes, including dynamic forms and menus, not template strings.
    missing = page.evaluate("""() => {
        const rules = {
            button: '.fastui-button,.fastui-segment,.fastui-tab,.fastui-list-row,.fastui-asset-card',
            'input:not([type=hidden])': '.fastui-input',
            textarea: '.fastui-textarea',
            select: '.fastui-select[data-fastui-select]',
            dialog: '.fastui-dialog',
            progress: '.fastui-progress',
            table: '.fastui-table',
        };
        return Object.entries(rules).flatMap(([tag, pattern]) =>
            [...document.querySelectorAll(tag)].filter(el => !el.matches(pattern))
                .map(el => el.outerHTML.slice(0, 110)));
    }""")
    assert not missing
    assert page.evaluate("""() => [document.documentElement, ...document.querySelectorAll('dialog[open]')]
        .every(node => node.scrollWidth <= node.clientWidth + 1)""")


def test_research_keyboard_and_dialog(browser, tmp_path, monkeypatch):
    with serve(tmp_path, monkeypatch) as (origin, app):
        topic = app.research.change("local", "projects", {"title": "课题", "question": "问题"})
        page = browser.new_page(color_scheme="light", reduced_motion="reduce")
        page.goto(f"{origin}/research.html#project/{topic['id']}/overview")
        selected = page.get_by_role("tab", selected=True)
        expect(selected).to_have_text("概览")
        for key, label in [("End", "记录"), ("Home", "概览"), ("ArrowRight", "任务与分工"),
                           ("ArrowRight", "实验"), ("ArrowRight", "证据与文稿"), ("ArrowLeft", "实验")]:
            selected.press(key)
            expect(selected).to_have_text(label)
            expect(selected).to_be_focused()
            expect(page.get_by_role("tabpanel", name=label)).to_be_visible()
            check_controls(page)
        trigger = page.get_by_role("button", name="新增委派")
        expect(trigger).to_have_css("min-height", "28px")
        expect(trigger).to_have_css("border-radius", "4px")
        expect(trigger).to_have_css("background-color", "rgb(21, 95, 184)")
        trigger.click()
        dialog = page.get_by_role("dialog")
        expect(dialog).to_have_css("border-radius", "16px")
        expect(dialog.get_by_label("任务名称")).to_have_css("border-radius", "8px")
        check_controls(page)
        agent = dialog.get_by_role("combobox", name="执行 Agent")
        agent.press("Enter")
        expect(page.get_by_role("listbox", name="执行 Agent", exact=True)).to_be_visible()
        agent.press("Escape")
        expect(page.get_by_role("listbox")).to_have_count(0)
        expect(dialog).to_be_visible()
        agent.press("Escape")
        expect(dialog).to_have_count(0)
        expect(trigger).to_be_focused()
        page.close()


def test_research_decisions_use_the_version_shown(browser, tmp_path, monkeypatch):
    with serve(tmp_path, monkeypatch) as (origin, app):
        def change(path, **body):
            return app.research.change("local", path, body)

        project = change("projects", title="Demo", question="Why?")["id"]
        root = "projects/" + project
        trial = change(root + "/experiments", group="R01", protocol="v1", metric="F1",
                       source="log", baseline=70, result=71, status="finished")
        page = browser.new_page(reduced_motion="reduce")
        page.goto(f"{origin}/research.html#project/{project}/trials")
        dialog = page.get_by_role("dialog")

        def refresh_while_opening(label):
            # A second session changed the record. Open its old detail before the GET returns.
            def open_detail(route):
                page.get_by_role("button", name=label).first.click()
                route.continue_()

            page.route(origin + "/api/research", open_detail, times=1)
            refresh = page.locator("[data-cmd=refresh]")
            refresh.click()
            expect(dialog).to_be_visible()
            expect(refresh).not_to_have_attribute("aria-busy", "true")

        expect(page.get_by_role("button", name="R01")).to_be_visible()
        change("experiments/" + trial["id"], version=trial["version"], result=85)
        refresh_while_opening("R01")
        expect(dialog.get_by_text("71", exact=True)).to_be_visible()
        dialog.get_by_role("button", name="核对结果").click()
        expect(dialog.get_by_role("alert")).to_contain_text("记录已更新")
        assert not app.research.view("local")["experiments"][0]["confirmed"]
        page.keyboard.press("Escape")

        agent = next(a for a in app.research.view("local")["agents"] if a["role"] == "coordinator")

        def assign(title):
            return change(root + "/assignments", title=title, agent=agent["id"],
                          agentVersion=agent["version"], acceptance="Review")

        job = assign("委派甲")
        path = "assignments/" + job["id"]
        delivery = change(path + "/run", version=job["version"])
        page.goto(f"{origin}/research.html?reload#project/{project}/work")
        expect(page.get_by_role("button", name="委派甲")).to_be_visible()
        assign("新增委派乙")
        returned = change(path + "/return", version=delivery["version"], reason="Redo")
        change(path + "/run", version=returned["version"])
        refresh_while_opening("委派甲")
        expect(dialog).not_to_contain_text("新增委派乙")
        dialog.get_by_role("button", name="通过", exact=True).click()
        dialog.get_by_label("复核意见").fill("OK")
        dialog.get_by_role("button", name="确认通过").click()
        expect(dialog.get_by_role("alert")).to_contain_text("记录已更新")
        assert all(a["status"] != "accepted" for a in app.research.view("local")["attempts"])
        page.close()


def test_late_confirmation_preserves_new_draft(browser, tmp_path, monkeypatch):
    with serve(tmp_path, monkeypatch) as (origin, app):
        lab = app.research
        project = lab.change("local", "projects", {"title": "Demo", "question": "Why?"})["id"]
        lab.change("local", f"projects/{project}/experiments", dict(
            group="R01", protocol="v1", metric="F1", source="log", baseline=70, result=71, status="finished"))
        page = browser.new_page(reduced_motion="reduce")
        page.goto(f"{origin}/research.html#project/{project}/trials")
        page.get_by_role("button", name="R01").click()
        draft = page.get_by_label("任务名称")

        def start_draft(route):
            page.keyboard.press("Escape")
            page.get_by_role("button", name="新增委派").click()
            draft.fill("保留草稿")
            route.continue_()

        page.route("**/confirm", start_draft, times=1)
        page.get_by_role("button", name="核对结果").click()
        expect(page.locator("main")).to_contain_text("已核对 1 / 1")
        expect(draft).to_have_value("保留草稿")
        page.close()


def test_touch_and_theme_across_boards(browser, tmp_path, monkeypatch):
    with serve(tmp_path, monkeypatch) as (origin, app):
        app.add_repository("Demo", str(initialize_repo(tmp_path / "repo")))
        page = browser.new_page(viewport={"width": 390, "height": 844}, has_touch=True,
                                color_scheme="dark", reduced_motion="reduce")
        page.goto(origin)
        root = page.locator("html")
        expect(root).to_have_attribute("data-fastui-theme", "dark")
        expect(page.get_by_role("heading", name="任务", exact=True)).to_be_visible()
        create = page.locator("[data-action=new-task]").first
        expect(create).to_be_enabled()
        expect(create).to_have_css("min-height", "44px")
        create.tap()
        repo = page.locator("select[name=repositoryId]")
        expect(repo).to_have_css("font-size", "16px")
        check_controls(page)
        repo.tap()
        expect(page.get_by_role("listbox")).to_be_visible()
        page.keyboard.press("Escape")
        page.locator("[data-action=settings]:visible").first.tap()
        expect(page.get_by_label("本机路径")).to_have_css("min-height", "44px")
        check_controls(page)
        page.evaluate("localStorage.setItem('fastlabs-theme', 'light')")
        page.goto(origin + "/research.html")
        expect(root).to_have_attribute("data-fastui-theme", "light")
        page.get_by_role("button", name="新建课题").first.tap()
        title = page.get_by_label("课题名称")
        expect(title).to_have_css("font-size", "16px")
        expect(title).to_have_css("min-height", "44px")
        check_controls(page)
        page.close()


def test_task_confirmation_stays_with_the_visible_task(browser, tmp_path, monkeypatch):
    with serve(tmp_path, monkeypatch) as (origin, app):
        def planned_task(name):
            key = app.store.create_task(name, "Goal", "", str(tmp_path), 1)
            app.store.replace_subtasks(key, [
                dict(key="part", title="Step", instructions="Review", weight=1, dependencies=[])
            ])
            app.store.update_task(key, status="awaiting_approval")
            return key

        first, second = planned_task("Alpha"), planned_task("Beta")
        page = browser.new_page(reduced_motion="reduce")
        page.goto(origin)
        page.locator(f'[data-task-id="{first}"]').click()
        expect(page.get_by_role("heading", name="Alpha")).to_be_visible()
        check_controls(page)
        delete = page.get_by_role("button", name="删除任务")
        delete.click()
        dialog = page.get_by_role("dialog")
        expect(dialog.get_by_role("button", name="取消")).to_be_focused()
        check_controls(page)
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(delete).to_be_focused()

        # Hold Beta's detail request. An old Alpha action must never target Beta.
        endpoint = f"{origin}/api/tasks/{second}"

        def try_stale_action(route):
            page.evaluate("document.querySelector('[data-action=delete-task]')?.click()")
            route.continue_()

        page.route(endpoint, try_stale_action, times=1)
        page.locator(f'[data-task-id="{second}"]').click()
        expect(page.get_by_role("heading", name="Beta")).to_be_visible()
        expect(dialog).to_have_count(0)
        check_controls(page)
        # The next poll can finish while the user is editing an executor setting.
        draft = page.locator("#verifier-model")

        def edit_during_poll(route):
            draft.fill("local-draft")
            route.continue_()

        page.route(endpoint, edit_during_poll, times=1)
        page.wait_for_event("requestfinished", predicate=lambda request: request.url == endpoint)
        page.evaluate("() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve)))")
        expect(draft).to_have_value("local-draft")
        page.close()


def test_hosted_account_controls(browser, tmp_path, monkeypatch):
    with serve(tmp_path, monkeypatch, hosted=True) as (origin, app):
        accounts = app.web_accounts
        user = accounts.prepare(dict(name="Admin", email="admin@example.test",
                                     password="test-admin-passphrase", role="admin"))
        with accounts.write() as db:
            accounts.insert(db, user)
            accounts.insert(db, accounts.prepare(dict(name="Member", email="user@example.test",
                                                      password="test-user-passphrase", role="user")))
        page = browser.new_page(reduced_motion="reduce")
        page.goto(origin + "/research.html")
        page.get_by_label("邮箱").fill("admin@example.test")
        page.get_by_label("密码").fill("test-admin-passphrase")
        expect(page.locator(".app-shell")).to_be_hidden()
        check_controls(page)
        page.get_by_role("button", name="登录").click()
        expect(page).to_have_url(origin + "/")
        for url in ("/", "/research.html"):
            page.goto(origin + url)
            page.get_by_role("button", name="账号菜单").click()
            page.get_by_role("menuitem", name="用户管理").click()
            dialog = page.get_by_role("dialog")
            dialog.get_by_role("button", name="创建用户").click()
            role = dialog.locator("select[name=role]")
            role.press("Enter")
            expect(page.get_by_role("listbox", name="角色", exact=True)).to_be_visible()
            role.press("ArrowDown")
            role.press("Enter")
            expect(role).to_have_value("admin")
            check_controls(page)
            page.keyboard.press("Escape")
            expect(dialog).to_have_count(0)
            expect(page.locator(".fastui-select-popup")).to_have_count(0)
        page.close()

        mobile = browser.new_page(viewport={"width": 320, "height": 740}, has_touch=True)
        mobile.goto(origin)
        mobile.get_by_label("邮箱").fill("user@example.test")
        mobile.get_by_label("密码").fill("test-user-passphrase")
        expect(mobile.locator(".app-shell")).to_be_hidden()
        mobile.get_by_role("button", name="登录").tap()
        expect(mobile.get_by_role("button", name="账号菜单")).to_be_visible()
        expect(mobile.locator(".app-shell")).to_be_visible()
        expect(mobile.locator('[data-action=settings]:visible')).to_have_count(0)
        check_controls(mobile)
        mobile.close()
