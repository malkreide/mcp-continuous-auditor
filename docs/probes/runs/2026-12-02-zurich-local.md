# Zurich local HTTP integration — 2026-12-02

This records a bounded local integration, not an external deployment or a full
security/data-quality audit. The target was an actual, separately started
`zurich-opendata-mcp` process, not a mocked response. It was stopped after the run.

## Target and environment

* Target commit: `a3e3f642bc79323c3f6ebb15e3fb1258bba01833`, unchanged.
* Target package: 0.8.0; MCP SDK: 2.3.0; Python: 3.14.10 on Windows.
* Dependencies freshly resolved, not installed from the target's lockfile.
* Final run: 2026-12-02, 12:22:44–12:22:50 UTC.
* Endpoint: `http://127.0.0.1:27837/mcp`; ephemeral process, no longer running.
* Auditor base: `425a32ef09fbd90e0a931c868b6a9c7af9e7b96f`, with the parser
  corrections and regression tests proposed alongside this document.
* Portfolio base: `c904d5513b9d7410508a35c362c5cca8c83f0135`, with an explicit
  modern-HTTP target of `2026-07-28` on the existing Zurich entry.

## Observed replies

| Request | HTTP | Observation |
| --- | --- | --- |
| `tools/list`, modern envelope and required headers | 200 | 26 tools; complete/public/ttlMs 300000 |
| `tools/list`, missing `Mcp-Method` | 400 | HeaderMismatch negative control rejected |
| Probe's `initialize` variant | 400 | Missing modern `params._meta`; not a complete legacy handshake test |
| `GET /sse` | 404 | No SSE endpoint at this local path |
| `server/discover` | 200 | `supportedVersions: ["2026-07-28"]` |

No `Mcp-Session-Id` was issued in the recorded replies. No data-bearing tools
were called. The corrected probe reported:

```json
{
  "measured": {
    "artifact": "2026-07-28",
    "portfolio": "2026-07-28",
    "wire": "2026-07-28"
  },
  "unmeasured": [],
  "findings": [],
  "exit_code": 0
}
```

This is an excerpt, not the unchanged full raw report. The full report and HTTP
trace remain in the user's existing project documentation. The recorded real
Discovery reply is included as `tests/fixtures/spec-discover-2026-12-01.json`;
fixture-based regression coverage is distinct from the actual socket run above.

## Portfolio target scope

The explicit target is **modern HTTP with per-request metadata**, observed with
SDK 2.3.0 at the target commit above. The target's own
[dependency comments](https://github.com/malkreide/zurich-opendata-mcp/blob/a3e3f642bc79323c3f6ebb15e3fb1258bba01833/pyproject.toml#L35-L43)
already distinguish this from legacy `initialize`, which can use `2025-11-25`.
Historical audit metadata is not rewritten, and this single environment does not
certify all versions allowed by a dependency range.

The [official Discovery document](https://modelcontextprotocol.io/specification/2026-07-28/server/discover)
names `supportedVersions`; the previous reader looked only for aliases. The
inventory uses `id`, `repository` and `pypi_dist`; the previous reader did not.
Those were auditor parsing defects, not findings against the target server.

## Verification boundaries

All 52 spec-probe tests passed locally, including the regression tests added
after first observing their failures. Seven offline auditor gates and six
portfolio checks also passed. The full Windows run was **not green**: 1311 tests,
44 failures, 45 errors and two opt-in live-PyPI skips. Linux CI results must be
read independently from the proposed commit's checks; this document does not
turn that Windows result into a successful full-suite run.

External deployment and continuous auditor operation remain unmeasured.
The local protocol measurement does not close every part of
[Issue #65](https://github.com/malkreide/mcp-continuous-auditor/issues/65).
