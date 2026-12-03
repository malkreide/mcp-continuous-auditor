#!/usr/bin/env bash
#
# install.sh — register the daily 03:00 nightly-audit cron job in OpenClaw
# (Plan Phase 4). OpenClaw manages schedules through the CLI (`openclaw cron
# add|edit|remove`), not a config file, so this script is how the committed spec
# in openclaw/cron/nightly-audit.json becomes a live job. The JSON is the single
# source of truth for the prompt; this script reads it and fills the ${...}
# placeholders from the environment.
#
# HARD-FAIL ON UNRESOLVABLE MODEL (the headline Phase-4 requirement):
#   * OPENCLAW_AUDIT_MODEL is REQUIRED — there is no default, so the job is never
#     registered against an implicit/silent model;
#   * the job is created with `--fallbacks ""` (strict, no fallback chain), so
#     OpenClaw fails the run with a validation error if the model cannot be
#     resolved at runtime instead of quietly switching models.
#
# Run from the repo root on the gateway host:
#   OPENCLAW_AUDIT_MODEL="anthropic/claude-opus-4-6" \
#   TELEGRAM_ANNOUNCE_TO="123456789" \
#     openclaw/cron/install.sh
#
# Env:
#   JOB                    which committed spec to install: nightly-audit
#                          (default) or improve-loop (Plan Phase 6c — the
#                          weekly Sunday-04:30 improve run).
#   OPENCLAW_AUDIT_MODEL   (required) explicit, resolvable model ref for the
#                          auditor agent. Keep it a DIFFERENT family than the
#                          promptfoo grader (writer != checker — see README).
#   TELEGRAM_ANNOUNCE_TO   (required) chat/user id the report is announced to
#                          (e.g. 123456789, or -1001234567890:topic:42 for a
#                          forum topic).
#   OPENCLAW_CRON_REPLACE  set to 1 to update one existing job IN PLACE, disabled.
#   DRY_RUN                offline command preview; no Gateway RPC or mutation.
# Jobs are always installed DISABLED. Enable by ID only after operator approval.
#
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
JOB_NAME="${JOB:-nightly-audit}"
case "${JOB_NAME}" in
  nightly-audit|improve-loop) ;;
  *) echo "FATAL: unknown JOB='${JOB_NAME}' — use nightly-audit or improve-loop" >&2; exit 1 ;;
esac
SPEC="${HERE}/${JOB_NAME}.json"

: "${OPENCLAW_AUDIT_MODEL:?set OPENCLAW_AUDIT_MODEL to an explicit, resolvable model ref — there is no default, so the auditor never runs on a silent/implicit model}"
: "${TELEGRAM_ANNOUNCE_TO:?set TELEGRAM_ANNOUNCE_TO to the Telegram chat/user id for the --announce report}"

command -v openclaw >/dev/null || { echo "FATAL: openclaw CLI not found on PATH" >&2; exit 127; }
command -v python3  >/dev/null || { echo "FATAL: python3 not found (needed to read the spec)" >&2; exit 127; }
[ -f "${SPEC}" ] || { echo "FATAL: spec not found: ${SPEC}" >&2; exit 1; }
required_version="$(python3 -c 'import json,sys; print(json.load(open(sys.argv[1]))["openclaw"])' "${HERE}/../runtime-versions.json")"
actual_version="$(openclaw --version)"
[[ "${actual_version}" =~ (^|[[:space:]])${required_version//./\.}($|[[:space:]]) ]] || {
  echo "FATAL: expected OpenClaw ${required_version}; found ${actual_version}" >&2; exit 1;
}
[[ "${OPENCLAW_AUDIT_MODEL}" == */* ]] || {
  echo "FATAL: use an explicit provider/model reference, not an alias" >&2; exit 1;
}

# Pull the schedule, tz and prompt straight out of the committed spec so the CLI
# call can never drift from the reviewed JSON. python reads the file directly —
# the prompt is never interpolated through a shell (TOOLS.md: untrusted/no-eval).
read_spec() { python3 - "$SPEC" "$1" <<'PY'
import json, sys
spec = json.load(open(sys.argv[1], encoding="utf-8"))
key = sys.argv[2]
node = spec
for part in key.split("."):
    node = node[part]
sys.stdout.write(node if isinstance(node, str) else json.dumps(node))
PY
}

CRON_EXPR="$(read_spec schedule.value)"
CRON_TZ="$(read_spec schedule.tz)"
MESSAGE="$(read_spec payload.message)"
THINKING="$(read_spec payload.thinking)"
TIMEOUT="$(read_spec payload.timeoutSeconds)"

# Build the disabled create command before any RPC, for an offline preview.
set -- cron create "${CRON_EXPR}" "${MESSAGE}" --name "${JOB_NAME}" \
  --tz "${CRON_TZ}" --session isolated --model "${OPENCLAW_AUDIT_MODEL}" \
  --fallbacks "" --thinking "${THINKING}" --timeout-seconds "${TIMEOUT}" \
  --announce --channel telegram --to "${TELEGRAM_ANNOUNCE_TO}" --disabled
if [ "${DRY_RUN:-0}" = "1" ]; then
  echo "DRY_RUN: offline preview only; model credentials and duplicate jobs are NOT checked."
  printf 'openclaw'; printf ' %q' "$@"; printf '\n'
  exit 0
fi

# Validate BEFORE touching a job. Listing a model is a local availability check,
# not a paid provider inference; runtime/provider failures still fail the run.
openclaw config validate
models="$(openclaw models list --json)"
python3 - "${OPENCLAW_AUDIT_MODEL}" "${models}" <<'PY'
import json, sys
models = json.loads(sys.argv[2])["models"]
if not isinstance(models, list) or not any(
    isinstance(m, dict) and m.get("key") == sys.argv[1] and m.get("available") is True
    for m in models
):
    sys.exit("FATAL: explicit model is unknown or unavailable; no job was changed")
PY

# Include DISABLED jobs. Never turn an RPC/JSON error into an empty inventory.
jobs="$(openclaw cron list --all --json)"
existing_id="$(python3 - "${JOB_NAME}" "${jobs}" <<'PY'
import json, sys
document = json.loads(sys.argv[2])
jobs = document["jobs"]
if not isinstance(jobs, list) or not all(isinstance(j, dict) for j in jobs):
    sys.exit("FATAL: malformed job inventory")
matches = [j for j in jobs if j.get("name") == sys.argv[1]]
if len(matches) > 1:
    sys.exit("FATAL: multiple matching jobs; resolve ambiguity manually")
if matches:
    identifier = matches[0].get("id")
    if not isinstance(identifier, str) or not identifier or identifier.startswith("-"):
        sys.exit("FATAL: missing or invalid existing job ID")
    print(identifier)
PY
)"

if [ -n "${existing_id}" ]; then
  if [ "${OPENCLAW_CRON_REPLACE:-0}" = "1" ]; then
    # Edit atomically instead of delete-then-create: a failed edit preserves the
    # existing job. No schedule is activated by installation or replacement.
    set -- cron edit "${existing_id}" --cron "${CRON_EXPR}" --message "${MESSAGE}" \
      --tz "${CRON_TZ}" --session isolated --model "${OPENCLAW_AUDIT_MODEL}" \
      --fallbacks "" --thinking "${THINKING}" --timeout-seconds "${TIMEOUT}" \
      --announce --channel telegram --to "${TELEGRAM_ANNOUNCE_TO}" --disable
  else
    echo "A '${JOB_NAME}' cron job already exists (id ${existing_id})." >&2
    echo "Re-run with OPENCLAW_CRON_REPLACE=1 to replace it, or edit it with:" >&2
    echo "  openclaw cron edit ${existing_id} --model \"\$OPENCLAW_AUDIT_MODEL\" --fallbacks \"\"" >&2
    exit 1
  fi
fi

openclaw "$@"
echo "==> installed DISABLED. Inspect: openclaw cron list --all --json"
echo "Enable/run only by the returned job ID after deployment acceptance."
