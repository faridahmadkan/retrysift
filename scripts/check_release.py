# SPDX-FileCopyrightText: 2026 Farid Ahmad Khan
# SPDX-License-Identifier: Apache-2.0

"""Build local release files and smoke-test the wheel away from the source tree."""

import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import venv
from email.parser import BytesParser
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def verify_metadata(wheel: Path, sdist: Path) -> str:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    version = project["version"]
    name = f"retrysift-{version}"
    dist_info = f"{name}.dist-info"
    with ZipFile(wheel) as archive, tarfile.open(sdist) as source:
        metadata = BytesParser().parsebytes(archive.read(f"{dist_info}/METADATA"))
        assert metadata["Name"] == project["name"] and metadata["Version"] == version
        assert metadata["Author"] == metadata["Maintainer"] == "Farid Ahmad Khan"
        assert metadata["License-Expression"] == "Apache-2.0"
        assert set(metadata.get_all("License-File")) == {"LICENSE", "NOTICE"}
        assert "Author website, https://faridahmad.com/" in metadata.get_all("Project-URL")
        for filename in ("LICENSE", "NOTICE", "CITATION.cff", "CHANGELOG.md"):
            expected = (ROOT / filename).read_bytes()
            member = source.extractfile(f"{name}/{filename}")
            assert member is not None and member.read() == expected
            if filename in ("LICENSE", "NOTICE"):
                assert archive.read(f"{dist_info}/licenses/{filename}") == expected
    return version


def check() -> None:
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        out = work / "artifacts"
        subprocess.run(
            [sys.executable, "-m", "build", "--outdir", out], cwd=ROOT, check=True, timeout=180
        )
        (wheel,) = out.glob("*.whl")
        (sdist,) = out.glob("*.tar.gz")
        version = verify_metadata(wheel, sdist)
        target = work / "test-env"
        venv.EnvBuilder(with_pip=True).create(target)
        scripts = target / ("Scripts" if os.name == "nt" else "bin")
        python = scripts / ("python.exe" if os.name == "nt" else "python")
        cli = scripts / ("retrysift.exe" if os.name == "nt" else "retrysift")
        home = work / "captures"
        env = {**os.environ, "RETRYSIFT_HOME": str(home), "PIP_NO_INDEX": "1"}
        for key in ("PYTHONPATH", "PYTHONHOME", "RETRYSIFT_RUN_ID"):
            env.pop(key, None)

        def run(*cmd, data=b""):
            return subprocess.run(
                cmd, env=env, cwd=work, input=data, capture_output=True, check=True, timeout=40
            ).stdout

        run(python, "-m", "pip", "install", "--no-index", "--no-deps", wheel)
        run(python, "-m", "pip", "check")
        assert run(cli, "--version").decode().strip() == f"retrysift {version}"
        assert b"faridahmad.com" in run(cli, "--help")
        demo = json.loads(run(cli, "demo", "--json"))
        assert demo["analysis"]["total"] == 24 and demo["comparison"]["matched"] == 12
        assert b"Task failed" in run(cli, "demo", "--show", "B12")
        assert not home.exists()
        child = 'import sys;sys.stdin.buffer.readline();print(\'{"jsonrpc":"2.0","id":1,"result":{"content":[]}}\')'
        line = b'{"jsonrpc":"2.0","id":1,"method":"tools/call","params":{"name":"hello"}}\n'
        assert json.loads(run(cli, "proxy", "--", python, "-c", child, data=line))["id"] == 1
        db = sqlite3.connect(home / "runs.db")
        try:
            assert db.execute("PRAGMA user_version").fetchone()[0] == 1
            assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
            assert db.execute("SELECT complete FROM connections").fetchone()[0] == 1
            assert db.execute("SELECT status FROM calls").fetchone()[0] == "success"
        finally:
            db.close()
        dest = ROOT / "dist"
        dest.mkdir(exist_ok=True)
        checksums = []
        for path in (wheel, sdist):
            content = path.read_bytes()
            (dest / path.name).write_bytes(content)
            checksums.append(f"{hashlib.sha256(content).hexdigest()}  {path.name}\n")
        (dest / "SHA256SUMS").write_bytes("".join(checksums).encode("ascii"))
        print(f"Verified {wheel.name} and built {sdist.name}. Local files only.")


if __name__ == "__main__":
    check()
