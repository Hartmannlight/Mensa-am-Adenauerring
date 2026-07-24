# Mensa am Adenauerring Discord Bot

Neuentwicklung des Discord-Bots für den Speiseplan der Mensa am Adenauerring.
Die Daten stammen ausschließlich aus der öffentlichen GraphQL-API
[`api.mensa-ka.de`](https://api.mensa-ka.de/); ein HTML-Scraper wird nicht mehr
benötigt.

## Funktionen

- genau ein Slash Command: `/mensa`
- mobile und Desktop-taugliche Embeds
- Navigation über Werktage und klarer Heute-/Vergangen-/Geschlossen-Status
- Standardansicht für Linie 1–6 sowie alle Pizza-, Pasta- und Salat-Ausgaben
- zweites Embed für weitere Linien
- bis zu drei kombinierbare Ernährungs- und Allergenfilter
- ephemere Nährwert-, Umwelt- und Bilderansichten
- PostgreSQL-persistente Buttons, die Neustarts überleben
- automatische, veröffentlichte Tagesposts ohne Buttons
- datenabhängige Updates und separater Statuswechsel um 15:00 Uhr
- Sync- und Async-Python-Wrapper für die vollständige API

## Discord-Rechte

Die Anwendung benötigt die Scopes `bot` und `applications.commands`. Im
konfigurierten Announcement-Channel benötigt sie:

- View Channel
- Send Messages
- Embed Links
- Read Message History
- Use External Emojis, falls externe Emojis konfiguriert sind

Der Channel muss für `@everyone` read-only sein. Der Bot prüft diese
Voraussetzungen beim Start und deaktiviert den automatischen Post bei einer
Fehlkonfiguration. `Manage Messages` ist nicht erforderlich, da der Bot nur
eigene Nachrichten veröffentlicht und bearbeitet.

## Docker-Betrieb

Der versionierte [`deploy/`](deploy/)-Ordner ist der vollständige Inhalt für
den Stack-Ordner `/opt/docker/apps/mensa-adenauerring/`. Seine
`docker-compose.yml` startet PostgreSQL, führt zunächst die Alembic-Migration
aus und startet anschließend den Bot als unprivilegierten Benutzer. Die
Datenbank liegt im benannten Docker-Volume `postgres_data`.

Der Stack erfüllt dabei folgende Betriebsanforderungen:

- keine direkten Host-Portfreigaben;
- Bot-Metriken ausschließlich im externen Netzwerk `monitoring`;
- Datenbank und Migration ausschließlich im lokalen, internen Netzwerk;
- zentrale Raw-Env-Datei
  `/opt/docker/shared/secrets/mensa-adenauerring.env`;
- explizite Abbildung von `SECRET__...` und `CONFIG__...` auf die vom Image
  erwarteten Variablen;
- explizite Watchtower-Entscheidung für jeden Service.

Eine Vorlage für die zentrale Env-Datei liegt unter
[`docs/mensa-adenauerring.env.example`](docs/mensa-adenauerring.env.example).
Sie wird nicht in den Stack-Ordner kopiert oder versioniert. Das
Datenbankpasswort in `SECRET__...__DATABASE_URL` muss URL-kodiert sein; der
separate PostgreSQL-Wert bleibt das unveränderte Passwort.

Das Image in [`deploy/docker-compose.yml`](deploy/docker-compose.yml) ist auf
`ghcr.io/hartmannlight/mensa-am-adenauerring:beta` eingestellt. Für
reproduzierbare Produktion sollte dieser Wert vor dem Rollout auf den
veröffentlichten Image-Digest geändert werden. Die konkreten
Bereitstellungsschritte stehen in [`OPERATIONS.md`](OPERATIONS.md).

Für einen lokalen Image-Build ohne Produktions-Stack:

```powershell
docker build --tag mensa-adenauerring:local .
docker run --rm mensa-adenauerring:local python -m mensa_bot.smoke
```

Die Anwendung selbst akzeptiert weiterhin die folgenden Image-Variablen. Im
Produktions-Compose werden sie aus den gleichnamigen
`CONFIG__MENSA_ADENAUERRING__...`-Werten abgebildet:

| Image-Variable | Standard |
|---|---|
| `TIMEZONE` | `Europe/Berlin` |
| `DAILY_POST_TIME` | `09:30` |
| `CLOSE_TIME` | `15:00` |
| `REFRESH_INTERVAL_SECONDS` | `900` |
| `REFRESH_FUTURE_WEEKDAYS` | `5` |
| `TRACKED_MESSAGE_TTL_DAYS` | `30` |
| `REQUEST_TIMEOUT_SECONDS` | `20` |
| `PRICE_GROUP` | `student` |
| `MENSA_API_URL` | `https://api.mensa-ka.de/` |
| `MENSA_CANTEEN_ID` | Mensa am Adenauerring |
| `STANDARD_LINE_IDS` | bekannte Linie-1–6- und Pizza-UUIDs |
| `EMBED_COLOR_*` | statusabhängige Hex-Farben |
| `EMOJI_*` | Buttons und Bewertungsstern |
| `LOG_FORMAT` | `json` (alternativ `text`) |
| `LOG_INCLUDE_SOURCE` | `false` |
| `METRICS_ENABLED` | `true` |
| `METRICS_BIND_ADDRESS` | `0.0.0.0` |
| `METRICS_PORT` | `9091` |

## Logging, Metriken und Alarmierung

Der Bot schreibt standardmäßig ein JSON-Objekt pro Logzeile nach stdout. Wichtige
Ereignisse besitzen ein stabiles `event`-Feld; Discord-Interaktionen können über
`correlation_id`, `user_id`, `guild_id`, `channel_id` und `message_id`
nachvollzogen werden. Secrets werden nicht als Log-Felder verwendet. Für lokale
Entwicklung kann `LOG_FORMAT=text` gesetzt werden.

Der interne HTTP-Server stellt bereit:

- `GET /metrics`: Prometheus-Format
- `GET /health/live`: Prozess läuft
- `GET /health/ready`: Discord, Datenbank, Scheduler und Channel-Rechte sind bereit

Compose veröffentlicht Port 9091 nicht auf dem Host. Prometheus erreicht den
Bot über `bot:9091` im gemeinsamen Netzwerk `monitoring`. Ein Scrape-Beispiel
liegt in `deploy/configs/prometheus-scrape.example.yml`, die fertigen
Alert-Regeln in `deploy/configs/prometheus-rules.yml`. Die Regeln decken
unter anderem Prozessausfall, fehlende Readiness, API-Stale-Daten,
Cache-Fallbacks, Datenbankfehler, einen blockierten Refresh-Job, fehlende
Tagesposts, Discord-Verbindungsprobleme und hohe Gateway-Latenz ab.

Nach dem Kopieren der Regeln in das Prometheus-Regelverzeichnis muss Prometheus
neu geladen werden. Alertmanager-Routing und Empfänger bleiben Host-spezifisch
und werden deshalb nicht von diesem Compose-Stack verwaltet.

Nützliche erste PromQL-Abfragen:

```promql
rate(mensa_api_requests_total{outcome="error"}[15m])
histogram_quantile(0.95, sum by (le, operation) (rate(mensa_api_request_duration_seconds_bucket[15m])))
time() - mensa_api_last_success_timestamp_seconds
increase(mensa_exceptions_total[1h])
mensa_public_post_due
```

## Wrapper verwenden

Synchron:

```python
from datetime import date
from mensa_ka import MensaApiClient

with MensaApiClient() as client:
    snapshot = client.fetch_day(date.today())
```

Asynchron:

```python
from datetime import date
from mensa_ka import AsyncMensaApiClient

async with AsyncMensaApiClient() as client:
    today, tomorrow = await client.fetch_days((date.today(), date.today()))
```

Beide Clients bieten außerdem `get_canteens`, `get_canteen`, `get_meal`,
`api_version` und `auth_info`. Netzwerkfehler sowie `429`/`5xx` werden mit
exponentiellem Backoff wiederholt. Ein `httpx`-Transport kann für Tests
injiziert werden.

CLI-Diagnose:

```powershell
mensa-ka fetch
```

## Entwicklung

```powershell
python -m uv sync --locked --extra dev
python -m uv run --locked ruff format --check .
python -m uv run --locked ruff check .
python -m uv run --locked pyright
python -m uv run --locked pytest
docker compose config
```

`uv.lock` ist die verbindliche Abhängigkeitsauflösung für Entwicklung, CI und
Container-Build. Normale CI-Läufe aktualisieren keine Abhängigkeiten.

## Security- und Release-Automation

Renovate verwaltet Python-, Docker- und GitHub-Action-Updates. Pull Requests
durchlaufen gelockte Tests, Format/Lint, Typecheck, Coverage, Alembic gegen
PostgreSQL, Container-Smoke-Test, Dependency Review und CodeQL. Basisimages und
Actions sind über vollständige Digests beziehungsweise Commit-SHAs gepinnt.

Pull Requests gegen `beta` durchlaufen das wiederverwendbare Quality-Gate.
Ein Push auf `beta` veröffentlicht erst dann ein Image, wenn dieselben Tests,
Migrationen und Container-Smoke-Tests sowie der Trivy-Image-Scan erfolgreich
waren. Dabei werden zuerst der unveränderliche Tag `sha-<commit>` und danach
der bewegliche Tag `beta` nach
`ghcr.io/hartmannlight/mensa-am-adenauerring` gepusht. Eine CycloneDX-SBOM und
die vollständigen Scan-Ergebnisse bleiben 30 Tage als Workflow-Artefakte
erhalten.

Die bisherige Anwendung liegt weiterhin auf dem GitHub-Default-Branch
`master`; der Neubau wird auf `beta` entwickelt. Zeitgesteuerte GitHub
Workflows laufen erst automatisch, nachdem `beta` beim kontrollierten Cutover
zum Default-Branch gemacht wurde. Bis dahin kann der Candidate-Scan manuell
gestartet werden; jeder Beta-Publish enthält unabhängig davon sein eigenes
Security-Gate.

- [Security-/Release-Policy](docs/SECURITY_RELEASE_POLICY.md)
- [Manuelle GitHub-Einrichtung](docs/MANUAL_GITHUB_SETUP.md)
- [Rollback](docs/ROLLBACK.md)
- [Aktuelle Container-Funde](docs/SECURITY_FINDINGS.md)
- [Sicherheitsmeldungen](SECURITY.md)

Migrationen:

```powershell
alembic upgrade head
alembic revision --autogenerate -m "beschreibung"
```

Live-API-Tests sind nicht Bestandteil der normalen Unit-Tests. Discord wird in
den Tests nicht kontaktiert.

## Abgrenzung zum Altprojekt

Das frühere Projekt
[`Hartmannlight/Mensa-am-Adenauerring`](https://github.com/Hartmannlight/Mensa-am-Adenauerring)
bezog Daten per HTML-Scraping und hielt die letzte automatische Nachricht nur
im Arbeitsspeicher. Diese Version verwendet ausschließlich GraphQL und
persistiert API-Snapshots sowie Discord-Nachrichtenzustände in PostgreSQL.

Nicht implementiert sind API-Mutationen, Bewertungen, Bild-Uploads,
Admin-Kommandos und ein selbst berechneter Nutri-Score.
