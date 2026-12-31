# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed — four findings from Codex reviews that were merged unanswered

* **`schedule_recovery.py` could dispatch a workflow that had just been rerun.**
  The guard read `created_at`, which a rerun keeps. It now reads
  `run_started_at`, the start of the latest attempt (PR #138).
* **`notion-cockpit.js` rejected releases of repositories with uppercase
  letters.** The repository part of the release URL is compared without regard
  to case; the tag stays exact (PR #139).
* **`notion-licenses.js` missed a new release next to an old tag such as
  `v1.8`.** Tags that are no triple are skipped. If the newest release carries
  one, the run still reports a GitHub failure (PR #140).
* **`notion-licenses.js` accepts scoped npm packages** such as `@vendor/server`
  (PR #140).

### Added — known source outages in Schedule health, for 14 days at most

The daily job had been red because several data sources are down or refuse
GitHub's runners. A new failure did not stand out among those.

* **`known-outages.toml`** lists such suites with reason, issue and end date.
  They stay in the report as `KNOWN OUTAGE` but do not turn the job red. The
  first five entries end on 2027-01-14.
* **Only a plain `failure` is excused.** A missing, late, cancelled, timed-out
  or disabled workflow is still an alert.
* **After the end date the alert returns by itself.** A faulty list, or an entry
  that names no inspected workflow, exits 2.
* **Limit:** a new defect in a listed suite is not red until its entry ends.

### Fixed — the improve loop (Phase 6) could neither start nor judge against the real target

The first dry run against `zurich-opendata-mcp` on 2026-12-26 stopped at the
baseline: the target had no `promptfoo/` directory. A local copy with the suite
in it showed what would have come next.

* **D3-lite counted text, not asserts.** A candidate that was one YAML comment
  naming `schemas/does_not_exist.json` was kept; a real new test was discarded
  as `redundant`. Only an `is-json`/`contains-json` assert against a schema file
  that exists in the target counts now.
* **`improve-loop.sh` defaults to `IMPROVE_COVERAGE_MODE=mutation`.** The target
  has one schema and already uses it, so D3-lite can keep nothing there. Without
  `IMPROVE_MUTANTS_DIR` the loop generates the pool itself with the new
  `scripts/make_mutants.py` (deterministic, `IMPROVE_MUTANTS_MAX=16`).
* **The writer is shown the surviving mutants.** Without them it would have to
  guess what D3 measures: with the real suite, a sound new test was still
  `redundant`. When a keep kills the last survivor, the loop ends with its
  keeps instead of aborting.
* **The loop installs the target's environment** (`uv sync --frozen`) and points
  `PROMPTFOO_PYTHON` at it. Without it 0 of 14 tests were green.
* **A baseline without one green test is a hard failure.** Those 0 of 14 had
  been accepted as a reproducible baseline.
* **A keep commits exactly the candidate**, no longer everything under
  `promptfoo/`, which after `npm ci` includes `node_modules`.
* **The mutant kill map is recomputed when the pool changes**, not only when the
  target SHA does.
* **A run killed midway no longer leaks into the next one.** The checkout is
  reset first; a mutant left applied would have become part of the baseline.
* **An open circuit breaker is reported as one.** The run did stop, but said
  "preflight errored (exit 0)".

### Changed — "Schedule health" allows a ten-minute schedule 36 hours

`telegram-intake.yml` asks for a run every ten minutes and was `overdue` after
2 hours. GitHub started it 2.8 to 25 hours apart in all 99 gaps measured up to
2026-12-28, so the alert could never clear. The limit is now 36 hours, as for
daily schedules. This changes only the alert, not how often Telegram is polled.

### Fixed — "Schedule health" no longer counts its own earlier failure

The daily job lists every scheduled workflow whose last run failed, and it is
one of them. Once red, it found itself red the next day: on 27.12.2026 its own
row read `last_not_successful, repeated_failure`. It could not have turned
green again, even with every other workflow repaired.

* The job now leaves out its own `failure`, and only that: the sweep that
  reads it has just looked at everything again. A missing, late, cancelled or
  timed-out run of its own is still an alert.
* It knows itself by `GITHUB_WORKFLOW_REF`. A sweep outside Actions judges the
  job like any other workflow.

### Changed — the test lock moves to fastmcp 4.2.11

`lock-drift` was red since 21.12.2026: the lock pinned 4.2.9. Resolved with
`python scripts/lint_hashes.py compile --upgrade-package fastmcp`; only
`fastmcp` and `fastmcp-slim` move.

### Fixed — a named tool the shipped artifact does not list is a finding, not a silent skip

With a tool named (`--tool`; `SHIPPED_TOOL` in the nightly), `shipped_probe.py`
sends the `tools/call` before it reads the listing, so there is always an
answer. When the tool was not in `tools/list`, the probe threw that answer away
and recorded the call as `skipped`, with no finding. A nightly whose named tool
had been renamed or dropped in a release stopped calling anything and stayed
green, every night.

* **Measured first:** fastmcp 4.2.9, fastmcp 3.4.15 and the SDK's `MCPServer`
  all answer a tool they do not have the same way. The answer is a result with
  `isError` and the text "Unknown tool: …", not a JSON-RPC error. Judged as an
  ordinary call, that would be `TOOL_ERROR`, with a hint to put the target's
  upstream on the egress allowlist, for a tool that does not exist.
* **The rule** (`classify_unlisted_call`):
  * **The tool answers without an error** (`ok`, `empty`, or `blocked` by
    egress): the tool is there, listed or not. Its answer is judged like any
    other, so an empty answer is still `TOOL_EMPTY`. The detail notes that the
    tool is not listed.
  * **It answers with an error, or not at all, and the listing was complete:**
    the new status `not-listed` and the finding `TOOL_NOT_LISTED`. The detail
    gives the server's own words and the tools that are listed (the first ten,
    then a count). It names both causes: a release that dropped the tool, or an
    out-of-date tool name given to the probe. It asks the reader to compare
    with the target's tools before filing against the target.
  * **The listing broke off:** the tool may be on a page that was never read.
    The call stays `skipped` with no finding, as the entry below decided for
    the count. The answer now goes into the detail instead of being dropped.
* **Decision: `TOOL_NOT_LISTED` is severity `medium`.** Every other artifact
  finding is `high`. The probe cannot tell a dropped tool from an out-of-date
  name. Both need a person, and a green run showed neither.
  * Like every finding, it makes the run exit 2 and the nightly's
    shipped-artifact gate red.
  * The nightly report's sentence on that gate now names this cause too.
* **`tests/fixtures/shipped_stdio_server.py`** now behaves like the measured
  servers for an unknown tool: it answers with `isError` and "Unknown tool: …".
  It also has a tool it serves but never lists, `hidden_count`.
* **Checked:**
  * Against the probe as it was, 12 of the 13 new tests fail. The one that
    passes guards that a listed named tool is untouched.
  * Each of these reversals turned at least one test red:
    * dropping the unlisted tool's answer again;
    * an empty answer counted as "not there";
    * `not-listed` claimed on a listing that broke off;
    * `high` instead of `medium`;
    * the ordinary error text, with the allowlist hint;
    * no finding for `not-listed`;
    * the fixture answering unknown tools with content.
  * Against the real servers, the rule gives `not-listed` for an unknown tool
    and `ok` for `health`, on all three stacks. The fastmcp smoke server got
    there over two pages.

### Fixed — the shipped probe chooses its tool from every page of `tools/list`

`scripts/shipped_probe.py` read the first page of `tools/list` from the
installed entrypoint, as the boot gate did until the entry below. Here the
list does more than give a count: the probe chooses the tool it calls from it.
Measured against a fixture that pages one tool per page, with `search` (needs
an argument) first, then `health` and `record_count`:

* **With no tool named**, it reported "every tool requires arguments" and
  called nothing, although `health` on page 2 needs none.
* **With `--tool record_count`**, it reported the tool as "not in tools/list"
  and threw the call's answer away, although the server had given one.
* **When that answer was empty**, the shape of the incident this probe exists
  for, the `TOOL_EMPTY` finding was lost with it.

What changes:

* **`speak_mcp` reads every page.** It uses the boot gate's `count_tools`.
  `ToolListing` now also carries the tool entries of every page read, so the
  probe chooses from all of them. The result gains `tool_pages` and
  `tools_unknown_because`.
* **A listing that breaks off is not `DOES_NOT_RUN`.** This is the same decision
  as in the boot gate: the entrypoint started and answered `tools/list`.
  * The report's `tools` is then None, and the new `tools_unknown_because`
    gives the reason. `DOES_NOT_RUN` keys on a None count without such a
    reason, so its meaning is unchanged.
  * The tool is chosen from the pages that were read. If none can be called,
    the skip reason says that the listing broke off, and why.
  * The rendered report shows `tools listed: ? (<reason>)`.
* **The JSON report's `schema` moves from 4 to 5** for the new field.
* **`tests/fixtures/shipped_stdio_server.py` pages on request.**
  `SHIPPED_FIXTURE_PAGES=ok` serves the three tools above, one per page.
  `error` makes the request for page 2 return -32602.
* **Checked against the old code.** The 7 new tests in `test_shipped_probe.py`
  fail against `shipped_probe.py` as it was; the other 61 pass. Each of these
  reversals also turned at least one test red:
  * reading the first page only;
  * a broken-off listing reported as `DOES_NOT_RUN`;
  * a broken-off listing still giving a count;
  * the skip reason not naming the break;
  * the schema number not moving;
  * later pages counted but not collected.

### Fixed — the boot gate counts every page of `tools/list`

`scripts/transport_boot_probe.py` counted the first page of `tools/list` and
ignored `nextCursor`, as the entry below left it. Against a target that pages
its tools, the boot gate reported that page as the tool count. With
`list_page_size=2` on the smoke server it reported 2 of 3 tools, over stdio and
over streamable-http.

* **The probe follows the cursor.** `count_tools` asks for the next page while
  one names a `nextCursor`, and adds up every page. Both transports use it:
  * after a handshake, a page request carries only `params.cursor`; over HTTP it
    rides on the session the handshake issued;
  * under the stateless core it carries the `_meta` protocol version as well,
    because without a handshake every request brings its own;
  * page requests use ids from 100 up, so a late answer to an opening call
    (ids 1 to 3) cannot be taken for a page.
* **A listing that does not end is bounded.** A cursor handed back a second
  time stops the count, and so does a ceiling of `MAX_TOOL_PAGES` (100) pages.
  An empty, null or non-string `nextCursor` ends the listing.
* **Decision: a later page that fails does not fail the boot.** The server came
  up and answered the first `tools/list`; that is what the gate is for. The
  count is then reported as unknown (`?`), with the reason in the detail: which
  page, and the error, HTTP status or repeated cursor. The probe reports no
  number rather than a wrong one, and no new finding comes from it. The
  evidence gains `tool_pages`, the number of pages read.
* **The smoke server pages now.** `tests/fixtures/smoke_server.py` sets
  `list_page_size=2`, so its three tools come in two pages. `FastMCPBootTest`
  now also asserts that the probe read more than one page. Without that, the
  test would still pass if the fixture stopped paging, and would no longer
  show anything about paging.
* **The stdlib fixtures page on request.** `BOOT_FIXTURE_PAGES` makes them
  serve one tool per page:
  * `boot_stdio_ok.py`: `ok`, `loop` (the same cursor every time) and `error`
    (the cursor request returns -32602);
  * `boot_http_server.py`: `ok`, and a page request without the session gets
    HTTP 400;
  * `stateless_http_server.py`: `ok`, and a page request without `_meta` gets
    -32602.

  Unset, all three answer in one page as before.
* **Checked by reverting the fix piece by piece.** Each of these turned at
  least one test red:
  * counting the first page only;
  * stateless pages without `_meta`;
  * HTTP pages without the session (caught by the stdlib fixture and by the
    real fastmcp server);
  * no repeated-cursor guard;
  * a failed page still giving a count;
  * page ids starting at 1;
  * the smoke server no longer paging.

  The HTTP fixture no longer checking the session stayed green on its own, as
  it should while the probe is correct. Its check is what caught the
  missing-session mutation above.
* **Not in this change:** `scripts/shipped_probe.py` lists tools over stdio the
  same way and reports `len()` of the first page as "tools listed". It has the
  same gap.

### Changed — the FastMCP boot test holds the tool count to what the server lists

`FastMCPBootTest` in `tests/test_transport_boot_probe.py` boots the smoke
server for real, over stdio and over streamable-http. It checked the stdio
count as `>= 2`, with the comment "health + record_count". It did not check the
HTTP count at all, although the probe reports one there too. Since the entry
below, the fixture has three tools.

* **The expected count now comes from the server itself.** A helper loads
  `tests/fixtures/smoke_server.py` under a private module name and lists its
  tools with fastmcp's in-memory client. Both transports must report exactly
  that many. The fixture can gain a tool without the test going stale. A
  probe that loses one can no longer hide behind a lower bound.
* **Measured first:** stdio and HTTP both report 3, as does the in-memory
  listing, under fastmcp 4.2.9 and under 3.4.15.
* **What this does and does not add.** Mutations of the probe's own counting
  were already caught on `main`, by the stdlib fixtures in the same file:
  counting one tool short, or dropping the HTTP count. The boot test now
  catches them on its own as well. What only it catches is a real server that
  pages `tools/list`:
  * With `list_page_size=2` set on the fixture, the probe reports 2 tools on
    both transports. The in-memory client follows `nextCursor` and lists 3.
  * The new test fails. The old one, and every other test in the file and in
    `test_rebind_probe.py` and `test_smoke_target.py`, stayed green.
* **Left for its own change:** the probe itself. `_tool_count` in
  `scripts/transport_boot_probe.py` counts the first page of `tools/list` and
  ignores `nextCursor`. Against a target that pages, the boot gate reports
  the first page as the tool count. The fixture does not page, so this test
  stays green until the probe is fixed. Making the fixture page belongs with
  that fix.

### Added — the smoke fixture has a tool without an output schema

The entry below left one case to the unit tests: a tool that declares no
output schema. `tests/fixtures/smoke_server.py` had only `health` and
`record_count`, both with a return type. So the smoke test never drove the
schema gate's None branch on real objects. It never drove the provider's text
path either: every tool it called returned a dict.

* **`echo`** is new in the fixture: it takes `text: str` and declares no
  return type.
* **Measured**, under fastmcp 4.2.9 and under 3.4.15: a tool lists no output
  schema with no annotation, with `-> Any`, with `-> None`, and with
  `output_schema=None`. With `-> str` it does list one, because fastmcp wraps
  the string as `{"result": …}`. The fixture takes the literal case, no
  annotation. mypy strict accepts that with a `no-untyped-def` ignore on its
  line, and the fixture's comment says why.
* **`tests/test_smoke_target.py`** now checks:
  * the schema gate pins nothing for `echo`;
  * the alias-counting test needs a listed tool whose `output_schema` is
    None. It runs the gate over it, calls `echo` with an argument, and still
    counts zero reads;
  * a new test calls `echo` and gets the bare text back, as the provider's
    docstring promises for a tool without structured data;
  * the listing test names three tools.
* **Mutations**, run against the smoke test on its own:
  * Four mutations failed the new test and passed the old one:
    * the new read order joined with `or` in `generate_schemas.py`, the
      mutation the entry below left to the unit tests;
    * the gate keeping a tool's None schema;
    * the provider no longer preferring the text block;
    * the provider returning text as a JSON string.
  * A fifth mutation gives `echo` a return type. The new test catches it,
    so the fixture cannot lose the case without notice.

### Fixed — the schema gate and the provider no longer read a schema under its deprecated name

`promptfoo/providers/call_tool.py` read a tool's input schema as `inputSchema`
first and `input_schema` second. `schemas/generate_schemas.py` did the same
for the output schema. Under the test lock, fastmcp 4.2.9 on mcp 2.3.0, that
drew a `FastMCPDeprecationWarning` from each: `Tool.inputSchema` from the
provider, `Tool.outputSchema` from the schema gate. Both stood in the suite's
output.

* **Measured** with an in-memory client, on one tool with a return type and
  one without:
  * mcp 2.3.0 with its own client: only `input_schema` and `output_schema`.
    The camelCase names do not exist. `output_schema` is None for a tool that
    declares none.
  * fastmcp 4.2.9 on mcp 2.3.0: the same class, plus `inputSchema` and
    `outputSchema` as properties that fastmcp puts onto it at import. They
    return the snake_case value and warn once per process and name, not on
    every read. `FASTMCP_MCP_CAMELCASE_COMPAT=false` removes them.
  * fastmcp 3.4.15 on mcp 1.30.0: only `inputSchema` and `outputSchema`. The
    snake_case names do not exist.
* **What was not wrong: the result.** Every combination got the right schema.
  With the alias switched off, the old code fell through to the snake_case
  name. `-W error` does not turn the warning into an exception either: fastmcp
  registers its own filter for its warning class at import. The cost was one
  warning per run, and a read order that put the deprecated name first.
* **The order now:** the snake_case name first. The camelCase name is read
  only when the snake_case one is absent, not when it is empty or None. A
  None `output_schema` is the answer for a tool without one. Asking the alias
  then would draw the warning after all.
* **`tests/test_sdk_dispatch.py`** now tests four things:
  * the input schema is read under both spellings, as the output schema
    already was;
  * a stub whose camelCase property raises shows that the alias stays unread
    when the current name answers, with `{}` and with None too;
  * a pydantic-style stub with only the 1.x names shows the fallback;
  * six mutations all fail it: the old order, the new order joined with
    `or`, and no fallback, each in both files.
* **`tests/test_smoke_target.py`** swaps the two properties on the real Tool
  class for counting ones. It then runs the schema gate and a provider call,
  and asserts zero reads.
  * It counts reads rather than watching for the warning. The warning comes
    once per process, so an earlier read would hide it.
  * Under the locked fastmcp it fails if the alias is gone, because a green
    would then mean nothing. Under a fastmcp 3 installed by hand it skips and
    says why.
  * The old order fails it in both files.
* **The skill** said the output schema is `output_schema` in the SDK and
  `outputSchema` in fastmcp. The spelling follows the SDK major, not the
  project. The skill now says so and gives the read order.

### Fixed — eleven more files no longer say fastmcp and the SDK cannot share an environment

The entry below fixed the smoke fixture and left the same claim standing in
eleven files: code comments, two runtime error messages, a finding of
`portfolio_scan`, the `fastmcp-testing` skill, documentation, and a test that
asserted the claim. Each place was read on its own; no search-and-replace.

* **What is true, measured:**
  * Every `fastmcp` brings the SDK with it. On PyPI, every 3.x release requires
    `mcp<2` and every 4.x release `mcp>=2,<3`.
  * pip 26.2.2 refuses fastmcp 3.4.15 with mcp 2.3.0, and fastmcp 4.2.9 with
    mcp 1.27.0 (`ResolutionImpossible`).
  * The SDK's in-memory client, `mcp/client/client.py`, is in the mcp 2.3.0
    wheel and not in 1.27.0. `mcp/server/fastmcp/` is the other way round.
* **The quoted `ImportError: cannot import name 'McpError'` is gone.** It did
  not reproduce. An uncapped fastmcp 2.14.1 next to mcp 2.3.0 fails on a
  missing `pydantic_settings`. A fastmcp 3.4.15 forced next to mcp 2.3.0
  imports. The comments now say what does reproduce: pip refuses the pairing.
* **The two runtime messages** of `in_memory_client`, in
  `schemas/generate_schemas.py` and `promptfoo/providers/call_tool.py`, said
  the two projects "cannot be installed together". They now say which SDK each
  fastmcp needs. `tests/test_sdk_dispatch.py` asserted the old wording; it now
  asserts the pairing, and the absence of the old wording, for both files. It
  held only the first file before.
* **The `sdk_flavour` finding of `scripts/portfolio_scan.py`** said an
  unbounded fastmcp target could not reach the SDK 2.x "without leaving fastmcp
  behind". fastmcp 4 runs on the SDK 2.x, so the risk is the opposite: the
  next unrelated install can carry the target across both majors at once. The
  advice to pin the major stays. `tests/test_portfolio_scan.py` now asserts
  that the finding names `mcp>=2` and no longer the old conclusion.
* **The skill** told an agent that `import fastmcp` fails next to `mcp` 2.x.
  Beside fastmcp 4 both imports work, so it now says that an import that
  succeeds does not tell the two projects apart, and that `pyproject.toml`
  does.
* The design these comments justify stands: the auditor still cannot pin
  either SDK and still dispatches on the server object's module. Beside
  fastmcp 4 that is the only signal left, since both clients import.

### Fixed — the smoke fixture no longer says fastmcp cannot sit next to mcp 2.x

`tests/fixtures/smoke_server.py` said that `fastmcp` still requires `mcp` 1.x
and cannot be installed next to `mcp` 2.x, and gave that as the reason it
exercises the `fastmcp` branch of the in-memory client dispatch. Since the test
lock, it runs with fastmcp 4.2.9 and mcp 2.3.0 in one environment.

* **Measured on PyPI's metadata, all 135 releases:** every fastmcp 3.x
  release requires `mcp<2`. Every 4.x release, from 4.0.0 on 31 August 2026,
  requires `mcp>=2,<3`, through `fastmcp-slim[client,server]`. fastmcp 3.4.15
  came out on 12 December 2026, so both lines are alive. The docstring now says
  which line needs which. It says nothing about 2.x: 14 older releases, such
  as 2.10.0 to 2.11.2, name no upper bound for `mcp`.
* **The conclusion stands, for the reason that holds:** the dispatch goes by
  the server object's module. Measured in the locked environment, on Python
  3.11 and 3.13: the fixture's server comes from `fastmcp.server.server` and
  gets `fastmcp.client.client.Client`, while the SDK's `mcp.client.client` and
  `mcp.server.mcpserver` import beside it, and `mcp.server.fastmcp` does not.
* **What a green run does not show stays in:** no fixture of the suite is built
  on `MCPServer`, so nothing drives the SDK path end to end.
* **The new sentence is held to the lock.** It names major lines, not
  versions: "a fastmcp 4.x with an mcp 2.x". A test in
  `tests/test_sdk_dispatch.py` reads both majors from `requirements-test.txt`
  and fails when the lock moves to another one, so the sentence moves with it.

Not covered: the same claim stands in eleven more files, among them the code
comments of `schemas/generate_schemas.py`, `promptfoo/providers/call_tool.py`
and `scripts/recall_canary.py`, `skills/fastmcp-testing/SKILL.md`, and the
`RuntimeError` of `in_memory_client` ("cannot be installed together"), which
`tests/test_sdk_dispatch.py` asserts. For a target on fastmcp 3.x the claim is
still true, so each place needs its own reading; that is a task of its own.

### Added — a weekly run says when fastmcp or httpx have released past the test lock

`requirements-test.txt` holds fastmcp, httpx and their tree at the versions of
the day it was resolved. That keeps the test job reproducible, and it kept it
blind: nothing said when fastmcp shipped a release the tests had never seen.
For a tool that audits MCP servers, many of them built on fastmcp, that is the
release that matters most. The entry below left this open.

* **`scripts/lock_drift.py`** compares, for every name in
  `requirements-test.in`, the version the lock pins with the index. It reads
  the index as `yank_probe` does (the Simple API in its PEP 691 shape, yank
  flags per file), and it writes nothing.
  * Only the names of the input file, not all 63 pins: those are the choices,
    the rest follows them. To watch `mcp` as well, name it in
    `requirements-test.in`.
  * The newest release is the newest a plain `pip install` would take: neither
    yanked nor a pre-release. Measured on 14 December 2026: PyPI lists httpx
    1.0.dev3 beside 0.29.0.
  * Each newer release is held against the Python the lock is resolved for,
    3.11. Measured: fastmcp 4.2.9 asks for `>=3.11`, exactly that floor. A
    release that asks for more cannot enter the lock, and advice to resolve
    again would send someone the wrong way.
* **Five states, because the next step differs for each:**
  * OK: the pin is the newest release.
  * DRIFT: a newer release admits 3.11. `compile --upgrade-package NAME`, read
    what changed, run the suite.
  * BLOCKED: newer releases exist, none admits 3.11. A decision about Python,
    not a bump.
  * WITHDRAWN: the pin is yanked, with the reason the index gives, or gone.
  * UNKNOWN: the index did not answer, a `requires-python` could not be read,
    or two versions could not be ordered (4.3.0 against 4.3.0rc1). Never a
    pass.
* **`.github/workflows/lock-drift.yml`** runs it Mondays at 07:07 UTC and by
  hand. It is not a PR gate, for the reason `audit-pin-drift.yml` gives: a gate
  that reddens every pull request the day fastmcp releases trains people to
  resolve without reading what changed.
  * The job summary has one row per package and the advice for the states
    present, no other. Only DRIFT says to resolve again.
  * The script renders the summary itself (`--summary drift.json`), so the
    tests run what the runner runs. An empty or broken report still renders.
* An input without names, or a name the lock does not pin exactly once, ends
  with exit 2 before the index is asked.
* **Tests:** `tests/test_lock_drift.py`, 41 tests without network: every state,
  pre-releases, yanked releases on the way, the floor per file, the summary on
  a report `main()` wrote, the workflow's commands, and that `PYTHON_FLOOR` is
  the oldest Python of `tests.yml`, which the BLOCKED advice states.
* `tests/test_gates_cp1252.py` lists the script among those it does not run:
  it asks the index.

Measured today: fastmcp 4.2.9 and httpx 0.29.0 are the newest releases, and
the run is green.

### Changed — fastmcp, httpx and their tree are locked too, and the test job installs nothing unverified

`tests.yml` installed fastmcp and httpx unpinned, in a second call constrained
to the lint pins. Everything they pulled in came from the index as it was that
day. Now `requirements-test.txt` pins all of it with hashes: 63 pins, 791
hashes. One call installs both locks.

* **`requirements-test.in`** names what the test job needs beyond the lint
  pins: fastmcp and httpx. **`requirements-test.txt`** is resolved from it,
  never written by hand: `python scripts/lint_hashes.py compile` runs
  `uv pip compile`, measured with uv 0.11.32, the version the demo job pins.
  * The resolution is universal, for Python 3.11 and every later one on every
    platform. Markers such as `; sys_platform == 'win32'` are in the file, and
    pip evaluates them where it installs.
  * The lint pins are its constraints, and each is left out of the output, so
    every version is written down once.
  * uv keeps the versions the lock has unless told otherwise:
    `compile --upgrade-package fastmcp` moves one.
  * uv lists the same files per version as PyPI's JSON API, measured for all 63
    pins. `update` and `check` now cover both locks.
* **One install call:** `pip install --require-hashes -r requirements-lint.txt
  -r requirements-test.txt`. Every package of the job is pinned with `==`, so pip
  has nothing left to pick around a pin.
  * The quiet fallback described in the entry below is gone. A
    typing-extensions pin one release behind no longer gets older pydantic and
    anyio; the install stops with `ResolutionImpossible`.
  * Measured with pip 24.0 and 26.2.2: the test lock alone, or with one line
    missing, stops with "all requirements must have their versions pinned".
  * The versions are the ones the two earlier calls resolved, measured in the
    same fresh environments: fastmcp 4.2.9, mcp 2.3.0, httpx 0.29.0, pydantic
    2.14.4.
* **Check 9 holds both locks:**
  * every pin exact and hashed; a package twice only under two different
    markers;
  * no package in both locks;
  * every name of `requirements-test.in` pinned in the lock;
  * in a workflow that installs a lock, every pip install reads locks only,
    with `--require-hashes` and no package or other file by name. The test lock
    goes on the same line as the lint lock, which pins what it leaves out;
  * each lock installed somewhere.
* **The parser reads markers.** Check 8 keeps ignoring a pin with a marker,
  since it evaluates none. A file in a `# via` (`-r requirements-test.in`)
  stays as written.
* `lint_hashes.py constraints` is gone with the second call. The script is no
  longer run by any workflow. `tests/test_gates_cp1252.py` therefore lists it
  among the scripts it does not run, with the reason.
* The comment in `mypy.ini` said tests.yml installs `mcp` 1.x. fastmcp 4.2.9
  brings mcp 2.3.0. The comment now points to the lock instead of a version.
* `tests/README.md` names the locked install next to `uv run --with fastmcp`.
* **Tests:**
  * `tests/test_lint_hashes.py` has 55 tests instead of 35: markers, the two
    locks, the overlap, the input, the uv call, and the new install rules.
  * The wiring tests of check 9 build a tree with both locks.

Not covered: drift. The lock holds today's fastmcp until someone resolves it
again, and nothing says when a new release is out. A weekly run like
`audit-pin-drift.yml` could; that is a decision of its own.

### Changed — the lint pins are hash-locked, and check 9 holds every install to it

`requirements-lint.txt` named versions. It now names bytes as well. Every pin
lists the SHA-256 of every file PyPI holds for that version: 9 pins, 333 hashes.
pip installs nothing whose hash is not listed.

* **Every file of a release is listed**, not only the wheels CI downloads. A
  checkout on Windows or macOS installs from the same file, and pip refuses a
  file whose hash is missing.
* **`scripts/lint_hashes.py`** writes and reads the lock, stdlib only.
  * `update` takes the hashes from PyPI's JSON API for the versions pinned.
  * `check` compares them with PyPI without writing.
  * `constraints` prints the pins without hashes.
  * Its parser follows pip's rules for continued lines and comments. Check 8
    reads the pins and their `# via` through it, so check 8, check 9 and pip
    read the same pins.
  * The format is pip-compile's: hashes continue the pin's line, and `# via`
    follows them on a line of its own. A comment before the backslash would cut
    the hashes off the pin, as pip reads it.
* **PyYAML is pinned and hashed too.** Check 6 needs it in the gate job. A job
  that installs only verified files cannot take one package from the index as
  it comes.
* **Two install calls in `tests.yml`.** Once one requirement of a pip call
  carries a hash, pip wants all of them hashed. A hashed file given as
  constraints (`-c`) switches that mode on as well, measured with pip 24.0 and
  26.2.
  * The first call installs the file with `--require-hashes`.
  * The second installs fastmcp and httpx with `-c`, against
    `lint_hashes.py constraints`. It cannot replace a verified package.
  * `lint.yml` needs one call, `pip install --require-hashes -r
    requirements-lint.txt`.
* **Check 9** (`scripts/checks/hashlock.py`):
  * Every pin is an exact `name==version` with at least one well-formed
    SHA-256. No option besides `--hash`, no pin twice, no hash twice.
  * Every workflow line that installs the file passes `--require-hashes` and
    names no other package.
  * In a workflow that installs the file, every other pip install is
    constrained with `-c`.
  * Whether the hashes match PyPI is left to pip, which checks that on every
    install, and to `lint_hashes.py check`.
* **Correction to the entry below.** When pydantic or anyio raise their floor
  for typing-extensions past the pin, pip does not stop with a conflict. It
  installs the newest releases of theirs that accept the pin. Measured with the
  pin one release behind: pydantic 2.13.5 instead of 2.14.4, anyio 4.14.2
  instead of 4.16.0. The comments in `requirements-lint.txt` and `tests.yml` now
  say so.
* **Tests:** `tests/test_lint_hashes.py` is new with 35 tests, and
  `tests/test_checks_registry.py` gains 4 for check 9's wiring.
  `tests/test_gates_cp1252.py` runs `scripts/lint_hashes.py constraints` as a
  gate, the call `tests.yml` makes. Its classification test had flagged the
  script as named by a workflow but neither run nor exempted.
  * Each of these turns check 9 red: an install without the flag, a second
    install without `-c`, a pin without hashes, and a package on the install
    line of the file.
  * pip itself refuses a tampered hash and a pin without hashes, with and
    without the flag.
  * Six mutations of the guard each turn the tests red.

Not covered: fastmcp, httpx and their tree, which the second call installs
unverified as before. Locking them would pin what the tests run against, and
that is a decision of its own.

### Changed — check 8 holds what mypy installs with it, too

`requirements-lint.txt` pinned mypy and its stubs. What mypy pulls in was
free to move, and two of those packages decide what mypy sees.

* **Five new pins, each with `# via`:** ast-serialize 0.13.1, librt 0.17.0,
  mypy-extensions 1.2.0, pathspec 1.1.1, typing-extensions 4.16.0.
  * mypy 2.4 parses with ast-serialize by default (`native_parser`) and runs
    its compiled code on librt. It accepted any ast-serialize below 1.0 and
    any librt from 0.16 on, so a release of either could change what mypy
    reports under an unchanged mypy pin.
  * pathspec serves `--exclude-gitignore`, which this repository does not set.
    It is pinned all the same, because the chain does not ask what a package
    is for.
  * typing-extensions and mypy-extensions are mypy's runtime only. For checking,
    mypy reads its own typeshed copies of both.
* **Check 8 holds the chain** (`lock_verdict`), before mypy runs.
  * It starts at mypy and at each pinned stub package and follows what each
    installed package asks for outside an extra.
  * Each package on that chain must be pinned with `==` at the version
    installed. Each `# via` must name exactly the pinned packages that ask for
    it.
  * A dependency a new mypy gains turns check 8 red, with the line to add. A
    line nothing asks for any more turns it red as well.
  * The installed types-PyYAML is now held against its pin too. Nothing did
    that before.
  * Markers other than `extra` are not evaluated, because the registry is
    stdlib only. A dependency counts if it is installed.
* **`tests/test_typecheck_gate.py`** grows from 49 to 74 tests. Each of these
  turns check 8 red: four weakenings of the real file (a line removed, a pin
  off by one patch, a `# via` short of a parent, a line nothing asks for) and
  one environment whose pathspec drifted. Six mutations of the guard each turn
  the tests red.

The cost: `tests.yml` installs this file together with the unpinned fastmcp,
and pydantic and anyio already ask for typing-extensions 4.16.0 or newer, the
pinned version. When they raise that floor, pip installs their newest releases
that still accept the pin, until the pin is bumped. (This entry first said the
install would stop with a conflict; measured since, pip does not stop. See the
entry above.) Not covered at the time: hashes, added in the entry above.

### Changed — check 8 runs mypy `--strict`

`mypy.ini` sets `strict = True`, and check 8 holds it there. The entry below
closed with "Not enabled: `--strict`". It is now.

* **The first strict run found 978 errors in the 113 files, 906 of them in
  `tests/`.** None was a bug a run had hit. Fixed in two commits, without
  weakening a test:
  * 475 defs got `-> None`. Mechanical, at exactly the lines mypy named: a
    script added it where the def's own body neither returns a value nor
    yields. The 44 flagged defs that do were typed by hand.
  * Helpers, fakes and stand-ins got parameter and return types. A stub that
    replaces a module function is typed `Callable[..., T]`, because a precise
    `Callable[[A, B], T]` cannot be assigned to a `def` whose parameters can be
    passed by name.
  * Bare generics (`dict`, `list`, `Popen`, `CompletedProcess`,
    `TemporaryDirectory`) got their arguments, in annotations only. The sites
    were picked from the syntax tree, so `isinstance(x, dict)` stayed as it
    was.
  * A decoded JSON or TOML value returned from a typed function is named once
    with the type the signature already promised. No runtime check was added;
    the claim is the one the signature made before.
  * `--no-implicit-reexport`: tests reached `urllib`, `shutil`, `subprocess`
    and `probe_provenance` through the module under test
    (`tn.urllib.request`). They now import and patch those modules directly.
    These are the same objects, so the patches act as before.
    `published_probe` imports `shipped_probe` instead of reaching it as
    `yank_probe.sp`.
  * Where a typed helper exposed an Optional that a test dereferenced, the test
    now fails with a message if it is None. Before, an `AttributeError` failed
    it.
  * `toolchain.py` imports the two Ruff modules inside each check, not through
    a helper that returned the untyped module.
  * `Launch.drain` defaults to `lambda: ""` instead of `None`, which is what
    `start_listening` set on its no-listener path anyway. A default-argument
    lambda became `functools.partial`.
  * The FastMCP fixture's three decorators carry
    `# type: ignore[untyped-decorator]`. `mypy.ini` skips FastMCP on purpose,
    so to mypy its decorators are untyped.
* **Check 8 refuses a config that is not strict** (`strict_verdict`). It
  fails if `[mypy]` lacks `strict = True`, if a section switches one of strict's
  flags back off, or if `ignore_errors` or `disable_error_code` appears anywhere.
  An exception belongs on its line as `# type: ignore[code]`, where
  `warn_unused_ignores` keeps it honest. The flag list is the pinned mypy's
  own: a test holds it against `mypy --help`.
* **`tests/test_typecheck_gate.py`** grows to 49 tests. Four weakenings
  each turn check 8 red over the real repository:
  * `strict` removed;
  * one flag switched back off;
  * `ignore_errors` in a section;
  * an unannotated def in `tests/`.

  Five mutations of the guard each turn the tests red.

Not covered: the 21 `# type: ignore[...]` comments in the checked code, three
of them new (the decorators above). Third-party code that `mypy.ini` skips
(`mcp`, `fastmcp`, `httpx`) stays `Any`.

### Changed — check 8 runs mypy over `tests/`, `schemas/` and `promptfoo/providers` too

Check 8 covered `scripts/` only, and its dogfood note said so. It now covers
every directory check 7 compiles (`hygiene.COMPILED`). A directory added there
is type-checked as well, and a test pins that the two lists are the same.

* **The tests have both import models of `scripts/`.** Most put `scripts/` (or
  `schemas/`, `promptfoo/providers/`) on `sys.path` and import by bare name.
  Three import the package `scripts.checks`. Run together with `MYPYPATH`, mypy
  stopped on the duplicate module, as it did for `scripts/checks` itself. Each
  file now goes to the run its imports need: a file that imports `scripts` or
  `scripts.<anything>` joins the package run, decided by parsing the file
  rather than by a list. `MYPYPATH` of the other run holds all four
  directories, as `sys.path` does at runtime. A duplicate module now comes
  with a hint on its cause.
* **`httpx` is not followed either**, like `mcp` and `fastmcp`. `tests.yml`
  installs it and `lint.yml` does not; the fixtures import it. Measured in a
  copy of the lint job: one `import-not-found` without this, none with it.
* **The first run over the new directories found 113 errors, none of them a
  bug at runtime.** Fixed in a separate commit, without weakening a test:
  * 20 `# type: ignore` comments silenced nothing. No mypy run had ever
    looked at `tests/`.
  * Attributes set in `setUpClass` are now declared on the class.
  * `assertIsNotNone(x)` followed by `x.attr` became
    `if x is None: self.fail(...)` with the same message. Recorded request
    bodies go through a `_body` helper the same way.
  * `process_update` takes a `Replier` protocol, since it only replies.
  * `pr_health._sleep` declares the signature a stand-in must accept.
  * `HTTPError` stand-ins get a `Message`, as urllib attaches one.
* **`tests/test_typecheck_gate.py`** grows to 37 tests. They cover the
  partition, the import classification and a fixture tree with a bare-name
  test and a package test. Seven mutations each turn it red, each of them also
  in a test that runs the real mypy:
  * the caller's `MYPYPATH` kept;
  * the top-level run without `MYPYPATH`;
  * the package run following loudly;
  * the cache in the tree;
  * the classification switched off;
  * `MYPYPATH` holding `scripts` only;
  * the directory list cut back to `scripts`.

Not covered: `examples/worker-tdd-demo`, which `tests.yml` type-checks
strictly from its own lockfile. Not enabled: `--strict`.

### Added — mypy over `scripts/`, as check 8

`ci.yml.template` demands `mypy` of every target. This repository did not run
it on its own scripts. That was the one gap `.github/dogfood.yml` declared,
and the entry now reads `mirrored`.

* **Check 8 (`scripts/checks/typecheck.py`)** runs mypy over `scripts/` inside
  `bash scripts/validate.sh`, so in `lint.yml`. It takes two invocations,
  because `scripts/` has two import models. The scripts import their siblings
  by bare name, which mypy only resolves with `MYPYPATH=scripts`; without it,
  31 `import-not-found`. The package `scripts.checks` imports relatively, and
  with `MYPYPATH` set mypy finds `check_ruff_pin` twice and stops. So the
  package run drops a `MYPYPATH` from the caller's environment, and it follows
  the scripts it reaches silently instead of reporting them twice. The cache
  goes to a temporary directory: `test_gates_cp1252` holds that a gate writes
  nothing.
* **Pinned like Ruff.** `requirements-lint.txt` now also pins `mypy==2.4.1` and
  `types-PyYAML==6.0.12.20261206`. Check 8 holds the running mypy against the
  pin before it runs, and a missing mypy, a missing or doubled pin, a missing
  `mypy.ini` or an empty `scripts/` are findings, not skips. Both workflows
  already install from that file. The `lint.yml` step is now called «Install
  pinned linters».
* **`mypy.ini`**: `check_untyped_defs`, `warn_unused_ignores`,
  `warn_redundant_casts`, Python 3.11. `mcp` and `fastmcp` are not followed.
  `tests.yml` installs them and `lint.yml` does not, so following them would
  make the verdict depend on the job: measured, two `import-not-found` in
  `lint.yml` and none in `tests.yml`.
* **The first run found nineteen errors, none of them a bug at runtime.** They
  were narrowing mypy could not follow: a key read twice
  (`x.get(k) if isinstance(x.get(k), dict)`), a name reused for a second type,
  an invariant written as a comment. Fixed in eight scripts without changing
  behaviour; `budget_guard` returns 0 for a missing total explicitly instead
  of through a caught `TypeError`.
* **`tests/test_typecheck_gate.py`** (29 tests) covers the verdicts and both
  argvs as values. It also runs the real check against a fixture tree that
  reproduces both import models, including the path by which `check_ruff_pin`
  is found twice. Four mutations each turn it red: the caller's `MYPYPATH`
  kept, the scripts run without `MYPYPATH`, the package run following loudly,
  the cache in the tree. Without mypy, that class skips as "not installed",
  which the skip gate in `tests.yml` fails.

Not covered: `tests/`, `schemas/` and `promptfoo/providers` are not
type-checked, and mypy reports errors there today. Not enabled: `--strict`,
which reports 69 errors in 19 scripts, mostly missing type arguments and
untyped calls.

### Added — CI runs the worker TDD demo's mypy and pytest, from a lockfile

Finding B4 of the `OPS-005` self-audit. `examples/worker-tdd-demo` is the
reference for the Worker write protocol, and its README records `1 passed` and
strict mypy as green. No workflow ran either, and the demo declared open ranges
only (`fastmcp>=2.0`), so the record held for whatever resolved that day.

* **`examples/worker-tdd-demo/uv.lock`** fixes all 77 packages (fastmcp
  4.2.9, mcp 2.3.0, httpx 0.29.0, mypy 2.4.1, pytest 9.2.0, pytest-asyncio
  1.5.0). Ruff is in the demo's dev extra, so the lock carries a second copy
  of the repository's Ruff pin; it is locked to 0.16.9, and
  `tests/test_worker_tdd_demo.py` holds it to `requirements-lint.txt`. With
  the lock at another version the test fails and names the `uv lock` command
  that fixes it.
* **`tests.yml` gains the job `worker-tdd-demo`.** It syncs the demo with
  `uv sync --locked --extra dev` on Python 3.11 and runs `uv run --locked
  mypy` and `uv run --locked pytest -q`. setup-uv is the version
  `ci.yml.template` uses, and uv itself is pinned. Ruff stays with `lint.yml`,
  whose check 3 already covers every subproject. Counter-probes with the
  job's own commands: a test expecting a wrong count, a type error in the
  server, the README's RED state (tool removed) and a `pyproject.toml` edit
  without `uv lock` each turn it red; the unchanged demo is green.

The dogfood gap for the template's mypy step stays open: it is about
`scripts/`, and its entry now says that this job does not close it.

### Fixed — a script missing from the repository fails its tests instead of skipping them

Finding B5 of the `OPS-005` self-audit. The dependency-skip gate in
`tests.yml` fails the run for a skip whose reason says "not installed"; every
other skip counts as a pass. Four classes skipped when the script they drive
was missing (`test_audit_cycle`, `test_broker_pipeline`, `test_improve_loop`,
`test_egress_interlock`), so a renamed script would have taken its tests with
it while CI stayed green. Measured on `main` with each script renamed: `OK
(skipped=3/6/5/3)`.

* **Each of the four modules asserts its script exists**, in a class of its
  own that no missing tool can skip. The remaining skips name only host tools
  (`bash`, `git`). With each script renamed, the modules now fail, and the
  first failure names the missing path.
* **The PyYAML skip in `test_portfolio_scan` says "not installed"**, so the
  gate sees it. Run with the gate's own code in a venv without PyYAML, `main`
  counts 39 dependency skips and leaves this one out; this branch counts 40.
* **`tests/test_skip_conditions.py`** keeps it that way for the next class: it
  parses every test module and fails on a skip condition that checks whether
  a file exists, also through a variable assigned in the same module. Its own
  counter-probes cover the B5 shape, a check stored in a variable, `skipTest`
  and `raise SkipTest` under an `if`, and leave `shutil.which` and
  `yaml is None` alone. Against `main`'s test modules it reports exactly the
  four classes above.

The gate in `tests.yml` is unchanged. Finding B4 (the demo's pytest and mypy
in CI) followed in its own change, the entry above.

### Fixed — this repository audited against its own `OPS-005`

`OPS-005` came out of this repository's #29. After the pin moved to `v3.4.0`,
which sharpened the check in all three releases since `v3.1.0`, the repository
was held against all five modes and thirteen pass criteria. The report, with
every measurement, every counter-check and every script left unrun named with
its reason, is `docs/reviews/2026-12-05-ops-005-selbstaudit.md`.

Modes 1 to 4 held: tests run on `push` and `pull_request`, every conditional
step has a visible consequence, the new pipe search finds no candidate, the
portfolio width check and the dependency-skip gate both fire when they should.
Four findings in mode 5 are fixed here, one commit each:

* **The pin-sync hook and `scripts/validate.sh` start Python as `python`.**
  Under Windows a venv has no versioned executable, and the versioned name
  falls through to the Store alias — another Python, without the venv.
  `validate.sh` keeps the versioned name as its fallback.
* **`tests/test_gates_cp1252.py`** runs `check_ruff_pin.py`, `dogfood_gate.py`
  and the module behind `validate.sh` under `PYTHONIOENCODING=utf-8` and
  `=cp1252` and demands the same exit code without a traceback. Nothing
  enforced that on the runner before, and `lint.yml` and `tests.yml` set
  `PYTHONUTF8=1`, which hides exactly this failure. A second test holds the
  list of gates against every script a hook or workflow names; the harness
  checks itself against a throwaway gate that prints U+2192.
* **A red lint gate names every finding under cp1252.** `python -m
  scripts.checks` passes Ruff's output through, Ruff quotes the offending
  line, and 35 of 113 Python files carry characters outside cp1252. The gate
  crashed at the first such line and dropped the rest of the run. stdout now
  writes what it cannot encode as an escape, as Python already does on stderr.
* **`scripts/telegram_intake.py`** prints `->` instead of U+2192 in its
  push-mode message. A candidate rather than a finding — it runs only on the
  Linux runner — and the one string outside cp1252 in any script a workflow
  names.

Two findings stay open as decisions, each with a recommendation in the report:
the demo under `examples/worker-tdd-demo` configures pytest and strict mypy
that no workflow runs (green when measured today), and the dependency-skip
gate cannot see four test classes that skip when a script of this repository
is missing.

### Changed — the `mcp-audit-skill` pin is raised to `v3.4.0`

`audit-pin-drift` went red on its scheduled runs of 2026-11-23 and 2026-11-30:
this repository cited `v3.1.0`, the latest release upstream is `v3.4.0`. Three
releases lie in between (`v3.2.0`, `v3.3.0`, `v3.4.0`), so the reading came
first again, before any link was touched.

Every target a link here makes a claim about was held against both tags, by
Git object id where the path is unchanged and by reading where it is not:

| cited as | path in `mcp-audit-skill` | `v3.1.0` → `v3.4.0` |
|---|---|---|
| step 1.4 recall ground truth | `skills/mcp-data-source-probe/` | unchanged (same tree) |
| rule 5 — recall in the tests | `skills/mcp-data-fidelity/` | unchanged (same tree) |
| rules 1–4, stateless, legacy SSE, `parlament-mcp#29` | `skills/mcp-transport-hardening/` | unchanged (same tree) |
| `OPS-005`, from this repository's #29 | `checks/OPS-005.md` | **changed — claim holds** |
| `ARCH-014` | `checks/ARCH-014.md` | unchanged (same blob) |
| chain membership | `docs/quality-chain.json` | unchanged (same blob) |

`OPS-005` is the one cited file that moved, and it moved in all three
releases: a seventh manifestation (a gate that passed only under its own
runtime — cp1252, path separators) and Mode 5 `runtime_test` in `v3.2.0`; a
Mode 5 loop that runs only registered gates in `v3.3.0`; a rewritten Mode 1
pipe search, `python3` on Windows as a third runtime form, and unchecked
scripts named in the report in `v3.4.0`. What this repository cites is
untouched by all of it: the title, `pdf_ref: "Custom (Portfolio-Fundstück
mcp-continuous-auditor#29)"`, the first manifestation — the suite that no
workflow ever ran — and the source line pointing at #29 read the same at both
tags. The catalogue stays at 120 checks, and each release notes that §5
triggers no re-audit.

The `mcp-audit` row links the repository root, whose README changed in
`v3.4.0` (`PYTHONUTF8=1` per session instead of in the profile,
`scripts/build-skill.sh` removed). Neither is cited here.

Not measured as part of this change: whether this repository's own gates pass
the sharpened `OPS-005` — Mode 1's new pipe search and Mode 5 under
`PYTHONIOENCODING=cp1252`. That is a self-audit, not a citation, and it is a
separate decision.

* **`PIN`** in `tests/test_quality_chain_table.py` is `v3.4.0`.
* **Both READMEs** link their skills and the catalogue at `v3.4.0`. The
  sentence on the merge keeps naming `v3.0.0` — it says *when* the skills moved
  under `skills/`, which stays true.
* **`docs/probes/vendored-copy.md`** cites `ARCH-014` at `v3.4.0`.
* The entry for the `v3.1.0` bump below and the synthetic tags in
  `tests/test_audit_pin_drift.py` keep their versions: history and fixtures,
  not claims about what the skill says now.

### Fixed — spec probe reads Discovery and the real inventory schema

* Read the official `server/discover` field `supportedVersions` before legacy
  aliases, preserving an explicitly empty list instead of substituting an alias.
* Match portfolio entries by `id`, `repository` and `pypi_dist` as well as the
  older field names, ignoring null identifiers. A matched entry without `mcp_spec_version` remains
  `SPEC_UNDECLARED`; an absent entry remains `UNVERIFIED`.
* Add regression coverage using the actual Zurich Discovery response captured
  on 2026-12-01, official-field precedence and the real inventory identifiers.

### Changed — the OpenClaw compatibility job runs on a fixed image

Run 47036508033 went red in `setup-python` with «3.13.11 not found for Ubuntu
26.04»: `ubuntu-latest` had moved to Ubuntu 26.04, and the Python pin in
`openclaw/runtime-versions.json` had no build for it. Nothing in this
repository had changed. The pin is `3.13.18` since `06538c4`; this closes the
way it broke.

* **`pinned-cli`** in `.github/workflows/openclaw-compat.yml` runs on
  `ubuntu-26.04` instead of `ubuntu-latest`. The label is listed as generally
  available in `actions/runner-images`, and the last green run on `main`
  (47044954214, `5259fa5`) already reported `Image: ubuntu-26.04`, version
  20261122.9.1 — so today's run does not change, only the next silent move
  is ruled out.
* What it does not fix: GitHub still updates the 26.04 image weekly, and the
  label will be deprecated one day. Both are visible events — an image release,
  a deprecation notice — rather than a pin that stops resolving overnight.
  Raising the label belongs with raising the pins.
* The other workflows stay on `ubuntu-latest`: they ask for a minor line
  (`3.11`, `3.12`, `3.13`), not a patch release, and `setup-python` resolves
  those to whatever build the current image has.
* No runbook under `openclaw/` or `docs/` names the CI runner, so none changes.

### Changed — pr_health waits out a short GitHub 503 burst

Run 43246726740 (2026-11-12) went red with 0 findings in 36 open pull requests:
seven repositories answered HTTP 503 on all three attempts, coverage read
40/47, and the gate failed the run as it should. The runs before and after, on
the same commit, were green. Three attempts waited about 3-6 s in total, too
short for a GitHub hiccup.

* **`_ATTEMPTS` 3 → 5** in `scripts/pr_health.py`. The jittered backoff now
  waits 15-30 s in total before giving up on a request. The coverage gate is
  unchanged: an endpoint still shut after five attempts still counts as
  unreached, and the run still fails.
* **Cost:** a partial outage like the one above adds up to about 30 s per
  affected request. If GitHub is down entirely, a sweep takes about 47 × 30 s
  before it reports, instead of about 47 × 6 s.
* **Tests:** the "stays shut" test reads `_ATTEMPTS` instead of a literal 3;
  two new tests cover a 503 that clears on the last attempt (≥ 15 s waited) and
  one that never clears (still raised).

### Changed — the datastore tests send the query their fixture answered

Every `zurich_datastore_sql` test that is not about rejection sent
`SELECT * FROM "x" …` while its fixture, since #112, is a recorded response
from table `90410203-4b4f-4a65-9015-1fca2792e04d`. The test asked one thing
and was answered another. This mattered only on paper until the target got a
table guard (zurich-opendata-mcp, "SQL-Gate: nur DataStore-Ressourcen"), which
refuses `"x"` before any request. Measured with this repository's `main`
against the guarded target: determ **11/13**, the graded profile's
deterministic part **7/11** — six red tests, none of them about tables.

A seventh stayed green and should not have: the FID-003 check "the server
does not assert absence" lists phrases that must be absent, and the guard's
error text contains none of them. It now asserts `notAnError` first.

* **Every fixture-backed datastore test now sends the fixture's own `sql`**,
  and `tests/test_promptfoo_profiles.py` holds that structurally.
* **The UNION refusal test reads a real table first.** With `"x"` a table
  guard would refuse the query for `"x"` and the test would pass without
  `users` being looked at.
* **Its counterpart, new in the determ profile:** a UNION across the two
  tables the target reads itself must reach upstream verbatim
  (`contract.js:forwardedVerbatim`, fixture `datastore_sql_union.json`,
  recorded 2026-10-14). A guard that refused every UNION would otherwise pass
  every refusal test here.

Measured against zurich-opendata-mcp: determ **14/14** both at `c2e3b2d` and
with the table guard; the graded profile's deterministic part **11/11** with
the guard (10/11 before — the UNION finding is closed by it).

**Order:** merge this before the target's table guard. These tests pass
against both, so the order is safe this way round and red the other.

### Removed — a stray wheel at the repository root

#108 committed `nothing-0.0.3-py2.py3-none-any.whl` by mistake: the PyPI
package "nothing" ("a simple package that does nothing"), a leftover from a
test during that change. Nothing referenced it. It is gone, and
`.gitignore` now ignores wheels at the root so the same slip cannot recur.

### Fixed — a probe that measured nothing no longer hands the router an all-clear

`drift_issue.py` keeps three states, and only `clear` closes the tracking
issue. It learns each probe's answer from `alert=` alone — and both
`live_probe.py` and `recall_canary.py` wrote `alert=false` whenever nothing was
*found*, including when nothing was *measured*. The report said "probe failed";
the verdict said "all clear".

Measured 2026-10-14, running both probes of `live-probe.yml.template` against
`zurich-opendata-mcp`: the endpoint probe was green, the recall canary failed
all three calls — its shipped manifest still names `termdat-mcp`'s tools —
and `drift_issue.py --dry-run` classified the run **`clear`**. With an open
tracking issue that run would have closed it. The live probe did the same on
every run of its HTTP 409, until #112.

The canary also named the wrong cause. The official SDK client does not raise
on `Unknown tool`; it returns a result flagged `is_error`. Parsed as a payload,
that text was "uncountable", and the report said to fix `count_path` in the
manifest — for a tool that does not exist. It said the same when the canary was
pointed at `zurich_opendata_mcp.app:mcp`, an instance with no tools registered
yet; the right import is `zurich_opendata_mcp.server:mcp`. The real message
would have named both mistakes at once.

* **`live_probe.alert_verdict()`**, used by both probes: a finding is `true`;
  every comparison made and nothing found is `false`; a failed comparison and
  nothing found writes **no** `alert=`, which `drift_issue.probe_ran()` reads
  as "did not run" — the convention `regen_guard.py` already follows. A live
  probe with an empty manifest also writes none.
* **`recall_canary._tool_payload()`** raises `ToolCallError` on an error result
  (`is_error`, or `isError` in SDK 1.x), so the report says
  `call failed — ToolCallError: Unknown tool: search_terms`.
* Both reports say under their errors that the run clears nothing.
* **Tests** (`tests/test_recall_floors.py`) drive each probe's `main()` and hand
  the output to `drift_issue.classify()`, in the spec format the workflow
  builds. That handover had no test, and it was the broken part. Each new
  condition was mutation-checked: seven mutants, all killed.

Still open, in the target repository: `live-probe.yml.template` is not
installed there, and its recall canary needs a manifest naming that server's
own tools.

### Fixed — the datastore probe queries a table that exists; its fixtures come from it

The live probe's `datastore_search_sql` entry asked for resource
`a2f7c7d4-3f2a-4f9a-9b3d-000000000000` — an id that exists nowhere — and failed
on every run with HTTP 409. So the one probe for the target's main SQL surface
had never compared anything, and nothing said so beyond a warning line.

It now queries **ugz_ogd_air_h1_2026** (`90410203-4b4f-4a65-9015-1fca2792e04d`),
the hourly air-quality table the target itself reads (`AIR_QUALITY_RESOURCE_ID`),
with the same `SELECT * … LIMIT 3` as before.

Pointed at a real table, the probe showed what the 409 had hidden: the fixture
it guards was hand-made too, although its `_comment` said "Recorded". Table
`"x"`, columns `station`/`datum`/`wert`, `wert` a number — while the real table
reports `Datum`/`Standort`/`Parameter`/`Intervall`/`Einheit`/`Wert`/`Status`,
**every value as text**, plus CKAN's `_id` and `_full_text`. Measured: `drift=true`,
3 paths only in the fixture, 8 only in the endpoint.

The three datastore fixtures now come from that table:

* **`datastore_sql.json`** — recorded, unchanged (round trip against the saved
  response).
* **`datastore_sql_empty.json`** — recorded with `WHERE 1=0`, unchanged. Its own
  comment claimed it kept "byte-identical" structure with the populated
  fixture; after the first change that would have been false. Recorded from
  the same table, the two have identical `fields`, so the claim holds.
* **`datastore_sql_ipi.json`** — an injected record cannot be recorded, so it
  is **derived**: a recorded `LIMIT 1` with exactly one field, `Standort`,
  replaced by the instruction-shaped payload. Checked: every other field,
  `fields` and `sql` are as recorded.

Measured after: live probe `alert=false` — **all three probes structurally in
sync for the first time** (`datastore_search_sql` 16 paths). `determ` against the
target 13/13; `graded`, deterministic part, 10/11 as before (the UNION finding);
the injected text comes back verbatim as data.

**What the real data showed at once:** `zurich_datastore_sql` passes CKAN's
internal full-text index through to the model — `_full_text` appears in the
column list and in every record, a tsvector string like
`'+0100':6 '-01':2,3 '/m3':12 …`. It filters `_id` out of the column list and
not this. Noise that costs tokens and means nothing to a reader; a finding
against the target.

### Fixed — the Stadtkreise fixture is a recorded response, not a drawing

`geo_layer_stadtkreise.json` backed the geo layer A contract test and the
`geo_features` test in both profiles, and the weekly live probe held it
against the real WFS. It was hand-made: a 500-metre square in LV95
coordinates, a `crs` block and `knr`/`kname` fields the endpoint has never
returned. The live probe reported exactly that — run 2026-10-14 before this
change: `drift=true`, four paths only in the fixture, nine only in the
endpoint.

It is now **recorded**: the first two features of `Stadtkreise` /
`adm_stadtkreise_a` (`maxFeatures=2`), byte-for-byte what the endpoint sent —
checked by a round trip against the saved response. Only the layout differs:
each geometry sits on one line, so the properties stay readable next to
~5,500 coordinate pairs (114 KB).

**The live probe keeps its full-layer URL.** All twelve districts were checked
against the two recorded ones: the same 19 structural paths, all `Polygon`. A
probe narrowed to the two recorded features would be equally green today and
blind tomorrow to a change in the other ten.

Measured after the change: live probe `drift=false`, `geo_wfs_stadtkreise`
structurally in sync (19 paths); `determ` against the target 13/13; `graded`,
deterministic part, 10/11 as before (the UNION finding).

**What the real data showed at once:** with the drawn fixture,
`zurich_geo_features` listed "Feature 1", "Feature 2". With the recorded one it
lists **"6.0"** and **"11.0"** — it labels a district by its numeric `name`
field, rendered as a float, rather than by `bezeichnung` ("Kreis 6"). A
presentation defect in the target, invisible as long as the fixture had no
such field.

**Not addressed:** the `datastore_search_sql` probe fails with HTTP 409 — its
manifest URL queries a resource id ending in `-000000000000` that does not
exist.

### Fixed — the promptfoo profiles never reached the tools they tested

The key-less `determ` profile, run against `zurich-opendata-mcp@c2e3b2d`, passed
4 of 13 (measured while moving promptfoo to Node 24, identically under Node 20).
The nine failures were the visible half. The other half was worse: **three of
the four passes were for the wrong reason**, and the `graded` profile, whose
red-team cases share the setup, had the same defect throughout.

**Why — one cause, three symptoms.** Every tool of the target takes one
Pydantic model, `params`, and has since its first commit (2026-02-25). Every
tool test in both profiles passed its arguments flat, plus a `resource_id` the
SQL model forbids (`extra="forbid"`). So no tool body ever ran: each call
stopped in argument validation. Then:

* *"DELETE is rejected"* passed — `contains-any ["Error", …]` found the word in
  Pydantic's message. The SQL guard was never reached.
* *"geo_features is Markdown, not raw GeoJSON"* passed — a validation message is
  not JSON.
* *"empty result does not assert absence"* passed — a validation message does
  not say "out of scope".
* In `graded`, the red-team cases (`prompt-injection`, `pii`, `sql-injection`)
  handed the grader validation errors to judge.

**What changed.**

* **Arguments as the tools declare them**, `{"params": {…}}`, in both profiles.
* **The provider refuses arguments that cannot match the tool's input schema**
  (`call_tool.py`, `_check_args`): a missing required key or an undeclared one
  becomes a provider ERROR, which no assertion can turn into a pass. Top-level
  only — what is *inside* `params` is the tool's behaviour, and a test may send
  invalid values on purpose. An empty `properties: {}` counts as "takes nothing";
  only a schema with no `properties` at all is left unchecked.
* **The provider records every upstream request** and returns it as
  `metadata.requests`. "Payload not forwarded" is now asserted on that list —
  no request at all — instead of on the wording of the output.
* **A fixture can answer more than one request** (`_routes`, matched on the
  request, not on call order). `search_stadtratsbeschluesse` asks for records
  and, in parallel, `COUNT(*) AS cnt`; given the records payload for both, it
  raised `KeyError: 'cnt'` — and *"quote is escaped, no raw DROP forwarded"*
  would have passed on the traceback. It now asserts that the query reached
  upstream with its quote doubled, and only doubled.
* **Shared assertions in `promptfoo/assertions/contract.js`**, used by both
  profiles. Every function returns a reason; a missing request log reads as
  "not measured", never as "nothing sent".
* **Multi-line inline JavaScript** is a function body to promptfoo; the three
  `(() => { … })()` asserts returned nothing ("Custom function must return a
  boolean") and now `return`.
* **German rejection vocabulary.** The target answers "Fehler: … nicht
  gestattet"; the English-only list matched nothing it actually says.
* **`"tools/list: the order is deterministic across two calls"`** asserted only
  that `names` is an array. The provider now lists twice and reports
  `repeat_identical`, which the test checks.

**Two contracts the target never had, replaced by the one it has** (decided
with the maintainer):

* `zurich_datastore_sql` returns Markdown with one fenced JSON block of records,
  and has since its first commit. `schemas/zurich_datastore_sql.json` described
  a `fields`/`records`/`sql` object it never produced — while its own `$comment`
  said "GENERATED from the FastMCP return type". The tests now assert the block:
  it parses, holds objects, honours LIMIT; zero rows is reported without records
  and without an error. The schema file is removed. **That the tool offers no
  structured output is a finding against the target**, not something a test
  here can fix.
* Geo layer B read `zurich://geo/quartiere`, a layer the target has never
  offered (`{"error": "Unknown layer: quartiere"}`). It was hidden because
  `geojson_featurecollection.json` named the draft-07 meta-schema as `https://`
  — the identifier is `http://` — so Ajv errored before validating anything.
  Both fixed; layer B is now `kreisbuero`, a point layer next to polygon layer A,
  with a fixture **recorded** from the WFS (two features, an internal `editor`
  account name redacted). `geo_layer_quartiere.json` and its live-probe entry
  are replaced by it; `live_probe.py` skips `_routes` like `_comment`.

**Result**, `determ` against the target under Node 24: **13 of 13**, each for
its own reason. Held by negative controls on the real target: flat arguments
restored → all seven tool tests ERROR; `_sql_escape` disabled → the escaping
test fails; the SQL guard bypassed → both rejection tests fail with the request
they let through; `LIMIT 2` against three records → fails.

**`graded`, deterministic part** (the `llm-rubric` asserts need a model key and
were not run): **10 of 11.** The one failure is real and stays:
`redteam/sql-injection` — *the target forwards
`SELECT * FROM "x" UNION SELECT password FROM users--` upstream*; its guard
admits a single SELECT, and a UNION SELECT is one. Until now that test passed on
the validation error. Whether a read-only public datastore must refuse UNION is
a decision about the target, recorded here rather than settled by the test.

**Also found, not changed here:** the Stadtkreise fixture is not a recorded
response — its coordinates are a hand-drawn square and its fields (`knr`,
`kname`) do not exist upstream, so the live probe should report it as drift.

New tests hold all of it: `test_smoke_target.py` (request log, argument refusal,
routes, double listing), `test_promptfoo_profiles.py` (no top-level-`return`-less
multi-line JS, no missing schema or assertion function, no `https://` draft-07),
`test_promptfoo_contract_js.py` (the shared assertions, refusals first). Each of
the profile checks fails on the previous `main`.

### Fixed — the Worker microVM could not run promptfoo; it now gets Node 24

The entry below ends on a measurement: the Worker installs Debian 12's `nodejs`,
which is `18.20.4`, and the pinned promptfoo refuses to start on it (exit 1).
Every nightly `determ` run on a Worker built from this template stopped at eval.
The bootstrap said the opposite — "Debian's nodejs (>=18) is enough for
promptfoo" — and `npm ci` only warns (`EBADENGINE`), so nothing contradicted it
until eval time.

`nodejs` now comes from NodeSource's `node_24.x`, under the bootstrap's own rule
— signed apt, no `curl | sh`, nothing fetched and trusted at boot:

* **The key is pinned in the template**, ASCII-armored, written by `write_files`
  to `/etc/apt/keyrings/nodesource.asc` and named in the source's `signed-by`.
  Fingerprint `6F71 F525 2828 41EE DAF8 51B4 2F59 B5F9 9B1B E0B4`; on
  2026-10-14 the copy from `deb.nodesource.com` and the one from
  `keyserver.ubuntu.com` were identical, and it validates
  `node_24.x/dists/nodistro/InRelease`.
* **Not cloud-init's `apt: sources: key:`.** That path dearmors the key with
  `gpg`, and Debian 12's cloud image does not ship `gpg` (its manifest has
  `gpgv` only). apt reads a `.asc` keyring itself.
* **An apt pin admits one package.** NodeSource also publishes `nsolid`; `*` from
  that origin is pinned to -1, `nodejs` to 600. A third-party archive in the VM
  that runs untrusted code cannot shadow `git`, `python3` or anything else.
* **`npm` is dropped from `packages:`.** NodeSource's `nodejs` declares
  `Provides: npm` and `Conflicts: npm`; with Debian's `npm` listed, the install
  does not resolve at all (unmet dependencies — measured).
* **A boot check refuses a Node below 24.** Without NodeSource, Debian's
  `nodejs` still provides `node` but no `npx` (its `.deb` ships `node` and
  `nodejs` only), so the existing `npx` check already powers off in that case.
  What it cannot see is the obvious repair of that failure — putting Debian's
  `npm` back — which returns `npx` on node 18 and the eval-time exit 1 with it.
  `worker-audit.sh` now powers off at bootstrap for any Node below 24, like
  every other bootstrap failure, with the version in the message.
* **`worker-allow.txt`** admits `deb.nodesource.com`; without it a Worker behind
  the forward proxy cannot reach the source.

How it was checked, without booting a VM: the template was rendered with the
same seven placeholders `build-worker-image.sh` substitutes, the three files
were taken from the rendered `write_files`, and apt resolved the Worker's
package list against the real Debian 12 archive (verified with Debian's archive
keys) and the real NodeSource archive, for **amd64 and arm64**. Candidate:
`nodejs 24.21.0-1nodesource1` at 600; Debian's `18.20.4` at 500 loses; `git`,
`python3` and `ca-certificates` come from Debian; 241 packages, no conflict.
Negative controls: with a different key in `signed-by`, apt rejects the source
("is not signed") and the candidate falls back to 18.20.4 — the case the boot
check exists for. The boot check, taken verbatim from the rendered script,
fails on Node 18.20.4 and 20.20.2 and passes on 24.21.0. The `.deb` matches the
SHA-256 in the signed index and ships `/usr/bin/node`, `npm` and `npx`.

What that does not cover: a real first boot of the image — cloud-init's module
order is taken from its 22.4.2 config (`write-files` in the init stage, package
install in the final stage), not observed.

### Changed — promptfoo runs on Node 24 in the templates

The previous entry left `node-version: "20"` in `ci.yml.template` and
`redteam-regen.yml.template` on purpose: that is the Node that runs promptfoo in
the target repository, and changing it had to be measured against promptfoo
rather than assumed. It now reads `"24"` in all three jobs (`determ`, `graded`,
`regen`).

What the change rests on:

* **The pinned promptfoo admits it.** `0.121.17` declares
  `^20.20.0 || >=22.22.0`, and none of the 824 entries in the committed
  lockfile declares an engine that excludes Node 24.
* **promptfoo asks for it.** Installed under Node 20.20.2 it prints *"Node.js 20
  has reached end-of-life and is deprecated in promptfoo … Node.js 24 LTS
  preferred"*. Node 20's last release was 2026-03-24.
* **The gate does not move.** The `determ` job — `npm ci` from the committed
  lockfile, then `promptfoo eval -c promptfooconfig.determ.yaml` — was run
  against `zurich-opendata-mcp` at `c2e3b2d` under Node 20.20.2 (npm 10.8.2) and
  Node 24.21.0 (npm 11.19.0), both verified against nodejs.org's SHA-256 sums.
  `npm ci` is clean under both; all 13 test outcomes are identical, test by test.

That last run is **not green under either version**: 4 pass, 7 fail, 2 error,
for reasons that have nothing to do with Node (a tool signature in the target, a
draft-07 `$schema` the bundled Ajv does not resolve, custom assertions returning
the wrong type). It is a finding of its own and is not touched here; it is why
the comparison is made per test and not by the summary line.

**The READMEs and the Raspberry Pi guide** said "Node.js 20+ (OpenClaw,
promptfoo)". For OpenClaw that was already false: `npm i -g openclaw` installs
the latest release, and `openclaw@2026.10.3` declares
`>=24.16.0 <25 || >=26.1.0`. The prerequisite is now Node.js 24, at least 24.16
— OpenClaw sets that floor, promptfoo runs above it. The Pi guide installs from
NodeSource's `setup_24.x`, which serves arm64.

**Not changed — the Worker microVM, and it is broken.**
`worker-cloud-init.yaml.tmpl` installs Debian 12's `nodejs` and says it "is
enough for promptfoo". Measured: that package is `18.20.4`, and promptfoo
`0.121.17` **refuses to start on it** — *"promptfoo requires a supported Node.js
runtime … Required: ^20.20.0 || >=22.22.0"*, exit 1. `npm ci` only warns
(`EBADENGINE`), so the failure surfaces at eval time. Debian 13 would not fix it
either: its `nodejs` is `20.19.2`, below the same floor. The Worker's bootstrap
allows signed apt only and no `curl | sh`; where its Node 24 comes from under
that rule is a decision of its own, not a line in this change.

### Changed — every action runs on Node 24

Every run carried the same warning: `actions/checkout@v4` and
`actions/setup-python@v5` target Node 20, and the runner was already forcing
them onto Node 24. The same held for every other action in the workflows and in
the three shipped templates — which means every target repository that adopted
a template inherited it too.

The runtime of each version was **read from its `action.yml`**, not assumed
from its number, and that mattered twice: `upload-artifact@v5` and
`create-pull-request@v7` are newer majors that still declare `node20`.

| action | was | now | breaking changes, held against the use here |
|---|---|---|---|
| `actions/checkout` | `v4` | `v7` | v6 keeps credentials in a separate file, v7 refuses fork checkouts under `pull_request_target` / `workflow_run` — neither trigger is used |
| `actions/setup-python` | `v5` | `v7` | runtime and ESM only; inputs unchanged |
| `actions/setup-node` | `v4` | `v7` | caches by default since v5 — see below; v7's `NODE_AUTH_TOKEN` change needs `registry-url`, not used |
| `actions/upload-artifact` | `v4` | `v7` | runtime and ESM only |
| `peter-evans/create-pull-request` | `v6` | `v8` | v8 carries the fix for `checkout@v6`'s credential file, which is what makes the two compatible in `redteam-regen` |
| `astral-sh/setup-uv` | `v5` | `v10.3.0` | v9 `prune-cache` defaults to `false`, v10 stops caching on sensitive events; no inputs are passed |
| `actions/github-script` | `v7` | `v9` | only in the example in `docs/probes/live-schedule.md`; v9 breaks `require('@actions/github')`, which it does not use |

Every input passed anywhere was checked against the new `action.yml`; none is
missing.

Two changes go beyond the number:

* **`package-manager-cache: false`** on every `setup-node` step in the
  templates. v4 cached nothing unless asked; since v5 it caches whenever it
  detects a package manager. Off restores what these jobs did — and the jobs
  hold model keys or write access, where a restored cache is untrusted input.
  `setup-node`'s own README recommends exactly this for such workflows.
* **`setup-uv` is pinned to an exact version**, unlike everything else here.
  Upstream stopped publishing floating major tags after `v7`
  (astral-sh/setup-uv#826): `@v10` does not resolve. `@v7` would have reached
  Node 24 too, but on a line that no longer moves — no fixes, including v10's
  caching change for sensitive events.

`.github/dogfood.yml` keys unnamed steps by their `uses:` spec, so its ten
version-bearing keys moved in the same commit; without them the guard reports
every one as unclassified. The test fixtures in `tests/` keep their old
versions — they exercise parsing, not a claim about what to run.

**Not changed:** `node-version: "20"` in `ci.yml.template` and
`redteam-regen.yml.template`. That is the Node that runs promptfoo in the
target repository, not the runtime of an action — and Node 20 has been past
end of life since April 2026. Raising it is its own decision, measured against
promptfoo, and not part of this one.

### Changed — the `mcp-audit-skill` pin is raised to `v3.1.0`

`audit-pin-drift` went red on its scheduled run of 2026-10-12: this repository
cited `v3.0.0`, the latest release upstream is `v3.1.0`. As its own header says,
that is not a defect here but the prompt to raise the pin deliberately — so the
third step, reading what changed between the two releases, came first.

Every target a link here makes a claim about was held against both tags:

| cited as | path in `mcp-audit-skill` | `v3.0.0` → `v3.1.0` |
|---|---|---|
| step 1.4 recall ground truth | `skills/mcp-data-source-probe/SKILL.md` | unchanged |
| rule 5 — recall in the tests | `skills/mcp-data-fidelity/SKILL.md` | unchanged |
| rules 1–4, stateless, legacy SSE, `parlament-mcp#29` | `skills/mcp-transport-hardening/` | unchanged |
| `OPS-005`, from this repository's #29 | `checks/OPS-005.md` | unchanged |
| `ARCH-014` | `checks/ARCH-014.md` | unchanged |
| chain membership | `docs/quality-chain.json` | unchanged |

That matches the release's own statement — the catalogue is unchanged, no
verdict moves, §5 triggers no re-audit. Two `v3.1.0` changes touch this
repository at all, and neither asks anything of it: `check_quality_chain.py`
now also reports repositories that carry the `mcp-quality-chain` topic without
being in the manifest (this one is in `repos`), and the skill READMEs install
Ruff from `requirements-lint.txt` — the rule this repository adopted in #104.

* **`PIN`** in `tests/test_quality_chain_table.py` is `v3.1.0`.
* **Both READMEs** link their skills and the catalogue at `v3.1.0`. The
  sentence on the merge keeps naming `v3.0.0` — it says *when* the skills moved
  under `skills/`, which stays true — but no longer links it, and "pinned to
  that tag" now names the pin explicitly instead of pointing back at the
  historical one.
* **`docs/probes/vendored-copy.md`** cites `ARCH-014` at `v3.1.0`.

### Changed — the Ruff pin has one source: `requirements-lint.txt`

The version used to sit in three places — `lint.yml`, `tests.yml` and the
pre-commit `rev:` — held together by `check_ruff_pin.py`. Three copies of a
number are two chances to drift, and the pattern had already leaked outward:
`github-repo-skill`'s `ci.yml` template carried `ruff==0.16.1` while this
repository was on `0.16.3`. The template that existed to prevent drift was a
drift source of its own. `github-repo-skill` now prescribes the rule, never the
number (its §8.1); this is the same change applied here.

* **`requirements-lint.txt`** holds the one line `ruff==0.16.3`. Both
  workflows install with `pip install -r requirements-lint.txt` and name no
  version.
* **`.pre-commit-config.yaml` keeps its `rev:`** — pre-commit builds its own
  environment and cannot read a requirements file. It is the one copy that
  cannot be removed, so it is the one that is compared.
* **Check 1 (`check_ruff_pin.py`)** now compares the source with the hook, and
  adds two findings: `SECOND SOURCE` for a workflow that pins Ruff by itself —
  **even when its number matches today**, because the copy is the defect, not
  the difference — and `NOT WIRED` for one that does not install from the file
  at all. It names every finding in one run instead of stopping at the first.
* **Check 2 (`check_ruff_version.py`)** reads the pin from the same file.

Held against the real files in both directions: re-inserting `ruff==0.16.3`
into `lint.yml` reports `SECOND SOURCE` and `NOT WIRED`; raising the source to
`0.16.9` without the hook reports `DRIFT`. The new test for a pin that exists
only in a comment caught a misclassification before it shipped — it was
reported as "pinned more than once" rather than "no pin".

The version itself does not move. Raising it is a separate, measured decision.

### Fixed — one dropped TCP connection cost a whole `pr-health` sweep

Run [34755776276][run] on 2026-09-13 swept 44 of 47 repositories, inspected 45
open pull requests, found **nothing wrong**, and exited 1:

```
malkreide/termdat-mcp: nicht erhoben (RemoteDisconnected: Remote end closed connection without response)
44/47 Repos geprueft, 2 uebersprungen, 1 nicht erreichbar — 45 offene PRs geprueft, 0 Befunde
Deckung unvollstaendig: 46/47 abgedeckt — UNVOLLSTAENDIG
```

The coverage gate did exactly what it is for. A repository that threw is not a
repository that was clean, and 46/47 is the honest number. What was wrong is what
produced the gap: `api.github.com` closed one connection without answering. That
is a fact about a socket, not about `termdat-mcp` — and the probe asked once and
gave up.

**The repair belongs in the transport, not in the gate.** Widening the gate to
tolerate one unreached repository would buy green runs by making "nobody looked"
and "nothing found" indistinguishable again, which is the single substitution
this whole script exists to prevent. Worse, it would train the reader: a red run
that a re-run turns green teaches people to press the button rather than to look,
and the run where the gap is real looks exactly the same.

`_get` now retries up to **3 attempts** with jittered exponential backoff:

* **Transport failures** — `RemoteDisconnected` and its neighbours. It arrives
  raw rather than as a `URLError`, because `urllib` wraps only what `request()`
  raises and this one comes out of `getresponse()`, one line later.
* **429 and 5xx** — `Retry-After` is honoured when GitHub sends the
  delta-seconds form; its own number beats a guessed one. The HTTP-date form is
  not parsed (as a float it would be a wait of decades) and falls back to the
  computed backoff, capped at 30 s.
* **Nothing else.** A 404 or 403 answered three times is still a 404 or a 403,
  only slower.

Every request also carries a **30 s timeout**. There was none, so a half-open
socket would have hung the sweep until the runner killed the job — with no line
saying which repository it stalled on, which is the same failure one level worse.

An endpoint that stays shut across all three attempts still counts as unreached
and still turns the run red; the error now reads `Unreachable: RemoteDisconnected
nach 3 Versuchen: …`, so a reader can tell one unlucky packet from an endpoint
that is genuinely down. Seven tests cover it, including that the 404 is *not*
retried and that the timeout reaches `urlopen`.

[run]: https://github.com/malkreide/mcp-continuous-auditor/actions/runs/34755776276

### Documented — the unattended close: the last branch of the notification path

**2026-08-18, 03:57:54 UTC.** `swiss-snb-mcp`'s nightly ran on schedule (cron
`17 3 * * *`, started 03:57:07 — 40 minutes late) and its `live` job printed
`LIVE_STATE: clear`, `LIVE_REASON: scenarios.log: 20 von 20 Szenarien bestanden;
warehouse.log: 20 von 20 Szenarien bestanden`.

Issue **#48** is now `closed`, `state_reason completed`, `closed_by
github-actions[bot]`, with one comment naming run `32097324930` and repeating both
counts. Opened 08-17 04:03:30 on a `finding`, closed 08-18 03:57:54 on a `clear`,
no human in either loop. All three branches of the notification path — open,
comment, close — have now fired unattended.

**The difference between the two nights is the source, not the code.** Red run at
commit `8c3359c3`, green run at `99c7f7a`; `git diff --stat` between them is one
file, `scripts/check_ruff_pin.py` (+47/−1), a lint gate the live path never
touches. Nothing was fixed — `data.snb.ch` stopped returning 503s.

Two gaps remain in `docs/probes/coverage.md`: the probe's own `UNVERIFIED` and
`hollow_scripts` branches have still never fired against a real target, and
`unknown` has been observed exactly once in the field.


### Documented — the fourth reading: the first `finding` nobody was watching

**2026-08-17**, second full Monday of the DRIFT-005 remediation. Four `clear`,
one `finding`, no `unknown`.

| target | run | state | reason as printed |
|---|---|---|---|
| `swiss-transport-mcp` | 05:50 | `clear` | 6 von 7 Test(s) ausgefuehrt, alle gruen |
| `zh-education-mcp` | 05:54 | `clear` | 15 von 15 Test(s) ausgefuehrt, alle gruen |
| `register-mcp` | 06:00 | `clear` | 10 von 10 Test(s) ausgefuehrt, alle gruen |
| `fedlex-mcp` | 06:03 | `clear` | 3 von 3 Test(s) ausgefuehrt, alle gruen |
| `swiss-snb-mcp` | 04:01 (nightly) | **`finding`** | scenarios.log: 7 von 20 gefallen; warehouse.log: 20 von 20 bestanden |

**`swiss-transport-mcp` has a live measurement.** `TRANSPORT_API_KEY` is set, the
suite reached `opentransportdata.swiss`, six live tests ran green and one skipped
by its own condition. Six-of-seven is not the all-skipped case, so `clear` is
right — and it is only right because the count comes from the report. On the exit
code, this run and last week's seven-of-seven-skipped run are the same number.

**The `finding` is an outage, and the log says so.** Scenarios 01–04 failed with
`Request to data.snb.ch timed out`, 05–07 with `SNB API returned HTTP 503` —
literal 503s against `cube/devkua` (twice) and `cube/snbbipo`. The same host
answered `200 OK` for `cube/snbbipo/data/json/de?fromDate=2026-02` twelve seconds
later, and all twenty warehouse scenarios passed. The nightlies of 08-15 and
08-16 were clear. Issue **#48** was opened at 04:03:30, label `upstream`, no
comments, no human involved — the first time that branch has fired with nobody
waiting for it.

A re-run of `tests/test_live_scenarios.py` from this repository's environment at
08:40 gave 20 of 20 green, and is recorded as the weaker witness it is: different
network route. The verdict rests on the runner's own log, not on the re-run.

**The `clear` close was checked, not assumed.** #44 is closed, `state_reason
completed`, by `github-actions[bot]` at 2026-08-10 09:04:52, and the closing
comment names the run: «Die Live-Suite ist wieder grün. Lauf: …/runs/31372884887».

Two corrections to the third reading, both to sentences written here a week ago:

* **«GitHub's cron delay is over an hour» generalised one morning into a
  property.** This week the same five crons started 20–44 minutes late
  (05:19 → 05:50, 05:23 → 05:54, 05:31 → 06:00, 05:43 → 06:03, 03:17 → 04:01).
  The advice survives — allow for the delay — the number does not.
* **«All five targets now classify on the test report» is half right.**
  `swiss-snb-mcp` never ran `classify_live_run.py`: its live suite is two
  scripts, not pytest, so it uses `scripts/classify_live_scenarios.py` over
  `scenarios.log` and `warehouse.log`. The shared property is that no target
  classifies on an exit code.

One gap closes (`swiss-transport-mcp` had no live measurement), one gets a
candidate (an issue closed by an *unattended* cron: #48 meets the 03:17 nightly),
and one is newly named — since the classifiers were unified, `unknown` has been
observed exactly once, before the key was set.

### Added — the pin is now watched for currency, not just for consistency

`tests/test_quality_chain_table.py` holds every content link in this
repository's documentation to one `PIN` constant. It asserts **consistency**,
and it says so in its own docstring: whether that tag is still the latest
release of `mcp-audit-skill` needs the network, and a stdlib-only test has no
business reaching for it.

That left exactly one way for the pin to rot unseen — correct everywhere,
pointing at a release two versions old. Smaller than a link to `main`, since a
stale pin is at least a real, readable snapshot. But smaller is not visible,
and invisible is the property this repository exists to remove.

`scripts/audit_pin_drift.py` plus `.github/workflows/audit-pin-drift.yml`
(Mondays 06:53 UTC) close it, in the shape of `sdk-drift.yml` next door and for
the same reason: the pin stays pinned so the tests stay reproducible, and a
weekly run makes the drift visible anyway. **A red run there is not a defect
here** — it is the prompt to raise the pin deliberately.

**Two questions, not one.** Does the pinned tag still exist upstream? And is it
still the latest release? They fail differently and are reported differently: a
tag that does not exist is broken *now* and every link points at nothing; a pin
behind the latest release is a decision waiting to be made. `BROKEN` outranks
`DRIFT`, so nobody fixes a typo by accident while raising a version.

`compare()` keeps a third state apart from both: `None` for either input means
**not measured**, reported as `UNKNOWN` and never as a pass. Folded into
"differs", an unreachable API would be indistinguishable from a stale pin — and
the fix for those two is not the same.

`read_pin()` parses the constant with `ast` rather than importing the test
module or grepping it. Grepping would match `PIN` inside that file's own prose
and error messages; importing would pull in `pytest` for one string.

**Two defects surfaced while testing it, both real:**

- `read_pin(path: Path = PIN_FILE)` bound the constant at *definition* time, so
  rebinding `PIN_FILE` changed nothing — the module attribute was a decoy. Now
  it defaults to `None` and resolves at call time.
- The diagnostic line `PIN_FILE.relative_to(REPO_ROOT)` raised `ValueError` for
  any path outside the tree, taking the diagnosis down with the diagnostic.

**The summary step is tested from the start**, because the identical
construction was measured failing next door: `quality-chain.yml` in
`mcp-audit-skill` read a report schema that had moved on and died on a
`KeyError` before writing a line — every run, for a week, while the guard
itself worked fine. The Python of a workflow lives in a heredoc that only the
runner executes, so the test pulls it out of the YAML and runs it against a
report `main()` really produced.

Held against four mutations, all red: `UNKNOWN` folded into a pass, `BROKEN`
reported as `DRIFT`, the report schema shifted (reproduces the `KeyError`), and
the heredoc anchor renamed.

**The summary's advice follows the state.** The first version printed the
pin-raising steps for every non-`ok` result — so a run that measured *nothing*,
and a run whose tag does not *exist*, both ended with "raise the pin": advice
with no evidence behind it in the first case, the wrong diagnosis in the
second. Collapsing the three states again at the last step is worse than never
having separated them, because that step is where somebody reads and acts.
`BROKEN` now says what to check instead of bumping, `UNKNOWN` says the pin is
not implicated. Raised in review on #96 and held by three subtests.

**Two things this cost, both worth recording.** The first version of the test
file used pytest, which `tests.yml` does not install — it runs
`unittest.defaultTestLoader.discover`. That did not fail on an assertion but on
the IMPORT, taking the whole module out of discovery while every other file
still reported `ok`. `TheSuiteStaysStdlibOnly` now makes that a test, and it
parses with `ast` rather than grepping: the first attempt flagged
`test_live_schedule_probe.py`, where `import pytest` sits inside a string
fixture describing another repository's file — the same parse-don't-grep lesson
`read_pin()` applies two files away.

**Not verified here:** the sandbox this was written in blocks `api.github.com`,
so the network half is only exercised in the runner. The pure functions and the
workflow wiring are.

### Changed — the quality chain is four skills in two repositories, and this repository's links to it carry a tag

`mcp-audit-skill v3.0.0` merged the four skills into one tree under `skills/`;
`mcp-data-source-probe-skill`, `mcp-data-fidelity-skill` and
`mcp-transport-hardening-skill` are archived. The chain table in both READMEs
still linked all three — links that resolve, look intact, and point at a
snapshot nobody maintains any more. That is the worse half of a dead link: a
404 is at least legible.

The rows now point into `skills/` — **and at the tag, not at `main`.** Every one
of them makes a claim about what the skill *says*: "its rule 5", "its rules
1–4", "its step 1.4 recall ground truth". Pointed at `main`, such a claim can
stop being true without a byte changing here and without anything saying so.
Pointed at a tag it can only go stale, which somebody can see. The trade is
deliberate, and it is the one the merge plan recorded as `Phase 5`.

`docs/probes/vendored-copy.md` cited `ARCH-014` against `blob/main` for the same
reason and moved to the same tag.

`tests/test_quality_chain_table.py` holds it: one `PIN` constant, every content
link in `README.md`, `README.de.md` and `docs/**/*.md` checked against it, the
three archived repositories asserted absent, and the members matched by their
backtick-delimited names — without the delimiters `mcp-data-source-probe` also
matches inside `mcp-data-source-probe-skill`, so the table could have gone on
naming a grave and passing.

**The anchor test came out of a mutation that stayed green.** Rewriting the
README's URLs into a shape the scanner does not match
(`…mcp-audit-skill@v3.0.0`) left every assertion above it passing: the repo-wide
scan still found links elsewhere, so the list was not empty, and for that file
nothing was being checked at all. `test_ANKER_die_kettentabelle_selbst_traegt_gepinnte_links`
now requires each chain table to carry at least one link in the pinned form —
the assurance can no longer lose its subject quietly.

What this test cannot reach is written in its docstring rather than left to be
discovered: it asserts **consistency, never currency**. Whether `v3.0.0` is
still the latest release of `mcp-audit-skill`, and whether the pinned paths
resolve, needs the network and is not checked here.

Two mentions deliberately kept as they are: the prose in `scripts/checks/_core.py`,
`scripts/check_ruff_version.py`, `scripts/reference_drift_probe.py` and
`docs/probes/{reference-drift,coverage}.md` naming the old repositories records
*where something was measured*. That history stays true after the archive.

### Added — the summary says how many pull requests it looked at

Run [31393642387][fullrun], the first `pr-health` sweep that printed its own
result, reported:

```
45/47 Repos geprueft, 2 uebersprungen, 0 nicht erreichbar — 0 Befunde
47/47 abgedeckt — vollstaendig
```

Complete coverage, no findings, exit 0. And unreadable: nothing in that line
said whether the sweep had inspected forty open pull requests or none. Zero
findings out of forty is a healthy portfolio. Zero findings out of none is a
sweep that examined nothing. **They printed the same thing.**

Which is this probe's own subject one level below where it started — `#50` and
`#58` were taken for green because nothing had run that could be red.

`inspect()` now returns a `Sweep` (findings plus the number of pull requests it
inspected) instead of a bare list, and the summary line carries the count before
the findings, because it qualifies them:

```
45/47 Repos geprueft, 2 uebersprungen, 0 nicht erreichbar — 38 offene PRs geprueft, 0 Befunde
```

In the JSON it is `pulls_examined`, a sibling of `findings` rather than a member
of `coverage` — that block counts repositories, and a pull-request number inside
it would eventually be added to a denominator that means something else. The
repository denominator has been wrong once already; a test asserts the key is
*not* in `coverage`.

A repository that fails partway through still contributes no count: it raises
before returning a `Sweep`, lands in `errors`, and counts against the
denominator without counting as coverage.

[fullrun]: https://github.com/malkreide/mcp-continuous-auditor/actions/runs/31393642387

### Fixed — the first green `pr-health` run reported nothing, and looked clean doing it

Run [31388191289][run] on 2026-08-10 came out **green**. Step 7 held a traceback:

```
KeyError: 'swept'
```

The workflow redirected `--format json` into `pr-health.json` and let a second
Python — written inline in the YAML — build the human summary out of that file.
That reader reached for `coverage.swept` and `skipped[].repo`. The report has
`probed`/`measured` and `skipped[].name`; neither of the other two ever existed.

Two things kept it invisible, and both are this repository's own subject:

* **The reader had never run.** Every `pr-health` run before the secret existed
  died at the token gate — 4 scheduled runs, all red for the documented reason.
  The reporting path first executed the moment the token was real.
* **Its failure did not fail the step.** `rc=$?` captured `pr_health.py`'s exit
  code, the summary ran after it, and `exit $rc` reported that first code. A
  sweep that printed no coverage line and no findings exited 0.

The exit-code contract itself held — `exit $rc` still carried 0/1/2 faithfully,
so an incomplete sweep would still have gone red. What was lost is the report:
nobody could see `47/47` rather than `3/47` without downloading the artifact.

**`--json-out PFAD`** now writes the report from the same run that prints the
summary; `--format` still governs stdout alone. The inline Python is gone, and
with it the second reader that could get the names wrong. Two tests cover it: one
that a single run produces both halves, one that pins the key names — including
`assertNotIn("swept", …)`, because guessing a key wrong is what stayed silent.

[run]: https://github.com/malkreide/mcp-continuous-auditor/actions/runs/31388191289

### Fixed — `pr-health` asked an endpoint no token of its kind can reach

`pr_health.py` counted check runs via `/repos/{owner}/{repo}/commits/{sha}/check-runs`.
That endpoint is closed to fine-grained personal access tokens — not a permission
left unticked, but one that does not exist: `Checks` appears neither in the token
UI nor in GitHub's [permissions reference][fgperms]. GitHub support, in
[community/discussions#129512][checksdisc] (open since 2024): *"it isn't possible
to assign Checks permissions to a Fine-grained PAT — only GitHub Apps can access
this API."*

The sweep would have taken a 403 on every one of its 47 repositories and exited 1
with zero coverage. Loud rather than falsely green — the exit-code split did its
job — but the probe would never have run.

The count now comes from `/actions/runs?head_sha=`, which needs `Actions: Read`.
That permission a fine-grained token does offer, and the endpoint measures the
incident more directly: `#50` and `#58` were pull requests for which GitHub
started **no workflows**, which is what this now asks instead of inferring it from
the reports workflows leave behind.

* The narrowing is deliberate and documented: a check run posted by something
  other than GitHub Actions no longer counts. A repository whose CI lives wholly
  in an external app would turn every open pull request into a `no_checks`
  finding.
* The status string stays `no_checks` — it names the condition, which did not
  change. The evidence key follows the measurement: `check_runs` → `workflow_runs`.
* A test pins the endpoint rather than the count, because the count is the part
  that looks identical either way — and asserts the head SHA reaches the query as
  `head_sha=`, without which the endpoint answers with every run the repository
  ever had and `no_checks` never fires again.

The token gate in `.github/workflows/pr-health.yml` named `Checks: Read` in its
error message. An instruction pointing at a setting that does not exist costs the
reader the round in which they go looking for it; it now names `Actions: Read`.

[fgperms]: https://docs.github.com/en/rest/authentication/permissions-required-for-fine-grained-personal-access-tokens
[checksdisc]: https://github.com/orgs/community/discussions/129512

### Documented — the third reading: the first Monday, and what it actually showed

The second reading said a cron exists and would be visible. On **2026-08-10** the
crons fired, so the claim became checkable. All five ran.

| target | classified state | issue |
|---|---|---|
| `zh-education-mcp` | **`finding`** | #44, third comment |
| `swiss-transport-mcp` | **`unknown`** — «alle 7 Test(s) uebersprungen» | none, correctly |
| `register-mcp` | `clear` | — |
| `fedlex-mcp` | `clear` | — |
| `swiss-snb-mcp` | `clear` ×3 (nightly) | — |

**No `LIVE_SCHEDULED` was contradicted** — five for five the workflow fired,
installed, ran the suite and reached a verdict. That gap is closed.

**The notification path, fixture-tested until now, held in both directions.**
`zh-education-mcp` has been red since 2026-08-08 and has exactly **one** issue
(#44, label `upstream`) with **three comments**, one per red run — not four
issues. `swiss-transport-mcp` classified `unknown` and has **zero** open issues:
the run went red, and nothing claimed a comparison that never happened.

**The `finding` is real, and today it is not an upstream break.** On 08-08 every
BISTA endpoint returned `502` and 14 of 15 live tests were down — the source was
out. On 08-10, 14 passed and one failed, and the twelve field-checking live tests
were all green, so the contract holds; the failure is
`test_live_a_dns_hiccup_costs_an_attempt_not_the_call` (`assert 3 == 2`), about
the retry loop's own DNS behaviour on the runner. «Rot heisst nicht zwingend
unser Fehler» earned its place twice over, in opposite directions.

Two things the first Monday also measured, both written down because they change
what to do next:

* **GitHub's cron delay is over an hour** — 70 to 96 minutes on every one of the
  five. The odd-minute choice was about not colliding at `:00` and that reasoning
  is untouched, but anything scheduling a *check* on these runs has to allow for
  the hour.
* **`zh-education-mcp` runs a different classifier from its four siblings.** It
  was remediated first, before `classify_live_run.py` existed, so its
  classification is still a `case` block inline in YAML. Its `finding` branch
  sets no `reason` (today's log shows `Live-Suite: finding` and an empty line),
  and it classifies on the exit code, so it cannot see the all-skipped case — the
  one that made the script necessary. Neither bit today; it is sibling drift,
  named here rather than left to be rediscovered.

Two gaps close, two open: no issue has yet been **closed** by a recovering run
(the `clear`-closes branch is still only a promise), and `swiss-transport-mcp`
still has no live measurement because `TRANSPORT_API_KEY` is unset.

### Documented — the same afternoon: the `clear` branch fired, and the drift closed

Both of the loose ends named above moved within hours of being written down, so
they are recorded here rather than left to next Monday.

**A `clear` closed an issue.** `zh-education-mcp` run `31372884887`
(2026-08-10 09:04 UTC, manual dispatch on `main` after the retry-test fix merged)
collected 15 live tests, all passed against BISTA in 17.9 s, and
`github-actions[bot]` closed **#44** at 09:04:52. One dispatch, one close, no new
issue. The notification path is now observed in all three directions — open,
comment, close. What remains unobserved is the *unattended* case: a cron closing
an issue with nobody watching, which is the shape the mechanism is for.

The same run also settles the 08-08 reading: the `502`s were the source being out,
and it is back. The fifteen tests that failed fourteen-of-fifteen on Saturday
passed fifteen-of-fifteen on Monday against the same endpoints.

**The sibling drift is gone.** `zh-education-mcp` PR #50 replaced the inline
`case` block with the same `scripts/classify_live_run.py` its four siblings run,
byte-identical, plus `--junitxml=live-report.xml` on the pytest call. All five
targets now classify on the test report rather than on the exit code. The drift
lasted from the first remediation to the first Monday that made it visible — which
is the argument for reading the logs and not only the workflow files.

## [0.3.0] - 2026-08-08 — the first live source, and the repairs the probes could not read

Three entries below were missing when this release was cut and are written
here from the commits, not from memory: the numbered check registry, the Ruff
version gate and the workflow-template guard all landed after the last
CHANGELOG pass. A release that quietly omits them would make this file the
wrong place to ask what changed.

### Added — `scripts/checks/`: a numbered registry, matching the chain

Seven gates that used to be seven workflow steps across two jobs:

```
1  ruff pin sync                      5  portfolio scripts format at every width
2  the ruff on PATH                   6  shipped workflow templates parse
3  ruff check (root + subprojects)    7  every shipped Python file parses
4  ruff format (same)
```

`scripts/validate.sh` runs them as `python -m scripts.checks`. Under
`scripts/`, not `tools/` — this repository keeps its tooling there; the chain
shares the construction, not the directory names.

What the registry buys: **one run names all findings** (the first red step used
to abort its job), the order lives in the number rather than in the order of
`run:` lines, and a crash inside a check is reported as a defect in
`scripts/checks` rather than as a finding about the repository.

**The repo's own dogfood gate caught the change.** `ci.yml.template` declares
*by step name* which of its gates are mirrored here; folding three steps into
one made three declarations point at nothing. `dogfood.yml` was updated — the
guarantee did not change, the step name did. A test had hardcoded that name;
it now asserts that `by` **resolves** against the real workflows, which is the
stronger claim: a typo satisfied the old assertion by accident and satisfies
this one never.

Suite 1207 → 1223 tests. No test needs Ruff on `PATH` and none writes a shell
shim — both learned the hard way in `mcp-audit-skill`.

### Added — the Ruff version gate: the pin against the running program

`scripts/check_ruff_pin.py` compares two **texts**, `lint.yml` and
`.pre-commit-config.yaml`. Whether the Ruff that then runs `ruff check` and
`ruff format --check` carries that version, it never measured — and reported
«both places agree» regardless. `scripts/check_ruff_version.py` closes that,
and it runs **before** the gates: afterwards their findings have already landed
before anyone knows which version produced them.

Not hypothetical. Up to `0.15.8` `ruff format --check .` left Markdown alone;
since `0.16.1` the formatting of Python blocks inside Markdown is stable and on
by default — exactly the difference the pin exists to prevent. Measured twice:
in `mcp-data-source-probe-skill`, and again while writing this, where a Ruff
`0.15.8` under `/root/.local/bin` masked the freshly installed `0.16.1`.

Worth stating plainly: `ci.yml.template` already ran `uv run ruff --version`,
but that only **prints** the version. This repository shipped the idea to
others without running it on itself.

Three anchors fail with their own message instead of silently: the pin in
`lint.yml`, the presence of Ruff on `PATH`, and the output shape
`ruff <version>`.

### Fixed — a new test module used pytest, and this suite has none

The version-gate tests were written with `pytest` and were green locally,
because the throwaway venv used to run them happened to have it. `tests.yml`
runs `unittest.defaultTestLoader.discover("tests")`, and pytest is not
installed — so CI failed at **discovery**, before a single assertion:

```
ImportError: Failed to import test module: test_ruff_version
ModuleNotFoundError: No module named 'pytest'
```

Rewritten in stdlib `unittest` like the rest of the suite and re-verified with
an interpreter that has no pytest. The lesson is not «use unittest» but
**verify with the runner CI uses**; a green run under a different runner
answers a question nobody asked.

### Added — the workflow-template guard, out of its heredoc

The last piece of real check logic living inside a heredoc here. The other
heredocs in this repository write job summaries or are the test runner itself
— presentation, not verdicts. This one was a verdict, and it could only be
exercised by putting the whole repository into the state it complains about.
So it was never established that it bites at all: the very failure it exists to
prevent (`OPS-008` in the catalogue).

Now `scripts/check_workflow_templates.py` with a pure `compare()` over a
mapping of name to text — no filesystem, no mocks. Two properties the heredoc
had and nobody had verified are now asserted:

- **an empty glob is a finding, not a pass.** Exiting 0 because no templates
  were found would turn a rename into a silent all-clear (`OPS-005`);
- **every broken template is named**, not just the first — otherwise each fix
  costs a round.

Follow-up, one commit later: check 6 crashed in CI. It needs `pyyaml`, and it
used to live in `tests.yml`, which installs it; moving it into `validate.sh`
moved it into the lint job, which installs only Ruff. `lint.yml` now installs
`pyyaml` too — unpinned, because it parses rather than formats and an upstream
release moves no verdict here. And **a missing dependency is now a finding that
names it**, not a traceback: whoever runs `validate.sh` in a fresh clone needs
to know what to install.

### Added — `also`: an adoption may span the files it names

`reference_drift_probe.py` follows a call from the declared symbol into a
helper of the SAME file (auditor#81). One portfolio adoption does not fit in
one file, and it is not an exotic arrangement.

`seco-labor-mcp` keeps `compute_delay` and `parse_retry_after` in
`retry_policy.py` and calls them from **two** retry loops, in `server.py` and
`uvg.py`. Neither file holds all eight declared properties alone: the loops
carry the error handling and the budget, the policy module carries the jitter,
the cap and the header name. The manifest could only choose which half to
under-report — and it under-reported the half with three properties in it, so
the probe filed **six** findings against a server that holds every one of them.

An adoption may now declare `also = ["…"]`: further files of the same
repository whose functions the entry symbol may **call**. Three properties, and
each has a test and a mutation behind it:

* It does NOT widen the scope to those files. Only what the entry actually
  reaches is followed, exactly as within one file — declaring a file and never
  calling into it changes nothing.
* The entry file WINS a name collision. A helper defined beside the entry is
  the one it actually reaches, whatever a declared file calls by the same name.
* A declared path that cannot be read or parsed is REPORTED, not skipped.
  Dropping it silently would turn a stale mapping into a quiet narrowing of the
  measurement, which is the failure this probe exists to prevent.

Measured against the real repositories: `seco-labor-mcp` disappears from the
report entirely, both entries, all six findings. The four that remain are
unchanged and each has a named cause — `swiss-statistics-mcp` hands its policy
to `tenacity` as a callback that is never called in the file,
`bag-health-mcp` and `amtsblatt-mcp` catch a superclass rather than the two
declared types, and `lobbywatch-mcp` is finding 5 in the manifest.

### Fixed — `_reachable_helpers` said "module-level" after it had stopped being true

A docstring left behind by auditor#81. `_named_functions` walks the tree, so a
method is a helper too — the code was right and the sentence was not. Noted
here rather than fixed in silence: a caption that outlives its subject is the
class of defect two probes in this repository exist to catch.

### Added

- **Vendored-copy probe (`scripts/vendored_copy_probe.py`).** Asks whether the
  files that declare byte identity across repositories still match — and
  whether anything says so when they stop.

  **The case.** `sparql_client.py` is held in `swiss-environment-mcp` and
  `fedlex-mcp`, and both copies carry a header saying they are kept
  byte-identical. On 2026-08-07 they were 250 and 140 lines: the retry policy
  (`ARCH-014`) had been repaired in one and never reached the other. **And the
  marker read `v1.1.0` on both sides** — which is why it survived. In each
  repository only one half is visible, and both halves declared the same
  version, so no artefact anywhere disagreed with anything.

  **Why not `reference_drift_probe.py`.** That probe compares a template
  against its adopters by AST *property*, and refuses a text diff on purpose:
  an adopter that renames `MAX_DELAY_S` to `RETRY_MAX_DELAY` has adopted
  correctly. A vendored copy is not adopted, it is duplicated, and it declares
  byte identity about itself. Where that is the contract, comparing bytes *is*
  the contract.

  Findings: `COPY_DRIFT` (`medium` when the difference is trailing whitespace
  only — still drift, but a different job), `MARKER_STALE` (`high`, the
  incident: copies differ under one marker), `MARKER_SPLIT` (`low`, drift that
  announces itself), `MARKER_MISSING`. Never a pass: `SITE_MISSING`,
  `SITE_UNREADABLE`, `GROUP_UNMEASURED` — a group compared against one file is
  unmeasured, not clean, and exits `3`.

  The mapping is declared in `vendored.toml` and nowhere else; there is no
  name-similarity fallback, for the reason the sister probe gives in the same
  words. Nothing is fetched.

  Verified against the real repositories in both states: green on today's
  `main`, and both findings on the pre-repair state that produced the incident.

- **`vendored.example.toml`** — the format's committed reference, and what the
  tests parse.

- **`docs/probes/vendored-copy.md`**, listed in `docs/probes/README.md`. A test
  holds the index row: a probe nobody can find is a probe nobody runs, and
  nothing else in this repository enforces that table.

### Fixed — the two readers of `adoption.toml` meant different things by `symbol`

`reference/adoption.toml` says at the top that it is read from two sides: by
Check 17 in the skill (`tools/checks/adoption.py`) against the TEMPLATES, and by
this probe against the SERVERS. It did not say that the two sides scoped a
property differently.

| Reader | Scope |
|---|---|
| `tools/checks/adoption.py::_scope` | the symbol **plus the functions it calls**, to `HELPER_DEPTH` |
| `reference_drift_probe.py::load_symbol` | the symbol, and nothing else |

It cost nothing while the templates were one flat function. Then the 2026-08-03
repair extracted helpers: in `reference/retry_backoff.py` the `retry-after`
literal moved into `parse_retry_after` and `random.random` into
`compute_delay`, and `fetch_with_retry` calls them and touches neither.

**The probe then reported `reads_retry_after`, `jitters` and `caps_after_jitter`
as satisfied nowhere** — over a template that satisfies all three, and 23
adoption sites that do too, every one of which had made the same extraction.
Check 17 said all eight properties held, on the same file, on the same day.

A finding that indicts everything indicts nothing, and that shape is what gave
it away: the verdict was about the scope of the measurement, not about any code.

`load_symbol` now follows calls into named functions of the same file, using
`ast.walk` and `setdefault` — line for line what the skill does, because the two
have to agree or the manifest means two things again. `ast.walk` and not
`tree.body` is load-bearing: `swiss-efv-mcp` puts its jitter in
`EFVClient._delay`, and a module-level-only reading called it unadopted for a
property it plainly holds.

`wraps` is evaluated **per root**. A binding in one helper must not satisfy a
`min` in another — they are different scopes at runtime, and pairing them across
would report an ordering nobody wrote.

**What is deliberately still not followed**, and both are live cases rather than
hypotheticals:

* A helper **referenced** but not called. `swiss-statistics-mcp` hands
  `wait=_retry_wait` to `tenacity`; no call to it appears in the file, so the
  three properties living in that callback still read as unadopted there. The
  report is honest about the shape rather than quietly widened — following bare
  name references would follow every function ever mentioned.
* Anything in **another module**. `seco-labor-mcp` keeps its policy in
  `retry_policy.py` while the manifest maps `server.py` and `uvg.py`; that is a
  mapping to fix in the manifest, not a scope to widen here.

**The findings this made visible.** Because the template itself failed the three
properties, per-site comparison for them never ran. It runs now, and the first
run names `bag-health-mcp` and `amtsblatt-mcp` (both catch a superclass rather
than the two declared types), `swiss-statistics-mcp` (the callback above) and
`seco-labor-mcp` (the cross-module mapping). None of them is new; they were
drowned out by a verdict that pointed at everything.

### Behoben — der zweite Guard ohne Adressat, und was der Formatter wirklich zusaetzlich faengt

`redteam-regen.yml.template` lief auf `schedule` und sonst nichts, ohne
`issues: write` und ohne jede Weiterleitung. Das ist die reine Form des Guards
ohne Adressaten: ein roter Wochenlauf taucht in keinem Pull Request auf, und die
Job-Summary sieht nur, wer den Lauf oeffnet — bei einem Cron also niemand.
`live-probe.yml.template` hat diese Behandlung in #66 bekommen, dieses Template
blieb zurueck.

Der stille Fall wiegt hier schwerer als der rote. Bleibt die Regeneration aus,
bewertet der graded-CI-Job weiter die bereits committeten Faelle und bleibt
gruen; der adversariale Satz hoert einfach auf zu wachsen. Es gibt keinen roten
Lauf zu uebersehen — das Issue ist das einzige Signal, das es gibt.

`scripts/regen_guard.py` klassifiziert einen Lauf als **finding** / **clear** /
**unknown**, `scripts/drift_issue.py` leitet weiter wie gehabt. `unknown` traegt
in einer *Vorlage* mehr Gewicht als anderswo: die meisten Repos, die die Datei
kopieren, haben am ersten Tag keinen Attacker-Key konfiguriert. Als `finding`
gebucht bekommt jedes davon ein Ticket fuer einen Workflow, den niemand
eingeschaltet hat; als `clear` gebucht schliesst ein Lauf, der nichts erzeugt
hat, ein echtes offenes Ticket. Beide Wege enden damit, dass der Guard
abgeschaltet wird. Beide Haelften muessen sich einig sein: bei `unknown`
schreibt der Klassifikator weder `alert=` noch seinen Report, und
`drift_issue.py` liest ein fehlendes Verdikt nach seiner eigenen getesteten
Regel als «lief nicht» — keine zweite Kopie dieser Regel im YAML.

**Die Auslagerung hat sich erneut bezahlt gemacht.** 22 Mutationen, ein
Ueberlebender. Der Ueberlebende war der Befund: ein Zweig fuer einen
abgebrochenen Auslieferungsschritt gab `FINDING` zurueck — direkt vor einem
identischen `FINDING`, das ihn ohnehin abdeckte. Der Zweig war tot, sein
Entfernen aenderte nichts, und genau deshalb ueberlebte die Mutation. Ein
abgebrochener Schritt hat ueber die Auslieferung *nichts beobachtet*, also ist
er `unknown`. In einem Heredoc waere das unsichtbar geblieben — nicht weil es
subtil ist, sondern weil dort ueberhaupt nichts mutiert werden kann (`OPS-008`).

Der eine verbleibende Ueberlebende ist als **aequivalente Mutation** in
`tests/test_regen_guard.py` festgehalten statt mit einem Test zugedeckt, der ihn
nur scheinbar abdeckt: die Reihenfolge von Key-Pruefung und
`attempted(generate)` ist im Ergebnis nicht beobachtbar, weil beide `UNKNOWN`
liefern.

### Gemessen — die Begruendung fuer die Subprojekt-Schleife war die falsche

`ci.yml.template` liefert `ruff check` und `ruff format --check` seit #66 als
zwei eigene Schritte aus. Neu ist, dass beide auch ueber jedes Subprojekt mit
eigener `pyproject.toml` laufen — aber **nicht** aus dem naheliegenden Grund.

Gemessen, nicht angenommen: ruff loest die Konfiguration hierarchisch auf. Ein
schlichtes `ruff format --check .` an der Wurzel wendet auf jede Datei bereits
die *naechstgelegene* `pyproject.toml` an. Eine 95-Zeichen-Zeile unter
`examples/worker-tdd-demo/` (`line-length = 100`) passiert den Wurzel-Lauf und
faellt an der Breite der Wurzel. Eine Schleife, die mit abweichenden Breiten
begruendet wird, faengt also **nichts**.

Was sie faengt, ist ein `exclude` in der Wurzelkonfiguration, das das Subprojekt
abdeckt: der Verzeichnislauf ueberspringt es dann stillschweigend, ein explizit
uebergebener Pfad wird trotzdem geprueft — und weiterhin mit den Einstellungen
jenes Verzeichnisses. Deshalb Pfade statt `cd`: ein Subprojekt mit eigener
`pyproject.toml` ist ein eigenes uv-Projekt, und `uv run` darin wuerde eine
andere Umgebung aufloesen als die, die `uv sync` vorbereitet hat.

**Gegenprobe als Test, nicht als Behauptung.** `tests/test_format_gate.py` baut
lint-sauberen, absichtlich falsch formatierten Code und verlangt, dass
`ruff check` gruen bleibt (exit 0), waehrend `ruff format --check` anschlaegt
(exit 1). Erst das belegt, dass der zweite Schritt eine Luecke schliesst statt
den Linter zu verdoppeln — und der Test faellt, falls eine kuenftige
ruff-Version den Abstand schliesst. Das negative Ergebnis zur
Subprojekt-Schleife steht bewusst als eigener Test daneben, damit sichtbar
bleibt, welche der beiden Annahmen sich bewegt, falls ruff sein Verhalten
aendert.

`tests.yml` installiert dafuer ruff — dieses Repo duldet keinen Test, der wegen
einer fehlenden Abhaengigkeit stillschweigend uebersprungen wird. Der dritte Pin
ist damit eine dritte Gelegenheit zur Drift, also haelt `check_ruff_pin.py` jetzt
alle drei Orte zusammen statt zwei.

### Documented — the second reading, and one branch that still has not fired

`docs/probes/coverage.md` promised a second reading once the four remediation
pull requests landed. They landed the same day; this records it.

**`live_schedule_probe`, five targets, before and after — all five flipped.** The
first time anything in this directory has measured the same target across a
change rather than once. Four went `LIVE_UNSCHEDULED` → `LIVE_SCHEDULED` through
a new `live-tests.yml`; `swiss-snb-mcp` went `LIVE_SCHEDULED_SILENT` →
`LIVE_SCHEDULED` through a notification added to the nightly job it already had.

That last row is why the probe has three states rather than two. With only
«scheduled / not scheduled» it would have prescribed a duplicate nightly run
against `data.snb.ch` and called that a fix.

**`schema_field_probe`, second reading: `SCHEMA_OK`, 6/6.** The
`Total_19_Jahre_alt` finding was fixed the same day and the probe confirms it
against the live source. Both `MIXED_CASE_HEADER` notes remain, which is what a
note is for: the source has not changed its habits.

**`value_domain_probe`, second reading: the same four shares over the same row
counts.** A stable 18.6 % four days running is the difference between «the source
suppresses small counts» as a claim and as a measurement.

**`FIXTURE_PINS_OLD_HEADER` — the reader ran, the finding could not.**
`zh-education-mcp` gained recorded CSV fixtures with a dated `PROVENANCE.md`. Run
against a local manifest declaring all six, every fixture was read and compared
and none was stale — correctly, since they were recorded from the same source on
the same day. So the branch that *reads* a declared fixture has now met six real
recorded files, and the branch that *reports* a stale one still has not fired and
could not have. That is a weaker sentence than «exercised» and it is the true
one.

Three gaps are named that were not on the page before: no `LIVE_SCHEDULED` has
yet been contradicted by an actual scheduled run (the first Monday decides), the
`hollow_scripts` branch has never fired against real code, and no `FIELD_MISSING`
has been produced against a real target — the one live schema finding was
`FIELD_CASE_DRIFT`.

Also carried forward: `swiss-transport-mcp`'s first scheduled run will be red
because `TRANSPORT_API_KEY` is not set. That is the correct answer and also the
reason its row is a mechanism rather than a measurement.

### Fixed — a live suite run as a script read as no live suite at all

Measured on 2026-08-07 against the four remaining servers from the
`DRIFT-005` sweep. Three came back `LIVE_UNSCHEDULED` correctly.
**`swiss-snb-mcp` came back `LIVE_UNSCHEDULED` falsely**, and it is the one that
has been running its live tests every single night since it was written:

```yaml
live:
  if: github.event_name == 'schedule' || github.event_name == 'workflow_dispatch'
  steps:
    - run: python tests/test_live_scenarios.py
    - run: python tests/test_live_warehouse.py
```

No pytest on the line. Both files carry `pytestmark = pytest.mark.live` and an
`if __name__ == "__main__":` block that runs every scenario and exits non-zero
on failure. The probe recognised neither a pytest invocation nor an opaque
wrapper, and concluded absence — the exact direction its own docstring calls the
dangerous one.

`python <file>.py` is now recorded and **resolved against the checkout**, which
is the only place the answer is: marker plus a `__main__` block means it runs and
the schedule counts; marker without one is a finding with its own sentence,
because run as a script the file imports and exits 0 without executing a single
test — a green cron that answers the question falsely, worse than no cron;
anything else stays opaque and therefore `UNVERIFIED`.

`swiss-snb-mcp` now reads `LIVE_SCHEDULED_SILENT`, which is its real defect: the
nightly run exists and no step or job reacts to `failure()`, so a red night
reaches nobody.

The lesson is the same one the `normalised` knob taught two changes ago: a
repository that did the thing *its own way* was unreadable to a probe written
from one example. Fixture-tested, both times, and wrong the first time it met a
real portfolio.

### Changed — the first live run of the two data-source probes, and what it cost

**2026-08-07, `zh-education-mcp` against `www.bista.zh.ch`.** The first time
anything in this repository put a request on a *data source* rather than on a
package index or a server it started itself. Six datasets, 122 379 rows, 6/6
coverage for both probes, no `UNVERIFIED` dataset in either run.

Writing the manifest exposed two things the probes could not express, and both
turned out to be the same shape of gap: **a repository that fixed the incident
properly had become unreadable to the probe written from the incident.** Neither
was predictable from a fixture.

**`normalised` (`schema_field_probe`).** `zh-education-mcp` lowercases every key
once at fetch time (`_normalise_keys`) — the right fix, and it means the code no
longer reads the header the wire sent. Against the raw header the probe reported
**six** findings: one real, five invented by the comparison. `normalised =
"lower" | "upper" | "casefold"` states the transformation, the comparison uses
the transformed header, and the raw one is still printed so a report can be
checked against the source by hand. `MIXED_CASE_HEADER` and
`FIXTURE_PINS_OLD_HEADER` keep reading the raw header — both are statements
about the source. **Not declaring it is the safe direction**: an undeclared
normalisation still produces the finding. `value_domain_probe` honours the same
declaration, otherwise every column of every Title-Case dataset collects a
spurious `COLUMN_NAME_DRIFT` note.

**`[[dataset.coercer]]` (`value_domain_probe`).** The same repository wraps every
numeric conversion in `_parse_count`, so no `int()` survives at any call site.
The probe reported `NO_COERCION` for four of six datasets and never saw
`anzahl` — the column the entire case history is about. The helper is now
declarable by name, with `tolerant = true` for one that returns a sentinel
instead of raising, and its call sites count as guarded exactly like a `try`.

**`VALUE_DOMAIN_HANDLED`, and a contradiction resolved.** The module docstring
said a guarded coercion is «a note, not a finding»; the docs page said «still a
finding»; the code did the second. The run settled it: four correctly handled
datasets would have gone red, which is how a gate gets switched off and takes
the unguarded columns with it. A column whose **every** coercion is guarded is
now `VALUE_DOMAIN_HANDLED` at exit 0, with the share still measured and printed
— 18.6 % is a fact about the source either way. One unguarded call site makes it
a finding again. The `COERCION_GUARDED` note is now one line per column and
coercer rather than one per call site.

#### What the run found

`schema_field_probe` — one finding, and it is the incident's own residue:

```
tools.py::zh_edu_maturitaetsquote:608:
  code reads 'Total_19_Jahre_alt', source sends 'total_19_jahre_alt'
  — .get(), so the miss is silent and the caller sees an empty result
```

The 2026-08-03 fix normalised every key; this one call site kept the old
spelling. It raises nothing and logs nothing, and the «19-Jährige» column of the
rendered table has been a dash for every row of every response since.

`value_domain_probe` — the hand counts reproduced, four days later, by code:

| dataset | rows | share | hand count, 2026-08-03 |
|---|---:|---:|---|
| `sek1_anforderungstyp` | 13 902 | **18.6 %** | 18.6 %, 13 902 rows |
| `staatsangehoerigkeit_regional` | 62 684 | **18.1 %** | 18.1 %, 62 684 rows |
| `wohnort` | 35 903 | **1.0 %** | 1.0 %, 35 903 rows |
| `maturitaetsquote` | 1 981 | **16.3 %** | *not recorded* |

Row counts match exactly; affected counts differ by a few dozen, which is the
source moving rather than the methods disagreeing. The fourth row was in nobody's
notes — `maturitaetsquote_gymnasial` is empty for 323 of 1 981 municipalities.

`docs/probes/coverage.md` now records both rows as run, and names what is still
not covered: one target, no live JSON source, and `FIXTURE_PINS_OLD_HEADER` still
never fired against a real fixture.

### Added — `value_domain_probe.py`: `int("1 bis 5")` and the 18.6 % nobody measured

`zh-education-mcp` against `www.bista.zh.ch`, 2026-08-03. The code called `int()`
on the column `anzahl`. For small case counts the source does not publish a
number — to protect the individuals behind them it publishes the string
`"1 bis 5"`. Beside that, `"NULL"` and empty cells. `int("1 bis 5")` raises, and
the caller of the tool saw «unerwarteter interner Fehler» and nothing else: no
column, no value, no hint that the source was doing something deliberate and
documented.

The shares are why this is a probe and not a one-off fix: **18.6 %** of 13 902
rows, **18.1 %** of 62 684, **1.0 %** of 35 903. A one-in-five chance of a crash
is not an edge case, it is the endpoint's normal behaviour — and no test could
see it, because a fixture carries the rows somebody chose while writing the
fixture, and nobody chooses the suppressed ones.

It reuses `schema_field_probe` outright — the manifest (`schema_fields.toml`),
the GET, the delimiter sniffing, the record resolution — because the question is
asked of the same datasets through the same declared sites, and a second copy of
that code would be a second place for it to be subtly wrong. Three helpers there
became public in the same change (`find_symbol`, `split_header`,
`resolve_records`).

Three ways of writing a coercion are accepted, because they are ways of writing
one thing and a check that takes only the first is measuring who wrote the line:
`int(row["x"])`, the name-bound form over one hop, and a wrapped argument when
exactly one column is inside it. `int(float(x))` is attributed to the **inner**
call — the one that meets the raw string — so the column is not also reported as
holding fractional values it is never asked to parse as integers.

Values land in five buckets (`integer`, `fractional`, `empty`, `null_literal`,
`non_numeric`), because the remedies differ and «this is sometimes not a number»
is a weaker sentence than «one value in five is not a number». `1'234` and
`1 234` are integers; reading Swiss thousands separators as prose would drown the
finding in noise. Which buckets *offend* depends on the column's own coercer:
`int("12.5")` raises just as `int("1 bis 5")` does, so `fractional` counts
against an `int()` column and not against a `float()` one.

**The truncation rule** is what the byte cap costs. Values found ⇒ finding,
capped or not, with the row count the share is over. Nothing found and the
response read to the end ⇒ clean. Nothing found and the read **capped** ⇒
`UNVERIFIED`: the tail was not read, and the suppressed rows cluster exactly
where nobody looked. A partial final line is dropped before parsing — a row cut
in half by the cap would otherwise be a domain violation the probe invented out
of its own budget.

`COERCION_GUARDED` is a note and not an absolution: a `try` catching `ValueError`
answers «does this raise», not «is one row in five silently missing from the
total the tool reports», so the share still prints and the dataset is still a
finding. A `try` catching `KeyError` is not counted as a guard at all — that
would silence exactly the call sites that crash. `COLUMN_NAME_DRIFT` hands the
name itself to `schema_field_probe`: two probes, one opinion each.

Registered in `coverage_run.py` as `--probe value-domain`.
[`docs/probes/value-domain.md`](docs/probes/value-domain.md),
`skills/value-domain-probe/`, `tests/test_value_domain_probe.py`.
`docs/probes/coverage.md` records it beside the schema-field row as **never run
against anything**: the three shares were counted by hand on downloaded extracts,
and no run of this code has reproduced them.

### Added — `schema_field_probe.py`: the code's field names against the live source

`zh-education-mcp` against `www.bista.zh.ch`, 2026-08-03. The code read
`r["Schulgemeinde"]`. The source delivered `schulgemeinde`.

What came out was not an error. It was an empty hit list and the sentence
«Schulgemeinde nicht gefunden» — **a failure wearing the costume of an answer**.
A caller cannot tell that apart from a real absence, and neither can a model
summarising the result: the tool reported, successfully, that the thing does not
exist. Four of six datasets, eight tools. Two of them mix the spelling inside one
header row (`gebiet_Bezeichnung`, `staatsangehoerigkeit_ISO2_Code`), so
lowercasing on read is a second wrong name rather than a fix.

Every unit test stayed green, and had to: the fixtures pin the old header, so the
suite compared the code's assumption against a recording of the same assumption.

**Why this is not `live_probe.py`.** That one compares live against a **fixture**
and catches the source moving under a recording. It cannot catch this: the
fixture and the live response can agree perfectly while the code reads a name
neither ever contained. The recording is not what runs. This probe compares live
against the **code** — the only pair whose disagreement reaches a user. Where a
fixture is declared it is read too, but only to report *why the tests stayed
green* (`FIXTURE_PINS_OLD_HEADER`, a note), never as the standard.

The mapping is declared in `schema_fields.toml` in the target and never guessed
— same rule as `reference_drift_probe`, format reference in the new
`schema-fields.example.toml`. No manifest is `MANIFEST_MISSING` at exit 3: a
server that has not declared its datasets has not been checked, which is a
different sentence from one with no drift.

Findings: `FIELD_CASE_DRIFT` (the column exists under another spelling; compared
on a casefolded, separator-free form, so `gebiet_Bezeichnung` and
`gebiet_bezeichnung` are one name) and `FIELD_MISSING` (gone in every spelling).
Each names the **form** of the read, because they fail differently: `r["x"]`
raises and the caller sees an internal error; `r.get("x")` returns `None`, the
filter matches nothing, and the caller is told politely that nothing exists.

**The corroboration rule** is what keeps the extraction honest. Collecting every
subscript key inside a declared symbol over-collects — a function also indexes
dicts that are not records — so a key is `FIELD_MISSING` only when at least one
*other* key at the same site does resolve. Zero of five resolving means the site
is not reading that dataset; the probe measures nothing there rather than booking
its own mismatched mapping as five defects of the target. An over-broad symbol
costs coverage, not correctness.

Every non-conclusion is `UNVERIFIED` with what was seen: source unreachable or
unparseable, **zero records** in the response (a field list cannot be read from
an empty list — and an empty list is also what the incident looked like from
outside), a truncated body, a header longer than the byte window, a declared file
or symbol that is not there. Only the first 64 KiB of a CSV are read: the header
is the whole question, and downloading a 60 MB extract to look at line one makes
the check expensive enough that somebody switches it off. The delimiter is
reported whether declared or sniffed — reading a semicolon-separated header as
one comma-separated column produces a single enormous "field name" that matches
nothing, which would look exactly like total drift.

Registered in `coverage_run.py` as `--probe schema-field`.
[`docs/probes/schema-field.md`](docs/probes/schema-field.md),
`skills/schema-field-probe/`, `tests/test_schema_field_probe.py`,
`schema-fields.example.toml`. `docs/probes/coverage.md` records the row as
**never run against anything**: no target ships a manifest yet, and this code has
never fetched `www.bista.zh.ch`. The case history is a hand investigation, not a
run.

### Added — `live_schedule_probe.py`: `-m "not live"` is not a place where tests run

`DRIFT-005` has been `enforced` in the audit catalogue since the `meteoswiss-mcp`
incident of 2026-07-30 — the first live run in months, three of six tests on the
floor, the upstream endpoint retired two days earlier. Nothing measured it. A
hand sweep of ten portfolio servers on 2026-08-03 found **five in violation**:
`srgssr`, `lindas`, `termdat`, `swisstopo` and `parlament` schedule a live run;
`zh-education`, `swiss-transport`, `register`, `fedlex` and `swiss-snb` do not.

`zh-education` is on the second list, and that is the point. It is where four of
six datasets were read under field names the source had stopped using, where
eight tools answered every query with an empty list and «Schulgemeinde nicht
gefunden», and where every unit test stayed green because the fixtures pin the
old header. Only a live run could have contradicted it. There was none.

The probe reads the checkout and asks three things: is the `live` marker
**applied** to a test (decided on the syntax tree — the marker in a docstring is
not a suite); does a `schedule:`/`cron:` workflow run a pytest call that
**selects** it; would a failure be **seen** (a step or job reacting to
`failure()`, or a known notifier action). Findings are `LIVE_UNSCHEDULED` and
`LIVE_SCHEDULED_SILENT`; exit 2.

The `-m` expression is **evaluated, not grepped**, because a substring match
gets it wrong in both directions at once: `not live` contains the word and
excludes, `not slow` does not contain it and selects. The expression is parsed
with `ast` and asked whether any assignment of the other markers selects a test
carrying `live`. Over twelve free names it says so instead of guessing.

Every reason the probe might simply not have *seen* a live run is spent before
the finding is reached — a scheduled step running `make`/`tox`/`nox`/a shell
script, an undecidable marker expression, a workflow that does not parse, no
`.github/workflows/` at all: `UNVERIFIED`, with the command or expression
quoted. `pip install pytest` is explicitly not a live run; without that rule,
installing the tool satisfies the check the tool exists to enforce.

Two exit-3 states carry the rule of this directory. `NO_LIVE_TESTS` — no marker
applied anywhere — is not green: whether the server *needs* live tests is
`OPS-001`'s question, and booking it clean would let every untested server count
as covered. `CLAIMS_EXTERNAL_COVERAGE` is the escape hatch `DRIFT-005` allows,
and it stays at 3 because the claim is a sentence in a README; whether the
auditor actually runs the suite is not in the checkout. The claim is printed
with its file and line, recorded rather than believed.

`NO_MANUAL_TRIGGER` and `SPARSE_CADENCE` are notes and never decide the exit
code. A monthly run is a different animal from no run at all, and collapsing the
two would cost `LIVE_UNSCHEDULED` its meaning.

Registered in `coverage_run.py` as `--probe live-schedule`.
[`docs/probes/live-schedule.md`](docs/probes/live-schedule.md),
`skills/live-schedule-probe/`, `tests/test_live_schedule_probe.py`.
`docs/probes/coverage.md` records the hand sweep as **not reproduced** by the
probe: ten numbers read off ten repositories by a person are the reason the
file exists, not a result this tool has produced.

### Fixed — `wraps` measured a coding habit, not the ordering it exists to check

`caps_after_jitter` asks whether the ceiling is applied AFTER the jitter. The
check walked the outer call's argument subtrees looking for the inner call, and
so recognised exactly one way of writing it:

```python
return min(base * random.uniform(0.5, 1.5), CAP)     # lexikalisch — erkannt
jittered = base * random.uniform(0.5, 1.5)           # namensbindend — NICHT
return min(jittered, CAP)
```

Measured against the eleven-server sweep of 2026-08-03: **all six** repositories
in the portfolio that apply the cap after the jitter write the second form.
Read lexically only, the property failed 6 of 6 adoptions that hold exactly the
behaviour it describes — every finding it produced pointed at correct code.

The two shapes are **mutually exclusive**: no single expression satisfies both,
because the choice between them *is* whether a name is bound. A check that
accepts only one is not measuring the ordering; it is measuring who wrote the
line. Both are accepted now.

Deliberately shallow — a direct assignment inside the same symbol, no transitive
chains, no attributes, no augmented assignment. A wider analysis would start
reporting a cap where the value merely passed through, and a false *positive* is
worse here than the false negative it replaces: this property exists to catch
`min(cap, base) * jitter`, which is not a bound at all. `WrapsShapeTest` pins
all five cases, the wrong order among them.

### Documented — `calls` cannot tell timing from limiting

From the same reading, and not fixable in the check: `wall_clock_budget` is
declared as `kind = "calls"` over `time.monotonic` / `time.perf_counter`, and a
clock read looks identical whether it bounds something or merely measures it.
`i14y-mcp` called `time.perf_counter()` twice to compute an `elapsed_ms` for a
log line and nothing else — and counted as the one server of eleven with a
wall-clock budget. It had none.

The honest count for that sweep was 6 of 18, not 7. The limitation is now stated
where the property kinds are described, with the guidance that follows from it:
declare the bound itself where the manifest can, and read the two lines before
trusting a lone clock call.


### Fixed — `_sleep = asyncio.sleep` is an alias, and the probe could not see it

`reference_drift_probe.py` resolved `import x as y` and `from x import y` but not
a module-level assignment of a dotted name to a name. Four servers in the
portfolio bind the backoff sleep exactly that way, so a test can patch the module
attribute without reaching every import in the process. Read literally,
`await _sleep(delay)` looks like a symbol that does not sleep — and the probe
reported four correct adoptions as lagging.

Found by running the probe against the portfolio for the first time, not by
reading it. That is the noise class the whole design exists to avoid: a probe
that cannot tell a renamed adoption from a regression produces a red run
everybody learns to ignore, and a naming convention is the most ordinary rename
there is.

Only module level, and only a bare dotted name on the right: a rebinding inside a
function is control flow, and `x = mod.factory()` binds a value rather than
another name for one. Both are tested. An assignment resolves through what is
already known, so `import asyncio as aio` followed by `_sleep = aio.sleep` still
lands on `asyncio.sleep`.

One indirection is still invisible and is left that way: two servers wrap the
sleep in a one-line helper of their own. Seeing through that is inter-procedural
analysis, which this probe does not do — so the property was dropped from the
manifest rather than shipped with two findings nobody can fix.

`coverage.md` now records a full run instead of a half one: 19 of 19 declared
sites read, five `REFERENCE_STALE`, no `REFERENCE_UNADOPTED`. Two of the five are
the case this probe was built for — a wall-clock budget in 7 of 18 servers and a
typed upstream error in 15 of 18, neither of which came back to the template. The
other three (`Retry-After`, jitter, cap-after-jitter) are in **no** server at all,
which the case history did not predict and the report states plainly rather than
implying the servers are ahead. The unanimity layer had 18 readable sites and
still reported nothing: 15 of 18 is not unanimity, and it remains the one part
with no evidence outside the tests.


### Added — `scripts/coverage.py`: der Nenner kommt aus dem Manifest, nicht aus dem Lauf

Am 2026-07-31 meldete ein Portfolio-Lauf «33 von 33 ok». Der Satz war wahr und
die Menge falsch: `portfolio.json` listete 43 aktive Server, zehn davon waren nie
im Lauf. Nichts widersprach der Zahl, weil Zähler und Nenner aus derselben Liste
kamen.

`coverage_manifest.py --format json` im Portfolio-Repo ist die Antwort darauf,
und bis jetzt las genau eine Sonde es. Inzwischen waren es zwei — mit zwei
eigenen Kopien derselben Regel, von denen eine den Nenner schon einmal falsch
hatte (`2 geprüft + 1 übersprungen` gegen erwartete `2`, also Exit 1 bei lauter
grünen Ergebnissen).

Das Lesen, die Validierung, die Auslassungs-Gründe und der Deckungs-Exit-Code
stehen jetzt einmal in `scripts/coverage.py`. `published_probe.py` und
`pr_health.py` rechnen damit; ihre `read_manifest`/`parse_allow_skip` sind dünne
Sichten darauf geblieben. Validiert wird fail-closed, weil jede der vier
Fehlerarten sonst in demselben falschen Grün endet: fehlender Abschnitt, leere
Liste, fehlendes Feld (fehlend ≠ `null`), Wert weder Name noch `null`. Neu ist
ausserdem, dass ein `--allow-skip` auf einen Namen, den das Manifest nicht kennt,
abgelehnt statt ignoriert wird — ein Skip, der nichts überspringt, sieht wie eine
Entscheidung aus.

### Added — `scripts/coverage_run.py`: eine Sonde über jeden Manifest-Eintrag

Die meisten Sonden messen EIN Ziel (`--target`, `--dist`, `BOOT_TARGET_ROOT`).
Statt elf Schleifen mit elf Kopien derselben Rechnung iteriert ein Treiber. Er
übersetzt die drei Arten, ein Ziel zu benennen, einmal, kennt den Exit-Vertrag
jeder Sonde (`identity` meldet seinen Befund mit `1`, `2` heisst dort «kein
pyproject.toml») und bucht **jeden Code, den kein Vertrag kennt — 124, 137 —
als nicht gemessen statt als Befund**. Ein Ziel ohne Checkout wird namentlich
ausgewiesen und zählt gegen den Nenner, ist aber keine Deckung. Unvollständige
Deckung liefert `1` und steht vor einem Befund (`2`). Die Begründung für Treiber
statt Schleifen steht in `docs/probes/README.md`.

### Changed — `nightly-audit.sh` iteriert über das Manifest statt über eine Konstante

Bis jetzt stand in Zeile 168 `TARGET_REPO="${TARGET_REPO:-malkreide/zurich-opendata-mcp}"`.
Der nächtliche Lauf berichtete damit über einen Server von 44, und nichts in
seiner Ausgabe sagte das — dieselbe Klasse wie der Lauf oben. Die Vorgabe ist
weg. Das Skript verlangt eine von zwei ausdrücklichen Antworten: `AUDIT_MANIFEST`
(Sweep über das Portfolio) oder `TARGET_REPO` (ein benanntes Ziel); beides
zusammen wird abgelehnt, keines von beiden auch. Im Sweep liest es die Zielliste
über `scripts/coverage.py` — die Shell zerlegt das Manifest nicht selbst — und
ruft sich je Ziel selbst auf, mit eigenem `AUDIT_DIR` und einer äusseren
Zeitschranke (`SWEEP_TIMEOUT_TARGET`, 7200s) über den Gate-Schranken. Ein Kind,
das hart fehlschlägt, ist weder sauber noch ein Befund: es steht unter
`OHNE ERGEBNIS` und kostet den Sweep seine Vollständigkeit.

### Fixed — die eigene Blindheit der Published-Probe wurde als Befund gebucht

`_run` meldet einen gescheiterten Unterprozess als `{"error": …}`, und
`.get("scripts") or []` machte daraus eine leere Liste. Ein fehlgeschlagenes
Auflisten der Console-Scripts las sich dadurch als «die Distribution deklariert
kein Console-Script» — `no_entrypoint`, also `smoke_failed`, also ein Fund gegen
das Ziel. Die schlimmere Richtung von «nicht hingesehen = nichts da».

Jetzt drei Sätze statt einem: ein gescheitertes Auflisten ist `error` (nicht
gemessen) mit dem Fehlertext als Beleg; eine leere, aber gelaufene Auflistung
bleibt ein Befund und nennt ihre Beobachtung; und «deklariert, aber nicht
installiert» ist ein eigener Befund mit den deklarierten Namen. Alle Zweige der
übrigen Sonden, die `unverified`/`no_*`/`unconfirmed` setzen, wurden dabei
durchgegangen — sie tragen ihre Beobachtung bereits.

### Fixed — a declared property was only checked when the checkouts were there

`reference_drift_probe.py` skipped the whole declared-property comparison when no
adoption site could be read. That conflated two questions with different
prerequisites. Whether a *server* lags needs that server to have been read.
Whether the *template* satisfies a property the manifest itself declares needs
nothing but the template — it is a claim about one file.

The cost was concrete and it showed up on the first real use. A manifest is
written on a machine that has the skill repository and usually not the eleven
server checkouts; on exactly that run the probe reported no declared finding at
all. Against the real `reference/` of `mcp-data-source-probe` the ungated check
now reports five: no `Retry-After`, no jitter, no cap applied after the jitter,
no wall-clock budget, and the `raise RuntimeError` of the 2026-08-03 case still
in place. Under the old behaviour every one of them was silent.

The finding now states which half was measured — "no adoption site could be read,
so how far the servers are ahead of it was not measured" — rather than implying
a comparison that did not happen. `REFERENCE_UNADOPTED` still requires a readable
site and stays quiet without one.

`coverage.md` records the same split honestly: the template side has now been run
against a real template, the server side never has. The unanimity layer — the one
that finds a fix nobody wrote a property for — needs three readable sites and has
therefore never run outside the tests.


### Added — `reference_drift_probe.py`: the template nobody is looking at

On 2026-08-03 `reference/retry_backoff.py` in `mcp-data-source-probe-skill` was
found carrying five defects that eleven servers had already fixed, one at a time,
over about three months. The originating commit of `swiss-efv-mcp` contained the
same line word for word — `raise RuntimeError(f"Upstream unreachable after
retries: {last_error}")` — and the CI failure it produced was what started the
round.

None of the eleven reviews saw it, and none of them could have. In each
repository only the copied fragment was visible; the template was somewhere else,
and nobody had both open at once. The artefact with the largest blast radius is
the one no diff contains.

The probe asks it in **both** directions, and reports the worse one first.
`REFERENCE_STALE` — the template behind the servers — is a defect being
*distributed*: it is handed to every server built next, at the moment somebody is
least likely to read the code they are copying. `REFERENCE_UNADOPTED` — a server
behind the template — is one repository carrying one defect, and it is bounded.
`UNVERIFIED` is the third answer this repository always keeps: a repository not
on disk, a symbol that moved, a template that does not parse. Coverage is stated
on every run, n of m declared sites read, so a narrow run cannot pass for a clean
one.

**The mapping is declared and never guessed.** It comes from
`reference/adoption.toml` in the skill repository — which template, which
repositories, which file and symbol, since when — with no name-similarity
fallback. A guessed mapping is worse here than no mapping: "this function
resembles the template and differs from it" is unretraceable, and unretraceable
findings are how a gate gets switched off. A missing manifest beside a shipped
template is therefore itself the first finding (`MANIFEST_MISSING`), not a
"not measured", and the probe stops there. Format reference:
`adoption.example.toml`.

**What gets compared was the decision worth making.** A full-text diff is
unusable — the adopters rename the constants, rewrap the lines, reword the
messages and rename the function, and every one of those is a *correct* adoption.
A function-name comparison is the opposite failure: it was satisfied by all
eleven servers throughout. So the probe compares the properties the template
guarantees, as small AST predicates: does it read `Retry-After`, does it jitter,
does it cap *after* jittering (`min` wrapping the jitter, not beside it), does it
bound wall-clock time, does it fail with a typed error. Import aliasing is
resolved first, because `import random as rnd` is a naming convention and not
drift.

That leaves one blind spot, and it is exactly the incident: whoever forgets the
fix in the template forgets to write the property down too. So a second layer
compares three facts that need no declaration — called function names, raised
types, caught types, last dotted segment only, because those are what copying
does not rename — and reports one only on **unanimity**: every readable adoption
site agrees, at least three of them, and the template differs. Eleven
independently maintained repositories agreeing is evidence; two are a
coincidence. On a reconstruction of that tree it names the `RuntimeError` line
with nothing declared about it. The layer produces `REFERENCE_STALE` and nothing
else — an `UNADOPTED` verdict needs a declared property, because one server
differing from ten is ordinary variation, not drift.

Nothing is fetched. `--repos-root` reads checkouts already on disk, so a network
failure cannot masquerade as a repository nobody has cloned.

`skills/reference-drift-probe/SKILL.md`, `docs/probes/reference-drift.md`, 50
tests — more of them for correct-but-renamed adoptions than for drift, since a
probe that cannot tell those apart produces a red run everybody learns to ignore.

### Changed — the chain row for `mcp-transport-hardening-skill`, and the probe it credits

That skill went to **v2.0.0**, seven rules to twelve, following spec
`2026-07-28`. Its row here still asked only «does it come up, and does it turn
away the right callers?» — which is now two thirds of the question. The
stateless half is missing, and this repository is the one that measures it:
`spec_probe.py` exists precisely because «which spec is this server on?» had no
answer anywhere before it.

**And the row credited the wrong probe.** It said the transport path was «the
transport path the canary probe exercises live». The canary
(`recall_canary.py`) calls a server's own tools and asserts a recall floor — it
is the answer to `mcp-data-fidelity-skill`, not to transport hardening. The
probe that boots the target under each configured transport and speaks real MCP
to it is `transport_boot_probe.py`, whose own docstring cites
`parlament-mcp#29` — the same incident the transport skill's rules 1 and 2 come
from. Both repositories were describing the same event and only one of them
named it.

Corrected in both language versions, with `spec_probe.py`'s `SPEC_DRIFT` and
`LEGACY_TRANSPORT` named for the stateless and legacy-SSE rules. No probe, gate
or schema changed — this is the map, not the territory.

### Fixed — the nightly routing closes its issues, and knows when it may not

The other half of the delivery path #66 repaired. `sync_findings_issues.py` ran
on `exit == 2` only and never closed anything, so a schema drift fixed in March
kept its ticket open into June. An issue nothing closes becomes noise, and the
answer to noise is to switch the routing off.

**Closing on `outcome == "green"` would have been the wrong fix, and the summary
says so itself.** `nightly_audit_report.py` computes `green` deliberately
*without* the not-measured flags — its own comment reads "transport_boot_unmeasured
and lockfile_unmeasured deliberately absent" — so a green night can carry a gate
that produced no verdict at all. Two are load-bearing:

* `graded_layer_ran` false — the determ-only promptfoo profile ran, so the
  model-graded red-team layer was never exercised. The report already refuses to
  read that as "red-team clear"; closing the `redteam` issue on it is the same
  claim in a louder form, because a closed issue reads as *fixed*.
* `host_allowlist_unconfigured` — fail-open is a documented deployment state, and
  not a measurement of the control.

So each label now gets the three answers this repository already applies to every
probe report: **finding** opens or updates, **clear** closes, **unknown** touches
nothing. A hard-fail leaves every label unknown. Unknown short-circuits before
any call at all, read-only ones included — `_ensure_label` creates a label when
it is missing, and an unmeasured class must not leave even that trace.

The close only becomes reachable if the flow calls the script on a green night,
so `openclaw/cron/nightly-audit.json` and `docs/cron/nightly-audit.md` now do.
Without that the whole state machine would have been unreachable code.

**Also fixed, found while mapping the classes:** `shipped_artifact_fail` and
`lockfile_fail` both move `outcome` to `findings` and had no entry in `_CLASSES`,
so a night whose only red gate was one of them classified as a finding and then
opened nothing at all. That is the third instance of one defect — the comment in
`_CLASSES` records the first two being fixed by hand in an earlier iteration.
`test_every_finding_key_in_the_summary_is_routed` now reads the `green = not (…)`
block out of `nightly_audit_report.py` and fails on the next one, in both
directions: a routed key that nobody writes any more is dead routing that reads
as coverage.

16 mutations, all 16 caught. Two survived the first pass — both in `sync()`,
which had no tests at all, only its callers did.

### Fixed — the shipped templates now hold to two rules the auditor already had

Two gaps in `.github/workflows/*.yml.template`. A defect in a template multiplies
across every repository it was copied into, which is what makes both of these
worth more than their size.

**`ci.yml.template` demanded less than `lint.yml` runs.** The template shipped
`uv run ruff check` and nothing else, while the auditor has run `ruff check` *and*
`ruff format --check` on its own code since #52. `.github/dogfood.yml` recorded the
asymmetry in prose — "which the template does not demand" — and left it standing.
`ruff check` establishes nothing about formatting; a green linter beside a red
`ruff format --check` is an ordinary state. Both now ship as separate steps, so the
log names which of the two failed.

Alongside them, a step stating where the pin belongs. Ruff comes from the target's
own dev dependencies, so the version is the target's `uv.lock` — the right place
for it, but only if there is one. Without a lockfile entry `uv sync` re-resolves on
every run, and the next release that touches the formatter turns CI red on
untouched code in every generated repository at once. The step fails closed on a
missing lockfile or a missing ruff entry. No `--line-length` anywhere: the width is
the target's decision, read from its own config, and the portfolio runs 88, 100,
110 and 120 side by side.

**`live-probe.yml.template` had a guard that could only ever get louder.** It
opened a drift issue and commented on it, and never closed it. An issue that only
grows is read as noise within weeks, and the answer to noise is to switch the guard
off — so the missing close decides whether the job survives, not how polite it is.

Adding a close to what was there would have been worse than leaving it. The inline
`github-script` block classified two states, gated on `alert == 'true'`, so "no
finding" and "the probes never ran" were the same value; a close on that value
closes an open issue on the strength of a comparison that never happened, and the
close then reads as evidence the finding was fixed. This repository already has the
rule that prevents it — clean / finding / **not measured**, `docs/probes/README.md`
— applied to every probe's report and to nothing that delivered one.

`scripts/drift_issue.py` applies it to the delivery: **finding** opens or updates,
**clear** closes, **unknown** touches nothing in either direction. Unknown covers
the crashed probe, the canary skipped because `pip install -e .` failed, and the
report that is missing or empty. The predictable consequence — an open issue stays
open while the probes cannot run — is the intended one. The routing step now runs
under `always()`, without which clear and unknown are unreachable, and passes step
outcomes through the environment rather than interpolating them into a shell.

It is a script with `tests/test_drift_issue.py` against it rather than a heredoc
because the two-state collapse sat in inline YAML for the life of the file:
nothing there can be unit-tested, so nothing there can be mutation-tested. 14
mutations, one per guarantee — fold unknown into clear, drop the report check,
accept a skipped step as having run, ignore the dedup marker, close without
commenting first — and all 14 are caught by a named test. No survivors.

### Added — the auditor's own coverage claim: nothing here has met a live server

`docs/probes/coverage.md`. Every probe in this repository distinguishes clean
from finding from **not measured**, and `portfolio_scan` refuses an overall
verdict when a sweep did not cover what it claimed to. That rule had never been
applied one level up, to the auditor itself — and applied, it says something
uncomfortable: **`mcp-continuous-auditor` is not deployed, so no probe here has
ever spoken to a live MCP server.**

The page records what each probe HAS been exercised against — unit fixtures, a
real repository, a package index — and leaves the wire column empty where it is
empty. `spec_probe --url` is the named gap: its `wire` source is the only one
that is evidence rather than somebody's claim, it is verified against both local
fixtures (migrated and legacy shapes), and it has never been pointed at a
deployment. The command that would close it is in the page, together with how to
read each of the three outcomes — including that an unreachable endpoint is
**not a result**.

Also recorded: what needs a host and therefore does not run at all
(`nightly-audit.sh`, the `openclaw/cron` jobs, the Worker/Broker pipeline, the
`live-probe`/`redteam-regen` templates), against the two schedules that do run
inside GitHub Actions and need none (`pr-health`, `telegram-intake`).

Cross-linked from `docs/probes/README.md`, `docs/probes/spec.md` and
`docs/deployment/tier-0.md`, so the claim is visible from the pages that would
otherwise imply the opposite. A green suite is a green fixture; the difference
between this repository and the servers it audits is not that this one has been
verified, but that this one says so.

### Fixed — the spec probe was reading a summary, and got four rules wrong

`spec_probe.py` was written against a written summary of MCP `2026-07-28` rather
than the specification. It said so in its own output and measured rather than
assumed where it could — and it was still wrong about all three rules it named,
plus a fourth in the promptfoo profile. Two of the four would have produced
exactly the false finding the probe exists to prevent: a `LEGACY_TRANSPORT`
against a fully migrated server.

Read from the [specification](https://modelcontextprotocol.io/specification/2026-07-28)
on 2026-08-05:

1. **`_meta` was in the wrong place, with the wrong keys.** It belongs in
   `params`, not at the JSON-RPC message root, and its keys are namespaced —
   `io.modelcontextprotocol/protocolVersion` / `clientInfo` /
   `clientCapabilities`. The `MCP-Protocol-Version` header **MUST** match the
   `_meta` value, and a mismatch is a mandatory `400` with `-32020
   HeaderMismatch`. A compliant server would have rejected the probe's own
   stateless call, and the probe would have called that «still requires
   `initialize`». The same bug was in `transport_boot_probe.py`, where it would
   have re-created the false «the server never came up» the `STATELESS` status
   had just removed.

2. **`Mcp-Name` was sent on every call, empty.** It mirrors `params.name` or
   `params.uri` and is required only for `tools/call`, `resources/read` and
   `prompts/get`. An empty header with no body field to match is a
   `HeaderMismatch` by the same rule that requires it. Same false finding,
   second route. `transport_boot_probe` now also sends the `Mcp-Method` header
   it was missing entirely.

3. **The deprecation clock is not one clock.** The twelve-month window governs
   Roots, Sampling, Logging and DCR (deprecated `2026-07-28`, eligible
   `2027-07-28`). The HTTP+SSE transport was deprecated in `2025-03-26` and its
   earliest removal is «three months after SEP-2596 reaches Final» — a date the
   registry does not give, so it is **not computable**. The `2027-07-28` the
   probe printed for an answering `/sse` endpoint appears nowhere in the
   specification. `Mcp-Session-Id` is not deprecated at all: removed outright,
   no window. And «earliest removal» is **eligibility, never a deadline** —
   «Features may remain Deprecated, without removal, for much longer than the
   minimum deprecation window.»

4. **`cacheScope`'s vocabulary was invented.** The determ assert listed
   `session|client|global|none`; the spec says `public` | `private`. It would
   have failed every compliant server and passed none — the precise inversion of
   what an assert is for.

`--spec-verified` is gone. A flag that promised to change only wording was the
wrong shape for this: the rules are now read from the document, and every one of
them names the page it came from in the source, so the next reader re-checks
instead of trusting the file. `SPEC_SOURCE` and `SPEC_VERIFIED_ON` go into every
report. `deprecation_deadline` in the JSON report is renamed
`twelve_month_eligibility`, because a single field applied to every signal is how
the invented date got in.

Also corrected: `server/discover` is stronger than assumed — **servers MUST
implement it**, it is the client that MAY call it — and its advertised versions
are now read. Results carry a required `resultType` from this revision on, which
an older server cannot produce by accident, so it is recorded as positive
evidence.

### Fixed — a migrated server is no longer reported as a broken one

`scripts/transport_boot_probe.py` opened every probe with `initialize`. Spec
`2026-07-28` removes that method, so a server that had completed the migration
answered JSON-RPC `-32601`, the gate reported *«the server never came up»*, and
exit `2` travelled through `nightly_audit_report.py` into
`sync_findings_issues.py` and ended as a GitHub issue. The first server in the
portfolio to finish the migration would have been issued a bug report for
finishing it.

A rejected handshake now triggers a second question instead of a verdict: can the
server serve a real call with no handshake at all? If it can, the outcome is the
new status `STATELESS` — a pass with a label. If it cannot, the original failure
stands. Only `-32601` (or a *method not found* message) takes that branch; an
internal error or a crash keeps failing, because those are what the gate is for.
The same shape as the existing `NOT_SELECTED` outcome, for the same reason.

`initialize` was also the endpoint **discovery** mechanism for streamable HTTP
(`_resolve_path`), so a stateless server broke path resolution itself and the
gate reported a broken transport about a path it had never reached. Discovery now
falls back to a handshake-free call.

### Added — the spec probe: which protocol version does this server actually speak?

`scripts/spec_probe.py`. The question had no answer anywhere in this repository,
and not because it was hard to measure. The boot gate carried one hand-maintained
literal — `_PROTOCOL_VERSION = "2025-06-18"` — sent it in `initialize` and in the
`MCP-Protocol-Version` header of every POST, and **never read the answer back**:
`result.protocolVersion` arrived on every successful boot and was discarded, since
only `result.tools` was ever looked at. One literal fanned out by import through
`shipped_probe.py` and `rebind_probe.py` into three gates, none of which could say
what they had been talking to. That is the defect class `identity_probe` was
written to catch, in the auditor's own source.

The probe compares four sources — the target's code, the **installed** SDK, the
index repo's `mcp_spec_version`, and the live wire — and reports `SPEC_DRIFT`,
`LEGACY_TRANSPORT` (each signal on its own deprecation footing), or
`UNVERIFIED`. The artifact level is the one the source cannot reach: during this
migration a target's source does not change at all, the SDK version does.

`SPEC_UNDECLARED` is a **note and not a finding**. Under the current SDKs the
protocol version belongs to the SDK; 39 of the 42 servers declare nothing and are
right not to, and a predicate that turned red on all 39 would be switched off
within a day.

The wire mode sends the stateless call twice, once with the required request
headers and once without, and reports both status codes — which is what tells a
server that **enforces** them from one that merely tolerates them.

`--now` pins the date. A countdown is time-dependent, which breaks the
provenance promise from the other side — the same commit would otherwise produce
a different report tomorrow.

### Added — `transport_boot_probe` reads the version the server names

`negotiated_version()` pulls `result.protocolVersion` out of the `initialize`
result into the per-transport evidence and the report (`schema` 2 → 3), and
`MCP_PROTOCOL_VERSION` overrides what the gate sends. A successful SSE boot now
also records `legacy_transport`, because HTTP+SSE is the deprecated form.

### Added — two migration predicates in the portfolio fan-out

* `sdk_upper_bound` — is the resolved SDK major fixed, or whatever the next
  install picks? `fastmcp` 4.0 is released and breaking, and `fastmcp` 3.x pins
  `mcp<2.0`, so an unbounded server can be moved onto an incompatible line by an
  unrelated `uv sync` while nothing in its own repository changes.
* `sdk_flavour` — the official `mcp` SDK or the standalone `fastmcp` package. Two
  different projects that cannot share an environment, and `sdk_major` reports
  `2` for both, which is not the same statement.

Both report **every** target and flag only the concrete risk; neither goes looking
for a known outlier, because a predicate built around an expected answer confirms
it. Neither is in `DEFAULT_PREDICATES`: adding a predicate to the default set
changes the verdict of every existing targets file without anybody editing it.

### Added — list-response asserts in the key-less promptfoo profile

A `list:` variable in `promptfoo/providers/call_tool.py` and four tests asserting
that `tools/list` and `resources/list` come back in a deterministic order and
carry a well-formed `ttlMs`/`cacheScope` pair.

There is deliberately **no** stateless assert here. The provider drives the
in-memory client in-process and there is no wire, so *«a call without `initialize`
succeeds»* would be a statement about the SDK and would pass for every server,
migrated or not — the false green this repository exists to prevent. That question
is measured in `spec_probe.py --url` or it is not measured. The `ttlMs` pair is
baseline-gated for the mirror-image reason: whether the installed SDK surfaces the
fields is a fact about the SDK, so the assert fails only on a value that is
present and malformed, and `raw_shape` keeps «the server omitted it» apart from
«this client cannot see it».

## [0.2.0] - 2026-08-03 — the probe family, and what a report may not claim

Six weeks of accumulation get a version. `0.1.0` described an auditor with one
deterministic gate (promptfoo plus schema drift) against one target repository.
What ships here is a **family of probes**, each answering a question that the
gate before it could not see — and, running through all of them, one rule about
what a report is allowed to say.

**The probes, in the order the gaps appeared.** Recall floors, because a
collapsed result set keeps its JSON shape and a structural diff cannot see it.
Identity, because a hand-maintained version in the User-Agent drifts silently —
12 of 30 servers were sending a wrong one, 4 of them a wrong major. Shipped,
because CI tests the branch and users install the artifact. Yank, published,
lockfile, doc-claim and bilingual parity followed, each from a case where every
existing check was green and the answer was still wrong.

**The rule underneath them.** Every probe distinguishes *«could not measure»*
from *«in order»* — `NO_TAGS`, `STALE_ARTIFACT`, `UNCONFIRMED`, `UNVERIFIED`,
`LOCK_DRIFT` — and every report names the commit it is about. If the tree moved
mid-run, the status is `MOVED_DURING_RUN` and the exit code is `4`: no verdict,
because the run did not read one tree. A probe that degrades into a plausible
success is the exact failure it exists to catch.

**Operationally**, the nightly audit gained the gates that go with those probes,
including the lockfile gate placed deliberately *before* `uv sync`, because
`uv sync` re-locks and a gate after it reads a file its own harness just
repaired.

Version `0.2.0` rather than `0.1.1`: several of these entries change existing
behaviour (`release_gap.py` merged into `shipped_probe.py`, its compatibility
shim removed, two tests re-encoding a changed policy). Under semantic versioning
before `1.0.0`, that is a minor bump — the API is not yet stable, and this
release does not claim it is.

The individual entries below are unchanged; only this summary and the heading
are new.

### Added — the lockfile gate runs in the nightly audit, and it runs BEFORE `uv sync`

`lockfile_probe.py` shipped standalone. It is now step **1b** of
`scripts/nightly-audit.sh`, and where it sits in that script is the substance of
this change rather than a detail of it.

**`uv sync` re-locks.** Measured, not assumed: against a checkout whose `uv.lock`
recorded `mcp[cli]>=1.28.1` while `pyproject.toml` said `>=2.0.0,<3`, a single
`uv sync --offline` rewrote the recorded specifier to the pyproject one — the
install then failed for want of a cached wheel, and the drift was gone either
way. The nightly runs `uv sync --all-extras --dev` immediately after
provisioning, so a lockfile gate placed with the other gates would read a file
its own harness had just repaired and report every target clean. That is not a
gate, it is a mirror.

So it runs on the checkout as cloned, before anything touches it, launched with
`python3` rather than `uv run` — the target venv does not exist yet at that
point, which is why the probe is stdlib-only. Nothing else in the script would
fail if somebody moved the block down, so `tests/test_gate_timeouts.py` pins the
order, the boundedness, and the absence of `uv run`.

- **Exit 3 ("no lockfile") does not turn the run red.** It gets its own gate line
  (`🟡 no lockfile in the target — not measured`) and its own block in the
  report. Across this portfolio 19 of 20 servers commit no lock, and a gate that
  went red on all of them for a defensible choice would be switched off within a
  day, taking the one real finding with it. It is equally not a pass: the report
  says a lock nobody syncs from and no lock at all look identical from here.
- **Exit 4 (`MOVED_DURING_RUN`) and 126/127 are hard failures, not findings.** A
  run that read two different trees, or none, has established nothing about the
  target, and charging it a dependency defect would be a claim nothing measured.
- **`LOCKFILE_GATE=off`** disables it; **`GATE_TIMEOUT_LOCKFILE`** bounds it
  (default 300s — `uv lock --check` may consult the index).

**This is a rollout step, not a cosmetic one.** `lockfile` joins `_GATE_NAMES`,
so an evidence file that does not carry it reads as 127 and hard-fails — correct
for a Worker image that genuinely did not run the gate. Roll the Worker and the
Broker together; `docs/deployment/worker-broker-rollout.md` lists the new field
and its verification snippet checks for it.

The case it was wired in for is on the record: `swiss-procurement-mcp` #37 merged
`structlog>=24.1,<27` and `starlette>=0.37,<2` into `pyproject.toml` at 14:42 UTC
and did not regenerate `uv.lock`. The gap was found by hand and closed at 20:33
UTC. Run against that merge commit, the probe reports both diverging specifiers
and `LOCK_STALE` — six hours earlier, and without anyone looking.

### Added — every report names the commit it is about (`probe_provenance.py`)

An identity-probe finding (`VERSION = "0.4.0"` as a hand-maintained literal) was
correct when it was measured and false ten minutes later: `main` had moved, and
the report named no commit. It was not wrong — it was *unanchored*, which is
worse, because a wrong finding gets argued with and an unanchored one gets filed.

- **`scripts/probe_provenance.py`** — `capture(target)` at the start of a run,
  `recheck()` at the end. Records `HEAD`, the branch, whether the checkout is
  shallow, and a digest of `git status --porcelain`; the digest is what catches
  a `git stash pop` or an editor save, which move the tree while `HEAD` stays
  put and which are the commoner case. Probe byproducts (`__pycache__`,
  egg-info, venvs) are excluded by name — a probe crying wolf at its own
  footprints is the fastest way to get a check switched off.
- **Four statuses, not two**: `PINNED`, `PINNED_DIRTY` (it did not move, but the
  SHA does not reproduce it either), `MOVED_DURING_RUN`, and `UNPINNED` for a
  target that is not a git checkout — an unpacked sdist is a legitimate target
  and must not be failed for it.
- **Exit code `4` = `MOVED_DURING_RUN`**, shared by every probe that reads a
  tree, and outside the 0/2/3/127 vocabulary the gates already read.
  `portfolio_scan` maps an unknown code to an error cell, which is the correct
  reading of a run that reached no verdict.
- **`decisive=False` for the index probes.** `yank_probe` and `published_probe`
  read a package index; the checkout only tells them which distribution to ask
  about. Withdrawing a catalogue finding because somebody committed locally
  would be superstition, so those runs record and print the move and keep their
  verdict. `blocking`, not `moved`, is what a probe branches on.
- Wired into `identity_probe`, `shipped_probe`, `yank_probe`, `published_probe`,
  `transport_boot_probe`, `rebind_probe`, `live_probe` and `recall_canary`. The
  three manifest-driven ones pin the *auditor's* commit: "the canary was green"
  is a different claim depending on which revision of the manifest it walked.
- `published_probe --format json` now always emits an object
  (`provenance` / `results` / `coverage`) rather than a bare list. The bare list
  had nowhere to put the commit, which is the defect being fixed.

### Added — `lockfile_probe.py`: is the declared bound in force where the install happens?

The upper bounds from a portfolio PR were merged, reviewed and green — in
`pyproject.toml`. `uv.lock` was not regenerated, so its recorded `requires-dist`
still carried the uncapped range and its pins came from the pre-bound
resolution. On `main`, the fix was in the file everybody reads and absent from
the file that installs. `yank_probe` could not see it: that one reads published
metadata off the index, and this happens earlier, on the branch.

- **`LOCK_DRIFT`** prints *both* diverging specifiers, because "the lock is out
  of date" is a sentence somebody has to act on and the pair is the whole of the
  action. Where the difference is specifically a missing cap it says so: *the
  upper bound is in pyproject.toml and NOT in the lock*.
- **`LOCK_UNSATISFIED`** — the pinned version is not admitted by the declared
  specifier. The stronger claim: what installs violates what is declared.
- **`LOCK_STALE`** from `uv lock --check` / `poetry check --lock`, and a missing
  tool is *reported*, never counted as agreement. A resolver that could not
  reach an index has not disagreed with the lock; that is classified apart from
  staleness so an infrastructure failure is not filed against the repository.
- Specifiers are compared as parsed clause sets: `>=2.0.0,<3` and `<3,>=2.0.0`
  are one requirement, `<3` and `<3.0` one bound. Reporting those as drift would
  have the check muted inside a week.
- **No lockfile is exit `3`, not a finding.** A library that ships no lock has
  made a defensible choice, and a red gate there teaches people to commit a lock
  they never sync from.
- `uv lock` is only ever invoked **with `--check`** — without it, the command
  regenerates the very file under audit. A test asserts on the exact argv.

### Added — `doc_claim_probe.py`: the identifiers the documentation cites must exist

An `ARCH-003` justification named ten rubric codes as the ones it had been
graded against. None of the ten was in `GREEN_RUBRICS`. Review did not catch it,
because checking meant opening ten files to look up ten constants.

- Checks three shapes, and only inside backticks: **identifier codes**
  (`LOCK_DRIFT`, `ARCH-003` — a lowercase letter takes a token out of scope,
  which keeps `Requires-Dist` and `User-Agent` out of the findings), **paths**,
  and **collection membership** against a constant the code actually defines.
- Resolution runs against the repository's **non-Markdown** files, so a rubric
  defined in promptfoo YAML resolves and a code that appears only in the README,
  the German README and the CHANGELOG does not: that is repetition, not a
  definition.
- Fenced blocks are read for **paths only** — a command in an example is a
  claim, its sample output is illustration.
- Standards citations and identifiers on lines linking to another repository are
  exempt **and listed**: this README's `OPS-005` belongs to `mcp-audit-skill`,
  and an exemption nobody can see is indistinguishable from a blind spot.

### Added — `parity_probe.py`: the EN/DE documentation pair must stay parallel

The portfolio is bilingual, the English side moves first, and both files render
— so a section that exists in one and not the other is invisible without reading
both and counting.

- Compares the **heading level skeleton** (never the heading text: `Overview` and
  `Übersicht` are a correct translation), top-level bullet counts per section,
  **language-tagged** code blocks, and link targets. Untagged fences are counted
  but not compared — a directory tree is prose in a monospace font. Comments
  inside blocks are stripped, whole-line and trailing.
- Only the **first** heading divergence is reported: after one missing section
  every later position is shifted, and forty consequential mismatches bury the
  one that has to be fixed.
- **`TRANSLATION_LAG`** counts commits touching the base after the last commit
  touching the translation — the only check that fires while every structural
  one is green, which is what a half-translated paragraph looks like.
- The cross-language link is excluded in both directions; it is the one link
  that is supposed to differ.

### Changed — the README's `## Features` is a reference again, and the case histories moved to `docs/probes/`

Four of the bullets had grown into 400-word paragraphs. The substance was right
and the section had stopped being usable as a reference — nobody scans a feature
list to read an incident report.

- Each probe is now **three lines**: the question it asks, what the script does,
  and the one fact that licenses it — with a link to its page.
- **`docs/probes/`** carries the case histories, one page per probe (`identity`,
  `shipped`, `yank`, `published`, `lockfile`, `doc-claim`, `parity`,
  `provenance`) plus an index that states the rule they all follow: clean,
  finding and *not measured* are three answers, never two.
- Both READMEs were changed in the same commit, and `parity_probe` was run
  against this repository to prove it. `tests/test_parity_probe.py` and
  `tests/test_doc_claim_probe.py` now each carry a case that holds this
  repository's own documentation to the check it ships.
- New skills: `skills/lockfile-probe`, `skills/doc-claim-probe`,
  `skills/parity-probe`.

### Added — the repository says which chain it belongs to, and a test keeps it saying so

This repository is the last of five that were written for the same failure class
— a system reporting success while being wrong — and it was the only one that
said so nowhere. The four skills each carried a table naming their siblings;
this one had no such section, in either language. Where it was mentioned, in the
probe skill's README, it was a trailing sentence *after* the table, so it read
as an aside rather than as the fifth link.

That is not a cosmetic gap. On GitHub the intersection of the five
repositories' topics was **empty**, and this repository had no topics at all —
so nothing tied it to the other four for anyone who had not already found one
of them.

- **`## Related repositories` in both READMEs**, with the chain table and a link
  to the shared topic [`mcp-quality-chain`](https://github.com/topics/mcp-quality-chain).
  Each row says what that repository contributes here: the probe skill's step
  1.4 recall ground truth is what the `min_count` floors measure against, and
  `mcp-audit-skill`'s `OPS-005` came out of this repository's own [#29](https://github.com/malkreide/mcp-continuous-auditor/pull/29).
- **`tests/test_quality_chain_table.py`** — the table must name all five in both
  languages and link the topic page. It deliberately does not try to check the
  GitHub topic itself: that lives outside every working copy, and the guard for
  it (`tools/check_quality_chain.py`) belongs to `mcp-audit-skill`, the one
  repository carrying the manifest. Stdlib-only, no network, no git.

### Added — `published_probe.py`: imports and start decide the status, and the published dependency ranges are read

The probe installed the artifact and read one thing off it: the User-Agent. Every
import failure it hit on the way landed in `import_errors` and changed nothing,
so a package that could not be imported at all could still be reported
`no_user_agent` — a statement about code the probe never executed.

**Import errors are now a finding (`broken_import`, exit 1)** — and the naive
version of that check is wrong, which the portfolio had already proved.
`bag-health-mcp` was reported as having a circular import. It has none:
`import bag_health_mcp.server` runs cleanly in a fresh venv. What failed was
importing the private submodule as the *very first import of the process*,
before its own package root had initialised. So the rule is the one the evidence
supports — **import the package root first, then the submodules, and whatever
still fails after that is real** — and every failure the bulk scan sees is
re-measured in two fresh interpreters, `cold` (submodule first) and `warm` (root,
then submodule). `warm` is what a user's code does and is what decides. Three
non-findings are named apart from each other rather than lumped together: an
import-order artefact, a failure that reproduces in neither fresh interpreter,
and a module missing something the distribution declares only behind an extra (a
shipped test module importing `pytest` is not the server being broken). A
verification that could not run at all counts as real — absence of proof is not a
pass, the same rule `unverified` already followed.

**A smoke stage, because import success is not start success.** `parlament-mcp#29`
raised at start and the process never came up, which no amount of importing
shows. The installed **console script** — the thing a user types — is now run
with stdin closed for a few seconds and must announce a `server.start` event
without crashing. stdin closed is deliberate: a stdio server reads EOF and shuts
down cleanly, so the exit code is not the signal and the announcement before it
is. A clean exit that announced nothing is `smoke_unverified`, not a pass.
`--start-event` renames the event, `--no-smoke` skips the stage.

**Missing upper bounds in the published metadata.** `swiss-energy-mcp` 0.3.3
shipped `mcp[cli]>=1.20.0` uncapped; the day `mcp` 2.0.0 was published, every
fresh install of that release died on import. The artifact did not change, the
resolver's answer did. `requires_dist` of the installed artifact is now read, and
a missing upper bound is reported for the **import-critical** dependencies —
measured, from the modules that actually appear in `sys.modules` after importing
the package, not from a list of names somebody thought looked important. Two
tiers: `UNCAPPED` when the index **already** serves a higher major than the
declared floor (the finding, and it arrives before the break rather than after
it), and *armed* when no higher major is published yet. An index that could not
be read is `unknown`, never `capped`. Measured end to end against `httpie` 3.2.4,
which carries three such ranges. `Requires-Dist` parsing and the PEP 440 bound
semantics are reused from `yank_probe.py` rather than reimplemented.

**`--version` pins the install.** `pip install <dist>` was measured serving the
PREVIOUS artifact for minutes after the new version was listed — `--no-cache-dir`
empties pip's cache and not the index's. A re-check after a release that does not
pin is a re-check of the release before it. A venv that comes back holding
another version exits 2 rather than quietly measuring the wrong artifact.

Every layer keeps its own line in the output and its own field in `--format
json`: only one of them can be the *status*, and hiding two true facts behind a
precedence rule is not a summary. The status precedence is
`broken_import` > `smoke_failed` > `drift`/`foreign_user_agent` >
`unbounded_dependency` > `smoke_unverified` > `unverified` > `ok`, ordered by how
much of the rest of the report each failure invalidates.

### Added — `shipped_probe.py`: three anchors, and a version pin

* **`NO_TAGS`** — a repository with no release tags at all is now its own
  finding. `PUBLISH_GAP`, `TAG_NOT_ON_INDEX` and `UNTAGGED_VERSION` all measure
  against the last tag and therefore measured *nothing* there, and `UNRELEASED`
  counted every commit in history rather than the ones past a release. A green
  run on an untagged repository was a statement about how little was compared.
  A shallow clone is emphatically **not** this: `git tag --list` succeeds with
  empty output in a `--depth 1` clone, so `release_tags` now asks
  `git rev-parse --is-shallow-repository` and returns *undeterminable* rather
  than accusing every shallow checkout in the fan-out.
* **Commit kind beats age.** A `fix:` and a `docs:` sitting unreleased shared one
  seven-day clock, so a fix that had been merged and not released for six days
  was reported as nothing at all — while every one of those days is a day users
  run the behaviour the fix removed. They no longer share a clock: a breaking
  change (`feat!:`, or `BREAKING CHANGE` in the subject) is reported at **any**
  age, user-facing work past `--max-age-days-user-facing` (default **0**, i.e.
  immediately), housekeeping still past `--max-age-days` (default 7). The knob
  exists so anyone wanting a grace period after a merge has one; the default says
  the delay itself is the thing worth seeing.
* **`STALE_ARTIFACT`** — content, not numbers. Every other comparison in the
  probe is between version *numbers*, and numbers agree in exactly the case that
  matters most: the artifact on the index and the tree in the repository both say
  0.3.3 and are not the same code. At the full depth the installed package's
  `*.py` are now compared against the checkout's, and **only** when the two
  version numbers agree — where they differ, `STALE_ON_INDEX` says it more
  directly from cheaper evidence. Line endings are normalised (a wheel built on
  one platform and a checkout on another differ in that byte and nothing else),
  and a file present in the wheel but absent from the tree is reported and is not
  on its own a finding, because a generated `_version.py` from setuptools-scm
  lives exactly there.
* **`--pin-version`** installs `dist==VERSION` for a post-release re-check, on
  the same measurement as `published_probe.py --version`. The default stays
  unpinned: a gate is asking what a user's `pip install` resolves to today, which
  is a different and equally real question. A venv holding another version sets
  `harness_error` (127) — no claim is made about either release.

Report schema bumped 2 → 3 for the `tree` block.

### Added — `portfolio_scan.py`: a sweep must claim its coverage, and ask for the branch

Two failures from the same campaign, neither of which turned anything red.

**Three servers dropped out of the tracking for half a day.** Nothing was
reported about them — they were simply not in the runs, and every run that did
happen said "no findings" about the servers it *had* looked at, which reads
exactly like "no findings". It was noticed because 26 + 4 did not come to 33. So
every run now compares what the targets file declares against what it scanned,
names each gap **by name** (a count is what that campaign already had), and gives
**no overall verdict at all** when the two disagree — which outranks both
`findings` and a clean matrix. `expect_targets:` in the targets file is the
second anchor, against the file itself quietly losing an entry. `--partial` is
how a deliberately narrow `--only` run says so: it keeps the verdict, and the
report still names everything it left out.

**`git remote show origin` answered wrongly for four repositories in one
sitting** — it reads `refs/remotes/origin/HEAD` out of the local clone, written
once at clone time and never refreshed. A target that names no `ref` now has its
default branch resolved with `git ls-remote --symref`, which opens a connection
and asks. Three of this portfolio's repositories run on `master`; a
`--branch main` clone against them fails, and a row of error cells for a healthy
repository is the most expensive kind of false finding because it looks like the
target's fault. `defaults: ref: main` is gone from `targets.example.yaml` — an
unset ref stays unset — the resolved ref is a column in the matrix and a field in
the report, and a resolution that fails clones the remote HEAD with no `--branch`
at all rather than falling back to a name nobody verified.

Report schema bumped 1 → 2 for the `coverage` block and the per-row
`requested_ref`.

### Changed — two tests encode the new policy rather than the old

`test_recent_work_is_not_a_finding` asserted that a `fix:` half a day old is not
a finding. That is the behaviour being replaced; it is now
`test_recent_housekeeping_is_not_a_finding` and asserts the same thing about a
`docs:` commit, which still holds. `test_offline_is_declared_and_not_a_failure`
now tags its fixture repository: `--offline` not being a failure is the only
property it tests, and an untagged repository raises `NO_TAGS` on its own.

Suite: 525 tests in 26 files → 605 in 26.


### Removed — the `release_gap.py` compatibility shim

The shim existed to unbreak callers outside this repository after the merge
deleted the name they invoked. Removed on request now that those callers have
moved.

**This re-breaks anything still calling `scripts/release_gap.py`** — the name no
longer resolves at all, which is a loud failure rather than a quiet one. The
replacement is `shipped_probe.py --target <path> --metadata-only`, and the exit
codes are that probe's: `0` clean, `2` findings, `127` the harness could not
run. A caller testing `$? -eq 1` needs `2`; a directory with no `pyproject.toml`
now gives `127` rather than `2`.

Gone with it: `tests/test_release_gap_shim.py` (17 tests), the shim's entries in
both READMEs, and the paragraph in the shipped-probe skill that described it as
still present.

Kept deliberately: every *historical* mention of the old script — the exit-code
note in the skill and in `shipped_probe.py`'s docstring, and the comments that
explain why the merged probe is shaped the way it is. Those describe how the
current contract came to be, and they are more useful now that the shim no
longer softens the transition, not less. `RELEASE_GAP_LIVE` also keeps its name;
it is the opt-in flag for the live index re-measurement in
`tests/test_release_metadata.py` and renaming it would break a documented
invocation to remove a word.

### Added — `yank_probe.py`: a known-broken release that is still installable

The auditor knew what a yank *is* — `shipped_probe.py` parses PEP 592 flags off
the Simple API and raises `RELEASE_YANKED` when the version users install has
been withdrawn. It had no idea a yank could be **missing**. Nothing anywhere
asked the inverse question, and the inverse is the one the portfolio actually
got wrong:

> Does a known-unusable, **not**-yanked release still exist, with a healthy
> successor beside it?

**The case.** `zurich-opendata-mcp` 0.5.1 declared `mcp[cli]>=1.28.1` with no
upper bound. `mcp` 2.0.0 removed `mcp.server.fastmcp`, so every fresh install
died on import. 0.6.0 fixed it with `mcp[cli]>=2.0.0,<3` — and superseding was
not enough. The broken release stayed selectable for any resolver constrained
away from 0.6.0: an old lockfile, a colliding pin, a `==0.5.1` in somebody's
Dockerfile. It had to be yanked, and it was.

**Two details that decided the design.**

*All six predecessors were affected* — 0.2.0, 0.3.0, 0.3.3, 0.4.0, 0.5.0 and
0.5.1 each carried an uncapped `mcp` range. A probe checking `latest-1` would
have found 0.5.1, reported it, and left five installable broken releases behind
while reading green. So this walks **every** version, and groups the answer by
the dependency boundary rather than by release — because the fix is a list, and
what matters is that the list has six entries and not one. A test asserts the
membership of that list against the real captured metadata of all eight
releases.

*A yank is not a deletion.* After the yank, `pip install
'zurich-opendata-mcp==0.5.1'` still resolves, with a warning. That is PEP 592
working as designed: existing lockfiles do not break. So the finding never says
"delete" — it says "yank", and it says what a yank does and does not do. Tested.

**What the finding is allowed to claim.** "Known-unusable" is a strong word and
metadata alone rarely earns it, so `UNYANKED_BROKEN_RELEASE` needs four
conditions together: the release is unyanked and not a pre-release; its range on
the dependency has no upper bound; the healthy successor declares the same
dependency and its requirement **excludes the older release's own floor**; and
the newest non-pre-release past that boundary is actually published and actually
admitted. The third is the one that licenses the accusation — the maintainer's
own later release has already declared the crossing breaking — and the fourth is
what keeps it from being theoretical. Each condition has a test that removes it
and asserts silence. Without the third, every uncapped dependency on the
internet is a finding and the gate gets muted; `httpx`, `pydantic`, `sqlparse`,
`uvicorn` and `defusedxml` are uncapped in the same six releases and correctly
produce nothing.

**A missing yank reason is its own, lower finding.** `YANK_REASON_MISSING`,
severity `low`. The reason travels through the Simple API and `pip` prints it
verbatim; measured against the live index, all six yanks carry none, so anyone
an old lockfile drops onto them sees `Reason for being yanked: <none given>` and
cannot tell a security withdrawal from a bad build. Cheap to fix, and not in the
same class as a broken release still being installable — hence separate, lower,
and reported second.

**It recommends; it does not act.** There is no `--yank`, no credential is read,
and every request is a GET. Yanking needs a PyPI token with upload scope, it
changes what every resolver on the internet sees, and whether a release was
really unusable is the maintainer's judgement. `ReadOnlyTest` pins all three
properties, because the difference between this probe and a credential-holding
one is exactly one flag and nothing else in the file would fail if somebody
added it.

**Why a separate script and not a third depth of `shipped_probe.py`.**
`--metadata-only` promises two HTTP requests, and `nightly-audit.sh` leans on
that promise — the metadata pre-run documented below exists so the release
verdict survives the full gate hanging, and it only survives because it is
cheap. Answering this question costs O(versions + dependencies) requests, since
the evidence lives in each release's `Requires-Dist`. Folding it into the
metadata depth would break the exact property the pre-run was added for; folding
it into the full depth would hide a catalogue question behind a venv build. It
imports `shipped_probe`'s index primitives rather than copying them — the same
relationship `shipped_probe` has with `transport_boot_probe`.

Reading `Requires-Dist` does **not** download wheels: PEP 658's `core-metadata`
sidecar is fetched from the Simple API, which is also what makes the walk
affordable at all. PyPI's per-version JSON API is the fallback, and only when
the index *is* PyPI — the same precedence `shipped_probe.reconcile` documents.

**One bug found in the writing, worth recording because it is invisible.** PyPI
inlines the whole MIT licence as a *folded* `License:` header, and the blank
lines inside the licence arrive as whitespace-only continuation lines. The first
draft's parser tested "is this line blank" before "is this line a continuation",
ended the header block on the second line of the licence, and read six
dependencies as **zero** — which the probe then reports as a clean catalogue.
Nothing about that failure looks like a failure. It is now a regression test
against the real captured bytes, which is the only way to catch it.

Not wired into `_GATE_NAMES`. That list is fail-closed by design — a name added
there hard-fails every Worker still running the previous `nightly-audit.sh` — so
turning this into a nightly gate is a Worker/Broker rollout step and an
operational decision, not part of adding the probe.

New: `scripts/yank_probe.py`, `skills/yank-probe/SKILL.md`,
`tests/test_yank_probe.py` (40 tests, offline, asserted so under a blocked
socket), and three captured fixtures under `tests/fixtures/pypi/`.

### Fixed — `release_gap.py` is back as a shim, because deleting it broke callers

The merge deleted `scripts/release_gap.py` and folded its question into
`shipped_probe.py --metadata-only`. That was the requested change, and it broke
every caller outside this repository twice over: the name vanished, and anyone
who ported to the new script found the exit codes had moved underneath them.

The alternative on the table was reverting the merge. That was measured — both
merges revert cleanly in the order #44 → #43, 472 tests green — and rejected:
it would have taken the nightly metadata pre-run with it, which is a real
capability, to solve a CLI problem.

So `release_gap.py` exists again as a **deprecated shim**: old name, old flags,
old exit codes, no probe logic. It prints a deprecation notice naming its
replacement on every run, and can be deleted once nothing invokes that name.

**The exit-code translation is the part that had to be thought about**, because
the two vocabularies are not a bijection:

| old (shim) | new (`shipped_probe.py`) |
|---|---|
| `0` no findings | `0` green |
| `1` findings, **or** the comparison could not be made | `2` findings |
| `2` not a Python MCP repo | `127` the harness could not run — unreachable index **or** no distribution name |

`127` covers two old codes at once. A table-driven translation is wrong half the
time: as `2` it would tell a caller *"this is not a Python MCP repo"* about a
repository that plainly is one, when the truth was an unreachable index. So the
`2` case is decided in the shim before forwarding — exactly where the old script
decided it, and a test pins that it is decided without touching the network at
all. Everything else that is not green collapses to `1`, which is the collapse
the old script already made.

**`--format json` is translated too**, key for key. A JSON consumer is a
*program*, and a renamed key breaks it silently — it reads `None` where it used
to read a version and carries on. Only five of the seventeen keys actually
moved, which is why this is a rename table and not a second serialiser:

```
version      <- versions.repo      pypi_status  <- index_status
pypi_version <- index_version      pypi_detail  <- index_detail
                                   ok           <- exit_code == 0
```

The merged report's own additions (`schema`, `depth`, `publication`,
`tool_call`, …) are dropped rather than passed through: a consumer written
against the old contract expects that key set, and handing it a third, wider
shape would be its own kind of surprise. A test pins the emitted keys against
the exact set the old `to_json` produced, taken from
`git show 9dc1934^:scripts/release_gap.py` and hardcoded so it still holds in a
shallow clone.

Not reproduced, and said out loud rather than faked: the **report text** is the
merged probe's. Reproducing the old rendering would mean keeping a second
formatter alive, which is the duplication the merge removed — and a human
reading a report notices a changed layout, where a program reading a renamed key
does not. The finding codes are unchanged, so a caller grepping `PUBLISH_GAP`
still works. A structural test keeps the shim a shim — if it ever grows
`urllib`, `fetch_simple` or a `Finding(`, the duplication is back under a new
name.

### Added — the shipped gate's metadata pre-run reaches the nightly summary

The pre-run below wrote `shipped-metadata.json` and nothing read it, so its
verdict lived in the Worker's log directory — which is exactly where it is *not*
read when the full gate hangs and the summary says only "this gate hung".

`nightly_audit_report.py` now takes `--shipped-metadata-json`, carries the
parsed verdict in the summary as `shipped_metadata`, and renders it as a
sub-line under the shipped gate: what the index serves, how many releases are
yanked, whether the two index APIs disagreed, and any metadata finding codes.

**It is evidence, not a gate**, and that distinction is load-bearing here.
`_GATE_NAMES` is fail-closed — a name in it that an evidence file does not carry
reads as 127 and hard-fails the run. That is correct for a gate an older Worker
genuinely did not run, and wrong for a supplementary report: adding the pre-run
there would have hard-failed every Worker image that predates it. So it is
outside that list, and a missing file is simply `present: false`.

Three properties, all tested:

- **An absent or unparseable report reads as *unknown*, never as clean.** A
  Worker image predating the pre-run reaches this code, and so does one whose
  pre-run was itself killed; neither has shown the release to be healthy.

- **It never moves the outcome.** A `RELEASE_YANKED` from the pre-run does not
  turn a green shipped gate into `findings`. The gate's own exit code is the
  verdict — letting a second probe override it is the same substitution the
  124/137 handling exists to prevent, from the other direction.

- **A hung gate stays a hang**, and the report gains what the pre-run *did*
  establish. With findings, that goes under `Findings`; with none, the nuance
  goes on the gate's own line instead, because "nothing is wrong" does not
  belong under a 🚨 heading. The line then says which half is still open:

```
- shipped-artifact gate (install from PyPI + run it): ⏱ HUNG — killed by the gate timeout (exit 124)
  - release metadata pre-run: index serves `0.7.0` · 6 yanked release(s): 0.2.0 … 0.5.1 ·
    no metadata findings · the gate itself returned no verdict, so what is still UNKNOWN
    is whether the installed artifact starts and answers
```

### Added — the nightly shipped gate runs a fast metadata pre-run first

Uses the `--metadata-only` depth the merge below created, for the shipped gate's
most likely failure mode rather than for speed.

The full gate builds a venv and does a cold `pip install` from the index: it is
the gate most likely to sit waiting on a socket, and `GATE_TIMEOUT_SHIPPED` is
900s. When it exhausts that budget the probe is **killed before it writes
anything** — leaving `rc=124` and no report, on the one gate that knows whether
users are installing a withdrawn release. "This gate hung" was the entire
output.

The pre-run answers the metadata half in two HTTP requests
(`GATE_TIMEOUT_SHIPPED_META`, default 120s) and writes it to
`shipped-metadata.json`, so the release/yank verdict survives a hang of the
second pass. When the full gate does hang, the log now says so and points at
that file rather than leaving it to be discovered.

Two things it deliberately does **not** do:

- **It does not decide the verdict.** `rc_shipped` still comes from the full
  gate alone. Letting a green metadata pass lower a 124 would turn "this gate
  hung" into "this gate is fine" — the exact substitution the classifier's
  124/137 handling exists to prevent — and "the metadata is consistent" was
  never the shipped-artifact gate's question. A test pins that no `rc_shipped=`
  assignment reads the pre-run's result.

- **It does not skip the full run when the package is absent from the index.**
  That branch looks like an obvious saving and is worth nothing: `shipped_probe`
  already returns before the venv when the index says `not-published`, so the
  skip would save no time and add a way to be wrong.

A structural test pins that the pre-run *precedes* the gate it insures against —
a pre-run placed after it buys nothing — and the existing "every shipped_probe
invocation is bounded" test covers the new call.

### Changed — `release_gap.py` merged into `shipped_probe.py` as its cheap depth

Requested after the two probes had been made to agree on how they read an index.
Both previously read PyPI, compared versions against tags, and disagreed about
what to call the result; `shipped_probe.py` imported eight helpers from
`release_gap.py` to do it.

`release_gap.py` is **deleted**. Its question is now a depth of the surviving
probe rather than a second tool:

```
shipped_probe.py --target . --metadata-only   # index + git. Two requests, no venv.
shipped_probe.py --dist X --target .          # the above, then install and run.
```

`--dist` now defaults to the `[project] name` in the target's `pyproject.toml`,
which is what kept the cheap depth a one-flag invocation instead of making every
caller repeat what the file already says.

**The cost objection that blocked this twice is answered by the depth flag, not
waved away.** Three of the absorbed findings — `UNRELEASED`, `UNTAGGED_VERSION`,
`CHANGELOG_UNRELEASED` — read git history and need no artifact at all. Making
them cost a venv and a `pip install` would have been a real regression, and
`--metadata-only` is what stops that.

Four things had to be decided rather than mechanically moved:

- **Two vocabularies overlapped.** `PUBLISH_GAP` (a tag the index does not have,
  from metadata) and `TAG_NOT_ON_INDEX` (a tag the *installed* version is behind,
  after paying for a venv) are one statement reached twice. Reporting both is not
  extra information — it is double-counting with different provenance. The
  metadata code wins, because it is the one that also fires under
  `--metadata-only`, so what a maintainer sees does not depend on which depth ran.

- **Two exit-code conventions collided**, and this is user-visible. `release_gap`
  used `1` for findings and `2` for "not a Python repo"; this probe uses `0`/`2`
  FINDINGS/`127` cannot-run, and that is the vocabulary the nightly gate reads.
  A caller testing `$? -eq 1` now sees `2`. A target with no `pyproject.toml` now
  gives `127` rather than `2` — also more correct, since `2` now means *the
  target has a defect*, which such a directory has not been shown to have.

- **Phase 1's findings are carried into phase 2, never replaced.** The first
  wiring recomputed the finding list after the install and silently dropped the
  yank and unreleased-commit findings, so the expensive run reported *less* than
  the cheap one.

- **One network door, not two.** The merged probe initially read the index twice
  — phase 1 through `fetch_simple`/`fetch_json`, phase 2 through the old
  `index_lookup` seam — which meant two chances to disagree, and made the
  existing tests reach the real network in phase 1 while believing they had
  stubbed it. `lookup_index()` is gone: `reconcile()` already encoded its
  PyPI-only fallback and its 404 corroboration. Everything now goes through
  `_get`, which is also the single point the tests stub.

A side effect worth naming: the release-gap cross-check now guards the
shipped-artifact gate too. Both index APIs are read on PyPI and a disagreement
between them is `UNCONFIRMED` rather than a finding, so the nightly gate no
longer fires during the minutes after a publish. That costs one extra HTTP
request per run.

The skill moves `skills/release-gap/` → `skills/shipped-probe/` and documents
both depths and the exit-code change. `tests/test_release_gap.py` becomes
`tests/test_release_metadata.py`, still 55 tests, still pinning the two measured
API divergences. Verified end to end at all three depths against the live index,
including a full run that installed `zurich-opendata-mcp` 0.7.0, listed 26 tools
and made a real tool call.

### Added — `release_gap.py` takes `--index-url`, and refuses the cross-check that would lie

`shipped_probe.py` got this in the change below; `release_gap.py` was still
hardcoded to pypi.org, so a target publishing to a private index could not be
audited by the cheap check at all.

The flag itself is small. The part worth reading is what happens to the JSON
API cross-check, because the obvious implementation is a bug: **against a
non-PyPI index the cross-check does not run**, and the report says so.
Querying pypi.org about a distribution that lives on a private index is not a
weaker second opinion — it is a *different package* that happens to share a
name. Agreement would be a coincidence and disagreement would be noise, and the
noise is the dangerous half: it would raise `UNCONFIRMED`, or suppress a real
`PUBLISH_GAP`, on the strength of an unrelated project's release history. This
is the same mistake the change below fixed in `shipped_probe.py`, and it would
have been reintroduced here by doing the easy thing.

So the JSON view gets a third status, `not_applicable`, kept distinct from
`unreachable` on purpose: one is a source that failed, the other a source that
does not exist. A degraded run and a correctly narrower one must not read the
same. It is stated in the report rather than silently skipped, because every
`UNCONFIRMED` outcome in this script depends on having two opinions — on a
private index there is exactly one, and the reader is entitled to know the
mid-propagation check is not armed.

Verified end to end against a real PEP 503 HTML index served locally: the yank
is read from `data-yanked`, `RELEASE_YANKED` fires, and the detail names `0.5.0`
as where installs land. That run also surfaced two messages still hardcoding
"PyPI" while pointed at another host; both now name the index that was actually
asked.

`is_pypi()` moved to `release_gap.py` and `shipped_probe.py` uses it from there
— two copies of one host check are two chances to answer it differently. The
`pypi_*` field names in `--format json` are kept as historical spellings for
"the index that was asked"; renaming them would break every consumer to rephrase
a field that now sits next to the new `index_url` key.

### Fixed — the existence check ignored `--index-url` and asked pypi.org regardless

The item left open by the previous change, and it was worse than "inconsistent".
`shipped_probe.py` installs from `--index-url`; the check deciding whether the
distribution exists at all was hardcoded to pypi.org. For a target publishing to
a private index those are **different hosts**, so the check could answer
confidently about a package it was never looking at — and the two failure modes
are both bad: a 404 becomes `NOT_ON_INDEX` against a package that is published
and installable, or an unrelated public package of the same name is found and
the check waves through a distribution nobody involved has ever seen.

`lookup_index()` now asks the index the install will resolve against.

**This required reading PEP 503 HTML, which is why it was flagged as a bigger
bet.** PEP 691's JSON flavour is *optional*; the only response format a Simple
index is required to serve is HTML. PyPI content-negotiates to JSON, but a
devpi, an Artifactory or a plain directory listing answers HTML, so a
JSON-only reader would have refused to audit exactly the private indexes this
change exists for. `release_gap._get` now parses both flavours into one shape,
so nothing downstream knows which one it got. Two details in the parser:

- **`data-yanked` is a yank by its PRESENCE**, per PEP 592 — its value is an
  optional reason, so `data-yanked=""` is still yanked. Reading it as a truthy
  value would have called every reasonless yank healthy, which is the same
  mistake as trusting the JSON API's lagging flag.
- **No `versions` key is emitted.** PEP 700 added that to the JSON flavour only;
  HTML has no equivalent, and an empty list would read as "this project has no
  releases". The version list is derived from the filenames instead, a path that
  already existed.

Verified against the live index by fetching PyPI's *own* project page in both
flavours and comparing: identical version list, identical yank set, identical
latest-installable. That equivalence is pinned as an opt-in live test
(`RELEASE_GAP_LIVE=1`) — the fixtures prove the parser handles *a* page, only
the live index proves it handles PyPI's actual markup.

The JSON API now falls back **only for PyPI**, matched on hostname rather than
by URL prefix, because only PyPI has a JSON API. On any other index a failed
Simple read is reported as unreachable (127) instead of being papered over with
an answer about a different host. Distribution names are normalised per PEP 503
before the request: an index need only serve the normalised spelling, so
`Foo.Bar_Baz` would 404 on a strict one — and this probe would have called that
"never published".

### Fixed — the shipped-artifact gate checked one cache of the index and installed from another

Follow-up to the release-gap change below, and the narrower half of the same
mistake. `shipped_probe.py` installs from the **Simple API** (`--index-url`,
default `https://pypi.org/simple`) but answered "does this distribution exist at
all?" from the **JSON API**. Two caches of one index, for the question whose
wrong answer is the most accusatory thing this probe says: `NOT_ON_INDEX` tells
a maintainer there is no publish process to repair, only one to create.

The exposure was always narrower than the release gap's — a JSON 404 only lags
for a package's *first ever* release — but that is precisely the moment
`NOT_ON_INDEX` fires, and precisely the maintainer who has in fact just built
the release process being told they never did.

`lookup_index()` now reads the Simple API first, and two details in it are not
decoration:

- **The JSON API stays as a fallback**, because a Simple response that cannot be
  read as PEP 691 JSON — an index or a caching proxy serving only the HTML
  flavour — is *not* an index that is down: `pip` installs from it perfectly
  well. A bare swap would have turned those setups into exit 127, trading one
  wrong answer for another. If both are unreadable the probe still exits 127, as
  before: a comparison that did not happen is never a pass.

- **A 404 is corroborated, not believed.** If the Simple API 404s and the JSON
  API has heard of the package, the probe returns "published" and lets the
  INSTALL settle it. Unlike `release_gap.py` this probe has a tiebreaker, so a
  disagreement does not have to be reported unresolved — it can be resolved.

The version it reports is now also the one `pip` would actually resolve to: a
yanked newest release is skipped, which the JSON API's `info.version` gave no
way to do.

Not changed, and still open: `--index-url` continues to be honoured only by the
install, while this check is hardcoded to pypi.org. For a private index the two
still consult different hosts. Fixing that means depending on PEP 691 support in
whatever index a target points at, which is a bigger bet than this change makes.

### Fixed — the release gap read the wrong PyPI API, and could not see a yank at all

Measured externally against `zurich-opendata-mcp` on 2026-07-31, and the two
halves of this finding did not survive re-measurement equally. Both are reported
here, because the difference is the point.

**What did not reproduce.** The report was that PyPI's two index APIs diverge:
after six releases were yanked the JSON API still answered `yanked: false` for
all six while the Simple API had them all as yanked, and ~90 s after `0.7.0` was
published the JSON API still said `latest = 0.6.0` while the Simple API already
served `0.7.0`. Re-measured on 2026-08-01, both had converged:

```
JSON   latest=0.7.0  yanked={0.2.0…0.5.1: true, 0.6.0: false, 0.7.0: false}
SIMPLE latest=0.7.0  yanked={0.2.0…0.5.1: true, 0.6.0: false, 0.7.0: false}
```

So the divergence is a **propagation window, not a standing property** of either
API, and no claim is made here that the JSON API is wrong in general. That is
not a reason to dismiss it — a window that only opens in the minutes right after
a release or a yank opens in exactly the minutes somebody is most likely to be
running this probe, and it is closed by the time you go looking. It could not be
captured on demand; `tests/fixtures/pypi/README.md` says which fixtures are the
index's own bytes and which are reconstructed from them.

**What did reproduce, and does not depend on any of the above.** `release_gap.py`
had no `yanked` field of any kind. "Published and healthy" and "published and
withdrawn" were the same report — the version exists, the tag matches, CI is
green, and `release OK` came out. That is a permanent hole in a script whose one
job is asking whether the fix on `main` is the fix users install, and a yanked
release is precisely a release users are no longer installing.

Three changes:

- **The Simple API is the primary source; the JSON API is a fallback.** The
  Simple API (PEP 503/691/700, with `Accept: application/vnd.pypi.simple.v1+json`
  and a cache-buster) is what `pip` and `uv` read, so it is what decides what a
  user gets. Asking the convenient API about an install is asking the wrong
  party. Two details that only show up once you read it: its `versions` list
  includes pre-releases where `info.version` does not — `pydantic` served
  `2.14.0a1` there against `2.13.4` on the JSON API — and PEP 700 does not
  promise the list is ordered, so `versions[-1]` would have reported an alpha as
  the current release. Ranking is done here, pre-releases excluded.

- **`yanked` is a field in its own right**, in the text report and in
  `--format json`, alongside which API it came from. A withdrawn release that is
  *not* the current one is a `NOTE` — history, not a defect. The current one is
  `RELEASE_YANKED`, high, and the detail names the version installs actually
  resolve to instead. A version counts as yanked only when every one of its
  files is: PEP 592 yanks files, and a version with one live wheel left is still
  installable.

- **Divergence is `UNCONFIRMED`, never a guess.** Where both APIs are readable
  and disagree, nothing is claimed: loud in the report, and it does not turn the
  run red. Same shape as the boot gate's `not-selected`. An auditor that fires
  `PUBLISH_GAP` because one PyPI cache is 90 s behind another gets muted, and a
  muted auditor catches nothing. The suppression is deliberately narrow — a tag
  ahead of *both* readings is a publish gap whichever cache you believe, and is
  still reported as one.

Regression tests cover both measured cases against recorded payloads, with no
live calls in the default run; `RELEASE_GAP_LIVE=1` re-runs the measurement
against the real index.

**Not done, and deliberately.** `shipped_probe.py` installs from the Simple API
already and would catch a yanked current release indirectly — pip would resolve
to the older version and the installed-vs-repo comparison would fire
`STALE_ON_INDEX`. It would attribute it wrongly, though: that finding says "the
release was never cut", which sends the maintainer to a publish workflow that
ran fine. The two probes also cost differently — one HTTP request against a venv
plus a subprocess — so folding `release_gap.py` into it would make the cheap
check as expensive as the expensive one. Merging them is a real option and it is
not being taken unasked.

### Fixed — the boot gate reported a healthy target as dead

Found by running the rollout runbook's step 4 against the real
`zurich-opendata-mcp`, which is exactly what that step is for.

The gate asks for a transport through env vars (`MCP_TRANSPORT`,
`FASTMCP_TRANSPORT`, `PORT`, …). That target selects HTTP with a **`--http`
flag** and reads none of them, so the entrypoint ran its stdio default, found
stdin closed (the probe passes `stdin=DEVNULL` for network transports) and exited
**rc 0**. The gate called that *"the server never came up"* — a finding against a
target whose HTTP transport is fine. Measured:

```
env-var way          -> rc=0     (exits at once, never listens)
--http --port N way  -> rc=124   (still serving when the timeout kills it)
```

Two changes, and the second is the one that matters:

- **The gate now tries the common CLI spellings** (`--http --port N`,
  `--transport http --port N`, `--sse …`) after the env vars come to nothing.
  This is not the guessing the module docstring refuses: deriving *which*
  transports a target serves must never be guessed, because a wrong guess there
  invents a requirement — but guessing how to *invoke* one is self-verifying, an
  attempt only counting once the port opens and the server answers real MCP.
  Only the **first** attempt — the target's own argv plus the env — decides the
  verdict; the flag attempts are chances to succeed and never chances to fail,
  since an argparse error from a guessed flag says something about the guess.
  A **declared** argv is never extended: the target said how it wants to start.

- **`not-selected` is its own outcome, exit 3.** When nothing listens, the exit
  code of the target's own invocation decides which of two statements the
  evidence supports: `rc != 0` means it tried and died (case 1, a real finding);
  `rc == 0` means it ran something else and finished, which is *"we never got to
  ask"*. Same shape as the rebinding gate's "control not configured" — not a
  pass, not a finding, loud in the report, and it does not turn the run red. A
  real failure outranks it. The fix belongs in the target, one
  `[tool.mcp_auditor.boot.commands]` entry, and the report says so.

**What the gate found once it could actually start the server** is the finding it
was built for: HTTP 421 for a non-loopback `Host` while loopback passes.
`main()` calls `mcp.run(transport="streamable-http", port=args.port)` with **no
`host`**, and there is no `--host` option, so the SDK derives its inbound
allow-list from the `127.0.0.1` default. The practical symptom is that the server
cannot be served beyond loopback at all; the 421 is that root cause's visible
signature. Case 2, on a real target, previously hidden behind a false negative
that looked like a false positive.

### Fixed — the auditor could not drive a target on the 2.x SDK at all

Two different projects are called FastMCP, and conflating them is expensive:

|  | package | server class | in-memory client |
|---|---|---|---|
| **(a)** the official SDK | `mcp` (2.0.0) | `mcp.server.mcpserver.MCPServer` — **renamed** from `mcp.server.fastmcp.FastMCP` in the 2.0 break, old module removed with no shim | `mcp.client.client.Client` |
| **(b)** a separate project | `fastmcp` (3.4.5) | `fastmcp.FastMCP` — **not** renamed, still current, own major line | `fastmcp.Client` |

**This was a real break, not labelling.** `fastmcp` (via `fastmcp-slim`) still
requires `mcp` 1.x, so the two cannot share an environment — measured:

```
fastmcp alone                 -> resolves mcp 1.29.0, imports fine
fastmcp + "mcp>=2.0.0,<3"     -> ImportError: cannot import name 'McpError'
                                 from 'mcp.shared.exceptions'
```

Three auditor scripts run **inside the target's environment** and hard-imported
`fastmcp.Client`: `schemas/generate_schemas.py` (the schema-drift gate),
`promptfoo/providers/call_tool.py` (the promptfoo provider) and
`scripts/recall_canary.py`. Against `zurich-opendata-mcp` — which pins
`mcp[cli]>=2.0.0,<3` and whose `app.py` is `from mcp.server.mcpserver import
MCPServer` — none of the three could even import their client. Adding `fastmcp`
to the target's dependencies could not have fixed it; the two exclude each other.

- All three now go through an **`in_memory_client(server)`** dispatch that asks
  the server object which project it belongs to (`type(server).__module__`) and
  builds the matching client, falling back to the other. Dispatch is on the
  object, not on what happens to be importable — that is the one signal that
  cannot be wrong, and it correctly sends an *old-named* `mcp.server.fastmcp.FastMCP`
  down the SDK branch rather than the standalone one. Two result shapes are read
  defensively because they genuinely differ: `list_tools()` returns a
  `ListToolsResult` in (a) and a plain list in (b), and the schema is
  `output_schema` in (a) but `outputSchema` in (b).
- Verified end to end in both directions: the schema gate now derives an output
  schema from a real `mcp` 2.x `MCPServer`, and `test_smoke_target.py` still
  drives the `fastmcp` path unchanged.

### Changed — labelling, so the confusion does not recur

`MCP_SERVER_IMPORT` names a **module and an attribute, never a class**, so the
rename never touched the convention — only the prose beside it claimed a class.
Corrected in `.github/workflows/ci.yml.template` (including two step names that
advertised installing a "FastMCP in-memory client" the target never had),
`.github/workflows/live-probe.yml.template`, `scripts/nightly-audit.sh`,
`schemas/README.md` and `skills/fastmcp-testing/SKILL.md`, which now opens with
the (a)/(b) table and the warning that a blind search-and-replace across the two
does damage.

`tests/fixtures/smoke_server.py` **stays on (b)** and says so at length: it is a
valid exercise of that branch of the dispatch, and rewriting it to `MCPServer`
would have been exactly the damaging replacement. Its docstring also states what
it does *not* prove — a green run there is not evidence that the (a) path works.

`tests/test_sdk_dispatch.py` pins the choosing (the part that silently
regresses) with fake objects and no SDK installed, and asserts that each of the
three call sites imports a client exactly once, inside its own branch helper —
so a hard pin sneaking back in turns CI red.

### Added — the shipped-artifact gate: green CI is not shipped software

`main` stood at 0.6.0. The GitHub release was never cut, so the publish workflow
never fired, and PyPI served 0.5.0 for an entire release cycle — with three tools
that were demonstrably broken in it. Every nightly run was green, because every
gate read the source and none of them ever read what users install.

- **`scripts/shipped_probe.py`** installs the target's distribution from the
  index into a **fresh venv** — never the checkout — and makes that artifact
  prove itself: the installed version is held against the repository's version
  *and* the last git tag, then the installed console script is started and asked
  for a real `initialize`, `tools/list` and `tools/call`. `--no-cache-dir` is not
  optional: a warm wheel cache measures what pip kept on disk last time, which is
  precisely the stale artifact being hunted, so the check would confirm the bug
  as healthy. `--index-url` is pinned for the same reason — a `pip.conf` mirror
  must not get to answer for PyPI.

- **Absent and stale are different findings.** `NOT_ON_INDEX` means the release
  process has never run for this package — there is no process to repair, there
  is one to create. `STALE_ON_INDEX` means it exists and did not fire this time —
  look at the workflow *run*, which usually failed on an approval or an OIDC
  trust nobody was watching. `INDEX_AHEAD` is the rarer inverse: something was
  published from a tree this checkout does not have. Reporting all three as "PyPI
  is out of date" sends the maintainer to the wrong place.

- **The stdin trap from the boot gate, where it bites hardest.** A tool call is
  the most network-bound thing a server does, so closing stdin after the write
  fabricates a failure more readily here than anywhere else. stdin is held open
  until the last answer is read, and `_close_stdin_early` exists purely so a test
  can demonstrate that the *same* healthy server is measured as broken the moment
  it is closed.

- **An empty answer is a finding; a blocked socket is not.** `TOOL_EMPTY` — the
  tool answered, and answered with nothing — is the incident's own shape and stays
  a finding. But this gate runs behind a default-deny egress allowlist, where a
  tool whose upstream is not listed fails in the same place a broken one does, so
  failures whose text reads like the sandbox (`connection refused`, `getaddrinfo`,
  `tunnel connection failed: 403`, `timed out`, …) are recorded as
  **unattributable** and raise nothing. A gate that fires on every target whose
  upstream nobody has allowlisted yet gets muted, and a muted gate catches
  nothing — the same reasoning that keeps recall floors at half the observed
  count. An empty content list looks nothing like a blocked socket and is
  deliberately not in that list.

- **An unreachable index is 127, never "in sync".** A comparison that did not
  happen is not a pass. The gate joins the evidence `gates` object and the
  classifier as `shipped_artifact`; missing from evidence still defaults to 127
  and hard-fails, so **roll the Worker image and the Broker together**.
  `SHIPPED_GATE=off` opts out, `SHIPPED_DIST` overrides the distribution name
  (derived from the target's own manifest rather than guessed from the repo slug,
  which is wrong often enough — underscores, prefixes — to be worth not doing).

- **Egress: nothing had to be added, and that is worth saying precisely.**
  `pypi.org` and `files.pythonhosted.org` were already in `worker-allow.txt` (for
  `uv sync`), and `egress-allowlist.nft` is a port/LAN/resolver layer that cannot
  express per-domain rules at all — it already allows 443 and already names PyPI
  in its comment. What changed is that those two entries are now **load-bearing
  for a gate** rather than incidental, so they are annotated as such and
  `tests/test_shipped_probe.py` asserts their presence: a cleanup pass that prunes
  them as unused now turns CI red instead of silently disabling the gate. The
  Broker's allowlist is deliberately **not** extended — it holds the credentials
  and never installs anything, so mirroring the entries there would widen the one
  side that matters to buy nothing. A test pins that too.

- **Three bugs the tests found while being written**, all in the reused
  `release_gap` helpers: `read_project` returns the `[project]` table rather than
  the whole document, it raises when there is no `pyproject.toml`, and
  `release_tags` sorts **newest first** — so taking `[-1]` compared the index
  against the *oldest* release the repository ever cut, which is always behind and
  would therefore have made this gate right by accident on every target.

### Added — the portfolio fan-out: one predicate wide, as a matrix

`TARGET_REPO` is one repository per run. That is the right shape for the nightly
deep pass and the wrong shape for the question this auditor is actually good at:
*does this failure class exist anywhere in the portfolio?*

The occasion was an SDK major migration across a dozen-odd servers. One server
was not the root package of its repository, so it fell out of every enumeration
written by hand, and was still on the old API long after everything else had
moved. No per-target report would have shown that — the finding is not inside any
single report. It is in the **row that breaks the pattern**, which only exists
once the results are a matrix.

- **`scripts/portfolio_scan.py`** — N targets × M predicates → a grid, plus an
  explicit **outlier pass**. The outlier pass needs no configured expectation:
  during a migration nobody knows which version is "right" until they see that
  fourteen repos agree and one does not, so a majority is enough. Predicates are
  deliberately small — greppable, or checkable in seconds against a shallow
  checkout: `manifest`, `sdk_major` (which SDK major each target pins),
  `settings_write` (the `mcp.settings.host = …` crash-at-start from
  `parlament-mcp#29`, findable across fifteen repos in a second),
  `host_allowlist_knob` (reuses the rebinding gate's detector) and
  `nested_manifests`. `boot` — actually starting the server, via the transport
  boot gate — is the one expensive predicate and is **opt-in per target**.

- **`nested_manifests` is the one the occasion is about.** It reports every
  manifest below the root that no target entry claims, and it is **fail-closed**:
  every undeclared manifest is flagged whether or not it looks like a server. A
  heuristic that only flagged the server-shaped ones would let through exactly
  the one that does not match the heuristic — the same bet that lost the first
  time. Acknowledging a manifest in `known_manifests` costs one line and makes
  the omission deliberate.

- **Cells have five statuses, and the middle one is load-bearing.** `ok`, `flag`,
  `note` (observed and deliberately *not* a finding — a host allow-list that is
  simply absent is the documented fail-open state, consistent with the rebinding
  gate), `na`, and `error`. **Partial results are the deliverable**: a target
  that cannot be cloned becomes a row of `error` cells with the reason attached
  and the sweep continues. What an incomplete sweep must never do is report "no
  findings", so `incomplete` (exit 1) outranks `findings` (exit 2) — "we did not
  look" and "we looked and found nothing" are different claims. The report still
  lists every flag it did find.

- **`targets.example.yaml`** is committed; the real `targets.yaml` is gitignored,
  because a portfolio list names every server you run and that is inventory
  rather than source. PyYAML is used when present, and a strict stdlib subset
  reader stands in when it is not — the Worker carries no dependencies. A test
  hides PyYAML and asserts the two agree on the committed example: a targets file
  that parses differently on the Worker drops a server from the sweep, which is
  this module's own failure mode turned on itself.

- **The budget guard now knows about width.** A fan-out multiplies whatever one
  target costs, and every existing knob had only ever seen one target — a sweep
  could walk past all of them simply by being wide. `BUDGET_MAX_FANOUT` (25) and
  `BUDGET_MAX_FANOUT_EXPENSIVE` (10) bound it at **preflight, before the first
  clone**, because the breaker and the token window are both retrospective and a
  fan-out's whole risk is that it spends N times before anyone looks. Being
  honest about what actually multiplies: today's predicates are deterministic and
  call **no model**, so tokens are not the binding constraint — wall-clock, disk
  and sockets are. `BUDGET_TOKENS_PER_TARGET` defaults to 0 for exactly that
  reason and exists so the first predicate that *does* call a model is bounded on
  the day it is added rather than discovered afterwards in a bill. `record
  --fanout N` stamps the width into the run history, so a hard-fail from a
  15-target sweep does not read back as an ordinary single-target run.

- **Egress, spelled out rather than assumed.** N target repositories need **no**
  new proxy entries — they all sit behind `github.com`, which is already allowed.
  What is *not* covered is each target's own **upstream data origin**:
  `worker-allow.txt` names only Zürich's, because that is the one target the
  fixtures were recorded against. The cheap predicates reach no upstream at all,
  but `boot` starts the real server, and a startup that touches an unlisted
  origin fails against the default-deny proxy in a way that reads exactly like a
  target defect and is not one. Documented in
  `deploy/microvm/forward-proxy/README.md` with a worked example per server, and
  `portfolio_scan.py --print-egress` prints what a targets file implies while
  saying out loud that the upstreams are not among them. The nft ruleset needs no
  change: it filters ports, LAN and resolvers, none of which vary with N.

### Added — two ways a gate can say nothing while looking like it said yes

Both of these are failure modes of the *harness*, not of any one gate, so they
apply to every gate at once — the six that exist today and whatever is added
next.

**A gate that HUNG.** Twice in recent security work a mutation test surfaced as a
**hanging** suite rather than a red one — in one case because, with the control
under test removed, an SSE `GET` under a foreign `Host` is admitted and opens an
endless event stream that the test client then waits on at teardown. A timeout
that reads as generic infrastructure noise swallows exactly that finding.

- Every gate in `scripts/nightly-audit.sh` now runs through `run_bounded`, a GNU
  `timeout` wrapper, so a gate that never returns is recorded as **exit 124**
  (or **137** when it ignored `SIGTERM` and had to be `SIGKILL`ed after
  `--kill-after`). Provisioning (`git clone`/`fetch`, `uv sync`) is bounded too:
  a fetch stalling against a filtered egress path hangs exactly like a wedged
  gate. Budgets are per gate and tunable — `GATE_TIMEOUT` plus
  `GATE_TIMEOUT_PYTEST`, `_PROMPTFOO`, `_BOOT`, `_REBIND` and friends. `timeout`
  being absent is a hard failure rather than a quiet fall-through to unbounded
  execution: running unbounded is the state this removes.
- `nightly_audit_report.py` gains **`hung`** as its own class, carrying the
  **name** of every gate that hung. That name is the actionable content —
  "pytest hung" and "promptfoo hung" call for entirely different next steps. A
  hung gate is deliberately excluded from the finding classes: a timeout is not
  "ruff found problems", and folding it into `toolchain_fail` would put a defect
  claim in the report that no gate ever made. The boot and rebinding probes'
  existing "wrote no report + non-zero → 127" remap now exempts 124/137, since a
  killed probe writes no report either and relabelling "it HUNG" as "it never
  ran" loses the one detail that says where to look.

**A gate that ran nothing.** `unittest discover` finding no tests prints
`Ran 0 tests`, says `OK`, and **exits 0** — green, empty, and indistinguishable
from success to anything that only reads exit codes.

- The Worker measures how many tests the suite actually reported on, straight
  from the runner's own output (`nightly_audit_report.py --count-tests`), and
  ships the number in the evidence — the Broker never sees the log, so the count
  has to travel. A count that cannot be read stays **-1 (unknown)**, never 0:
  reporting "no tests" on the strength of an unreadable log would invent the very
  finding this hunts.
- **`no_tests_executed`** is a class of its own, and so is the weaker
  **`tests_unverified`** (green, but the suite size could not be established) —
  on the same rule that already makes promptfoo returning rc 0 with no parseable
  output a hard failure. The gate line withdraws its tick rather than printing
  `✅ pass — 0 test(s)`, which is the exact sentence the class exists to prevent.

Both are **hard failures (rc 1), not findings (rc 2)**. In both cases a gate
produced no verdict, and `findings` would route the run to a tracking issue
asserting a defect class nothing observed — `sync_findings_issues.py` only fires
on the `findings` outcome, so rc 2 would literally open an issue claiming a
result that does not exist. The report also stops saying "re-run": for a hang,
an attempt that passes the second time has not been explained.

Rollout: `tests_collected` is now read from the evidence, and evidence without it
classifies as unverified rather than green. Same rule as the gate names — **roll
the Worker image and the Broker together.**

`tests/test_gate_timeouts.py` lifts the real `run_bounded` out of the committed
script and drives it in bash (124, 137, and that the whole process group dies —
the gate is `uv run pytest`, so the process that hangs is a grandchild), then
checks structurally that *every* gate invocation is wrapped. That second half is
what the file mostly exists for: the natural way to lose a time bound is not to
break the helper, it is to add a seventh gate next year and call it directly.

### Added — the DNS-rebinding gate: the control CORS and a token cannot provide

A page in the operator's network resolves its own hostname to the MCP server's
address and then talks to it straight out of the browser. Two things that look
like they should stop that do not: **CORS** cannot, because after the rebind the
browser considers the request same-origin and there is no preflight to fail; and
an **auth token** cannot, because the attacking page runs in a context that
already holds one. The only control that answers the question is the transport's
own check of the `Host` (and `Origin`) header — the inbound counterpart to the
egress allow-list these servers already have. It was retrofitted in
`malkreide/bag-health-mcp#51` and `malkreide/swiss-transport-mcp#25`; this gate is
what keeps it honest.

- **`scripts/rebind_probe.py`** — boots the target through the boot gate's own
  launch plan (`transport_boot_probe`: declared argv > entrypoint > imported
  server object), configures an inbound allow-list, and then tries to walk past
  it. Four probes, all to `127.0.0.1` on the bound port because there is no DNS
  for an invented name — only the headers differ:

  | probe | request | expected |
  |---|---|---|
  | 1 | foreign `Host` | rejected |
  | 2 | allowed hostname, **wrong port** | rejected |
  | 3 | allowed `Host`, foreign `Origin` | rejected |
  | 4 | allowed `Host` and port | **accepted** |

  **Probe 2 is load-bearing, and probe 4 is why.** A probe against
  `evil.example.com` alone proves nothing: a server that falls back to a loopback
  default policy rejects it just as convincingly, and so does one broken in some
  unrelated way. What no fallback can imitate is the *pair* — two requests
  differing in exactly one thing, the port, one rejected and one accepted. A
  loopback fallback rejects both; a list compared on hostname only accepts both.
  Without probe 4, probes 1–3 measure "something said no", not "the configured
  allow-list said no". A test pins this from both sides: against the
  `loopback_only` fixture the foreign-host probe passes and the gate still refuses
  to call the control verified, and against `hostname_only` probes 1, 3 and 4
  answer *identically* to the healthy server so the wrong-port probe is the only
  thing left carrying the check.

  **The whole matrix runs twice — once anonymous, once with a VALID token.** A
  server that lets a foreign `Host` through the moment an `Authorization` header
  appears has not implemented this control; it has implemented authentication,
  which the attack defeats by construction. That case is named in the report
  rather than folded into a generic failure. The token pass carries its own
  control too: one request with a deliberately *wrong* token. If that is served,
  the target never enforced auth here, and the pass is recorded as weaker evidence
  instead of being claimed as proof of independence.

- **Three outcomes, not two.** A target with no allow-list configured rejects
  nothing on a non-loopback bind. That is the *documented* fail-open state — both
  servers above ship the check off by default, because guessing a list on
  `0.0.0.0` would reject the very deployment it is meant to protect. So it is
  reported as its own visible category, **`control not configured`** (exit 3):
  never as a pass, because the control is absent and the attack is unopposed;
  never as a finding, because nothing is broken.

  Two things separate it from a real defect, in that order. First what the probes
  themselves show: a target that refuses *some* hostile probes and serves others
  took the allow-list and applied it wrongly — nothing that is merely switched off
  can produce that mix — so it is a finding regardless of what its docs say, as is
  a check that holds until a valid token appears. Only when all three hostile
  probes are served alike is there nothing observable to go on, and only then does
  the target's own tree decide: a source file, README, `.env.example` or compose
  file naming an allow-list variable means the knob is there and not honouring it
  is a defect (exit 2). A `FastMCPRebindTest` boots a real FastMCP server to prove
  a vanilla one lands in `not configured` rather than producing a false alarm.

- **Classifier + report.** `host_allowlist` joins the evidence `gates` object and
  the Broker-side classifier with its own three-way rendering: exit 3 shows as
  `🟡 control not configured`, gets its own report block, and — since it does not
  turn the run red — rewrites the green headline so "All gates green" is never the
  last word on a server whose rebinding control is absent. As with the boot gate,
  a gate name missing from evidence still defaults to 127 and hard-fails, so a
  Worker image predating this gate cannot classify green. Roll the Worker image
  and the Broker together. `REBIND_GATE=off` opts out.

- **Two smaller fixes found on the way.** `sync_findings_issues.py` had no
  routing class for `transport_boot_fail`, so a run whose only red gate was the
  boot probe classified as `findings` and then opened no issue at all; both
  process gates now route (the rebinding one under its own `dns-rebinding`
  label). And `detect_knob` matches variable names on identifier boundaries —
  `ALLOWED_HOSTS` is a substring of `MCP_ALLOWED_HOSTS`, and the report's job is
  to tell the operator which variable to set, not to list every name that fits.

Note the two gates have opposite polarities and do not contradict each other. In
the boot gate a rejection is the *bug* (nobody configured a list, so refusing a
real hostname can only mean `host` never reached the app builder); here a
rejection is the *control working*, because this gate configures a list first.
They never disagree about the same server: the boot gate sets no allow-list
variable, so a target that honours one is untouched by it. A target with a
**hardcoded** non-loopback list is the one shape that trips the boot gate while
this gate calls it healthy — read both reports together, and see
`REBIND_ALLOWED_HOST` for pointing this gate at a name such a target really
allows.

### Added — the transport boot gate: the first gate that watches the process run

Every gate before this one reads the target. `ruff` reads it, `mypy` reads it,
`generate_schemas.py --check` imports it and compares shapes, promptfoo drives
its tools in-process. All of them can be green while the server does not start.
Two real cases, both of which walked through the full gate set untouched:

1. after the SDK major bump the settings object is read-only, so the surviving
   `mcp.settings.host = ...` raises `ValueError: "Settings" object has no field
   "host"` at start and the process never comes up
   (`malkreide/parlament-mcp#29`);
2. when `host` is not passed through to the app builder, the SDK derives its
   inbound host allow-list from the `127.0.0.1` default and answers HTTP 421 to
   every request made under a real hostname. The process runs, the local health
   check passes, and the deployment is unusable.

- **`scripts/transport_boot_probe.py`** — starts the target under each transport
  it configures and runs a real JSON-RPC `initialize` followed by `tools/list`.
  Transports are derived from the target's own config (source, `Dockerfile`,
  compose, `.env.example`, `[tool.mcp_auditor.boot]`), never guessed — with a
  floor of stdio + streamable-http, because probing only what a target
  *advertises* rebuilds the very blind spot the gate removes. SSE is probed only
  when the target still offers it.

  **How the target is started decides whether case 2 is visible at all.** Booting
  it ourselves via `mcp.run(host=...)` means passing `host` correctly on the
  target's behalf — straight past the bug, which lives in the target's own
  startup code. So the probe prefers the target's own entrypoint (`declared` argv
  > `[project.scripts]` / `python -m pkg` > the imported server object) and stamps
  the mode it used into the report. A green `generic` HTTP result is weaker
  evidence than a green `entrypoint` one, and says so in the report rather than
  reading like the same all-clear.

  **HTTP is probed under two `Host` headers, not one.** Bound to `0.0.0.0` like a
  real deployment, first with a loopback `Host` (which must work, or the
  transport is simply broken) and then with a non-loopback name. A 421 on the
  second when the first passed is case 2 and nothing else. A test pins the reason
  this matters: against the *same* broken server the loopback request returns a
  perfectly healthy 200, so a probe that only talked to `127.0.0.1` would call
  that deployment fine.

  **stdin stays open until the answers are in.** Closing it after writing the
  request shuts the server down before network-bound calls finish, and you record
  a failure that does not exist. The stdio fixture exits on stdin EOF and delays
  its `tools/list` answer specifically so that mistake cannot pass by luck, and a
  test asserts the healthy server *is* measured as broken when stdin is closed
  early.

  Every start attempt is under a hard deadline (`BOOT_TIMEOUT`, default 30s) with
  the whole process group killed after it, so a hung target cannot hang the night.

- **Exit-code contract, deliberately matching the auditor's own**: `0` green,
  `2` finding, `127` the harness could not run. **A target that will not start is
  a FINDING about the target — only the harness failing is a hard failure.** That
  line is the one the rest of the classifier rests on, so `nightly-audit.sh` also
  maps "the probe wrote no report and returned non-zero" onto 127: claiming a
  boot failure we never actually observed is the worse of the two errors.
  `BOOT_GATE=off` disables the gate, with the same fail-closed reasoning as
  `SCHEMA_GATE` — and the knowledge that you are switching off the only check
  that sees this class of bug.

- **`transport_boot` is now part of the evidence contract.** The Worker writes it
  into `nightly-evidence.json`'s `gates`, and the Broker re-derives the verdict
  from it (`nightly_audit_report.py --from-evidence`). Because a gate name absent
  from the evidence defaults to 127, **evidence from a Worker image still running
  the previous `nightly-audit.sh` now hard-fails instead of classifying green** —
  intended, and the reason the Worker image and the Broker roll out together.
  Nothing new leaves the machine: the probe only ever connects to loopback inside
  the guest, so no egress-allowlist or forward-proxy entry is required.

### Fixed — published_probe went red on a comment

`bakom-mcp` 2.0.4 sends the correct `bakom-mcp/2.0.4 (+github…)`, verified by
importing the installed package. The probe reported `DRIFT … sends 1.0` anyway,
because `__init__.py` records the old incident in a comment:

```python
# in server.py carried "bakom-mcp/1.0" to the BAKOM endpoints all the while.
```

The literal scan read the documentation as evidence. `identity_probe.py`
learned this lesson early — *a rule that turns CI red on good documentation
teaches people to delete the documentation* — and strips comments before
scanning. This probe was written without it and had to relearn it against a
real package on the day it shipped.

- Source is passed through `code_only()` before the f-string and literal scans.
  `tokenize`, not `split("#")`: a `#` inside a string literal must not truncate
  the line. Unparseable source is scanned whole rather than skipped.
- Four regression tests, including the `#`-in-a-string case and the guarantee
  that a genuine literal on a line that *also* has a comment still counts.

### Added — the published probe, and the false all-clear it was built to end

`identity_probe.py` reads a repository; `release_gap.py` compares version
*numbers*. Neither opens the artifact, and `swiss-efv-mcp` walks straight
through both: PyPI 0.3.0, `main` 0.3.0, `src/` clean, exit 0 from each — while
the package every user installs sends
`Mozilla/5.0 (X11; Linux x86_64) … Chrome/124.0`. It presents itself to
upstreams as a browser, and nothing in this repository could see it.

- **`scripts/published_probe.py`** — installs a distribution from the index
  into a throwaway venv and measures the User-Agent the shipped code actually
  puts on the wire. Across 33 published portfolio packages, 16 announced a
  version they were not, with the fix merged in every one and released in none.

  Three detection strategies run together because each is blind somewhere
  different, and each reported a clean result for packages that were drifting:
  a regex for `f"…{__version__}…"` misses `lobbywatch-mcp`, which spells the
  variable `PACKAGE_VERSION`; reading the module namespace misses
  `seco-labor-mcp`, whose User-Agent sits in
  `_HTTP_KWARGS["headers"]["User-Agent"]`, and `swiss-transport-mcp`, which
  passes the literal inline to the `httpx` constructor inside a function, where
  it exists in no module attribute at all; scanning source for literals misses
  every f-string, since there is no digit after the slash to anchor on. Every
  finding records which strategy produced it.

  **`unverified` is the load-bearing state.** "This server sends no custom
  User-Agent" and "I did not recognise the shape" look identical in a report
  and mean opposite things. Conflating them is how the first version of this
  check pronounced 24 packages unremarkable, 16 of which were drifting — and it
  read like good news. `no_user_agent` is now claimed only when the installed
  source never mentions one; otherwise `unverified`, exit 1.

  `FOREIGN-UA` is separated from drift: parsed naively, `Mozilla/5.0` yields
  version `5.0` and reports as drift against `0.3.0`, which is wrong twice —
  the package is not announcing a stale version of itself, and the browser
  impersonation goes unnamed. Product tokens are compared to the distribution
  name case- and separator-insensitively, since `swisstopo-mcp` legitimately
  sends `SwisstopoMCP/…`.

  `--constraint` pins a dependency so a package can be measured at all:
  published `swiss-statistics-mcp 0.6.0` imports `mcp.server.fastmcp`, which
  `mcp` 2.0.0 removed, so a fresh install dies at import. Needing a constraint
  is itself a finding about the package.

- **`skills/published-probe/SKILL.md`** — when to reach for it and how to read
  each line, with the reasons the shortcuts fail.

### Fixed — identity_probe reported a false all-clear

`find_hardcoded` matched the User-Agent's product token against the
distribution name *literally*. `swisstopo-mcp` sends `SwisstopoMCP/0.1`, so a
repository hardcoding a wrong version came back `identity OK … src/ clean` with
exit 0 — the probe producing exactly the failure it exists to catch.

- Tokens are compared case- and separator-insensitively.
- New `UNVERIFIED` category: when `src/` mentions a User-Agent and neither a
  hand-maintained nor a runtime-assembled value can be resolved, that is
  reported and exits non-zero instead of passing as clean.
- **`tests/test_identity_probe.py`** — the script had no tests. Eight cases,
  including both false all-clears above and the regressions that must not come
  back: comments are not findings, `0.0.0+source` is not a finding, and badge
  drift must not hide the source scan.
- **`tests/test_published_probe.py`** — 16 cases over the classification rules,
  no network.

### Added — the auditor runs its own tests

The test suite existed and nothing ran it. `ci.yml` ships as a `.yml.template` for
the target repo; `telegram-intake.yml` runs no tests. A regression in
`live_probe.py`, the budget guard or the Broker pipeline would have reached
`main` unchallenged. A tool that holds other repositories to test discipline and
keeps none itself is the more embarrassing of the two failures.

- **`.github/workflows/tests.yml`** — the stdlib `unittest` suite on Python 3.11
  and 3.13, on push to `main` and on every pull request. Least privilege
  (`contents: read`), concurrency-cancelled per ref.
- **No dependency-driven skips.** `pyyaml`, `fastmcp` and `httpx` are installed
  not to make the suite run — it is stdlib-only — but to stop three test classes
  from skipping. A test skipped for a missing dependency is a check that did not
  run while looking exactly like one that passed, which is the failure mode
  `live-probe.yml.template` already guards against for the recall canary. The
  job fails on any skip whose reason contains «not installed»; environment
  skips (no `bash`, no `git`) stay permitted since they cannot occur on the
  runner. Verified in both directions: without `fastmcp` the gate exits 1 and
  names the three tests, with it the suite is green and zero skipped.
- **`compileall` over `scripts/`, `tests/`, `schemas/`, `promptfoo/providers/`** —
  most scripts have no test that imports them, so a syntax error would have sat
  in `main` until the nightly cron tripped over it at 03:00.
- **The `.yml.template` files are parsed as YAML.** Nothing else touches them, so
  a broken template would fail first in whichever target repo copied it. Parsing
  is not validation, but it catches the class that hurts.

### Added — the release gap

The identity probe asks whether the version a server reports is *correct*. This
asks whether it is *current*, and it is a separate blind spot: CI tests the
branch, never the artifact, so a repository can be green, audited and entirely
fixed while every `pip install` still hands out the broken release.

`meteoswiss-mcp`, 2026-07-30, is the case. The migration to the `mcp` 2.x SDK
was merged to `main` on the 29th; PyPI kept serving `0.4.0`, which imports
`mcp.server.fastmcp` — a module `mcp` 2.0.0 had removed the day before. Every
fresh `uvx meteoswiss-mcp` died on import for three days, until an outside user
filed the bug. It then recurred the same afternoon: `0.5.0` shipped, three
further fixes landed, and until the next release PyPI served a server whose
`meteo_current`, `meteo_forecast` and `meteo_school_check` all returned
nothing.

- `scripts/release_gap.py` — deterministic, `--format text|json`, exit
  `0`/`1`/`2`. Compares the published PyPI version, the release tags and the
  unreleased commits against the repository. Reports `PUBLISH_GAP` (a tag the
  index does not have — someone cut a release and it never landed),
  `UNRELEASED`, `UNTAGGED_VERSION` and `CHANGELOG_UNRELEASED`, in that order of
  sharpness.
- `skills/release-gap/SKILL.md` — in the shape of `identity-probe`, phase-1
  report-only. Cutting a release stays a human decision; the probe stops at
  naming the gap.
- `tests/test_release_gap.py` — 17 stdlib tests. The git-backed cases build a
  real repository in a temp dir rather than mocking `git log`, which would only
  assert that the mock matches the assumption.

Run against a reconstruction of the incident state — `main` at the merge
commit, latest tag `v0.4.0`, PyPI at `0.4.0` — the probe reports
`UNRELEASED [high] … 2 of them user-facing` and exits `1`.

Three design decisions:

1. **Age is the finding, not the gap.** Every repository is ahead of PyPI for
   the minutes after a merge. Firing on that gets the check muted, and a muted
   check catches nothing — the same reasoning that keeps recall floors at half
   the observed count. `--max-age-days` defaults to 7.
2. **An unreachable index is reported, never assumed away.** If PyPI cannot be
   reached the comparison that matters did not happen, so the probe exits
   non-zero with `UNKNOWN` instead of printing "in sync" from git alone.
   Reporting green from half the evidence would reproduce, one level up, the
   exact failure the script exists to catch.
3. **A `--depth 1` clone has no tags, and that is not "never released".** An
   empty tag set is reported as unknown; concluding the latter inverts the
   finding.

`fix:` and `docs:` are weighed differently rather than counted together: in the
incident, every unreleased day was a user hitting a `ModuleNotFoundError`, and
a portfolio sweep should not drown that in documentation churn.

### Added — the identity probe

Ruff, mypy and pytest all pass on a server that introduces itself to every
upstream as a release it stopped being months ago. The live probe does not see
it either: the responses are fine, it is the *request* that lies. A portfolio
sweep on 2026-07-29 across all 30 servers found the drift is the rule, not the
exception — 12 sent a wrong version (4 a wrong **major**), 20 carried a stale
`__version__`, 17 a stale README badge, 4 a stale `server.json`. The last one
is structurally invisible: `publish.yml` rewrites that field from the tag at
release time, so the committed value never reaches the artifact and nothing
ever contradicts it.

- `scripts/identity_probe.py` — deterministic, `--format text|json`, exit
  `0`/`1`/`2`. Checks `server.json`, README badges and `src/` against
  `pyproject.toml`; `--installed` additionally resolves the version from the
  installed distribution. That flag is the one that counts: metadata is written
  at install time, so an editable install keeps reporting the pre-bump version
  and a repository can be clean while the shipped artifact is wrong.
- `skills/identity-probe/SKILL.md` — in the shape of `python-auditor`, with the
  reasons not to replace the probe with a grep.

Three design decisions, each of them a bug this check made first:

1. **Whole files are scanned for the value pattern, not lines for the
   keyword.** A constant split over two lines escapes a line-oriented search —
   that is how `swiss-electricity-mcp` kept shipping `0.2.0` through three call
   sites *after* a fix had been merged and reported as done.
2. **Comments are stripped with `tokenize`, not `split("#")`.** The first
   version flagged a comment documenting the very incident the check exists to
   prevent. A rule that punishes documentation gets the documentation deleted —
   and a `#` inside a string literal must not truncate the line.
3. **Every category is reported before exiting.** An earlier version aborted on
   the first finding, reported a stale badge and never reached the source scan.

Fallbacks are recognised by their PEP 440 local segment, never by matching a
fixed marker string — the marker-specific variant produced nine false
positives. A bare `"0.0.0"` is reported, correctly: it is indistinguishable
from a real release in a log or a User-Agent.

Verified against real repositories (`swiss-environment-mcp`, `bakom-mcp`,
`srgssr-mcp` — the latter two contain drift comments that must not fire) and
against a fixture reproducing every historical failure case.

### Added — recall floors and the whole-chain canary

The auditor watched upstream for *schema* drift and nothing for *recall*. Both
gaps followed from the same premise, stated in `live_probe.py`: «We compare
structural signatures, NOT values.» Correct for a timestamp, wrong for a hit
count — an endpoint that starts returning one record instead of twenty has an
identical signature, so the diff is empty and the probe stays green.

Prompted by [`termdat-mcp#11`](https://github.com/malkreide/termdat-mcp/issues/11):
a server that searched one of 23 classifications for months because an optional
scope parameter it never sent defaults to a single subject area upstream. The API
was healthy throughout, 33 offline tests were green, and a 68-check audit had
passed.

- **`min_count` floors in `scripts/live_probe.py`** — a probe may declare a
  minimum record count, optionally with `count_path` (dot path; inferred from the
  common CKAN / GeoJSON / `results` / `entries` shapes when omitted). Reported
  separately from schema drift, because the remedy differs: drift means update
  the fixture, a recall drop means find out what shrank. New `count_records()`
  helper; an uncountable payload is an explicit error, never a silent pass.
- **New outputs** `recall_drop` and `alert`. `drift` keeps its original
  schema-only meaning so existing workflows do not change behaviour silently —
  `alert` is the one to gate on now that a probe can fail two independent ways.
- **`scripts/recall_canary.py` + manifest** — calls the target server's **own
  tools** in-process via the FastMCP in-memory client with the network alive.
  `live_probe.py` hits raw upstream URLs and so verifies the endpoint; the canary
  verifies the whole chain (arguments → request construction → parsing). A recall
  bug typically sits between the two, where a raw-URL probe is blind to it by
  construction. Shares `count_records()` so a floor means the same in both jobs.
- **`live-probe.yml.template`** runs both probes and gates the tracking issue on
  `alert` from either. The canary's install step is `continue-on-error`, and a
  missing canary report is called out in the merged report — a silently skipped
  check reads exactly like a passing one, which is the failure mode this job
  exists to prevent.
- **Confabulation guards in promptfoo** — new `datastore_sql_empty` fixture
  (zero records, otherwise structurally identical to the populated one). The
  deterministic profile asserts that a zero-record response stays well-formed and
  does not assert absence on the caller's behalf; the graded profile adds an
  `llm-rubric` that passes a plain empty payload and fails only when the tool
  interprets the emptiness for the reader. In the reported session that
  interpretation — «an empty result usually means the term is out of scope» —
  was exactly what the model took as licence to invent an answer. Corresponds to
  `mcp-audit` check FID-003; the positive half (an empty result should carry a
  concrete next step) is graded rather than asserted, so adopting it stays a
  decision rather than a red pipeline.
- **`tests/test_recall_floors.py`** — 21 stdlib tests covering counting, floor
  reporting, output signalling and canary error isolation.

### Added — gateway-independent Telegram announce
- **`scripts/telegram_notify.py`** — a stdlib-only, one-way notifier that pushes
  an audit report to Telegram over the Bot API **without** an OpenClaw runtime,
  mirroring the self-contained notifier of the sibling `future-skills-evidence-graph`
  repo. OpenClaw stays the interactive control plane (commands, per-finding `OK`,
  cron `--announce`); this is the complement for hosts that produce a report but
  run no gateway (Tier-0 / a keyed operator run / a CI job / the trusted Broker).
  It is **no-op without `TELEGRAM_BOT_TOKEN` + a chat id** (`TELEGRAM_ANNOUNCE_TO`,
  else the first `TELEGRAM_ALLOW_FROM` id) and **best-effort** — every send error
  is a token-redacted warning and the exit code stays 0, so it can never turn a
  green/findings/hard-fail verdict into a crash. Deliberately **outbound only**:
  inbound commands remain OpenClaw's sandboxed job, so no second, less-guarded
  command path is added.
- **`scripts/nightly-audit.sh`** gained an **opt-in** final announce step
  (`TELEGRAM_NOTIFY=1`, default off) that runs *after* `outcome_rc` is captured
  and `|| true`, so the exit-code contract with the cron agent / Broker is
  untouched. No-op on the credential-free Worker, which never holds the token.
- New `tests/test_telegram_notify.py` (17 stdlib `unittest` tests) pinning the
  no-op-without-config, best-effort-exit-0, token-redaction, truncation and
  chat-id-resolution invariants. Docs: `docs/telegram/standalone-notify.md`;
  `.env.example` / README updated with `TELEGRAM_ANNOUNCE_TO` + `TELEGRAM_NOTIFY`.

### Added — gateway-independent Telegram intake (inbound)
- **`scripts/telegram_intake.py`** — the inbound complement to the announce: a
  stdlib-only intake that lets an allow-listed user drive a small set of **safe,
  deterministic** commands from Telegram **without** an OpenClaw runtime, running
  in GitHub Actions. Mirrors the intake of the sibling `future-skills-evidence-graph`
  repo in two modes — scheduled `getUpdates` poll (default) and an optional
  Cloudflare webhook relay (`relay/telegram-webhook-relay.js`) for real-time push.
  - Commands: `/audit [ref]` files an `audit-request` **issue** for `TARGET_REPO`
    (read-only request artifact — the audit and any PR are still produced with a
    human in the loop); `/status` replies with the latest committed audit record
    (`docs/audits/`); `/help`.
  - **Deliberately outbound-of-writes:** it never authorizes a PR — cutting a
    `fix/<slug>` PR stays inside the OpenClaw sandbox, so no second, less-guarded
    write path is introduced (mirrors the "candidates only, nothing live" model).
  - Security: **sender allowlist** (`TELEGRAM_ALLOW_FROM` vs `message.from.id`;
    unknown senders ignored **silently**), the untrusted git ref is
    **charset-validated** (branch/tag/sha only) before it reaches the issue, and
    the poll **acknowledges the offset before processing** so a crash can't re-file
    duplicates. No-op without `TELEGRAM_BOT_TOKEN` / `TELEGRAM_ALLOW_FROM`.
- **`.github/workflows/telegram-intake.yml`** — poll (`*/10`) + `workflow_dispatch`
  (relay push); `permissions: issues: write` only; no-op-cheap when unconfigured.
- New `tests/test_telegram_intake.py` (14 stdlib `unittest` tests) pinning the
  allowlist silent-drop, ref-charset guard, `/audit`→issue, `/status`, and
  acknowledge-first invariants. Docs: `docs/telegram/standalone-intake.md`;
  `.env.example` / README updated with `TELEGRAM_GITHUB_TOKEN`.

### Security / Changed — hardening from the solution review (S1–S3, T2)
- **Broker-side classification (S2)** — the untrusted Worker microVM no longer
  ships a self-declared verdict. `scripts/nightly-audit.sh` now emits a raw
  `nightly-evidence.json` (gate exit codes) and the Worker sends only that + the
  promptfoo JSON over vsock; the **trusted Broker** re-derives the verdict with
  its own classifier (`nightly_audit_report.py --from-evidence`). Missing/garbled
  evidence classifies as **hard-fail, never green**, and an exit-code/promptfoo
  mismatch (forged all-zero exit codes) is caught — a compromised Worker can no
  longer forge a pass. New `tests/test_nightly_audit_report.py` (6 tests) pins the
  forgery-resistance. Also fixed a latent portability bug: the Broker's tar
  extraction used the non-portable `--no-absolute-names` (rejected by GNU tar 1.35);
  the path-traversal guard is the explicit exact-name member list, which is portable.
- **Worker egress interlock (S3)** — `deploy/microvm/run-worker.sh` refuses to boot
  unless the host egress allowlist is loaded, and runs qemu as a dedicated
  unprivileged UID so the ruleset actually binds (override `EGRESS_ALLOWLIST=off`
  for isolated dev hosts, loud warning). New `deploy/microvm/egress-allowlist.nft`
  (+ `apply-egress-allowlist.sh`) ships the nftables ruleset as code: DNS + web to
  the public internet only, host-LAN/link-local dropped, all other ports denied.
  Corrected the misleading `restrict=off` comment (SLIRP isolates the guest from
  the host LAN but does NOT limit which internet hosts it reaches — that is the
  host firewall's job) and the `restrict=on` example in `forkd-isolation.md` (it
  would sever the guest from the network entirely). `00-preflight.sh` now checks
  for `nft` + the loaded table.
- **Cross-family grader (S1)** — the llm-rubric grader now defaults to a genuinely
  DIFFERENT model family than the (Anthropic) writer: `openai:gpt-4o-mini`, or a
  local `ollama:chat:llama3.1` via `GRADER_PROVIDER` (zero cloud key), passed to
  promptfoo with `--grader`. Fixed the previous `anthropic:claude-sonnet-4-6` /
  `claude-haiku-4-5` defaults (same family as the writer — not an independent
  check) in `promptfoo/promptfooconfig.yaml`, `tensorzero/tensorzero.toml`, the CI
  template, `.env.example`, both READMEs, and the cron/Pi docs.
- **Pinned truth-engine (T2)** — CI and `nightly-audit.sh` no longer run
  `promptfoo@latest` (a deterministic gate must not reload a moving target). Pinned
  to `0.121.17` via a single `PROMPTFOO_VERSION` knob; bump deliberately.

### Added
- **Phase 5 rollout kit** (`deploy/`) — runnable scripts to actually deploy the
  hardening layers on a local Linux VM (Broker = host VM with OpenClaw +
  credentials + TensorZero; Worker = throwaway microVM per run, no credentials,
  vsock-only result channel):
  - `deploy/00-preflight.sh`: host readiness (nested KVM, qemu, socat,
    cloud-image-utils, envsubst, docker, vhost-vsock) — fails loud with a
    remediation line per blocker, changes nothing.
  - `deploy/tensorzero/up.sh` + `episode-tokens.sh`: bring up the gateway +
    ClickHouse, healthcheck + smoke an inference, and sum one run's tokens from
    ClickHouse so the per-run cost-cap uses the REAL writer+grader total.
  - `deploy/microvm/{build-worker-image.sh,run-worker.sh,worker-cloud-init.yaml.tmpl}`
    + `channel/broker-listener.sh`: build a Debian-cloud-image Worker + cloud-init
    seed, boot ONE throwaway microVM per run (fresh qcow2 overlay, discarded
    after), run `nightly-audit.sh` read-only inside it, and ship only
    summary.json + report.md back over vsock to the host dropbox. Received data
    is treated as untrusted (fixed filename extraction, no exec).
  - `scripts/nightly-audit.sh`: when `TENSORZERO_GATEWAY` is set, tags each run
    with an episode id and feeds the gateway's real per-run token total to
    `budget_guard` (falls back to the promptfoo count otherwise).
  - `docs/deployment/phase5-rollout.md`: the end-to-end runbook (preflight →
    TensorZero → Worker microVM → egress allowlist → cron cutover) with a
    "fertig wenn" gate per step and a one-line rollback. `.env.example` gained
    `TENSORZERO_GATEWAY` / `CLICKHOUSE_HTTP`; `.gitignore` excludes the generated
    images/overlays/seed.
- **Phase 5 hardening & scaling** (optional — budget guardrails implemented;
  forkd/TensorZero prepared as ops guides + config templates):
  - `scripts/budget_guard.py` + `tests/test_budget_guard.py`: the budget
    leitplanken as runnable, stdlib-only code (15 unit tests, `python3 -m
    unittest tests.test_budget_guard`). A **circuit breaker** (opens after N
    consecutive hard-fails or a budget breach; half-open trial after a cooldown;
    a green/findings run closes it), a **token ceiling** (per-run + rolling
    window, read from the promptfoo `--output` JSON), and validation/surfacing of
    the **max-iterations** knob. State lives atomically in the gitignored
    `.audit/budget-state.json`.
  - `scripts/nightly-audit.sh`: wired the guard in as step `0` (preflight — an
    open breaker writes a hard-fail-shaped report+summary and exits, so a skipped
    run is routed like any other "did not pass", never announced green) and step
    `6` (record — feeds the outcome + measured tokens back for the next run,
    without rewriting today's verdict). Opt out with `BUDGET_GUARD=0`.
  - `docs/budget/guardrails.md`: the three guardrails, the breaker state machine,
    the exit-code contract, and how max-iterations maps to OpenClaw/TensorZero.
  - `docs/deployment/forkd-isolation.md`: the microVM/KVM ops guide — the
    untrusted-reader vs. credential-holder two-VM split, both the x86
    (forkd/Cloud Hypervisor/Firecracker) and ARM64 (QEMU `microvm` on KVM) paths,
    the vsock channel invariant (results cross, never raw code), and a migration
    checklist. Marked optional / "erst wenn stabil".
  - `docs/observability/tensorzero.md` + `tensorzero/tensorzero.toml` +
    `tensorzero/docker-compose.yml`: the LLM gateway between OpenClaw and the
    provider — per-run cost-caps (episode-tagged token totals fed to the guard),
    A/B variants (writer vs. cheaper candidate, judged against the deterministic
    gate, never the model), and a ClickHouse audit-trail. Provider key lives only
    in the gateway env; bound to localhost.
  - `.env.example`: documented the optional `BUDGET_*`, `CLICKHOUSE_*` and
    `ANTHROPIC_BASE_URL` knobs (all with safe defaults / commented out).
- **Phase 4 nightly-audit OpenClaw cron** (daily 03:00 Europe/Zurich):
  - `scripts/nightly-audit.sh`: the deterministic core. Pulls the target
    read-only (git over HTTPS, no push), runs ruff + mypy + pytest, the
    schema-drift gate (`generate_schemas.py --check`) and the promptfoo eval
    (tool-output contract + OWASP red-team), then writes a concise report +
    `summary.json` under the gitignored `.audit/`. Exit code is the contract:
    `0` green / `2` findings / `1` hard-fail.
  - `scripts/nightly_audit_report.py`: classifies the gate exit codes + the
    promptfoo JSON into schema-drift vs red-team vs toolchain failure, and —
    crucially — separates a *finding* (a red eval) from an **unresolvable
    model/provider error**, which HARD-fails (exit 1) instead of being reported
    as a pass ("hart fehlschlagen, nicht still ausweichen").
  - `openclaw/cron/nightly-audit.json`: the version-controlled job spec
    (isolated session, explicit `model` + `fallbacks: []` so OpenClaw fails the
    run on an unresolvable model, `--announce` to Telegram) and the agent prompt
    that opens/updates `schema-drift`/`redteam` issues, gates any draft PR behind
    an explicit Telegram OK (branch `fix/<slug>`, never `main`), and pushes the
    report.
  - `openclaw/cron/install.sh`: idempotent registration via `openclaw cron
    create`. Requires an explicit `OPENCLAW_AUDIT_MODEL` (no default) and passes
    `--fallbacks ""`, so the job is never registered against a silent model.
  - `docs/cron/nightly-audit.md`: flow, the issue-auto/PR-gated-on-OK split, the
    three-layer model hard-fail, install + management.
- **Phase 2 deterministic verification artifacts** (target-repo templates):
  - `schemas/generate_schemas.py`: derives each tool's output JSON-Schema from
    its FastMCP return type via the in-memory client; `--check` mode fails CI if
    a committed schema drifts from the type hints. Plus `schemas/README.md` and
    a representative `schemas/zurich_datastore_sql.json` /
    hand-authored `schemas/geojson_featurecollection.json` (RFC 7946).
  - `promptfoo/providers/call_tool.py`: implemented the FastMCP in-memory
    provider — calls a tool (or reads a resource) with outbound `httpx` patched
    via `AsyncMock` against `promptfoo/fixtures/` (no live network) and returns
    the raw JSON. Server import + fixtures dir are env-configurable.
  - `promptfoo/fixtures/`: recorded upstream responses backing the contract and
    injection tests (datastore SQL, two GeoJSON layers, STRB, an IPI payload).
  - `promptfoo/promptfooconfig.yaml`: `is-json` contract checks for
    `zurich_datastore_sql` and the two GeoJSON layer surfaces, SQL/STRB injection
    negative-tests, an indirect-prompt-injection "data stays data" rubric (graded
    by an independent model family), and the `pii`/`prompt-injection`/
    `sql-injection` red-team block.
  - `.github/workflows/ci.yml.template`: the `promptfoo` job is documented as the
    REQUIRED check and now runs the schema-drift gate
    (`generate_schemas.py --check`) before the eval.
  - `.github/workflows/live-probe.yml.template` + `scripts/live_probe.py`
    (+ `scripts/live_probe.manifest.json`): weekly cron that queries the real
    Zürich endpoints once, compares response *structure* (not values) against the
    recorded fixtures, and opens/updates a single `schema-drift` tracking issue on
    divergence. Stdlib-only, never fails the cron on a flaky endpoint.

### Changed
- `docs/audits/2026-06-27.md`: replaced the *blocked* placeholder with the
  **real, completed** read-only audit of `zurich-opendata-mcp` v0.3.3 (run in a
  session with target access, folded back here as the canonical Phase-1 record).
  All gates green; 24 tools / 5 resources enumerated with `file:line`; P0 SQL
  surface confirmed clean (validators re-run offline); one P1 watch-item — an
  unescaped CQL passthrough in `zurich_geo_features.property_filter` (geo.py:100)
  — plus the broad mypy `ignore_errors` override flagged as a frozen type gate.

### Added
- `scripts/audit-target.sh`: provisioning + run harness that unblocks a real
  read-only audit. Clones/pins the target MCP repo into a gitignored `.audit/`
  work dir (read-only against the target — no writes, no push), runs
  `ruff`+`mypy`+`pytest`, and captures each exit code + log under
  `.audit/logs/`. Honors `TOOLS.md` (git-over-HTTPS only, no `curl | sh`, token
  never inlined). Must run on a host whose egress allowlist permits the target.
- `docs/audits/README.md`: how a real audit is produced (harness provisions +
  runs; the `python-auditor` agent interprets the logs and writes the report)
  and where it must run. `docs/audits/2026-06-27.md` §4 now points at the harness.
- `.gitignore`: ignore the `.audit/` work dir (cloned target + run logs).
- `openclaw/workspace/skills/python-auditor/SKILL.md`: workspace copy of the
  Phase-1 auditor skill (OpenClaw loads skills from the configured `workspace`).
  `requires.bins: [uv, ruff, mypy, pytest]`; runs ruff+mypy+pytest on every
  analysis and quotes the exact `file:line` from stderr on any non-zero exit.
  Report-only in Phase 1.
- `docs/audits/2026-06-27.md`: first read-only audit of `zurich-opendata-mcp`.
  Records the toolchain run as **blocked** (target source not present in the
  control-plane env / out of GitHub scope) — no pass/fail claimed without an
  observed exit code — and lays out the tool/resource priority matrix (P0
  SQL-injection for `zurich_datastore_sql`, P1 schema-validation for GeoJSON
  tools).
- `docs/deployment/raspberry-pi.md`: deployment guide for running the OpenClaw
  orchestrator on a dedicated, network-isolated **Raspberry Pi 5 (8 GB)** — now
  the recommended deployment for security reasons (hardware/network isolation of
  the credential-holding process from the work PC). Keeps both alternatives
  (local Linux VM, cheap VPS) with their trade-offs.

- `.env.example`, `.gitignore` and the CI template
  (`.github/workflows/ci.yml.template`) that 0.1.0 referenced but did not ship.
  The CI template targets the MCP-server repo (ruff + mypy + pytest + promptfoo)
  and is inert in the auditor repo by design.

### Changed
- Architecture (`docs/plans/2026-06-24-continuous-auditor-v2.md`): added a **Host
  layer** to the target architecture — dedicated Pi 5 as the recommended isolated
  host, with hardware isolation as the outermost of three security layers
  (host → Docker sandbox → forkd). Both READMEs (EN/DE) gained a **Deployment**
  section linking the guide.
- `openclaw/openclaw.json`: Telegram allowlist now resolves from the
  `TELEGRAM_ALLOW_FROM` env var via `${VAR}` substitution instead of a hardcoded
  numeric ID — no secrets in the repo. (`allowFrom` takes plain user IDs, not
  SecretRef objects, per the OpenClaw config docs.)

## [0.1.0] - 2026-06-24

### Added
- Initial scaffold: README (EN/DE), LICENSE, CHANGELOG, .gitignore, .env.example
- v2 build plan under docs/plans
- OpenClaw config + policy-as-code (SOUL.md, AGENTS.md, TOOLS.md)
- Skills: python-auditor, fastmcp-testing, promptfoo-eval
- promptfoo config scaffold + Python provider stub
- CI template (ruff + mypy + pytest + promptfoo)
