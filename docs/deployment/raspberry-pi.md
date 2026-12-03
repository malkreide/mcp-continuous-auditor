# Deployment auf dediziertem Gerät (Raspberry Pi 5) — empfohlen

> Status: Empfohlene Betriebsart · Ziel: OpenClaw-Orchestrator auf einem
> isolierten, günstigen Gerät statt auf dem Arbeits-PC.

## Warum überhaupt ein eigenes Gerät?

Die schwere Arbeit dieser Lösung — die LLM-Inferenz — läuft **nicht lokal**,
sondern in der Cloud (Anthropic API). Lokal läuft nur der **OpenClaw-Orchestrator**:
ein Agent, der Shell-Tools startet, ein GitHub-PAT und einen Anthropic-Key hält
und über Telegram gesteuert wird. Genau dieser Prozess ist die Komponente mit
dem größten Blast-Radius — und der Grund, ihn vom persönlichen PC zu trennen.

Das Projekt mindert das Risiko bereits in mehreren Schichten (Docker-Sandbox,
fein-granularer PAT ohne Secrets / nur PR, kein Push auf `main`, Telegram-ID-Gating;
siehe `openclaw/workspace/TOOLS.md`). Ein **dediziertes Gerät** ergänzt das um eine
echte Hardware- und Netzwerk-Isolationsschicht:

- Auf dem Gerät liegen **keine privaten Daten** — selbst ein Sandbox-Ausbruch trifft
  nur eine Wegwerf-Maschine, nicht deinen Arbeits-PC.
- Es lässt sich in ein **eigenes VLAN / Gäste-Netz** hängen, getrennt vom PC.
- Der **Egress** lässt sich am Router hart auf die nötigen Ziele begrenzen
  (passt exakt zur Egress-Policy in `TOOLS.md`).

**Empfehlung: ein dedizierter Raspberry Pi 5 (8 GB), netz-isoliert.** Bestes
Verhältnis aus Isolation, Kosten und geringer Wartung. Warum der Pi reicht: Er
orchestriert nur und ruft Cloud-APIs auf — eine leichte Last. Kein lokales Modell.

## Voraussetzungen (Hardware)

- Raspberry Pi 5, **8 GB RAM** (4-GB-Modell wird mit Node + Python + Docker zu eng).
- microSD ≥ 32 GB (besser: NVMe-SSD via M.2-HAT für Docker-Layer und Logs).
- Stabile Stromversorgung (offizielles 27-W-USB-C-Netzteil) und Ethernet.

## 1. Betriebssystem

Ein **64-bit Linux mit systemd 254+** ist für die geprüfte Dienstvorlage nötig.
Bookworm mit systemd 252 erfüllt deren cgroup-Vertrag nicht; vor der Auswahl
Raspberry-Pi-OS-/Debian-Version und ARM64-Pakete am Gerät prüfen. 32-bit erfüllt
den Toolchain-Vertrag nicht.

```bash
# Architektur prüfen — muss aarch64 liefern:
uname -m            # -> aarch64
```

Nach dem ersten Boot:

```bash
sudo apt update && sudo apt full-upgrade -y
sudo apt install -y git curl ca-certificates
```

## 2. Laufzeiten und feste Versionen

Der verbindliche [Kompatibilitätsvertrag](openclaw-compatibility.md) nennt
OpenClaw 2026.12.1, Node 24.22.1 sowie feste Python-/uv-/Docker-/promptfoo-Stände.
Nutze dessen Installations- und Prüfablauf. Die ARM64-Verfügbarkeit, konkreten
OS-Paketrevisionen, Docker-Image-Digests und Sandbox-Werkzeuge sind am gewählten
Pi nachzuweisen; die x86-Linux-Prüfung ersetzt diesen Nachweis nicht.

## 3. OpenClaw + promptfoo installieren

Folge dem [versionsgebundenen Ablauf](openclaw-compatibility.md#install-and-validate-before-installing-any-service).
Keine ungepinnten Installationen und keine Netzwerk-Skripte direkt in einer Shell
ausführen. Bei nativen ARM64-Abhängigkeiten einen passenden Build prüfen; ein
Wechsel auf x86 ist eine dokumentierte Hostentscheidung, keine stille Ersetzung.

## 4. Projekt aufsetzen

```bash
git clone https://github.com/malkreide/mcp-continuous-auditor.git
cd mcp-continuous-auditor
cp .env.example .env        # Tokens eintragen — NIE committen (.gitignore deckt das)
```

Trage in `.env` ein: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOW_FROM`,
`ANTHROPIC_API_KEY`, `GITHUB_TOKEN` (fine-grained, nur Ziel-Repo,
contents + pull-requests + **issues**, **keine** Secrets — `issues: write` für
die Findings-Tickets), `TARGET_REPO`.

## 5. Netzwerk-Isolation (der eigentliche Sicherheitsgewinn)

Lege den Pi in ein **eigenes VLAN / Gäste-Netz** und beschränke den **ausgehenden**
Verkehr am Router auf das Nötige. Die Egress-Allowlist deckt sich mit der Policy
in `TOOLS.md`:

| Ziel | Wofür |
|---|---|
| `api.telegram.org` | Kontrollebene (Befehle, Reports) |
| `api.anthropic.com` | LLM-Provider (Schreiber / Tool-Provider-Familie) |
| `api.openai.com` | unabhängiger Grader (Default `openai:gpt-4o-mini`) — entfällt bei lokalem `GRADER_PROVIDER=ollama:…` |
| `github.com`, `api.github.com`, `*.githubusercontent.com` | Ziel-Repo, PRs |
| Zürcher Open-Data-Endpunkte | nur zum Aufzeichnen der Fixtures |

Alles andere ausgehend blockieren. Eingehend wird **nichts** benötigt —
Telegram-Long-Polling ist rein ausgehend, also keine Portfreigabe nötig.

## 6. OpenClaw als Dienst (systemd)

Verwende die geprüfte [Unit deploy/tier0/openclaw.service](../../deploy/tier0/openclaw.service)
und den [Pfad-/Rechtevertrag](openclaw-compatibility.md#paths-and-permissions).
Die alte Kombination openclaw start / --config ist für die feste Version ungültig.
Der Dienst startet openclaw gateway run; Konfiguration und persistenter State
werden über explizite Umgebungsvariablen gewählt. ProtectSystem=strict lässt nur
/var/lib/mcp-auditor beschreibbar. Dort liegt der vollständige Auditor-Workspace,
die Secrets bleiben ausserhalb des Sandbox-Mounts unter /etc/mcp-auditor.

Vor einer Installation: Konfiguration validieren, Pfade/Rechte/Node-PATH prüfen,
systemd-analyze verify ausführen. Keine zweite native Gateway-Unit parallel
installieren. Hoststart, Reboot und Docker-/Netzwerk-Abnahme bleiben echte
Deployment-Prüfungen; dieser Vorlagencheck aktiviert keinen Dienst oder Zeitplan.

## 7. Smoke-Test

```bash
# Auf Telegram dem Bot "audit" schreiben -> read-only ruff/mypy/pytest-Report.
# Deterministische Verifikation lokal:
./promptfoo/node_modules/.bin/promptfoo eval -c promptfoo/promptfooconfig.yaml
```

## Härtungs-Checkliste

- [ ] 64-bit OS, `uname -m` = `aarch64`
- [ ] Pi in eigenem VLAN/Gäste-Netz
- [ ] Egress-Allowlist am Router aktiv (Tabelle oben), Rest blockiert
- [ ] Keine eingehenden Portfreigaben
- [ ] `.env` mit `chmod 600`, nicht im Git
- [ ] GitHub-PAT fein-granular: nur Ziel-Repo, contents + pull-requests + issues, keine Secrets
- [ ] Docker-Gruppe nur für den Service-Benutzer
- [ ] `unattended-upgrades` für Sicherheits-Patches aktiv
- [ ] systemd-Härtung (`NoNewPrivileges`, `ProtectSystem=strict`) gesetzt

---

## Alternativen (gleichwertige Isolation, falls kein Pi)

Beide Wege bleiben unterstützt — sie isolieren den Orchestrator ebenfalls vom
Arbeits-PC, mit anderen Trade-offs.

### A) Lokale VM auf dem PC
Eine Linux-VM (Proxmox, VirtualBox, KVM) in einem eigenen Subnetz. **Vorteil:**
keine Extra-Hardware. **Nachteil:** läuft auf derselben physischen Maschine wie
deine privaten Daten — schwächere physische Trennung als ein separates Gerät.
Setup identisch zu Schritt 2–7 (x86_64 statt aarch64 — der ARM64-Check entfällt,
native Abhängigkeiten sind hier nie ein Thema).

### B) Günstiger VPS
Eine kleine Cloud-Instanz (z. B. Hetzner CX22, ~4 €/Monat). **Vorteil:**
vollständig getrennt vom PC, mehr Leistung, immer erreichbar. **Nachteil:**
deine Credentials (GitHub-PAT, Anthropic-Key, Telegram-Token) liegen dann auf
einem Cloud-Host — Vertrauen in den Anbieter nötig. Egress-Allowlist via
Cloud-Firewall statt Heim-Router.

> Unabhängig vom Host: Die **Wahrheitsinstanz** (pytest + promptfoo) läuft ohnehin
> in **GitHub Actions**, also außerhalb jedes lokalen Geräts. Nur der OpenClaw-
> Orchestrator braucht ein Zuhause — und dafür ist der dedizierte Pi 5 die
> empfohlene Wahl.
