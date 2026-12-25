#!/usr/bin/env python3
"""Every gate a hook or workflow runs ends under cp1252 as it does under UTF-8.

`OPS-005` in `mcp-audit-skill` (since v3.2.0, sharpened in v3.4.0): a gate
that prints a character outside cp1252 dies with `UnicodeEncodeError` under
Windows as soon as its output is redirected — pre-commit, a pipe, an agent —
although the check itself passed. The Linux runner never sees it. It writes
UTF-8, and `lint.yml` and `tests.yml` even set `PYTHONUTF8=1` for the gates.

So this test forces the encoding instead of waiting for a Windows machine:
each gate runs twice, under `PYTHONIOENCODING=utf-8` and `=cp1252`, output
captured, and must end with the same exit code and without a traceback. A red
gate may stay red. It may not turn red for a different reason.

WHY THE LISTS ARE HELD TOGETHER
-------------------------------
`GATES` is written by hand, and a hand-written list ages silently on the day
a new hook arrives. So a second test reads every script a hook or workflow
names and demands that each one is either run here or listed in
`NICHT_GEFAHREN` with a reason. **An exception does not acquit**: a script
there is not checked but visibly unchecked, and the self-audit in
`docs/reviews/2026-12-05-ops-005-selbstaudit.md` says what was read by hand.

WHY THE HARNESS CHECKS ITSELF
-----------------------------
A run whose encoding never reached the gate would pass every gate — green
because the test lost its subject. `-I` in the call would do exactly that:
isolated mode drops every `PYTHON*` variable. So the first class holds the
harness against a throwaway gate that prints U+2192. It must go red under
cp1252, and its `->` twin must not.

Stdlib-only, no network. The names `GATES`, `NICHT_GEFAHREN` and `QUELLEN`
are the ones in `OPS-005`'s template, so the portfolio reads them alike.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

#: Was Hook und Workflows aufrufen und hier ohne Argumente und Netz laeuft,
#: ohne etwas zu schreiben. Schluessel: das erwaehnte Skript. Wert: der Aufruf.
GATES: dict[str, tuple[str, ...]] = {
    "scripts/check_ruff_pin.py": ("scripts/check_ruff_pin.py",),
    "scripts/dogfood_gate.py": ("scripts/dogfood_gate.py",),
    # `lint.yml` startet `bash scripts/validate.sh`, und das ist nur die Huelle
    # um dieses Modul. Gefahren wird das Modul mit dem Python dieses Laufs,
    # nicht das `python` aus dem PATH, das die Huelle waehlen wuerde.
    "scripts/validate.sh": ("-m", "scripts.checks"),
}

#: Erwaehnt, aber hier nicht gefahren. Der Grund ist Pflicht. Eine Ausnahme
#: entlastet nicht: Das Skript ist sichtbar ungeprueft, nicht geprueft.
NICHT_GEFAHREN: dict[str, str] = {
    "scripts/audit_pin_drift.py": "fragt die GitHub-API ab (Netz)",
    "scripts/openclaw_compat_smoke.py": (
        "braucht die OpenClaw-CLI und startet ein Gateway, das Zustand schreibt"
    ),
    "scripts/lint_hashes.py": (
        "kein Workflow ruft es auf, lint.yml und tests.yml nennen es im "
        "Kommentar; `update` und `check` fragen PyPI ab, `compile` braucht uv "
        "und Netz, `update` und `compile` schreiben die Sperrdateien"
    ),
    "scripts/lock_drift.py": "fragt den Paketindex ab (Netz)",
    "scripts/schedule_health.py": "braucht --manifest, GitHub-API und JSON-Ausgabe",
    "scripts/pr_health.py": "braucht --manifest, fragt die GitHub-API ab, schreibt JSON",
    "scripts/telegram_intake.py": "braucht Bot-Token und Netz, legt Issues an",
}

#: Wo ein Gate aufgerufen werden kann. Die Vorlagen `*.yml.template` gehoeren
#: nicht dazu: Sie laufen in den Ziel-Repos, nicht hier.
QUELLEN = (
    ".pre-commit-config.yaml",
    ".claude/hooks/*.sh",
    ".github/workflows/*.yml",
    ".github/workflows/*.yaml",
)

#: Ein Skript dieses Repos. Das Lookbehind laesst Pfade in fremden Checkouts
#: aus — `pr-health.yml` ruft `.portfolio/scripts/coverage_manifest.py` auf,
#: das im Portfolio-Repo liegt. `.sh` gehoert dazu, weil `validate.sh` das
#: Lint-Gate ist; die Vorlage in OPS-005 sucht nur `.py` und saehe es nie.
ERWAEHNUNG = re.compile(r"(?<![\w./-])scripts/[\w-]+\.(?:py|sh)\b")


def _lauf(
    aufruf: tuple[str, ...], kodierung: str, cwd: Path = ROOT
) -> subprocess.CompletedProcess[str]:
    """Ein Lauf mit erzwungener Kodierung und umgeleiteter Ausgabe.

    `PYTHONIOENCODING` wirkt nur bei umgeleiteter Ausgabe; `capture_output`
    leitet um. `os.environ` wird kopiert statt neu gebaut: Ohne `SYSTEMROOT`
    scheitert unter Windows schon der Subprozess, nicht das Gate.
    """
    env = {
        **os.environ,
        "PYTHONIOENCODING": kodierung,
        # Hebt den UTF-8-Modus auf, den tests.yml fuer den ganzen Lauf setzt.
        "PYTHONUTF8": "0",
        # Ein Gate in GATES schreibt nichts, auch keinen Cache.
        "PYTHONDONTWRITEBYTECODE": "1",
        "RUFF_NO_CACHE": "true",
    }
    return subprocess.run(
        [sys.executable, *aufruf],
        cwd=cwd,
        env=env,
        capture_output=True,
        encoding=kodierung,
        errors="replace",
        timeout=300,
        check=False,
    )


def _startdatei(aufruf: tuple[str, ...]) -> Path:
    """Was der Aufruf tatsaechlich startet.

    Fehlt es, enden beide Laeufe gleich und ohne Traceback — `python -m`
    meldet ein fehlendes Modul in einer Zeile. Der Test waere gruen, ohne
    irgendetwas gefahren zu haben.
    """
    if aufruf[0] == "-m":
        return ROOT / aufruf[1].replace(".", "/") / "__main__.py"
    return ROOT / aufruf[0]


def _erwaehnt() -> set[str]:
    gefunden: set[str] = set()
    for muster in QUELLEN:
        for quelle in ROOT.glob(muster):
            gefunden |= set(ERWAEHNUNG.findall(quelle.read_text(encoding="utf-8")))
    return gefunden


class DieMessungGreift(unittest.TestCase):
    """Die Gegenprobe aus OPS-005, fest eingebaut statt einmal von Hand."""

    def _wegwerf_gate(self, meldung: str) -> tuple[int, int, str]:
        with tempfile.TemporaryDirectory() as tmp:
            gate = Path(tmp) / "gate.py"
            gate.write_text(f'print("{meldung}")\n', encoding="utf-8")
            soll = _lauf((str(gate),), "utf-8", cwd=Path(tmp))
            ist = _lauf((str(gate),), "cp1252", cwd=Path(tmp))
        return soll.returncode, ist.returncode, ist.stderr

    def test_ein_pfeil_in_der_erfolgsmeldung_wird_rot(self) -> None:
        # Escape statt Zeichen: diese Datei selbst bleibt in cp1252 lesbar.
        soll, ist, stderr = self._wegwerf_gate("Pin OK \\u2192 alles gleich")
        self.assertEqual(soll, 0, stderr)
        self.assertNotEqual(
            ist,
            0,
            "Ein Gate mit U+2192 in der Erfolgsmeldung blieb unter cp1252 gruen. "
            "Die Kodierung kommt nicht beim Gate an — meist ein `-I` im Aufruf, "
            "das PYTHONIOENCODING verwirft. Dann misst jeder Test unten nichts.",
        )
        self.assertIn("UnicodeEncodeError", stderr)

    def test_dieselbe_meldung_mit_ascii_bleibt_gruen(self) -> None:
        soll, ist, stderr = self._wegwerf_gate("Pin OK -> alles gleich")
        self.assertEqual((soll, ist), (0, 0), stderr)


class GatesUnterCp1252(unittest.TestCase):
    def test_jedes_gate_endet_unter_cp1252_wie_unter_utf8(self) -> None:
        for name, aufruf in GATES.items():
            with self.subTest(gate=name):
                for datei in (ROOT / name, _startdatei(aufruf)):
                    self.assertTrue(
                        datei.is_file(),
                        f"{datei.relative_to(ROOT).as_posix()} fehlt — ohne "
                        "Datei enden beide Laeufe gleich, und dieser Test waere "
                        "gruen, ohne etwas gefahren zu haben.",
                    )
                soll = _lauf(aufruf, "utf-8")
                ist = _lauf(aufruf, "cp1252")
                # assertFalse statt assertNotIn: Dieses kippte den ganzen
                # stderr ein zweites Mal in die Meldung.
                self.assertFalse(
                    "Traceback (most recent call last)" in ist.stderr,
                    f"{name} bricht unter cp1252 ab:\n{ist.stderr[-2000:]}",
                )
                self.assertEqual(
                    ist.returncode,
                    soll.returncode,
                    f"{name} endet unter cp1252 mit {ist.returncode} statt "
                    f"{soll.returncode}:\n{ist.stderr[-2000:]}",
                )


@unittest.skipIf(shutil.which("ruff") is None, "ruff binary not installed")
class EinRotesGateBleibtAusDemselbenGrundRot(unittest.TestCase):
    """Der gruene Pfad oben belegt nur die Erfolgsmeldungen.

    `python -m scripts.checks` reicht auf dem roten Pfad Ruffs Ausgabe durch,
    samt zitierter Quelltextzeile. Gemessen beim Selbstaudit: Ein Befund in
    einer Zeile mit U+2192 liess das Gate unter cp1252 mit Traceback enden,
    und der zweite Befund wurde nie gedruckt. Hier stehen deshalb zwei.
    """

    def test_beide_befunde_erscheinen_ohne_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "bad.py").write_text(
                "import os  # → eins\nimport sys  # → zwei\n",
                encoding="utf-8",
            )
            aufruf = ("-m", "scripts.checks", "3", "--root", tmp)
            soll = _lauf(aufruf, "utf-8")
            ist = _lauf(aufruf, "cp1252")
        self.assertEqual(soll.returncode, 1, soll.stdout[-2000:])
        self.assertEqual(ist.returncode, 1, ist.stderr[-2000:])
        self.assertFalse(
            "Traceback (most recent call last)" in ist.stderr,
            f"rot aus dem falschen Grund:\n{ist.stderr[-2000:]}",
        )
        for name in ("`os` imported but unused", "`sys` imported but unused"):
            with self.subTest(befund=name):
                self.assertTrue(name in ist.stdout, f"fehlt: {name}")


class JedesErwaehnteSkriptIstEingeordnet(unittest.TestCase):
    def test_es_gibt_ueberhaupt_erwaehnungen(self) -> None:
        """Leer ist ein Befund: Dann passt das Muster nicht mehr, und jede
        Zusage darunter waere erfuellt, ohne dass etwas geprueft wurde."""
        self.assertTrue(_erwaehnt(), "Kein Skript in Hooks oder Workflows gefunden.")

    def test_weder_gefahren_noch_ausgenommen(self) -> None:
        offen = _erwaehnt() - set(GATES) - set(NICHT_GEFAHREN)
        self.assertFalse(
            offen,
            f"Weder in GATES noch in NICHT_GEFAHREN: {sorted(offen)}. Laeuft es "
            "ohne Argumente und Netz und schreibt nichts, gehoert es nach GATES; "
            "sonst nach NICHT_GEFAHREN, mit Grund.",
        )

    def test_kein_eintrag_ohne_erwaehnung(self) -> None:
        veraltet = (set(GATES) | set(NICHT_GEFAHREN)) - _erwaehnt()
        self.assertFalse(
            veraltet,
            f"Eingetragen, aber von keinem Hook und keinem Workflow erwaehnt: "
            f"{sorted(veraltet)}",
        )

    def test_kein_skript_steht_in_beiden_listen(self) -> None:
        self.assertFalse(set(GATES) & set(NICHT_GEFAHREN))

    def test_jede_ausnahme_hat_einen_grund(self) -> None:
        for name, grund in NICHT_GEFAHREN.items():
            with self.subTest(skript=name):
                self.assertTrue(grund.strip(), f"{name}: Ausnahme ohne Grund")


if __name__ == "__main__":
    unittest.main()
