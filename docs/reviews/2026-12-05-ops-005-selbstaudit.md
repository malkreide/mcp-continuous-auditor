# Selbstaudit gegen `OPS-005` — mcp-continuous-auditor (Stand 2026-12-05)

> `OPS-005` («Pipeline unterscheidet ‹bestanden› von ‹nicht gelaufen›») ist aus
> diesem Repo entstanden: [#29](https://github.com/malkreide/mcp-continuous-auditor/pull/29),
> über 150 Tests und kein Workflow, der sie ausführte. Seither hat der Check
> sieben Ausprägungen und fünf Modi. Dieser Bericht hält das Repo gegen die
> Fassung, auf die es seit [#118](https://github.com/malkreide/mcp-continuous-auditor/pull/118)
> gepinnt ist.

| | |
|---|---|
| Katalog | [`mcp-audit-skill` v3.4.0](https://github.com/malkreide/mcp-audit-skill/blob/v3.4.0/checks/OPS-005.md), Blob `4e65ec2783ab` |
| Geprüfter Stand | `main` bei `36e57e6` (vor den Korrekturen dieses Berichts) |
| Umgebung | Linux, Python 3.11.18 und 3.13.18, Ruff 0.16.9, mawk 1.3.4 |
| Nicht verfügbar | Windows. Der Pfadtrenner und der Store-Alias sind nur gelesen, nicht gefahren |

Bewertungsstufen: **erfüllt** (gemessen), **Befund**, **teilweise**, **nicht
geprüft**. «Nicht geprüft» heisst nicht «kein Befund».

---

## 1. Ergebnis je Pass-Kriterium

| # | Kriterium (gekürzt) | Ergebnis | Beleg |
|---|---|---|---|
| 1 | Ein committeter Workflow führt die Tests aus, bei `push` und `pull_request` | erfüllt | `tests.yml`, `openclaw-compat.yml` |
| 2 | Jeder Schritt mit `continue-on-error`, `if:`, `\|\| true` hat eine sichtbare Folge | erfüllt | §2.1 |
| 3 | Kein Test skippt wegen einer Abhängigkeit, die die CI installieren könnte | erfüllt, mit blindem Fleck | §2.2, B5 |
| 4 | `run:`-Blöcke mit Pipes setzen `pipefail` | erfüllt | §2.1: 0 Kandidaten, Gegenprobe gefahren |
| 5 | Jedes Gate ist in beide Richtungen verifiziert | teilweise | Skip-Gate, Breiten-Gate und cp1252-Test gegengeprüft; die übrigen Gates nicht |
| 6 | Kopierte Artefakte gegen jede genutzte Konfiguration geprüft | erfüllt | §2.3, Gegenprobe gefahren |
| 7 | Linter und Formatter über alle Verzeichnisse mit eigenem Code | erfüllt für Python | §2.4: 112 von 112 versionierten `.py` |
| 8 | Jeder konfigurierte Regelsatz wird von einem Workflow aufgerufen | **Befund** | B4 |
| 9 | Kein Gate per Kommentar stillgelegt | erfüllt | §2.4 |
| 10 | Jedes Gate endet unter cp1252 wie unter UTF-8, ein Test erzwingt es | **Befund**, behoben | B3, B6 |
| 11 | Was erwähnt, aber nicht gefahren wurde, steht beim Namen im Bericht | erfüllt durch diesen Bericht | §3 |
| 12 | Hooks und Anleitungen starten Skripte mit `python`, nicht mit dem versionierten Namen | **Befund**, behoben | B1, B2 |
| 13 | Der Bericht unterscheidet «kein Befund» von «nicht geprüft» | erfüllt durch diesen Bericht | §3 |

---

## 2. Was gemessen wurde

### 2.1 Modus 1 — Workflows

- Zwei Workflows führen Tests aus, beide bei `push` (main) und `pull_request`.
- Sechs bedingte Schritte. `audit-pin-drift` schreibt eine Zusammenfassung und
  hat einen eigenen roten Schritt. `pr-health` lädt sein Artefakt mit
  `if-no-files-found: warn` hoch. `telegram-intake` ist kein Gate, sondern der
  Eingangskanal. Ohne Token schreibt er eine Logzeile, und keine Prüfung fehlt.
- Die neue Pipe-Suche aus v3.4.0 findet in den sechs aktiven Workflows **keinen
  Kandidaten**. Gegenprobe: In einem Wegwerf-Workflow fand sie genau die eine
  echte Pipe (`python check.py | tail -4`) und liess `jq ".x|.y"` und `||` aus.
  In den drei ausgelieferten `.template`-Workflows gibt es einen Kandidaten:
  `ci.yml.template:204`, ein `case`-Muster (`anthropic:*|anthropic/*|…`) und
  keine Pipe.

### 2.2 Modus 2 — Skips

- Auf dem Runner (`main`, beide Python-Versionen) gibt es 2 Skips, beide in
  `test_release_metadata.LiveDivergenceTest`. Sie sind Opt-in
  (`RELEASE_GAP_LIVE=1`), keine Abhängigkeits-Skips.
- **Gegenprobe des Skip-Gates aus `tests.yml`:** Derselbe Runner in einer venv
  ohne jede Abhängigkeit endet mit Exit 1 und meldet 39 Abhängigkeits-Skips.
  Zwei Module (`test_dogfood_gate`, `test_workflow_templates`) scheitern laut
  am Import von `yaml`. Das ist gewollt.
- Ein Skip zählte nicht: «PyYAML is absent, so there is nothing to compare to»
  (`test_portfolio_scan.py:126`). Siehe B5.

### 2.3 Modus 3 — kopierte Artefakte

`scripts/check_ruff_pin.py` wird ins Portfolio kopiert. Prüfung 5 in
`scripts/checks/ruff_gate.py` hält die Datei in `lint.yml` bei 88, 100, 110 und
120. **Gegenprobe:** eine Kopie mit einem Ausdruck, der bei 88 umbrochen und bei
100 zusammengezogen wird. `ruff format --check` bei 88 (die Breite dieses Repos)
liess sie durch, Prüfung 5 meldete sie bei 100. Gegen das echte Repo ist die
Prüfung grün.

### 2.4 Modus 4 — geprüfte Pfade

- Ruff sieht alle 112 versionierten Python-Dateien, inklusive `scripts/`,
  `tests/`, `schemas/`, `promptfoo/` und der Demo unter `examples/`. Die Liste
  der ungeprüften ist leer.
- Kein Schritt ist per Kommentar stillgelegt.
- `examples/worker-tdd-demo/pyproject.toml` konfiguriert pytest und mypy
  `strict`, und kein Workflow ruft eines davon auf. Siehe B4.
- Ausserhalb des Checks, nur zur Kenntnis: 18 Shell-Skripte und zwei
  JavaScript-Dateien (`promptfoo/assertions/contract.js`,
  `relay/telegram-webhook-relay.js`) laufen durch keinen Linter. `OPS-005` fragt nach dem
  Geltungsbereich konfigurierter Linter, und für diese Sprachen ist keiner
  konfiguriert.

### 2.5 Modus 5 — fremde Laufzeit

**Erwähnt** (Hooks und Workflows, Muster aus dem Check):
`audit_pin_drift.py`, `check_ruff_pin.py`, `dogfood_gate.py`,
`openclaw_compat_smoke.py`, `pr_health.py`, `telegram_intake.py`. Dazu
`scripts/validate.sh` (`lint.yml`), das das Muster des Checks nicht trifft, weil
es nur `.py` sucht. `.portfolio/scripts/coverage_manifest.py` (`pr-health.yml`)
liegt im Portfolio-Repo und ist nicht Gegenstand.

**Gefahren**, je unter `PYTHONIOENCODING=utf-8` und `=cp1252`, Ausgabe
umgeleitet, `PYTHONUTF8=0`, ohne `-I`, unter Python 3.11 und 3.13:

| Gate | utf-8 | cp1252 | Traceback |
|---|---|---|---|
| `scripts/check_ruff_pin.py` | 0 | 0 | nein |
| `scripts/dogfood_gate.py` | 0 | 0 | nein |
| `python -m scripts.checks` (hinter `validate.sh`) | 0 | 0 | nein |

**Gegenprobe der Messung:** Ein Wegwerf-Gate mit U+2192 in der Erfolgsmeldung
endete unter cp1252 mit Exit 1 und Traceback, sein Zwilling mit `->` mit 0.

**Roter Pfad:** Der grüne Lauf belegt nur die Erfolgsmeldungen. Ein Befund in
einer Zeile mit U+2192 liess `scripts.checks` unter cp1252 mit Traceback enden,
und der zweite Befund wurde nicht mehr gedruckt. Siehe B6.

**Versionierter Interpreter-Name:** Die Suche aus dem Check (`git grep`) traf
`.pre-commit-config.yaml:34`. Siehe B1. `scripts/validate.sh:9` hatte denselben
Standard, ausserhalb der Suchfläche. Siehe B2.

**Pfadtrenner** (nur gelesen): Ein Kandidat in den gefahrenen Gates,
`scripts/checks/ruff_gate.py:93`. Der Pfad geht an Ruff und in die
Erfolgsmeldung, und nichts vergleicht diese Ausgabe. Kein Befund.

---

## 3. Nicht gefahren — beim Namen

Diese Skripte erwähnt ein Workflow, gefahren wurden sie nicht. Gelesen wurde
jede Zeichenkette ausserhalb der Docstrings auf Zeichen ausserhalb von cp1252
(AST-Durchsicht). Das entlastet die Zeichenketten im Quelltext, nicht die
Exit-Codes und nicht durchgereichten fremden Text.

| Skript | Grund | Von Hand gelesen |
|---|---|---|
| `scripts/audit_pin_drift.py` | fragt die GitHub-API ab | kein Kandidat; `«»` und `—` liegen in cp1252 |
| `scripts/openclaw_compat_smoke.py` | braucht die OpenClaw-CLI, startet ein Gateway, schreibt Zustand | kein Kandidat |
| `scripts/pr_health.py` | braucht `--manifest`, fragt die GitHub-API ab, schreibt JSON | kein Kandidat |
| `scripts/telegram_intake.py` | braucht Bot-Token und Netz, legt Issues an | ein Kandidat, Zeile 400 (K1), behoben |

Ebenfalls **nicht geprüft**:

- **Windows selbst.** Der Store-Alias und der Pfadtrenner sind aus dem Check
  übernommen und im Code gelesen, nicht auf einem Windows-Rechner gefahren.
- **Wie `scripts/checks/ruff_gate.py` Ruffs Ausgabe dekodiert.** `_ruff()`
  liest sie mit `text=True`, also in der Kodierung der Locale. Unter Windows ist
  das cp1252, Ruff schreibt aber UTF-8. Das ergibt Zeichensalat und kann bei
  den fünf in cp1252 undefinierten Bytes abbrechen. Unter Linux nicht messbar;
  `encoding="utf-8", errors="replace"` wäre die Abhilfe. Nicht geändert, weil
  nicht gemessen.
- **Fehlerpfade von `dogfood_gate.py` und `check_ruff_pin.py`.** Gelesen, nicht
  gefahren. Fehler gehen nach stderr, wo Python Unkodierbares als Escape
  schreibt. Auf stdout landen nur Schrittnamen, Pfade und Versionen, und die
  sind heute alle in cp1252.
- **Die übrigen Gates in beide Richtungen** (Kriterium 5). Gegengeprüft wurden
  hier das Skip-Gate, Prüfung 5 und der neue cp1252-Test, sonst keines.

---

## 4. Befunde

| ID | Befund | Stelle | Status |
|---|---|---|---|
| B1 | Hook startet `check_ruff_pin.py` mit dem versionierten Interpreter-Namen. Unter Windows hat eine venv nur `python.exe`, der Aufruf landet beim Store-Alias | `.pre-commit-config.yaml:34` | behoben (`394285b`) |
| B2 | Derselbe Standard in `validate.sh`, ausserhalb der Suchfläche des Checks | `scripts/validate.sh:9` | behoben (`394285b`), Rückfall auf den versionierten Namen bleibt; beide Wege gefahren |
| B3 | Kein Test erzwingt Modus 5 auf dem Runner. `lint.yml` und `tests.yml` setzen für die Gates `PYTHONUTF8=1`, damit wäre ein Abbruch unter cp1252 in der CI unsichtbar | — | behoben (`bd5db05`): `tests/test_gates_cp1252.py` mit eingebauter Gegenprobe; von Hand gegen einen Pfeil in `check_ruff_pin.py` gehalten: rot, mit `->` grün |
| B4 | Die Demo `examples/worker-tdd-demo` nennt sich «runnable» und belegt im README `1 passed` und mypy `strict` grün. Kein Workflow führt pytest oder mypy dort aus, die Abhängigkeiten sind offen (`fastmcp>=2.0`). Heute gemessen grün: pytest 1 passed, mypy ohne Befund, mit fastmcp 4.2.7 und mypy 2.4.1 | `examples/worker-tdd-demo/` | behoben am 2026-12-12 (`a42b86e`, `c82f053`): `uv.lock` für die Demo mit Ruff am Pin des Repos, ein Test hält beide gleich. Der Job `worker-tdd-demo` in `tests.yml` fährt mypy und pytest daraus mit `--locked` auf Python 3.11, uv ist gepinnt. Gegenprobe: falsch erwartete Zahl, Typfehler, fehlendes Tool und pyproject-Änderung ohne neues Lock machen ihn je rot. Die Dogfood-Lücke für mypy über `scripts/` bleibt bestehen |
| B5 | Das Skip-Gate aus `tests.yml` erkennt nur «not installed». Vier Testklassen skippen, wenn ein Skript des Repos fehlt (`test_audit_cycle`, `test_broker_pipeline`, `test_egress_interlock`, `test_improve_loop`: «… missing»). Ein umbenanntes Skript liesse seine Tests still verschwinden. Dazu ein Abhängigkeits-Skip mit anderem Wortlaut (`test_portfolio_scan.py:126`). Heute löst keiner davon aus | `tests.yml`, vier Testmodule | behoben am 2026-12-12 (`18a325b`, `6a41e77`): Jedes Modul prüft sein Skript in einem eigenen Test, die Skips nennen nur noch Werkzeuge, der PyYAML-Skip sagt «not installed». Gegenprobe: Mit umbenanntem Skript meldete `main` «OK (skipped)», jetzt sind die Tests rot. Ohne PyYAML zählt das Gate 40 statt 39 Skips. Dazu ein Wächter-Test (`8ef8c6c`, `tests/test_skip_conditions.py`), der gegen `main` genau diese vier Klassen meldet |
| B6 | Rotes Lint-Gate bricht unter cp1252 an Ruffs zitierter Quelltextzeile ab: rot aus dem falschen Grund, weitere Befunde fehlen | `scripts/checks/__main__.py` | behoben (`b1de146`): stdout mit `backslashreplace`, Regressionstest mit zwei Befunden; ohne den Fix rot |
| K1 | Erfolgsmeldung mit U+2192. Kandidat, kein Befund, weil das Skript nur auf dem Linux-Runner läuft | `scripts/telegram_intake.py:400` | behoben (`95a9f49`) |

### Offene Entscheide

**B4 — Demo:** entweder ein Job, der pytest und mypy der Demo mit gepinnten
Versionen fährt (kostet einen Workflow-Schritt und hält die README-Aussage
wahr), oder im README ausdrücklich «nicht CI-gedeckt, zuletzt gemessen am …».
Empfehlung: der Job. Die Demo ist die Referenz für das Worker-Protokoll, und
ein Beleg, den niemand fährt, ist genau die Art Aussage, gegen die dieses Repo
antritt. **Entschieden am 2026-12-12:** der Job, umgesetzt wie in der Tabelle
vermerkt.

**B5 — Skip-Gate:** entweder in den vier Testklassen die Existenz des Skripts
**prüfen statt skippen** (Skip nur noch für fehlende Werkzeuge wie `bash`),
oder das Gate umkehren: jeder Skip ausserhalb einer Liste erlaubter Gründe ist
rot. Empfehlung: das Erste. Es ist kleiner, und es trennt «Werkzeug fehlt auf
diesem Rechner» sauber von «Gegenstand fehlt im Repo». **Entschieden am
2026-12-12:** das Erste, umgesetzt wie in der Tabelle vermerkt. Das Gate in
`tests.yml` bleibt unverändert.

---

## 5. Beobachtungen am Check selbst

Für `mcp-audit-skill`, nicht für dieses Repo:

- Das Muster in Modus 5 (`scripts/[A-Za-z0-9_-]+\.py`) trifft keine
  Shell-Hüllen und keine Modulaufrufe. Hier ist das wichtigste Lint-Gate genau
  so gebaut (`bash scripts/validate.sh` → `python -m scripts.checks`), und die
  Schleife hätte es nie gefahren.
- Dasselbe Muster trifft Pfade in fremden Checkouts
  (`.portfolio/scripts/coverage_manifest.py`) und meldet sie als Skript des
  geprüften Repos.
- Die Schleife misst nur den grünen Pfad. B6 zeigt, dass der rote Pfad eines
  Gates, das fremden Text durchreicht, eigens gefahren werden muss.
- Die `python3`-Suche liest nur Hooks, READMEs, CONTRIBUTING und `CLAUDE.md`.
  Eine Shell-Hülle, die lokal gestartet wird (B2), liegt ausserhalb.
