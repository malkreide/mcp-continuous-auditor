#!/usr/bin/env bash
# Every offline gate of this repository in one command.
#
# The checks themselves live under `scripts/checks/` — one function per gate,
# each runnable against a passed-in tree and therefore testable. This file is
# only the entry point.
set -euo pipefail

# `python` first: under Windows (Git Bash) a venv has no python3.exe, and
# `python3` would start the Store alias instead of the venv (OPS-005).
# `python3` remains the fallback for hosts that ship no `python`.
PY="${PYTHON:-python}"
command -v "$PY" >/dev/null 2>&1 || PY=python3

cd "$(dirname "$0")/.."
exec "$PY" -m scripts.checks "$@"
