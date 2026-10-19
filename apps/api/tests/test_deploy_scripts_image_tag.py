"""HOTFIX-IMAGE-TAG: install-docker.sh / update-docker.sh must reach `compose up` on a config
without app.image_tag (no APP__IMAGE_TAG in compose.env). Docker is a PATH shim; temp dirs only."""

from __future__ import annotations

import http.server
import os
import shutil
import socket
import stat
import subprocess
import sys
import threading
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ["install-docker.sh", "update-docker.sh"]

DOCKER_SHIM = """#!/usr/bin/env bash
echo "docker $*" >> "${STUB_LOG}"
exit 0
"""


class _Health(http.server.BaseHTTPRequestHandler):
    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):  # quiet
        pass


@pytest.fixture()
def health_port():
    srv = http.server.HTTPServer(("127.0.0.1", 0), _Health)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    yield srv.server_address[1]
    srv.shutdown()


def _shim_env(tmp: Path) -> dict[str, str]:
    bindir = tmp / "bin"
    bindir.mkdir()
    for name, body in (("docker", DOCKER_SHIM), ("sleep", "#!/usr/bin/env bash\nexit 0\n")):
        p = bindir / name
        p.write_text(body)
        p.chmod(p.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    # python3 with PyYAML (the scripts check `import yaml`) ahead of the system one.
    pybin = tmp / "py"
    pybin.mkdir()
    (pybin / "python3").symlink_to(sys.executable)
    env = {k: v for k, v in os.environ.items() if not k.startswith(("APP__", "DONNA_"))}
    env["PATH"] = f"{bindir}{os.pathsep}{pybin}{os.pathsep}{env.get('PATH', '/usr/bin:/bin')}"
    env["STUB_LOG"] = str(tmp / "docker.log")
    env["DONNA_RUN"] = str(tmp / "donna-run")  # never the real ../donna-run
    return env


def _config_without_image_tag(tmp: Path, api_port: int) -> Path:
    data = yaml.safe_load((ROOT / "config" / "donna.yaml.example").read_text(encoding="utf-8"))
    data["app"].pop("image_tag", None)
    data["app"]["bind"] = "127.0.0.1"
    data["app"]["api_port"] = api_port
    cfg = tmp / "run" / "config" / "donna.yaml"
    cfg.parent.mkdir(parents=True)
    cfg.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
    return cfg


@pytest.mark.parametrize("script", SCRIPTS)
def test_bash_syntax(script: str) -> None:
    subprocess.run(["bash", "-n", str(ROOT / "deploy" / script)], check=True)


@pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")
@pytest.mark.parametrize("script", SCRIPTS)
def test_script_reaches_compose_up_without_image_tag(script: str, tmp_path: Path, health_port: int) -> None:
    env = _shim_env(tmp_path)
    cfg = _config_without_image_tag(tmp_path, health_port)
    proc = subprocess.run(
        ["bash", str(ROOT / "deploy" / script), "--config", str(cfg)],
        cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120,
    )
    out = proc.stdout + proc.stderr
    env_file = cfg.parent / "compose.env"
    assert "APP__IMAGE_TAG=" not in env_file.read_text(encoding="utf-8")  # the trigger is really present
    assert proc.returncode == 0, out
    assert "all 9 spots match" in out
    calls = Path(env["STUB_LOG"]).read_text(encoding="utf-8").splitlines()
    ups = [c for c in calls if c.startswith("docker compose ") and " up " in f"{c} "]
    assert len(ups) == 1, calls
    assert f"--env-file {env_file}" in ups[0]
    if script == "update-docker.sh":
        assert ups[0].endswith("up --build -d --no-deps --force-recreate web api worker")
    else:
        assert ups[0].endswith("up --build -d")
    assert "Donna API health is ok." in out
    assert "stopped at line" not in out
    assert "overrides Donna" not in out  # no tag -> no override note
    # Live/real paths untouched: everything stayed in the temp dir.
    assert not (tmp_path / "donna-run").exists()
