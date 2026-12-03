# Tier-0 compatibility contract (OpenClaw 2026.12.1)

Baseline: [`openclaw/runtime-versions.json`](../../openclaw/runtime-versions.json).
This is a fixed compatibility candidate, not a claim that a production host has
been accepted. Revalidate it before upgrades; never install `@latest` as part of
the nightly run.

| Component | Fixed version | Evidence / boundary |
|---|---|---|
| OpenClaw | 2026.12.1 | npm package + real CLI/Gateway CI smoke |
| Node | 24.22.1 | security-patched 24.x; actual CLI CI runtime |
| Python | 3.13.18 | CLI smoke runtime; existing suite also runs on 3.11 and 3.13 |
| uv | 0.13.12 | fixed host candidate; verify executable on selected host in D3 |
| Docker Engine | 29.10.1 | fixed host candidate; architecture, image and isolation acceptance in D3 |
| promptfoo | 0.121.17 | existing `promptfoo/package-lock.json`; install with `npm ci` |

The host candidates for uv/Docker are release pins, **not measured installations**.
Retain OS package revision, Docker CLI/Compose versions and image digest in the
real host record; reject an unavailable platform package rather than substituting
an unrecorded version. Tier 0 does not require KVM, TensorZero or ClickHouse.

## Install and validate before installing any service

Use the reviewed OS-specific Node/Python/Docker installation procedure. Verify
download checksums/signatures; do not pipe network installers into a shell. With
the pinned Node on PATH and a dedicated service user:

```bash
# /opt/mcp-auditor/runtime is operator-owned, immutable to the agent workspace.
npm install --prefix /opt/mcp-auditor/runtime openclaw@2026.12.1
export PATH=/opt/mcp-auditor/runtime/node_modules/.bin:$PATH
openclaw --version
node --version
python3 --version
uv --version
docker version
# From a pinned, reviewed auditor checkout:
(cd promptfoo && npm ci)
```

The unit expects `/opt/mcp-auditor/runtime/bin/openclaw`; create an operator-owned
symlink there to the installed `../node_modules/.bin/openclaw`, and place the
pinned Node executable on the unit's PATH (or symlink `runtime/bin/node`). Keep
the npm-generated package lock for the runtime as a deployment artifact; npm's
transitive resolution is not claimed to be frozen by the OpenClaw version alone.

## Paths and permissions

| Path | Ownership / purpose |
|---|---|
| `/etc/mcp-auditor/openclaw.json` | reviewed template, readable by service; not writable by service |
| `/etc/mcp-auditor/openclaw.env` | root-owned mode 0600, loaded by systemd; never inside sandbox workspace |
| `/var/lib/mcp-auditor/state` | service-owned 0700; SQLite, jobs, credentials and sessions; persistent |
| `/var/lib/mcp-auditor/workspace` | service-owned pinned auditor checkout; only intended workspace mounted rw |
| `/opt/mcp-auditor/runtime` | operator-owned Node/OpenClaw installation |

Create the state/workspace directories before starting the unit, owned by the
dedicated `mcp-auditor` user. Copy the policy files from `openclaw/workspace/`
to the workspace root (AGENTS.md, SOUL.md, TOOLS.md, IMPROVE.md). A workspace
containing only those policy files cannot execute `scripts/nightly-audit.sh`:
the complete reviewed auditor checkout must be present. Do not copy `.env`,
gateway state or model/bot credentials into that workspace.

The environment file must include `OPENCLAW_GATEWAY_TOKEN`, Telegram values
and the explicitly selected model/provider settings from `.env.example`.
For manual maintenance, use the **same** HOME, OPENCLAW_STATE_DIR,
OPENCLAW_CONFIG_PATH and OPENCLAW_AUDITOR_WORKSPACE as the unit. Keep maintenance
environment outside the mounted workspace; do not assume the repo `.env` was
loaded or that a second CLI profile edits the running Gateway.

```bash
# In a protected maintenance environment with those variables set:
OPENCLAW_CONFIG_READONLY=1 openclaw config validate --json
openclaw gateway run --help
openclaw models list --json
DRY_RUN=1 OPENCLAW_AUDIT_MODEL=provider/model TELEGRAM_ANNOUNCE_TO=12345 \
  bash openclaw/cron/install.sh
```

The preview does not contact the Gateway, prove provider access, or check existing
jobs. Live installation validates config, requires an exact available catalog
model, and reads **all** jobs including disabled ones. Unknown/unavailable models,
invalid config, failed inventory and ambiguous duplicates stop before mutation.
An available catalog model is not proof its provider will accept a future request.
The explicit model and empty fallback chain remain in the persisted job.

## Service lifecycle

The old `openclaw start --config ...` unit is invalid for this version. Use the
foreground `openclaw gateway run` and `OPENCLAW_CONFIG_PATH` in
[`deploy/tier0/openclaw.service`](../../deploy/tier0/openclaw.service). Persistent
state is explicitly writable under ProtectSystem=strict. Exit 78 (invalid config)
does not enter a restart loop. Do not also run `openclaw gateway install`: that
creates another native service and can start it immediately.
The unit requires systemd 254+ and delegates a `gateway` subgroup for OpenClaw's
agent-exec cgroup supervision. Older systemd (for example Debian Bookworm's 252)
does not satisfy this contract. Check `systemd --version` on the selected host;
CI's foreground smoke cannot demonstrate service-owned cgroup delegation.

After D1/D3 approval and offline validation, the operator may install the unit,
check `systemd-analyze verify`, start it, query `openclaw gateway health --json`,
restart and verify the same job ID/state. Linux CI checks syntax and an ephemeral
foreground restart; it does not prove boot/autostart or hardening on your host.

## Scheduling remains disabled until acceptance

Both committed job specs and the installer now default to **disabled**. The config
also explicitly disables automatic memory dreaming.
OpenClaw 2026.12.1 otherwise creates its own enabled daily memory
promotion job at startup; disabling only our two job specs would miss it. The
real smoke rejects any unexpected job before installing the disabled audit job.
Legacy heartbeat settings are retired in 2026.12.1; do not add
`agents.defaults.heartbeat`. Existing installations can carry migrated monitor
jobs: inspect their complete inventory and obtain approval before enabling any.
Fresh CLI/Gateway startup does not create heartbeat jobs.
Creation returns the job ID. Duplicate names refuse; `OPENCLAW_CRON_REPLACE=1` edits exactly
one matching ID in place and leaves it disabled. There is no delete-then-create
window. Do not use the job name as a run ID. After the approved pilot/operations
acceptance, explicitly enable the returned ID with `openclaw cron enable <id>`.
Installing these templates never runs an audit or sends a Telegram message.

The production template binds the Gateway to loopback with token auth, isolates
tool calls in Docker and defaults to `network: none`. This default intentionally
cannot clone/install/call external servers: D3 must supply and test the approved
egress path and image/toolchain, without mounting gateway keys. Docker-group access
gives the Gateway powerful host access; Docker does not isolate the credential
holder itself. Issue routing and Telegram consumers need their own acceptance.
External `spec_probe --url` integration remains D5, not part of this CLI check.

## Reproduce the Linux check

```bash
python -m unittest discover -s tests -p test_openclaw_install.py -v
python scripts/openclaw_compat_smoke.py
```

The smoke uses fresh temporary state, dummy credentials, no enabled channels and
only a **disabled** job. Its configured model is a local HTTP catalog fixture;
inference endpoints reject and record any attempt. No cloud provider key is used.
It validates the production template, rejects an unknown
model, creates via the real installer/RPC, restarts the Gateway, and checks the
same job ID, disabled state, empty fallbacks and unchanged read-only config. It
never invokes an agent, provider inference or channel delivery. No system service
is installed by this test. Failed commands/timeouts are failures, not skips.

Sources (fixed tag): [package/engine](https://github.com/openclaw/openclaw/blob/v2026.12.1/package.json),
[cron CLI](https://github.com/openclaw/openclaw/blob/v2026.12.1/src/cli/cron-cli/register.cron-add.ts),
[cron list parsing](https://github.com/openclaw/openclaw/blob/v2026.12.1/src/cli/cron-cli/shared.ts),
[Gateway startup](https://github.com/openclaw/openclaw/blob/v2026.12.1/docs/cli/gateway/running.md),
[immutable config](https://github.com/openclaw/openclaw/blob/v2026.12.1/docs/cli/config.md).
