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
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main() -> None:
    if os.name != "posix":
        raise SystemExit("This smoke test requires Linux process-group cleanup")
    cli = shutil.which("openclaw")
    if not cli:
        raise SystemExit("openclaw is required")
    versions = json.loads((ROOT / "openclaw/runtime-versions.json").read_text())
    with tempfile.TemporaryDirectory(prefix="auditor-openclaw-") as tmp:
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
            "OPENAI_API_KEY": "compat-fixture-no-provider-request",
            "OPENCLAW_AUDIT_MODEL": "openai/gpt-4o-mini",
            "TELEGRAM_ANNOUNCE_TO": "12345",
            "PYTHONUTF8": "1",
        }

        def run(*args, ok=True):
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
        template["agents"]["defaults"]["model"] = {
            "primary": "openai/gpt-4o-mini",
            "fallbacks": [],
        }
        template["agents"]["defaults"]["models"] = {"openai/gpt-4o-mini": {}}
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

        def stop(process):
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGTERM)
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    os.killpg(process.pid, signal.SIGKILL)
                    process.wait(timeout=10)

        def start(log):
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
