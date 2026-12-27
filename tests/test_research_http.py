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


def test_restarted_experiment_never_reuses_the_previous_result(tmp_path, monkeypatch):
    with serve(tmp_path, monkeypatch) as (origin, app):
        def change(path, **fields):
            return app.research.change("local", path, fields)

        project = change("projects", title="Rerun", question="Repeatable?")
        first = change(f"projects/{project['id']}/experiments", protocol="A", metric="F1",
                       group="S1", baseline="1", result="2", status="finished", source="old.csv")
        path = f"experiments/{first['id']}"
        # The edit form can submit the previous value when switching back to running.
        running = change(path, version=1, status="running", result=first["result"], source="new.csv")
        assert running["result"] is None
        grant = change(path + "/reporter", version=running["version"])
        with httpx.Client(base_url=origin, trust_env=False) as client:
            response = client.post("/api/experiment-observations", json={"seq": 1, "status": "finished"},
                                   headers={"Authorization": "Bearer " + grant["token"]})
            assert response.is_success
            current = client.get("/api/research").json()["experiments"][0]
            assert current["status"] == "finished" and current["source"] == "new.csv"
            assert current["result"] is None and current["difference"] is None
            assert client.get(f"/api/research/versions/{path}@1").json()["result"] == "2"
            csrf = client.get("/api/fastcas/status").json()["csrf"]
            check = client.post(f"/api/research/{path}/confirm", json={"version": current["version"]},
                                headers={"Origin": origin, "X-CSRF-Token": csrf})
            assert check.status_code == 409


def test_metric_precision_survives_json_and_reporter_round_trip(tmp_path, monkeypatch):
    with (serve(tmp_path, monkeypatch) as (origin, app),
          httpx.Client(base_url=origin, trust_env=False) as client,
          httpx.Client(base_url=origin, trust_env=False) as observer):
        project = app.research.change("local", "projects", {"title": "Small", "question": "Scale?"})
        headers = {"Origin": origin, "X-CSRF-Token": client.get("/api/fastcas/status").json()["csrf"]}
        for index, raw in enumerate(["0.00001", '"0.00001"', "1e-5", '"1e-5"', "1e-12"]):
            data = ('{"protocol":"A","metric":"loss","group":"S%d","status":"running",'
                    '"baseline":123456789012.123456789012,"source":"log"}' % index)
            trial = client.post(f"/api/research/projects/{project['id']}/experiments",
                                headers=headers, content=data).raise_for_status().json()
            assert trial["baseline"] == "123456789012.123456789012"
            grant = app.research.change("local", f"experiments/{trial['id']}/reporter", {"version": 1})
            auth = {"Authorization": "Bearer " + grant["token"]}

            def report(value):
                return observer.post("/api/experiment-observations", headers=auth,
                                     content='{"seq":1,"status":"finished","result":' + value + '}')

            if index == 0:
                for invalid in ("1e-13", "1e12", "1e999999999999999999999999", '"1e-999"', "true"):
                    assert report(invalid).status_code == 400
            assert report(raw).status_code == 200
            current = app.research.revision("local", f"experiments/{trial['id']}@3")
            assert current["result"] == ("0.000000000001" if raw == "1e-12" else "0.00001")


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
        watch.write_text('{"seq":1, "status":"finished", "result":123456789012.123456789012}', encoding="utf-8")
        script = Path(__file__).resolve().parents[1] / "lab_research" / "report_experiment.py"
        process = subprocess.run([sys.executable, str(script), "--watch", str(watch)],
            env={**os.environ, "FASTLAB_REPORT_URL": origin, "FASTLAB_REPORT_TOKEN": grant["token"]},
            timeout=12, capture_output=True, text=True, encoding="utf-8", errors="replace")
        assert process.returncode == 0, process.stderr
        assert grant["token"] not in process.stdout + process.stderr
        view = app.research.view("local")
        assert view["reporters"] == {}
        assert view["experiments"][0]["difference"] == "+123456789011.123456789012"
        assert not view["experiments"][0]["confirmed"]


def test_opt_in_text_model_and_advice_are_separate_requests(tmp_path, monkeypatch):
    import json
    import time
    from http.server import BaseHTTPRequestHandler
    from lab_research import ResearchWorkspace
    from lab_research.runner import TextModel

    sent = []

    class Model(BaseHTTPRequestHandler):
        def do_POST(self):
            assert self.path == "/v1/chat/completions"
            data = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            sent.append(data)
            text = "按任务提交的草稿" if len(sent) == 1 else "核对样本数量"
            response = json.dumps({"choices": [{"message": {"content": text}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(response)))
            self.end_headers()
            self.wfile.write(response)

    with serve(tmp_path, monkeypatch) as (_, app), ThreadingHTTPServer(("127.0.0.1", 0), Model) as model:
        thread = threading.Thread(target=model.serve_forever, daemon=True)
        thread.start()
        try:
            gateway = TextModel(f"http://127.0.0.1:{model.server_port}/v1/chat/completions", "demo", "")
            lab = ResearchWorkspace(app.store, model=gateway, model_name="demo", spawn=app._spawn,
                                    gate=app.agent_gate, shutdown=lambda: app.shutting_down)

            def change(path, **fields):
                return lab.change("local", path, fields)

            def wait_for_review():
                for _ in range(100):
                    row = lab.view("local")["assignments"][0]
                    if row["status"] == "review":
                        return row
                    time.sleep(0.05)
                raise AssertionError("Missing draft")

            change("projects", title="excluded", question="private-other-project")
            project = change("projects", title="Topic", question="Question")
            writer = change("agents", name="A", description="order", role="coordinator", engine="model")
            reviewer = change("agents", name="B", description="check", role="reviewer", engine="model")
            job = change(f"projects/{project['id']}/assignments", agent=writer["id"], agentVersion=1,
                         reviewer=reviewer["id"], reviewerVersion=1, title="Summary", acceptance="Check")
            path = f"assignments/{job['id']}"
            change(path + "/run", version=1, allowModel=True)
            submitted = wait_for_review()
            assert len(sent) == 1
            change(path + "/consult", version=submitted["version"], allowModel=True)
            assert wait_for_review()["status"] == "review"
            latest = lab.view("local")["attempts"][0]
            assert latest["text"] == "按任务提交的草稿" and latest["check"]["text"] == "核对样本数量"
            assert len(sent) == 2 and all("tools" not in r for r in sent)
            assert "private-other-project" not in str(sent)
        finally:
            model.shutdown()
            thread.join()



def test_downloaded_reporter_is_one_complete_http_response(tmp_path, monkeypatch):
    import socket
    from pathlib import Path
    from urllib.parse import urlsplit
    from lab_research import report_experiment

    # A regular client stops at Content-Length and misses a second response.
    with serve(tmp_path, monkeypatch) as (origin, _):
        address = urlsplit(origin)
        with socket.create_connection((address.hostname, address.port), timeout=4) as sock:
            sock.sendall((f"GET /api/research/report-client HTTP/1.0\r\nHost: {address.netloc}\r\n"
                          "Connection: close\r\n\r\n").encode("ascii"))
            with sock.makefile("rb") as stream:
                head, body = stream.read().split(b"\r\n\r\n", 1)
    assert b" 200 " in head and b'filename="report_experiment.py"' in head
    assert body == Path(report_experiment.__file__).read_bytes()
