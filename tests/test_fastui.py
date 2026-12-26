"""The checked-in native UI must work offline from either FastLab entry point."""

from hashlib import sha256
import json
from pathlib import Path

import httpx

from test_research_http import serve


def test_fastui_assets_match_the_pinned_distribution(tmp_path, monkeypatch):
    folder = Path(__file__).resolve().parents[1] / "web" / "fastui"
    manifest = json.loads((folder / "provenance.json").read_text(encoding="utf-8"))
    assert manifest["package"] == "@fastrd/ui-foundation"
    assert manifest["version"] == "0.5.0"
    assert set(manifest["files"]) == {
        "index.js", "color-mode.js", "tokens.css", "controls.css", "LICENSE", "NOTICE.md"
    }
    with serve(tmp_path, monkeypatch) as (origin, _), httpx.Client(base_url=origin, trust_env=False) as client:
        for path in ("/", "/research.html"):
            html = client.get(path).raise_for_status().text
            head = html.split("</head>")[0]
            assert head.index("/fastui/tokens.css") < head.index("/fastui/controls.css")
            assert '/fastui/color-mode.js" data-storage-key="fastlabs-theme"' in head
        for name, digest in manifest["files"].items():
            asset = (folder / name).read_bytes()
            assert sha256(asset).hexdigest() == digest
            if name.endswith((".js", ".css")):
                response = client.get("/fastui/" + name).raise_for_status()
                assert response.content == asset
                assert ("javascript" if name.endswith(".js") else "css") in response.headers["content-type"]
