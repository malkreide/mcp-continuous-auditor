#!/usr/bin/env python3
"""Tests for scripts/reference_drift_probe.py — template vs. the servers.

The probe reads a skill checkout and several server checkouts, so these tests
build exactly that: a `reference/` directory with a manifest beside it, and
three throwaway repositories that copied it.

The CORRECT-ADOPTION cases matter as much as the drift ones, and there are more
of them here for that reason. A copied fragment is *supposed* to arrive renamed
— different constants, a different function name, `import random as rnd` instead
of `import random` — and a probe that cannot tell a renamed adoption from a
regression produces a red run that everybody learns to ignore. That is the exact
failure mode a full-text diff has, and avoiding it is the whole design.

Stdlib-only, no network, no git.
"""

from __future__ import annotations

import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import reference_drift_probe as rdp  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]

# The template as it is SUPPOSED to be: reads Retry-After, jitters, caps after
# jittering, keeps a wall-clock budget, and fails with a typed error.
GOOD_TEMPLATE = '''\
"""Retry with backoff — copy this into the server, do not reinvent it."""

import random
import time

MAX_DELAY = 30.0
BUDGET = 120.0


def request_with_retry(session, url, attempts=5):
    started = time.monotonic()
    last_error = None
    for attempt in range(attempts):
        try:
            return session.get(url)
        except TimeoutError as exc:
            last_error = exc
        if time.monotonic() - started > BUDGET:
            break
        hinted = session.headers.get("retry-after")
        base = float(hinted) if hinted else 2**attempt
        time.sleep(min(MAX_DELAY, random.uniform(0.0, base)))
    raise UpstreamUnavailable(last_error)
'''

# A correct adoption. Every constant renamed, the function renamed, the header
# spelled with different capitalisation, `random` imported under an alias, the
# attempt count different. Nothing here is drift.
GOOD_SITE = '''\
"""HTTP access for this server."""

import random as rnd
import time

CEILING = 45.0
TIME_BUDGET = 90.0


def _fetch_with_backoff(client, target, tries=4):
    begin = time.monotonic()
    failure = None
    for round_index in range(tries):
        try:
            return client.get(target)
        except TimeoutError as exc:
            failure = exc
        if time.monotonic() - begin > TIME_BUDGET:
            break
        advice = client.headers.get("Retry-After")
        window = float(advice) if advice else 2**round_index
        time.sleep(min(CEILING, rnd.uniform(0.0, window)))
    raise UpstreamUnavailable(failure)
'''

MANIFEST = """\
schema = 1

[[template]]
file = "reference/retry_backoff.py"
symbol = "request_with_retry"

[[template.property]]
id = "reads_retry_after"
says = "honours the server's own Retry-After hint"
kind = "literal"
any_of = ["retry-after"]
expect = "present"

[[template.property]]
id = "jitters"
says = "spreads the retry"
kind = "calls"
any_of = ["random.uniform"]
expect = "present"

[[template.property]]
id = "caps_after_jitter"
says = "applies the ceiling after jittering"
kind = "wraps"
outer = "min"
inner = ["random.uniform"]
expect = "present"

[[template.property]]
id = "wall_clock_budget"
says = "bounds the total time spent"
kind = "calls"
any_of = ["time.monotonic"]
expect = "present"

[[template.adoption]]
repo = "acme/alpha-mcp"
file = "src/http.py"
symbol = "_fetch_with_backoff"
since = "2026-05-14"

[[template.adoption]]
repo = "acme/beta-mcp"
file = "src/http.py"
symbol = "_fetch_with_backoff"
since = "2026-05-21"

[[template.adoption]]
repo = "acme/gamma-mcp"
file = "src/http.py"
symbol = "_fetch_with_backoff"
since = "2026-06-02"
"""


class Bed:
    """A skill checkout, a repos root, and however many server checkouts."""

    def __init__(self, tmp: Path):
        self.tmp = tmp
        self.skill = tmp / "skill"
        self.root = tmp / "src"
        (self.skill / rdp.REFERENCE_DIR).mkdir(parents=True)
        self.root.mkdir()

    def template(self, source: str, name: str = "retry_backoff.py") -> None:
        (self.skill / rdp.REFERENCE_DIR / name).write_text(source, encoding="utf-8")

    def manifest(self, text: str) -> None:
        (self.skill / rdp.REFERENCE_DIR / rdp.MANIFEST_NAME).write_text(
            text, encoding="utf-8"
        )

    def server(self, name: str, source: str, at: str = "src/http.py") -> None:
        path = self.root / name / at
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(source, encoding="utf-8")

    def servers(self, *sources: str) -> None:
        names = ("alpha-mcp", "beta-mcp", "gamma-mcp")
        for name, source in zip(names, sources, strict=True):
            self.server(name, source)

    def run(self, **kwargs: Any) -> rdp.Report:
        kwargs.setdefault("roots", [self.root])
        return rdp.run(self.skill, **kwargs)


class BedCase(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.bed = Bed(Path(self._tmp.name))

    def codes(self, report: rdp.Report) -> list[str]:
        return [f.code for f in report.findings]

    def details(self, report: rdp.Report) -> str:
        return " | ".join(f.detail for f in report.findings)


# --------------------------------------------------------------------------
# Nothing to measure, and the manifest
# --------------------------------------------------------------------------


class NotMeasuredTest(BedCase):
    def test_no_reference_directory_is_not_measured(self) -> None:
        """A repository that ships no template has nothing to be stale about."""
        with tempfile.TemporaryDirectory() as tmp:
            report = rdp.run(Path(tmp))
        self.assertEqual(report.exit_code(), rdp.EXIT_NOT_MEASURED)
        self.assertEqual(report.findings, [])
        self.assertIn("nothing was measured", report.notes[0])

    def test_reference_without_python_is_not_measured(self) -> None:
        (self.bed.skill / rdp.REFERENCE_DIR / "NOTES.md").write_text("x", "utf-8")
        report = self.bed.run()
        self.assertEqual(report.exit_code(), rdp.EXIT_NOT_MEASURED)
        self.assertEqual(report.findings, [])


class ManifestTest(BedCase):
    def test_missing_manifest_is_the_first_finding_and_the_probe_stops(self) -> None:
        """A template with no declared adopters has an unknown blast radius."""
        self.bed.template(GOOD_TEMPLATE)
        self.bed.servers(GOOD_SITE, GOOD_SITE, GOOD_SITE)
        report = self.bed.run()
        self.assertEqual(self.codes(report), ["MANIFEST_MISSING"])
        self.assertEqual(report.exit_code(), rdp.EXIT_FINDINGS)
        # It stops there: no comparison was attempted against the servers that
        # are sitting right beside it.
        self.assertEqual(report.templates, [])
        self.assertIn("retry_backoff.py", self.details(report))

    def test_dunder_init_alone_is_not_a_template(self) -> None:
        self.bed.template("", name="__init__.py")
        report = self.bed.run()
        self.assertEqual(report.findings, [])
        self.assertEqual(report.exit_code(), rdp.EXIT_NOT_MEASURED)

    def test_unmapped_template_is_a_finding(self) -> None:
        self.bed.template(GOOD_TEMPLATE)
        self.bed.template(GOOD_TEMPLATE, name="pagination.py")
        self.bed.manifest(MANIFEST)
        self.bed.servers(GOOD_SITE, GOOD_SITE, GOOD_SITE)
        report = self.bed.run()
        self.assertIn("TEMPLATE_UNMAPPED", self.codes(report))
        self.assertIn("pagination.py", self.details(report))

    def test_unmapped_ok_silences_it_and_the_exemption_is_visible(self) -> None:
        self.bed.template(GOOD_TEMPLATE)
        self.bed.template(GOOD_TEMPLATE, name="pagination.py")
        self.bed.manifest(
            MANIFEST.replace(
                "schema = 1", 'schema = 1\nunmapped_ok = ["reference/pagination.py"]'
            )
        )
        self.bed.servers(GOOD_SITE, GOOD_SITE, GOOD_SITE)
        report = self.bed.run()
        self.assertNotIn("TEMPLATE_UNMAPPED", self.codes(report))

    def test_schema_version_is_required(self) -> None:
        self.bed.template(GOOD_TEMPLATE)
        self.bed.manifest(MANIFEST.replace("schema = 1", "schema = 2"))
        report = self.bed.run()
        self.assertEqual(self.codes(report), ["MANIFEST_INVALID"])

    def test_adoption_without_since_is_invalid(self) -> None:
        self.bed.template(GOOD_TEMPLATE)
        self.bed.manifest(MANIFEST.replace('since = "2026-05-14"\n', ""))
        report = self.bed.run()
        self.assertEqual(self.codes(report), ["MANIFEST_INVALID"])
        self.assertIn("since", self.details(report))

    def test_since_must_be_a_date(self) -> None:
        self.bed.template(GOOD_TEMPLATE)
        self.bed.manifest(MANIFEST.replace('"2026-05-14"', '"last spring"'))
        report = self.bed.run()
        self.assertEqual(self.codes(report), ["MANIFEST_INVALID"])

    def test_template_without_adopters_is_invalid(self) -> None:
        self.bed.template(GOOD_TEMPLATE)
        head = MANIFEST.split("[[template.adoption]]")[0]
        self.bed.manifest(head)
        report = self.bed.run()
        self.assertEqual(self.codes(report), ["MANIFEST_INVALID"])
        self.assertIn("blast radius", self.details(report))

    def test_unknown_property_kind_is_invalid(self) -> None:
        self.bed.template(GOOD_TEMPLATE)
        self.bed.manifest(MANIFEST.replace('kind = "literal"', 'kind = "vibes"'))
        report = self.bed.run()
        self.assertEqual(self.codes(report), ["MANIFEST_INVALID"])
        self.assertIn("vibes", self.details(report))

    def test_the_committed_example_parses(self) -> None:
        """`adoption.example.toml` is the format's reference; it must load."""
        templates, unmapped, ignore = rdp.load_manifest(ROOT / "adoption.example.toml")
        self.assertEqual(len(templates), 1)
        self.assertEqual(
            {p.id for p in templates[0].properties},
            {
                "reads_retry_after",
                "jitters",
                "caps_after_jitter",
                "wall_clock_budget",
                "no_bare_runtime_error",
            },
        )
        self.assertEqual(len(templates[0].sites), 3)
        self.assertEqual((unmapped, ignore), ([], []))


# --------------------------------------------------------------------------
# The renamed-but-correct adoption. The noise the design exists to avoid.
# --------------------------------------------------------------------------


class CorrectAdoptionTest(BedCase):
    def setUp(self) -> None:
        super().setUp()
        self.bed.template(GOOD_TEMPLATE)
        self.bed.manifest(MANIFEST)

    def test_renamed_adoption_is_clean(self) -> None:
        """Renamed constants, renamed function, aliased import, different
        capitalisation of the header, a different attempt count — all correct."""
        self.bed.servers(GOOD_SITE, GOOD_SITE, GOOD_SITE)
        report = self.bed.run()
        self.assertEqual(report.findings, [], self.details(report))
        self.assertEqual(report.exit_code(), rdp.EXIT_GREEN)
        self.assertEqual(report.sites_read, 3)

    def test_reworded_message_is_not_drift(self) -> None:
        """Error text is prose. It is meant to be rewritten per server."""
        reworded = GOOD_SITE.replace(
            "raise UpstreamUnavailable(failure)",
            'raise UpstreamUnavailable(f"parliament API gave up: {failure}")',
        )
        self.bed.servers(reworded, reworded, reworded)
        self.assertEqual(self.bed.run().findings, [])

    def test_from_import_style_is_not_drift(self) -> None:
        """`from random import uniform` is the same call, written differently."""
        other = GOOD_SITE.replace(
            "import random as rnd", "from random import uniform"
        ).replace("rnd.uniform", "uniform")
        self.bed.servers(other, other, other)
        report = self.bed.run()
        self.assertEqual(report.findings, [], self.details(report))

    def test_one_site_with_an_extra_call_is_not_a_finding(self) -> None:
        """Ordinary variation between repositories. Unanimity is required."""
        chatty = GOOD_SITE.replace(
            "        failure = exc", "        failure = exc\n        log.warning(exc)"
        )
        self.bed.servers(chatty, GOOD_SITE, GOOD_SITE)
        report = self.bed.run()
        self.assertEqual(report.findings, [], self.details(report))


# --------------------------------------------------------------------------
# REFERENCE_UNADOPTED — the server is behind the template
# --------------------------------------------------------------------------


class UnadoptedTest(BedCase):
    def setUp(self) -> None:
        super().setUp()
        self.bed.template(GOOD_TEMPLATE)
        self.bed.manifest(MANIFEST)

    def test_a_site_missing_a_declared_property(self) -> None:
        stale = GOOD_SITE.replace('client.headers.get("Retry-After")', "None")
        self.bed.servers(stale, GOOD_SITE, GOOD_SITE)
        report = self.bed.run()
        self.assertEqual(self.codes(report), ["REFERENCE_UNADOPTED"])
        detail = self.details(report)
        self.assertIn("acme/alpha-mcp", detail)
        self.assertIn("reads_retry_after", detail)
        # The finding names WHEN the mapping was declared, so a reader can tell
        # a fresh adoption from one that has been drifting for a year.
        self.assertIn("2026-05-14", detail)

    def test_cap_before_jitter_is_unadopted(self) -> None:
        """The ordering, not the presence. Both versions cap AND jitter."""
        unbounded = GOOD_SITE.replace(
            "time.sleep(min(CEILING, rnd.uniform(0.0, window)))",
            "time.sleep(min(CEILING, window) * rnd.uniform(0.8, 1.2))",
        )
        self.bed.servers(unbounded, GOOD_SITE, GOOD_SITE)
        report = self.bed.run()
        self.assertEqual(self.codes(report), ["REFERENCE_UNADOPTED"])
        self.assertIn("caps_after_jitter", self.details(report))

    def test_every_site_missing_it_yields_one_finding_each(self) -> None:
        stale = GOOD_SITE.replace("time.monotonic", "time.time")
        self.bed.servers(stale, stale, stale)
        report = self.bed.run()
        self.assertEqual(self.codes(report).count("REFERENCE_UNADOPTED"), 3)


# --------------------------------------------------------------------------
# REFERENCE_STALE — the template is behind the servers. The dangerous one.
# --------------------------------------------------------------------------


class StaleDeclaredTest(BedCase):
    def test_template_failing_its_own_property(self) -> None:
        self.bed.template(GOOD_TEMPLATE.replace("time.monotonic", "time.time"))
        self.bed.manifest(MANIFEST)
        self.bed.servers(GOOD_SITE, GOOD_SITE, GOOD_SITE)
        report = self.bed.run()
        self.assertIn("REFERENCE_STALE", self.codes(report))
        detail = self.details(report)
        self.assertIn("wall_clock_budget", detail)
        self.assertIn("3 of 3 adoption site(s) read do", detail)
        # And no UNADOPTED noise: the sites are ahead, not behind.
        self.assertNotIn("REFERENCE_UNADOPTED", self.codes(report))

    def test_it_fires_with_no_checkouts_at_all(self) -> None:
        """The claim is about ONE file; it must not wait for the servers.

        A fresh manifest is written on a machine that usually has no server
        checkouts. Gating this on them meant the most important finding was
        invisible on exactly that run.
        """
        self.bed.template(GOOD_TEMPLATE.replace("time.monotonic", "time.time"))
        self.bed.manifest(MANIFEST)
        report = rdp.run(self.bed.skill)  # no --repos-root
        self.assertIn("REFERENCE_STALE", self.codes(report))
        self.assertEqual(report.exit_code(), rdp.EXIT_FINDINGS)
        detail = self.details(report)
        self.assertIn("wall_clock_budget", detail)
        # …and it says plainly what it did NOT measure.
        self.assertIn("was not measured", detail)
        self.assertEqual({u.code for u in report.unverified}, {"REPO_NOT_ON_DISK"})

    def test_no_unadopted_without_a_readable_site(self) -> None:
        """The other half genuinely needs the checkouts, and stays quiet."""
        self.bed.template(GOOD_TEMPLATE)
        self.bed.manifest(MANIFEST)
        report = rdp.run(self.bed.skill)
        self.assertEqual(report.findings, [], self.details(report))
        self.assertEqual(report.exit_code(), rdp.EXIT_NOT_MEASURED)

    def test_declared_and_implemented_nowhere_says_so(self) -> None:
        stale = GOOD_TEMPLATE.replace("time.monotonic", "time.time")
        self.bed.template(stale)
        self.bed.manifest(MANIFEST)
        site = GOOD_SITE.replace("time.monotonic", "time.time")
        self.bed.servers(site, site, site)
        report = self.bed.run()
        self.assertIn("REFERENCE_STALE", self.codes(report))
        self.assertIn("implemented nowhere", self.details(report))


class StaleUnanimityTest(BedCase):
    """The 2026-08-03 case, caught with nothing declared about it.

    The manifest here never mentions `RuntimeError`. That is the point: whoever
    forgets the fix in the template forgets to write the property down too, and
    a probe that only checks declared properties would call this clean.
    """

    def setUp(self) -> None:
        super().setUp()
        self.bed.template(
            GOOD_TEMPLATE.replace(
                "raise UpstreamUnavailable(last_error)",
                'raise RuntimeError(f"Upstream unreachable after retries: {last_error}")',
            )
        )
        self.bed.manifest(MANIFEST)
        self.bed.servers(GOOD_SITE, GOOD_SITE, GOOD_SITE)

    def test_convergent_removal_is_reported(self) -> None:
        report = self.bed.run()
        self.assertIn("REFERENCE_STALE", self.codes(report))
        detail = self.details(report)
        self.assertIn("convergent removal", detail)
        self.assertIn("raise:RuntimeError", detail)

    def test_convergent_addition_is_reported(self) -> None:
        report = self.bed.run()
        self.assertIn("convergent addition", self.details(report))
        self.assertIn("raise:UpstreamUnavailable", self.details(report))

    def test_it_never_produces_unadopted(self) -> None:
        """Unanimity speaks about the template only, by construction."""
        self.assertNotIn("REFERENCE_UNADOPTED", self.codes(self.bed.run()))

    def test_no_unanimity_flag_silences_it(self) -> None:
        report = self.bed.run(unanimity=False)
        self.assertEqual(report.findings, [], self.details(report))

    def test_the_floor_holds_it_back(self) -> None:
        report = self.bed.run(floor=4)
        self.assertEqual(report.findings, [], self.details(report))
        self.assertTrue(
            any("unanimity layer needs 4" in n for n in report.notes), report.notes
        )

    def test_ignore_list_silences_one_fact(self) -> None:
        self.bed.manifest(
            MANIFEST
            + '\n[unanimity]\nignore = ["raise:RuntimeError", "call:RuntimeError"]\n'
        )
        report = self.bed.run()
        self.assertNotIn("raise:RuntimeError", self.details(report))
        # …and the exemption is printed rather than applied invisibly.
        self.assertIn("raise:RuntimeError", report.ignored_facts)

    def test_one_dissenting_site_kills_unanimity(self) -> None:
        """Ten servers and one hold-out is not unanimity. It says nothing."""
        self.bed.servers(
            GOOD_SITE.replace(
                "raise UpstreamUnavailable(failure)", "raise RuntimeError(failure)"
            ),
            GOOD_SITE,
            GOOD_SITE,
        )
        report = self.bed.run()
        self.assertNotIn("convergent removal", self.details(report))


# --------------------------------------------------------------------------
# UNVERIFIED — never silently clean
# --------------------------------------------------------------------------


class UnverifiedTest(BedCase):
    def setUp(self) -> None:
        super().setUp()
        self.bed.template(GOOD_TEMPLATE)
        self.bed.manifest(MANIFEST)

    def test_no_checkouts_at_all_is_not_measured(self) -> None:
        report = self.bed.run()
        self.assertEqual(report.findings, [])
        self.assertEqual(report.exit_code(), rdp.EXIT_NOT_MEASURED)
        self.assertEqual({u.code for u in report.unverified}, {"REPO_NOT_ON_DISK"})
        self.assertIn("NOT a clean run", report.notes[0])

    def test_partial_coverage_is_stated(self) -> None:
        self.bed.server("alpha-mcp", GOOD_SITE)
        report = self.bed.run()
        self.assertEqual(report.sites_read, 1)
        self.assertEqual(report.sites_declared, 3)
        self.assertTrue(any("coverage: 1 of 3" in n for n in report.notes))

    def test_findings_from_the_readable_sites_still_stand(self) -> None:
        self.bed.server(
            "alpha-mcp", GOOD_SITE.replace('client.headers.get("Retry-After")', "None")
        )
        report = self.bed.run()
        self.assertEqual(self.codes(report), ["REFERENCE_UNADOPTED"])
        self.assertEqual(report.exit_code(), rdp.EXIT_FINDINGS)
        self.assertEqual(len(report.unverified), 2)

    def test_a_moved_symbol_is_unverified_not_clean(self) -> None:
        self.bed.servers(
            GOOD_SITE.replace("_fetch_with_backoff", "_fetch"), GOOD_SITE, GOOD_SITE
        )
        report = self.bed.run()
        codes = {u.code for u in report.unverified}
        self.assertEqual(codes, {"SITE_UNREADABLE"})
        # The mapping's own age is what makes it actionable.
        self.assertIn("2026-05-14", report.unverified[0].detail)

    def test_an_unreadable_template_compares_nothing(self) -> None:
        self.bed.template("def request_with_retry(:\n")
        self.bed.servers(GOOD_SITE, GOOD_SITE, GOOD_SITE)
        report = self.bed.run()
        self.assertEqual(report.findings, [])
        self.assertEqual([u.code for u in report.unverified], ["REFERENCE_UNREADABLE"])
        self.assertEqual(report.exit_code(), rdp.EXIT_NOT_MEASURED)

    def test_explicit_repo_path_resolves(self) -> None:
        elsewhere = self.bed.tmp / "elsewhere"
        (elsewhere / "src").mkdir(parents=True)
        (elsewhere / "src" / "http.py").write_text(GOOD_SITE, encoding="utf-8")
        report = rdp.run(
            self.bed.skill,
            roots=[self.bed.root],
            explicit={"acme/alpha-mcp": elsewhere},
        )
        self.assertEqual(report.sites_read, 1)

    def test_owner_scoped_layout_resolves(self) -> None:
        path = self.bed.root / "acme" / "alpha-mcp" / "src"
        path.mkdir(parents=True)
        (path / "http.py").write_text(GOOD_SITE, encoding="utf-8")
        self.assertEqual(self.bed.run().sites_read, 1)


# --------------------------------------------------------------------------
# The unit under the probe
# --------------------------------------------------------------------------


class UnitTest(unittest.TestCase):
    def unit(self, source: str, symbol: str = "") -> rdp.Unit:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "m.py"
            path.write_text(source, encoding="utf-8")
            unit, reason = rdp.load_symbol(path, symbol)
        self.assertEqual(reason, "")
        assert unit is not None
        return unit

    def test_alias_is_resolved(self) -> None:
        unit = self.unit(
            "import random as rnd\n\n\ndef f():\n    return rnd.uniform(0, 1)\n"
        )
        self.assertIn("random.uniform", [name for name, _ in unit.calls()])

    def test_from_import_is_resolved(self) -> None:
        unit = self.unit(
            "from random import uniform\n\n\ndef f():\n    return uniform(0, 1)\n"
        )
        self.assertIn("random.uniform", [name for name, _ in unit.calls()])

    def test_module_level_assignment_is_an_alias(self) -> None:
        """`_sleep = asyncio.sleep` so a test can patch the module attribute.

        Four servers in the portfolio bind the backoff sleep exactly this way.
        Read literally, `await _sleep(delay)` looks like a symbol that does not
        sleep, and the probe called four correct adoptions lagging.
        """
        unit = self.unit(
            "import asyncio\n\n_sleep = asyncio.sleep\n\n\n"
            "async def f():\n    await _sleep(1)\n"
        )
        self.assertIn("asyncio.sleep", [name for name, _ in unit.calls()])

    def test_assignment_alias_resolves_through_an_import_alias(self) -> None:
        unit = self.unit(
            "import asyncio as aio\n\n_sleep = aio.sleep\n\n\n"
            "async def f():\n    await _sleep(1)\n"
        )
        self.assertIn("asyncio.sleep", [name for name, _ in unit.calls()])

    def test_a_call_on_the_right_hand_side_is_not_an_alias(self) -> None:
        """`x = mod.factory()` binds a value, not another name for one."""
        unit = self.unit(
            "import mod\n\nclient = mod.factory()\n\n\ndef f():\n    return client.get()\n"
        )
        self.assertNotIn("mod.factory.get", [name for name, _ in unit.calls()])

    def test_a_rebinding_inside_a_function_is_not_an_alias(self) -> None:
        unit = self.unit(
            "import time\n\n\ndef f():\n    nap = time.sleep\n    return nap\n"
        )
        self.assertNotIn("nap", rdp._aliases(unit.node))

    def test_relative_import_is_left_alone(self) -> None:
        """A repo-internal module path differs per repository by construction."""
        unit = self.unit("from .http import retry\n\n\ndef f():\n    return retry()\n")
        self.assertIn("retry", [name for name, _ in unit.calls()])

    def test_intervening_call_yields_the_tail(self) -> None:
        unit = self.unit(
            "import random\n\n\ndef f():\n    return random.SystemRandom().uniform(0, 1)\n"
        )
        self.assertIn("uniform", [name for name, _ in unit.calls()])

    def test_tuple_except_is_read(self) -> None:
        unit = self.unit(
            "def f():\n    try:\n        pass\n    except (TimeoutError, OSError):\n        pass\n"
        )
        self.assertEqual(set(unit.caught()), {"TimeoutError", "OSError"})

    def test_bare_reraise_is_not_a_raised_type(self) -> None:
        unit = self.unit(
            "def f():\n    try:\n        pass\n    except OSError:\n        raise\n"
        )
        self.assertEqual(unit.raised(), [])

    def test_a_raise_is_not_also_a_call_fact(self) -> None:
        """Otherwise every changed exception is reported twice under two labels."""
        unit = self.unit("def f():\n    raise OSError('x')\n")
        self.assertIn("raise:OSError", unit.facts())
        self.assertNotIn("call:OSError", unit.facts())

    def test_the_same_name_called_elsewhere_keeps_its_call_fact(self) -> None:
        unit = self.unit("def f():\n    e = OSError('x')\n    raise OSError('y')\n")
        self.assertIn("call:OSError", unit.facts())

    def test_facts_are_last_segment_only(self) -> None:
        unit = self.unit(
            "import random as rnd\n\n\ndef f():\n    return rnd.uniform(0, 1)\n"
        )
        self.assertIn("call:uniform", unit.facts())

    def test_dotted_symbol_lookup(self) -> None:
        source = "class Upstream:\n    def fetch(self):\n        return 1\n"
        unit = self.unit(source, "Upstream.fetch")
        self.assertIsInstance(unit.node, ast.FunctionDef)

    def test_tail_match_is_symmetric(self) -> None:
        self.assertTrue(rdp._tail_match("random.uniform", "uniform"))
        self.assertTrue(rdp._tail_match("uniform", "random.uniform"))
        self.assertFalse(rdp._tail_match("time.time", "time.monotonic"))


# --------------------------------------------------------------------------
# The command line
# --------------------------------------------------------------------------


class CliTest(BedCase):
    def test_json_report_carries_coverage_and_exit(self) -> None:
        self.bed.template(GOOD_TEMPLATE)
        self.bed.manifest(MANIFEST)
        self.bed.servers(GOOD_SITE, GOOD_SITE, GOOD_SITE)
        out = self.bed.tmp / "r.json"
        code = rdp.main(
            [
                "--target",
                str(self.bed.skill),
                "--repos-root",
                str(self.bed.root),
                "--format",
                "json",
                "--report",
                str(out),
            ]
        )
        self.assertEqual(code, rdp.EXIT_GREEN)
        payload = json.loads(out.read_text(encoding="utf-8"))
        self.assertEqual(payload["probe"], "reference-drift")
        self.assertEqual(payload["coverage"], {"sites_declared": 3, "sites_read": 3})
        self.assertEqual(payload["exit_code"], rdp.EXIT_GREEN)

    def test_malformed_repo_path_cannot_run(self) -> None:
        self.assertEqual(
            rdp.main(["--target", str(self.bed.skill), "--repo-path", "nope"]),
            rdp.EXIT_CANNOT_RUN,
        )

    def test_floor_below_one_cannot_run(self) -> None:
        self.assertEqual(
            rdp.main(["--target", str(self.bed.skill), "--floor", "0"]),
            rdp.EXIT_CANNOT_RUN,
        )

    def test_render_never_calls_an_unmeasured_run_clean(self) -> None:
        self.bed.template(GOOD_TEMPLATE)
        self.bed.manifest(MANIFEST)
        text = rdp.render(self.bed.run())
        self.assertIn("UNVERIFIED", text)
        self.assertIn("NOT MEASURED", text)
        self.assertNotIn("every readable adoption site agree", text)


class WrapsShapeTest(unittest.TestCase):
    """`wraps` asks about ORDER, and order can be written two ways.

    Measured against the eleven-server sweep of 2026-08-03: every one of the six
    repositories that applies the cap after the jitter binds a local first. Read
    lexically only, `caps_after_jitter` failed 6 of 6 adoptions that hold exactly
    the behaviour it describes — the finding pointed at correct code.
    """

    PROP = rdp.Property(
        id="caps_after_jitter",
        says="applies the ceiling after jittering",
        kind="wraps",
        outer="min",
        inner=("random.uniform",),
        expect="present",
    )

    def holds(self, body: str) -> bool:
        source = f"import random\n\nCAP = 20.0\n\n\ndef f(base):\n{body}"
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "m.py"
            path.write_text(source, encoding="utf-8")
            unit, reason = rdp.load_symbol(path, "f")
        self.assertEqual(reason, "")
        assert unit is not None
        return rdp.holds(self.PROP, unit)

    def test_lexical_shape_holds(self) -> None:
        """min(base * random.uniform(...), CAP) — the inner call inside the args."""
        self.assertTrue(
            self.holds("    return min(base * random.uniform(0.5, 1.5), CAP)\n")
        )

    def test_name_bound_shape_holds(self) -> None:
        """jittered = ...; min(jittered, CAP) — what every real adopter writes."""
        self.assertTrue(
            self.holds(
                "    jittered = base * random.uniform(0.5, 1.5)\n"
                "    return min(jittered, CAP)\n"
            )
        )

    def test_the_wrong_order_still_fails(self) -> None:
        """The whole point of the property: a cap applied BEFORE the jitter.

        `min(base, CAP) * random.uniform(...)` contains a cap and a jitter and
        is not bounded — 20s times 1.5 is 30s. If this ever passes, the property
        has stopped measuring anything.
        """
        self.assertFalse(
            self.holds(
                "    capped = min(base, CAP)\n"
                "    return capped * random.uniform(0.5, 1.5)\n"
            )
        )

    def test_an_unrelated_local_does_not_count(self) -> None:
        """A name bound from something else must not satisfy the property."""
        self.assertFalse(
            self.holds("    plain = base * 2\n    return min(plain, CAP)\n")
        )

    def test_the_binding_must_be_inside_the_same_symbol(self) -> None:
        """Deliberately shallow: no transitive chains, no cross-function flow.

        A wider analysis would start reporting a cap where the value merely
        passed through, and a false positive is worse here than the false
        negative it replaces.
        """
        self.assertFalse(
            self.holds(
                "    jittered = base * random.uniform(0.5, 1.5)\n"
                "    passed_on = jittered\n"
                "    return min(passed_on, CAP)\n"
            )
        )


if __name__ == "__main__":
    unittest.main()


class HelperScopeTest(unittest.TestCase):
    """A property may follow a call out of the declared symbol into a helper.

    THE INCIDENT. This file and the skill's own `tools/checks/adoption.py` read
    ONE manifest from two sides, and until 2026-08-07 they meant different
    things by `symbol`: the skill took the symbol plus the functions it calls,
    this took the symbol alone. Nobody noticed while the templates were one flat
    function.

    Then the 2026-08-03 repair extracted helpers. `retry-after` moved into
    `parse_retry_after`, `random.random` into `compute_delay`, and
    `fetch_with_retry` calls them and touches neither. This reader therefore
    reported `reads_retry_after`, `jitters` and `caps_after_jitter` as satisfied
    *nowhere* — over a template that satisfies all three and 23 adoption sites
    that do too. A finding that indicts everything indicts nothing.
    """

    def unit(self, source: str, symbol: str) -> rdp.Unit:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "m.py"
            path.write_text(source, encoding="utf-8")
            unit, reason = rdp.load_symbol(path, symbol)
        self.assertEqual(reason, "")
        assert unit is not None
        return unit

    LITERAL = rdp.Property(
        id="reads_retry_after",
        says="honours the server's own hint",
        kind="literal",
        any_of=("retry-after",),
        expect="present",
    )
    CALLS = rdp.Property(
        id="jitters",
        says="spreads the retry",
        kind="calls",
        any_of=("random.random",),
        expect="present",
    )

    SOURCE = (
        "import random\n\n\n"
        "def parse_retry_after(resp):\n"
        '    return resp.headers.get("retry-after")\n\n\n'
        "def compute_delay(attempt, resp):\n"
        "    hinted = parse_retry_after(resp)\n"
        "    return hinted or random.random()\n\n\n"
        "async def fetch_with_retry(url):\n"
        "    return compute_delay(1, None)\n"
    )

    def test_a_literal_in_a_helper_is_seen(self) -> None:
        unit = self.unit(self.SOURCE, "fetch_with_retry")
        self.assertTrue(rdp.holds(self.LITERAL, unit))

    def test_a_call_two_helpers_deep_is_seen(self) -> None:
        """`fetch_with_retry` → `compute_delay` → `random.random`."""
        unit = self.unit(self.SOURCE, "fetch_with_retry")
        self.assertTrue(rdp.holds(self.CALLS, unit))

    def test_without_following_neither_would_be(self) -> None:
        """The counter-check: the entry symbol alone holds neither property.

        Without this, the two tests above could pass for the wrong reason — a
        source where the entry happens to contain the literal itself would
        satisfy them while the following was broken.
        """
        entry_only = rdp.Unit(self.unit(self.SOURCE, "fetch_with_retry").node)
        self.assertFalse(rdp.holds(self.LITERAL, entry_only))
        self.assertFalse(rdp.holds(self.CALLS, entry_only))

    def test_a_method_counts_as_a_helper(self) -> None:
        """`swiss-efv-mcp` puts its jitter in `EFVClient._delay`.

        A module-level-only reading called it unadopted for a property it
        plainly holds. `ast.walk` is what the skill uses, so it is what this
        uses.
        """
        source = (
            "import random\n\n\n"
            "class C:\n"
            "    def _delay(self):\n"
            "        return random.random()\n\n"
            "    async def fetch(self):\n"
            "        return self._delay()\n"
        )
        unit = self.unit(source, "C.fetch")
        self.assertTrue(rdp.holds(self.CALLS, unit))

    def test_an_unrelated_helper_is_not_followed(self) -> None:
        """Only what the entry reaches. Otherwise the scope is 'the file'."""
        source = (
            "import random\n\n\n"
            "def unrelated():\n"
            "    return random.random()\n\n\n"
            "async def fetch():\n"
            "    return 1\n"
        )
        self.assertFalse(rdp.holds(self.CALLS, self.unit(source, "fetch")))

    def test_a_callback_passed_by_name_is_not_followed(self) -> None:
        """A documented limit, and a live one.

        `swiss-statistics-mcp` hands `wait=_retry_wait` to tenacity; no call to
        it appears in the file. The report says so rather than widening to cover
        it — following bare name references would follow every function ever
        mentioned.
        """
        source = (
            "import random\n\n\n"
            "def _wait(state):\n"
            "    return random.random()\n\n\n"
            "async def fetch():\n"
            "    return retrying(wait=_wait)\n"
        )
        self.assertFalse(rdp.holds(self.CALLS, self.unit(source, "fetch")))

    def test_the_depth_is_bounded(self) -> None:
        """`HELPER_DEPTH` hops, not "until the file runs out".

        The chain length is a LITERAL, deliberately. A first version of this
        test built it from `rdp.HELPER_DEPTH + 2` and therefore grew with the
        constant it was meant to pin: raising the bound to 99 left it green,
        which the mutation run caught. A test that scales itself with its own
        subject measures nothing.
        """
        self.assertLessEqual(rdp.HELPER_DEPTH, 5, "the literal chain below assumes it")
        chain = "import random\n\n\n"
        for i in range(6):
            nxt = f"h{i + 1}()" if i < 5 else "random.random()"
            chain += f"def h{i}():\n    return {nxt}\n\n\n"
        chain += "def entry():\n    return h0()\n"
        self.assertFalse(rdp.holds(self.CALLS, self.unit(chain, "entry")))

    def test_a_chain_within_the_bound_is_followed(self) -> None:
        """The other direction, so the test above cannot pass by never following."""
        chain = (
            "import random\n\n\n"
            "def h2():\n    return random.random()\n\n\n"
            "def h1():\n    return h2()\n\n\n"
            "def entry():\n    return h1()\n"
        )
        self.assertTrue(rdp.holds(self.CALLS, self.unit(chain, "entry")))

    def test_wraps_is_evaluated_per_root_not_across_helpers(self) -> None:
        """A binding in one helper must not satisfy a `min` in another.

        They are different scopes at runtime; pairing them would report an
        ordering nobody wrote.
        """
        prop = rdp.Property(
            id="caps_after_jitter",
            says="ceiling after jitter",
            kind="wraps",
            outer="min",
            inner=("random.random",),
            expect="present",
        )
        split = (
            "import random\n\nCAP = 20.0\n\n\n"
            "def binds():\n"
            "    jittered = random.random()\n"
            "    return jittered\n\n\n"
            "def caps():\n"
            "    return min(jittered, CAP)\n\n\n"
            "def entry():\n"
            "    binds()\n"
            "    return caps()\n"
        )
        self.assertFalse(rdp.holds(prop, self.unit(split, "entry")))

        together = (
            "import random\n\nCAP = 20.0\n\n\n"
            "def delay():\n"
            "    jittered = random.random()\n"
            "    return min(jittered, CAP)\n\n\n"
            "def entry():\n"
            "    return delay()\n"
        )
        self.assertTrue(rdp.holds(prop, self.unit(together, "entry")))


class AlsoFilesTest(unittest.TestCase):
    """An adoption may span files it names, and only those.

    THE SHAPE. `seco-labor-mcp` keeps `compute_delay` and `parse_retry_after` in
    `retry_policy.py` and calls them from two retry loops in two other modules.
    Neither file holds all eight declared properties alone: the loops carry the
    error handling and the budget, the policy module carries the jitter, the cap
    and the header name. Before `also` the manifest could only choose which half
    to under-report — and it under-reported the half with three properties in it.
    """

    CALLS = rdp.Property(
        id="jitters",
        says="spreads the retry",
        kind="calls",
        any_of=("random.random",),
        expect="present",
    )

    LOOP = (
        "from . import policy\n\n\ndef fetch():\n    return policy.compute_delay(1)\n"
    )
    POLICY = (
        "import random\n\n\ndef compute_delay(attempt):\n    return random.random()\n"
    )

    def load(self, also: list[str]) -> tuple[rdp.Unit | None, str]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "loop.py").write_text(self.LOOP, encoding="utf-8")
            (root / "policy.py").write_text(self.POLICY, encoding="utf-8")
            return rdp.load_symbol(root / "loop.py", "fetch", [root / f for f in also])

    def test_without_also_the_property_reads_as_absent(self) -> None:
        """The state before this field — and the reason it was added."""
        unit, reason = self.load([])
        self.assertEqual(reason, "")
        assert unit is not None
        self.assertFalse(rdp.holds(self.CALLS, unit))

    def test_a_declared_file_makes_the_helper_followable(self) -> None:
        unit, reason = self.load(["policy.py"])
        self.assertEqual(reason, "")
        assert unit is not None
        self.assertTrue(rdp.holds(self.CALLS, unit))

    def test_declaring_a_file_does_not_widen_to_everything_in_it(self) -> None:
        """`also` makes a CALL followable; it does not put the file in scope."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "loop.py").write_text(
                "def fetch():\n    return 1\n", encoding="utf-8"
            )
            (root / "policy.py").write_text(self.POLICY, encoding="utf-8")
            unit, reason = rdp.load_symbol(
                root / "loop.py", "fetch", [root / "policy.py"]
            )
        self.assertEqual(reason, "")
        assert unit is not None
        self.assertFalse(rdp.holds(self.CALLS, unit))

    def test_the_entry_file_wins_a_name_collision(self) -> None:
        """A helper defined here is the one the entry actually reaches."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "loop.py").write_text(
                "def compute_delay(a):\n    return 1\n\n\n"
                "def fetch():\n    return compute_delay(1)\n",
                encoding="utf-8",
            )
            (root / "policy.py").write_text(self.POLICY, encoding="utf-8")
            unit, reason = rdp.load_symbol(
                root / "loop.py", "fetch", [root / "policy.py"]
            )
        self.assertEqual(reason, "")
        assert unit is not None
        self.assertFalse(rdp.holds(self.CALLS, unit))

    def test_an_unreadable_declared_file_is_reported_not_skipped(self) -> None:
        """A stale mapping must be loud, never a quiet narrowing."""
        unit, reason = self.load(["gone.py"])
        self.assertIsNone(unit)
        self.assertIn("declared in `also`", reason)

    def test_an_unparseable_declared_file_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "loop.py").write_text(self.LOOP, encoding="utf-8")
            (root / "broken.py").write_text("def (\n", encoding="utf-8")
            unit, reason = rdp.load_symbol(
                root / "loop.py", "fetch", [root / "broken.py"]
            )
        self.assertIsNone(unit)
        self.assertIn("not parseable", reason)

    def test_the_manifest_rejects_a_non_list_also(self) -> None:
        with self.assertRaisesRegex(rdp.ManifestError, "`also` must be a list"):
            rdp._site(
                {
                    "repo": "a/b",
                    "file": "x.py",
                    "since": "2026-08-07",
                    "also": "policy.py",
                },
                "where",
            )

    def test_the_manifest_rejects_an_empty_path_in_also(self) -> None:
        with self.assertRaisesRegex(rdp.ManifestError, "`also` must be a list"):
            rdp._site(
                {"repo": "a/b", "file": "x.py", "since": "2026-08-07", "also": [""]},
                "where",
            )

    def test_also_is_optional_and_defaults_to_nothing(self) -> None:
        site = rdp._site(
            {"repo": "a/b", "file": "x.py", "since": "2026-08-07"}, "where"
        )
        self.assertEqual(site.also, ())
        self.assertEqual(site.as_dict()["also"], [])
