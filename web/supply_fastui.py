"""Build local browser assets from FastUI's fixed release; no npm at runtime."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import tarfile
from urllib.request import urlopen

VERSION = "0.5.0"
SHA256 = "c06b2048eda26af1dd289a2e0562f5fadd47882aad130c3d4db950022c153934"
URL = f"https://registry.npmjs.org/@fastrd/ui-foundation/-/ui-foundation-{VERSION}.tgz"
ASSETS = ("tokens.css", "controls.css", "color-mode.js", "index.js")


def supply(artifact=None, *, check=False):
    payload = Path(artifact).read_bytes() if artifact else urlopen(URL, timeout=60).read()
    if hashlib.sha256(payload).hexdigest() != SHA256:
        raise ValueError("FastUI foundation SHA-256 mismatch")
    destination = Path(__file__).resolve().parent / "fastui"
    files = {}
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        for name in (*ASSETS, "LICENSE", "NOTICE.md"):
            directory = "package/dist" if name in ASSETS else "package"
            member = archive.getmember(f"{directory}/{name}")
            if not member.isfile():
                raise ValueError(f"Not a regular package asset: {name}")
            files[name] = archive.extractfile(member).read()
    files["provenance.json"] = (json.dumps({
        "package": "@fastrd/ui-foundation", "version": VERSION,
        "url": URL, "sha256": SHA256,
        "files": {name: hashlib.sha256(data).hexdigest() for name, data in files.items()},
        "generated_by": "python web/supply_fastui.py",
    }, indent=2) + "\n").encode("utf-8")
    if check:
        for name, data in files.items():
            if (destination / name).read_bytes() != data:
                raise ValueError(f"FastUI asset differs from the pinned package: {name}")
        return
    destination.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (destination / name).write_bytes(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--artifact")
    parser.add_argument("--check", action="store_true", help="Compare without writing files")
    args = parser.parse_args()
    supply(args.artifact, check=args.check)
