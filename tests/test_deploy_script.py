"""scripts/deploy_server.sh against a pretend server: a real Git repository and a small HTTP server."""

import os
import shutil
import signal
import socket
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "deploy_server.sh"

pytestmark = pytest.mark.skipif(
    sys.platform == "win32" or not all(map(shutil.which, ("bash", "git", "curl", "flock"))),
    reason="the deploy script runs on Linux",
)

# Answers like the API. It reads the commit and backend/behaviour.txt when it starts, as the real one does.
FAKE_API = """
import json, subprocess, sys
from http.server import BaseHTTPRequestHandler, HTTPServer
commit = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
behaviour = open("backend/behaviour.txt").read().strip()
if behaviour == "crash":
    sys.exit(1)
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        path, status, body = self.path.split("?")[0], 200, {}
        if path == "/health":
            status, body = (404, {}) if behaviour == "no health" else (200, {"commit": commit})
        elif path == "/recommend":
            body = {"recommendations": [] if behaviour == "bad search" else [{"Title": "Goblin"}]}
        self.send_response(status); self.end_headers(); self.wfile.write(json.dumps(body).encode())
    def log_message(self, *args): pass
HTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
"""

# Stands in for .venv/bin/python: records pip and Alembic, runs everything else for real.
FAKE_PYTHON = """#!/usr/bin/env bash
case "$*" in
  "-m pip "*) echo "pip $(cat backend/requirements-server.txt)" >> "$CALLS" ;;
  "-m alembic current") [ "$(cat "$DATABASE")" = "$(cat backend/migration.txt)" ] && echo "abc (head)" || echo "abc" ;;
  "-m alembic upgrade head")
    grep -q bad backend/migration.txt && exit 1
    echo migrate >> "$CALLS"; cat backend/migration.txt > "$DATABASE" ;;
  *) exec "$REAL_PYTHON" "$@" ;;
esac
"""


class Server:
    def __init__(self, tmp_path):
        self.tmp = tmp_path
        self.origin, self.repo = tmp_path / "origin", tmp_path / "SeoulMate"
        self.calls, self.database = tmp_path / "calls", tmp_path / "database"
        self.calls.touch()
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]
        (tmp_path / "api.py").write_text(FAKE_API)
        restart = tmp_path / "restart"
        restart.write_text(textwrap.dedent(f"""\
            #!/usr/bin/env bash
            echo restart >> "$CALLS"
            [ -f {tmp_path}/pid ] && kill "$(cat {tmp_path}/pid)" 2>/dev/null
            cd {self.repo}
            "$REAL_PYTHON" {tmp_path}/api.py {self.port} >/dev/null 2>&1 9>&- &
            echo $! > {tmp_path}/pid
            """))
        restart.chmod(0o755)
        self.env = {
            **os.environ,
            "SEOULMATE_DIR": str(self.repo), "SEOULMATE_LOCAL_API": f"http://127.0.0.1:{self.port}",
            "SEOULMATE_RESTART_CMD": str(restart), "SEOULMATE_DEPLOY_WAIT": "2", "SEOULMATE_DEPLOY_POLL": "0.1",
            "SEOULMATE_DEPLOY_LOCK": str(tmp_path / "lock"), "CALLS": str(self.calls),
            "DATABASE": str(self.database), "REAL_PYTHON": sys.executable,
        }
        self.git(self.tmp, "init", "-q", "-b", "main", str(self.origin))
        (self.origin / "backend" / "database").mkdir(parents=True)
        (self.origin / ".gitignore").write_text(".venv/\nruntime_data/\n__pycache__/\n")
        for name in ("community", "list_extras", "user_library", "wrapped"):
            (self.origin / "backend" / f"{name}.py").write_text("")
        self.first = self.release(packages="fastapi==1", migration="one", behaviour="fine")
        self.database.write_text("one\n")
        self.git(self.tmp, "clone", "-q", str(self.origin), str(self.repo))
        python = self.repo / ".venv" / "bin" / "python"
        python.parent.mkdir(parents=True)
        python.write_text(FAKE_PYTHON)
        python.chmod(0o755)
        subprocess.run([str(restart)], env=self.env, check=True)
        until = time.monotonic() + 10
        while not self.running and time.monotonic() < until:
            time.sleep(0.05)
        self.calls.write_text("")

    def git(self, folder, *args):
        identity = ("-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false")
        done = subprocess.run(["git", *identity, *args], cwd=folder, capture_output=True, text=True, check=True)
        return done.stdout.strip()

    def release(self, **files):
        """A new commit on main; keywords set the files the pretend server reads."""
        names = {"packages": "requirements-server.txt", "migration": "migration.txt", "behaviour": "behaviour.txt"}
        for key, content in files.items():
            (self.origin / "backend" / names.get(key, f"{key}.py")).write_text(content + "\n")
        self.git(self.origin, "add", "-A")
        self.git(self.origin, "commit", "-q", "-m", f"release {files}")
        return self.git(self.origin, "rev-parse", "HEAD")

    def deploy(self, *options):
        return subprocess.run(["bash", str(SCRIPT), *options], env=self.env, capture_output=True, text=True, timeout=60)

    @property
    def code(self):
        return self.git(self.repo, "rev-parse", "HEAD")

    @property
    def running(self):
        done = subprocess.run(["curl", "-s", f"http://127.0.0.1:{self.port}/health"], capture_output=True, text=True)
        return done.stdout

    def close(self):
        try:
            os.kill(int((self.tmp / "pid").read_text()), signal.SIGTERM)
        except (OSError, ValueError):
            pass


@pytest.fixture
def server(tmp_path):
    pretend = Server(tmp_path)
    yield pretend
    pretend.close()


def test_update_then_rollback_then_forward_again(server):
    second = server.release(packages="fastapi==2")
    done = server.deploy()
    assert done.returncode == 0, done.stdout + done.stderr
    assert server.code == second and second in server.running
    assert server.calls.read_text().split("\n")[:2] == ["pip fastapi==2", "restart"]

    done = server.deploy("--rollback")
    assert done.returncode == 0, done.stdout + done.stderr
    assert server.code == server.first and server.first in server.running
    assert "pip fastapi==1" in server.calls.read_text()

    assert server.deploy().returncode == 0
    assert server.code == second


def test_nothing_new_does_not_restart(server):
    done = server.deploy()
    assert done.returncode == 0 and "Already running" in done.stdout
    assert server.calls.read_text() == ""


@pytest.mark.parametrize("behaviour", ["crash", "bad search"])
def test_a_broken_version_goes_back_by_itself(server, behaviour):
    server.release(behaviour=behaviour, packages="fastapi==2")
    done = server.deploy()
    assert done.returncode == 1 and "previous version is running again" in done.stdout, done.stdout
    assert server.code == server.first and server.first in server.running
    assert server.calls.read_text().split("\n")[:4] == ["pip fastapi==2", "restart", "pip fastapi==1", "restart"]


def test_code_that_cannot_start_is_never_restarted(server):
    server.release(community="this is not python")
    done = server.deploy()
    assert done.returncode == 1 and "Nothing was restarted" in done.stdout
    assert server.code == server.first
    assert "restart" not in server.calls.read_text()


def test_a_migration_waits_for_the_option(server):
    second = server.release(migration="two")
    done = server.deploy()
    assert done.returncode == 1 and "--migrate" in done.stdout
    assert server.code == server.first and server.calls.read_text() == ""

    done = server.deploy("--migrate")
    assert done.returncode == 0, done.stdout + done.stderr
    assert server.calls.read_text().split() == ["migrate", "restart"]
    # The rollback leaves the newer database alone.
    assert server.deploy("--rollback").returncode == 0
    assert server.database.read_text() == "two\n" and server.code == server.first != second


def test_a_failed_migration_changes_nothing(server):
    server.release(migration="bad")
    done = server.deploy("--migrate")
    assert done.returncode == 1 and "Nothing was restarted" in done.stdout
    assert server.code == server.first and server.database.read_text() == "one\n"


def test_back_to_a_version_without_health(server):
    """The very first deploy starts from code that has no /health yet."""
    old = server.release(behaviour="no health")
    assert server.deploy().returncode == 0
    server.release(behaviour="crash")
    done = server.deploy()
    assert "previous version is running again" in done.stdout, done.stdout
    assert server.code == old


def test_refuses_changed_files_and_a_second_deploy(server):
    server.release(packages="fastapi==2")
    (server.repo / "backend" / "community.py").write_text("x = 1\n")
    done = server.deploy()
    assert done.returncode == 1 and "community.py" in done.stdout
    server.git(server.repo, "checkout", "-q", "--", ".")

    assert server.deploy("--rollback").returncode == 1  # nothing deployed yet
    assert server.deploy("--what").returncode == 1
    assert server.calls.read_text() == ""


def test_status_changes_nothing(server):
    server.release(packages="fastapi==2")
    done = server.deploy("--status")
    assert done.returncode == 0 and "1 commits on main" in done.stdout
    assert server.code == server.first
