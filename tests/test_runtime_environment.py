"""Exercise the documented settings and actual child process environment."""

import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest

from agent_adapter import ClaudeCLIAdapter, CodexCLIAdapter
from server import FastLab, load_local_env


def test_hosted_configuration_from_example(tmp_path, monkeypatch):
    example = Path(__file__).resolve().parents[1] / "fastlab.env.example"
    settings = [
        line[2:] for line in example.read_text(encoding="utf-8").splitlines()
        if line.startswith(("# FASTLAB_PUBLIC_URL=", "# FASTLAB_WEB_FASTCAS_", "# FASTLAB_ADMIN_"))
    ]
    assert len(settings) == 6
    monkeypatch.setattr(os, "environ", os.environ.copy())
    for row in settings:
        os.environ.pop(row.split("=", 1)[0], None)
    os.environ["FASTLAB_PUBLIC_URL"] = "https://configured.example.test"
    path = tmp_path / "fastlab.env"
    path.write_text("\n".join(settings), encoding="utf-8")
    if os.name != "nt":
        path.chmod(0o600)
    loaded = load_local_env(path)
    assert set(loaded) == {line.split("=", 1)[0] for line in settings} - {"FASTLAB_PUBLIC_URL"}
    assert os.environ["FASTLAB_PUBLIC_URL"] == "https://configured.example.test"


@pytest.mark.parametrize("tool", ["git", "codex", "claude"])
def test_service_secrets_stay_out_of_child_processes(tmp_path, monkeypatch, tool):
    names = ("FASTLAB_ADMIN_PASSWORD", "FASTLAB_WEB_FASTCAS_CLIENT_SECRET", "FEISHU_APP_SECRET")
    for name in names:
        monkeypatch.setenv(name, "test-only")
    monkeypatch.setenv("FASTLAB_FAKE_SETTING", "preserved")
    probe = tmp_path / "probe.py"
    probe.write_text(
        "import os, sys\n"
        "if len(sys.argv) > 1: sys.stdin.read()\n"
        "assert os.environ.get('FASTLAB_FAKE_SETTING') == 'preserved'\n"
        f"assert not set({names!r}).intersection(os.environ)\n",
        encoding="utf-8",
    )
    if tool == "git":
        result = FastLab._git(SimpleNamespace(git_bin=sys.executable), [str(probe)], cwd=tmp_path)
        assert result.returncode == 0
    else:
        adapter = CodexCLIAdapter(probe, tmp_path) if tool == "codex" else ClaudeCLIAdapter(probe)
        code, _, message = adapter.run("probe", tmp_path, "sample", "read_only")
        assert code == 0, message
    assert all(os.environ.get(key) == "test-only" for key in names)
