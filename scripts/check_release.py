"""Build local release files and smoke-test the wheel away from the source tree."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def check() -> None:
    with tempfile.TemporaryDirectory() as temp:
        work = Path(temp)
        out = work / "artifacts"
        subprocess.run(
            [sys.executable, "-m", "build", "--outdir", out], cwd=ROOT, check=True, timeout=180
        )
        (wheel,) = out.glob("*.whl")
        (sdist,) = out.glob("*.tar.gz")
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
        for path in (wheel, sdist):
            (dest / path.name).write_bytes(path.read_bytes())
        print(f"Verified {wheel.name} and built {sdist.name}. Local files only.")


if __name__ == "__main__":
    check()
