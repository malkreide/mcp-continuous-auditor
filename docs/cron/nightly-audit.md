# Nightly audit cron (Plan Phase 4)

A daily 03:00 OpenClaw cron job that audits the target MCP server unattended and
reports to Telegram. It is the proactive layer of the plan: *"Morgens ungefragt
ein Audit-Report auf Telegram, Findings als Issues."*

Two halves, by design:

| Half | Artifact | Responsibility |
|---|---|---|
| **Truth** | `scripts/nightly-audit.sh` + `scripts/nightly_audit_report.py` | Run the deterministic gates, classify the result, decide the exit code. |
| **Routing** | the OpenClaw isolated agent (`openclaw/cron/nightly-audit.json`) | Read the result, open/​update issues, gate the PR on a human OK, announce. |

The agent never overrides the exit code — the CI gates are the source of truth,
never an opinion (`openclaw/workspace/SOUL.md`).

## Flow

```
03:00  cron fires (isolated turn)
  └─ bash scripts/nightly-audit.sh
       1. git pull target (read-only, no push)      ← AGENTS.md / TOOLS.md
       1b. lockfile gate    (declared bound vs. the lock that installs)
           — runs BEFORE `uv sync`, which re-locks and would erase the evidence
       2. ruff + mypy + pytest
       3. schema-drift gate  (generate_schemas.py --check)
       4. promptfoo eval     (tool-output contract + OWASP red-team)
       5. write .audit/nightly-report.md + .audit/nightly-summary.json
       └─ exit 0 green | 2 findings | 1 hard-fail
  └─ agent reads the summary and routes:
       exit 1 → announce the hard-failure report, STOP (no issue, no PR)
       exit 0 → run scripts/sync_findings_issues.py (opens nothing; CLOSES the
                issues whose gate this run measured and found clean)
                announce "all green"
       exit 2 → run scripts/sync_findings_issues.py (deterministic: opens/updates
                one tracking issue per finding class, closes the classes this run
                cleared, deduped by a marker)
                announce the report, which asks: "reply OK to authorise a draft PR"
  └─ --announce delivers .audit/nightly-report.md to Telegram
```

### The exit-code contract

`scripts/nightly_audit_report.py` reduces the gate exit codes plus the
promptfoo JSON to one outcome:

- **0 green** — every gate passed.
- **2 findings** — schema drift (the deterministic schema gate diverged, or a
  promptfoo `is-json`/contract assert failed), a red-team hit (an OWASP plugin
  case succeeded against the surface), a lockfile whose recorded bound disagrees
  with `pyproject.toml`, and/or a red ruff/mypy/pytest.
- **1 hard-fail** — a gate could not *run*: a missing binary, a failed
  `uv sync`, promptfoo could not start, or **promptfoo reported provider/model
  errors**. An unresolvable or unauthorised model is a hard failure, never a
  silent pass (see below).

`schema_drift` and `redteam` are surfaced as separate booleans in
`nightly-summary.json` so the agent opens one issue per finding class with the
right label.

## Which target — and how many

Until 2026-08-06 the answer was a constant in `scripts/nightly-audit.sh`:

```bash
TARGET_REPO="${TARGET_REPO:-malkreide/zurich-opendata-mcp}"
```

So the nightly run audited **one** server out of a portfolio of 44 and nothing in
its output said so. That is the same class as the sweep that reported "33 von 33
ok" against 43 active servers: a true sentence about the wrong set. The default
is gone. The script now refuses to run without one of two explicit answers:

```bash
AUDIT_MANIFEST=manifest.json scripts/nightly-audit.sh          # the whole portfolio
TARGET_REPO=malkreide/zurich-opendata-mcp scripts/nightly-audit.sh   # one named target
```

**Sweep mode** takes the target list from `coverage_manifest.py --format json`,
read and validated by `scripts/coverage.py` — the same module every probe uses,
so the shell does not parse the manifest itself and there is no twelfth copy of
the rule. It then re-execs *itself* once per target, each with its own
`AUDIT_DIR` under `.audit/targets/<name>/`, so single-target mode stays the only
code path that runs a gate. Each child gets an outer time bound
(`SWEEP_TIMEOUT_TARGET`, default 7200s) above the per-gate bounds: over 44
targets one wedged child takes the night, and a night that produced nothing is
indistinguishable from a night that found nothing.

The sweep ends with `n/44 abgedeckt`, and its exit code is the portfolio-level
version of the same three answers:

| Code | Meaning |
|---|---|
| 0 | every manifest entry measured or excused, no findings |
| 2 | complete coverage, findings on at least one target |
| 1 | coverage **incomplete** — at least one target was not measured |

A child that hard-fails (its own exit 1: a gate could not *run*) is neither a
clean target nor a finding. It is an unmeasured one, it is named in the summary
under `OHNE ERGEBNIS`, and it costs the sweep its completeness. `1` outranks `2`
for the reason the rest of this repository exists: a run that did not look
everywhere has not raised a finding, it has raised nothing.

`AUDIT_ALLOW_SKIP` excuses entries, one `id:grund` per line. The reason is
mandatory and gets printed — a skip without one is not a skip, it is a gap with
an alibi.

## The two human gates

1. **Issues are automatic, PRs are not.** On findings a committed script
   (`scripts/sync_findings_issues.py`) opens or updates one tracking issue per
   finding class (labels `schema-drift` / `redteam` / `audit-finding`),
   **deterministically** deduped by a hidden marker — the agent only runs it, it
   does not eyeball open-vs-reuse (Analysis U-C, mirroring the weekly `live-probe`
   job's routing). It does **not** open a PR.

   It also **closes**, which is why it now runs on a green night too. An issue
   nothing ever closes reads as noise within weeks, and the answer to noise is to
   switch the routing off — the close is what keeps it credible, not what makes
   it tidy. The close is per label and needs more than `outcome == "green"`: the
   summary's `green` is deliberately computed *without* the not-measured flags,
   so a green night can carry a gate that produced no verdict. Each label
   therefore gets the same three answers every probe report here gets
   (`docs/probes/README.md`):

   | label | closed on a green night **unless** |
   |---|---|
   | `redteam` | `graded_layer_ran` is false — a determ-only profile never ran the model-graded layer |
   | `dns-rebinding` | `host_allowlist_unconfigured` — fail-open is a deployment state, not a measurement |
   | `audit-finding` | `transport_boot_unmeasured` or `lockfile_unmeasured` |
   | `schema-drift` | (nothing — the gate either ran or the night hard-failed) |

   A hard-fail leaves every label untouched: the audit did not complete, so
   nothing it failed to say is an all-clear. Closing an issue on that would put a
   "fixed" stamp on a comparison that never happened. The announced report ends with
   *"reply `OK` to authorise a draft PR"*. The draft PR is created only in a
   **later** turn, after your explicit Telegram OK, on a branch `fix/<slug>`,
   never on `main` (`openclaw/workspace/AGENTS.md`). A cron turn is a single
   fresh turn — it cannot block waiting hours for approval, so the approval is a
   separate, human-initiated message. This write path is **agent-assisted and
   manual, not an automated finding→PR pipeline** (demonstrated in
   `examples/worker-tdd-demo/`; Analysis U-D).

2. **Merge is always yours.** The PR is a draft; CI is the pass/fail oracle; you
   merge.

## Hard-fail on an unresolvable model

Required behaviour: *"Bei nicht aufloesbarem Modell: hart fehlschlagen, nicht
still ausweichen."* Enforced at three layers:

- **The OpenClaw job** sets an explicit `payload.model` and `payload.fallbacks:
  []` (strict). OpenClaw then *"fails the run with an explicit validation error
  instead of silently falling back"* when the model cannot be resolved.
- **`install.sh`** *requires* `OPENCLAW_AUDIT_MODEL` (no default) and passes
  `--fallbacks ""`, so the job can never be registered against an implicit model.
- **The eval** — if the promptfoo grader/provider model is unresolvable, the
  aggregator counts the provider errors and returns exit **1**; the agent
  announces the hard failure and opens nothing. It never reports the surface as
  "safe" just because the red-team could not run.

## Install

On the gateway host (the dedicated Pi / VM — see
`docs/deployment/raspberry-pi.md`), from the repo root:

```bash
OPENCLAW_AUDIT_MODEL="anthropic/claude-opus-4-6" \   # explicit, resolvable; see note
TELEGRAM_ANNOUNCE_TO="123456789" \                   # your Telegram chat/user id
  openclaw/cron/install.sh
```

- `DRY_RUN=1` prints an offline preview; it does not query the Gateway or prove model availability.
- Installation always leaves the job **disabled**. Enable by ID only after pilot/operations acceptance.
- `OPENCLAW_CRON_REPLACE=1` edits exactly one existing `nightly-audit` job in place and disables it; failed validation does not delete the previous job.
- Use the [fixed runtime, protected state/workspace and service contract](../deployment/openclaw-compatibility.md).
- For a Telegram forum topic, use `TELEGRAM_ANNOUNCE_TO="-1001234567890:topic:42"`.

> **Writer ≠ checker.** Keep `OPENCLAW_AUDIT_MODEL` a *different* model family
> than the promptfoo grader (`defaultTest.options.provider`, default
> `openai:gpt-4o-mini`; override with `GRADER_PROVIDER`) so the agent interpreting
> the audit is not the model grading it (README "Independent grader"). The writer
> is Anthropic, so the grader must NOT be an Anthropic model.

`openclaw/cron/nightly-audit.json` is the version-controlled source of truth for
the schedule and the agent prompt; `install.sh` reads it and fills the `${…}`
placeholders from the environment. OpenClaw has no config-file import for cron
jobs, so the CLI registration is how the spec goes live.

### Prerequisites on the host

- The repo is checked out and the cron runs from its root (the agent calls
  `scripts/nightly-audit.sh` by repo-relative path).
- `git`, `uv`, `node`/`npx`, `python3` on `PATH`.
- Egress allowlist permits the target repo origin and the Zürich endpoints
  promptfoo's fixtures were recorded against (`TOOLS.md`).
- The GitHub PAT is scoped to the target repo with **issues: write** (to file
  the drift/red-team tickets) in addition to contents + pull-requests.

## Manage

```bash
openclaw cron list --all --json    # includes disabled jobs; record returned ID
# Only after the approved pilot / operations acceptance:
openclaw cron enable <id>
# A manual run is a real audit and may send a report / route issues:
openclaw cron run <id>
openclaw cron edit  <id> --model "<ref>" --fallbacks ""   # change model, stay strict
openclaw cron remove <id>          # uninstall
```

The job reads `scripts/nightly-audit.sh` fresh on every run, so updating the
auditor is a `git checkout` in the checkout the cron runs from — no reinstall
unless the cron *spec* itself changed. When a release adds a **gate**, that is an
operational step rather than a code change, and it has an order at Tier 2. Both
paths: [docs/deployment/updating.md](../deployment/updating.md).

## Relationship to the other jobs

- **`ci.yml`** (per-PR, in the target repo) is the merge gate. The nightly job
  does not replace it — it watches `main` between PRs.
- **`live-probe.yml`** (weekly, in the target repo) probes the *live* Zürich
  endpoints for structural drift. The nightly job runs the *offline*
  deterministic suite (recorded fixtures, no live calls) every day.

Outputs land in the gitignored `.audit/` work dir; nothing here is committed by
the job.
