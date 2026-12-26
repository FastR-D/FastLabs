"""Exercise FastLab's actual HTTP boundary with private and hosted identities."""

import threading
from contextlib import contextmanager
from http.server import ThreadingHTTPServer

import httpx

from server import FastLab, FastLabHandler


@contextmanager
def serve(tmp_path, monkeypatch, hosted=False):
    monkeypatch.setenv("FASTLAB_PUBLIC_URL", "http://localhost" if hosted else "")
    monkeypatch.setenv("FASTLAB_RESEARCH_MODEL_URL", "")
    monkeypatch.setenv("FEISHU_APP_ID", "")
    app = FastLab(data_dir=tmp_path, codex_bin="missing-codex", claude_bin="missing-claude")
    handler = type("Handler", (FastLabHandler,), {"app": app})
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as http:
        origin = f"http://127.0.0.1:{http.server_port}"
        if hosted:
            app.web_accounts.origin = origin
        thread = threading.Thread(target=http.serve_forever, daemon=True)
        thread.start()
        try:
            yield origin, app
        finally:
            http.shutdown()
            thread.join()
            app.shutdown()


def test_local_research_api_requires_origin_and_same_csrf_as_task_board(tmp_path, monkeypatch):
    with serve(tmp_path, monkeypatch) as (origin, _):
        with httpx.Client(base_url=origin, trust_env=False) as client:
            path = "/api/research/projects"
            data = {"title": "Test", "question": "Why?"}
            assert client.post(path, json=data).status_code == 403
            csrf = client.get("/api/fastcas/status").json()["csrf"]
            client.headers.update({"Origin": origin, "X-CSRF-Token": csrf})
            assert client.get("/api/research").json()["projects"] == []
            row = client.post(path, json=data).json()
            edit = path + "/" + row["id"]
            assert client.post(edit, json={**data, "version": 1}).status_code == 200
            assert client.post(edit, json={**data, "version": 1}).status_code == 409
            assert client.get("/api/tasks").json()["tasks"] == []


def test_reporter_is_write_only_scoped_ordered_and_revocable(tmp_path, monkeypatch):
    with serve(tmp_path, monkeypatch) as (origin, _):
        with httpx.Client(base_url=origin, trust_env=False) as client, httpx.Client(
                base_url=origin, trust_env=False) as observer:
            client.headers.update({"Origin": origin, "X-CSRF-Token":
                                   client.get("/api/fastcas/status").json()["csrf"]})
            project = client.post("/api/research/projects", json={"title": "R", "question": "Q"}).json()
            trial = client.post(f"/api/research/projects/{project['id']}/experiments", json={
                "group": "R03", "metric": "F1", "protocol": "A", "baseline": 2,
                "status": "queued", "source": "log",
            }).json()
            endpoint = f"/api/research/experiments/{trial['id']}/reporter"
            grant = client.post(endpoint, json={"version": 1}).json()
            observer.headers["Authorization"] = "Bearer " + grant["token"]
            path = "/api/experiment-observations"
            assert grant["token"] not in client.get("/api/research").text
            assert observer.post(path, json={"seq": 1, "confirmed": True}).status_code == 400
            sample = {"seq": 2, "status": "running", "progress": "epoch 9"}
            assert observer.post(path, json=sample).status_code == 200
            assert observer.post(path, json=sample).status_code == 409
            assert observer.post(path, json={**sample, "seq": 1}).status_code == 409
            trial = client.get("/api/research").json()["experiments"][0]
            assert trial["progress"] == "epoch 9"
            assert client.post(endpoint, json={"version": trial["version"], "revoke": True}).is_success
            assert observer.post(path, json={**sample, "seq": 3}).status_code == 403


def test_hosted_owners_cannot_bind_someone_elses_git_task_or_read_private_project(tmp_path, monkeypatch):
    with serve(tmp_path, monkeypatch, True) as (origin, app):
        accounts = app.web_accounts
        password = "personal-passphrase"
        task = app.store.create_task("Existing task", "goal", "", "local", 1)
        for index in range(2):
            user = accounts.prepare(dict(name=f"User {index}", email=f"{index}@example.test",
                                         password=password))
            with accounts.write() as db:
                accounts.insert(db, user)
                if not index:
                    db.execute("INSERT INTO web_task_owners VALUES(?,?)", (task, user["id"]))
            with httpx.Client(base_url=origin, trust_env=False) as client:
                assert client.get("/api/research").status_code == 401
                csrf = client.get("/api/auth/session-init").json()["csrf"]
                client.headers.update({"Origin": origin, "X-CSRF-Token": csrf})
                token = client.post("/api/auth/login", json={"email": user["email"], "password": password})
                client.headers["X-CSRF-Token"] = token.json()["csrf"]
                data = {"title": "Private", "question": "What?", "taskIds": [task]}
                view = client.get("/api/research").json()
                assert view["projects"] == []
                if not index:
                    assert view["codeTasks"][0]["id"] == task
                    project = client.post("/api/research/projects", json=data).json()
                    assert project["taskIds"] == [task]
                else:
                    assert view["codeTasks"] == []
                    assert client.post("/api/research/projects", json=data).status_code == 404
                    path = f"/api/research/projects/{project['id']}"
                    assert client.post(path, json={**data, "version": 1}).status_code == 404


def test_standalone_reporter_delivers_and_seals_a_finished_pair(tmp_path, monkeypatch):
    import os
    from pathlib import Path
    import subprocess
    import sys

    with serve(tmp_path, monkeypatch) as (origin, app):
        def change(path, **fields):
            return app.research.change("local", path, fields)

        project = change("projects", title="Scope", question="Effect?")
        row = change(f"projects/{project['id']}/experiments", protocol="Test", metric="Score",
                     group="S1", status="running", baseline="1.00", source="scores.csv")
        grant = change(f"experiments/{row['id']}/reporter", version=row["version"])
        watch = tmp_path / "latest.json"
        watch.write_text('{"seq":1, "status":"finished", "result":1.25}', encoding="utf-8")
        script = Path(__file__).resolve().parents[1] / "lab_research" / "report_experiment.py"
        process = subprocess.run([sys.executable, str(script), "--watch", str(watch)],
            env={**os.environ, "FASTLAB_REPORT_URL": origin, "FASTLAB_REPORT_TOKEN": grant["token"]},
            timeout=12, capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert process.returncode == 0, process.stderr
        assert grant["token"] not in process.stdout + process.stderr
        view = app.research.view("local")
        assert view["reporters"] == {}
        assert view["experiments"][0]["difference"] == "+0.25"
        assert not view["experiments"][0]["confirmed"]
