#!/usr/bin/env python3
"""Pinned CLI/Gateway compatibility; ephemeral state, disabled jobs, no inference.

Linux only (process-group cleanup). Never installs a system service, enables a
job, invokes an agent, or sends a channel message. Fixture credentials below are
public non-secret strings and only test local configuration/availability.
"""

from __future__ import annotations

import json
import os
import shutil
import signal
import socket
import subprocess
import tempfile
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import TextIO

ROOT = Path(__file__).resolve().parents[1]


@contextmanager
def local_model_catalog() -> Iterator[str]:
    """An actual local catalog, never a paid provider or an inference endpoint."""
    unexpected: list[tuple[str, str]] = []

    class Catalog(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path != "/v1/models":
                unexpected.append(("GET", self.path))
                self.send_error(503)
                return
            body = json.dumps(
                {
                    "object": "list",
                    "data": [
                        {"id": "fixture-model", "object": "model", "owned_by": "compat"}
                    ],
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            unexpected.append(("POST", self.path))
            self.send_error(503, "Inference is forbidden in the compatibility smoke")

        def log_message(self, fmt: str, *args: object) -> None:
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Catalog)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/v1"
        assert not unexpected, f"Unexpected model API calls: {unexpected}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def main() -> None:
    if os.name != "posix":
        raise SystemExit("This smoke test requires Linux process-group cleanup")
    cli = shutil.which("openclaw")
    if not cli:
        raise SystemExit("openclaw is required")
    versions = json.loads((ROOT / "openclaw/runtime-versions.json").read_text())
    with (
        tempfile.TemporaryDirectory(prefix="auditor-openclaw-") as tmp,
        local_model_catalog() as model_url,
    ):
        base = Path(tmp)
        state, workspace = base / "state", base / "workspace"
        state.mkdir()
        workspace.mkdir()
        config = base / "openclaw.json"
        env = {
            **os.environ,
            "HOME": str(base),
            "OPENCLAW_STATE_DIR": str(state),
            "OPENCLAW_CONFIG_PATH": str(config),
            "OPENCLAW_CONFIG_READONLY": "1",
            "OPENCLAW_AUDITOR_WORKSPACE": str(workspace),
            "OPENCLAW_GATEWAY_TOKEN": "compat-fixture-token-never-deploy",
            "TELEGRAM_ALLOW_FROM": "12345",
            "TELEGRAM_BOT_TOKEN": "compat-fixture-never-send",
            "OPENCLAW_AUDIT_MODEL": "compat/fixture-model",
            "TELEGRAM_ANNOUNCE_TO": "12345",
            "PYTHONUTF8": "1",
        }

        def run(*args: str, ok: bool = True) -> subprocess.CompletedProcess[str]:
            result = subprocess.run(
                [cli, *args], env=env, text=True, capture_output=True, timeout=90
            )
            if ok and result.returncode:
                raise RuntimeError(f"{args}: {result.stdout}\n{result.stderr}")
            return result

        version = run("--version").stdout.strip()
        assert versions["openclaw"] in version, version
        # Validate the actual production template BEFORE disabling the channel
        # only in this isolated smoke configuration.
        template = json.loads((ROOT / "openclaw/openclaw.json").read_text())
        config.write_text(json.dumps(template))
        run("config", "validate", "--json")
        template["channels"] = {}
        template["models"] = {
            "providers": {
                "compat": {
                    "baseUrl": model_url,
                    "apiKey": "local-fixture-only",
                    "api": "openai-completions",
                    "models": [{"id": "fixture-model", "name": "Local fixture"}],
                }
            }
        }
        template["agents"]["defaults"]["model"] = {
            "primary": "compat/fixture-model",
            "fallbacks": [],
        }
        template["agents"]["defaults"]["models"] = {"compat/fixture-model": {}}
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        template["gateway"]["port"] = port
        config.write_text(json.dumps(template))
        run("config", "validate", "--json")
        before = config.read_bytes()
        run("gateway", "run", "--help")
        run("cron", "create", "--help")
        run("cron", "edit", "--help")

        def stop(process: subprocess.Popen[bytes]) -> None:
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=10)

        def start(log: TextIO) -> subprocess.Popen[bytes]:
            process = subprocess.Popen(
                [cli, "gateway", "run"],
                env=env,
                stdout=log,
                stderr=log,
                start_new_session=True,
            )
            try:
                for _ in range(30):
                    if process.poll() is not None:
                        raise RuntimeError("Gateway exited during startup")
                    result = run("gateway", "health", "--json", ok=False)
                    if result.returncode == 0:
                        return process
                    time.sleep(1)
                raise RuntimeError("Gateway never became healthy")
            except BaseException:
                stop(process)
                raise

        log_path = base / "gateway.log"
        try:
            with log_path.open("w") as log:
                process = start(log)
                try:
                    # Model rejection is exercised through the real installer.
                    invalid = subprocess.run(
                        ["bash", str(ROOT / "openclaw/cron/install.sh")],
                        env={**env, "OPENCLAW_AUDIT_MODEL": "invalid/no-such-model"},
                        text=True,
                        capture_output=True,
                        timeout=120,
                    )
                    assert invalid.returncode != 0, invalid.stdout
                    jobs = json.loads(run("cron", "list", "--all", "--json").stdout)[
                        "jobs"
                    ]
                    assert not jobs, jobs
                    installed = subprocess.run(
                        ["bash", str(ROOT / "openclaw/cron/install.sh")],
                        env=env,
                        text=True,
                        capture_output=True,
                        timeout=120,
                    )
                    assert installed.returncode == 0, (
                        installed.stdout + installed.stderr
                    )
                    jobs = json.loads(run("cron", "list", "--all", "--json").stdout)[
                        "jobs"
                    ]
                    assert len(jobs) == 1, jobs
                    job = jobs[0]
                    assert job["enabled"] is False, job
                    assert job["payload"]["fallbacks"] == [], job
                    job_id = job["id"]
                    replaced = subprocess.run(
                        ["bash", str(ROOT / "openclaw/cron/install.sh")],
                        env={**env, "OPENCLAW_CRON_REPLACE": "1"},
                        text=True,
                        capture_output=True,
                        timeout=120,
                    )
                    assert replaced.returncode == 0, replaced.stdout + replaced.stderr
                    jobs = json.loads(run("cron", "list", "--all", "--json").stdout)[
                        "jobs"
                    ]
                    assert len(jobs) == 1 and jobs[0]["id"] == job_id, jobs
                    assert jobs[0]["enabled"] is False, jobs
                    assert jobs[0]["payload"]["fallbacks"] == [], jobs
                finally:
                    stop(process)
                process = start(log)
                try:
                    jobs = json.loads(run("cron", "list", "--all", "--json").stdout)[
                        "jobs"
                    ]
                    assert len(jobs) == 1 and jobs[0]["id"] == job_id, jobs
                    assert jobs[0]["enabled"] is False, jobs
                    assert jobs[0]["payload"]["fallbacks"] == [], jobs
                    assert config.read_bytes() == before, "Read-only config changed"
                finally:
                    stop(process)
        except BaseException:
            print(log_path.read_text())
            raise
        print(
            json.dumps(
                {
                    "openclaw": version,
                    "template_valid": True,
                    "unknown_model_rejected": True,
                    "job_disabled": True,
                    "fallbacks": [],
                    "restart_persisted_job": True,
                    "config_unchanged": True,
                    "model_calls": 0,
                    "channel_sends": 0,
                    "scope": "ephemeral Linux CLI/Gateway; no service/host/Docker acceptance",
                },
                indent=2,
            )
        )


if __name__ == "__main__":
    main()
