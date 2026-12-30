# Mensa am Adenauerring Discord Bot

Neuentwicklung des Discord-Bots für den Speiseplan der Mensa am Adenauerring.
Die Daten stammen ausschließlich aus der öffentlichen GraphQL-API
[`api.mensa-ka.de`](https://api.mensa-ka.de/); ein HTML-Scraper wird nicht mehr
benötigt.

[Umstieg, Discord-Rechte und Abnahme](docs/UMSTIEG.md)

## Funktionen

- genau ein Slash Command: `/mensa`
- Discord Components V2 für Speisepläne und private Detailansichten
- Navigation über Werktage und klarer Heute-/Vergangen-/Geschlossen-Status
- Kompakte Übersicht der Hauptlinien mit Studierendenpreisen
- Details, [pizza]werk, Mehr und Vegan öffnen private Ansichten
- Ernährungsauswahl über das private Dropdown unter Vegan
- nur bei `/mensa` zusätzlich Zurück, Heute und Weiter für den Ersteller
- automatische Tagesposts mit optionaler Veröffentlichung im Ankündigungskanal
- datenabhängige Updates und separater Statuswechsel um 15:00 Uhr
- Sync- und Async-Python-Wrapper für die vollständige API

## Aktualisierung und Lebensdauer

Alle 15 Minuten prüft der Bot heute und die nächsten fünf Werktage (Mo–Fr).
Nur sichtbare Änderungen lösen eine Bearbeitung aus. „Stand“ zeigt den
Abrufzeitpunkt der zuletzt angezeigten Daten in der konfigurierten Zeitzone.
Um 15 Uhr prüft der Bot zusätzlich den Ausgabestatus. Manuell gesendete
Archivvorschauen werden nicht automatisch bearbeitet.

Die vier Aktionen des Tagesposts funktionieren über ihre datierten IDs auch
nach einem Neustart, sofern der Bot läuft und Daten verfügbar sind. Die
Dropdowns privater Antworten verfallen nach zehn Minuten Inaktivität oder
einem Neustart. Über den ursprünglichen Button lässt sich die Ansicht neu öffnen.
Für persönliche Nachrichten entfernt der stündliche Aufräumjob nach
`TRACKED_MESSAGE_TTL_DAYS` (Standard 30 Tage) die gespeicherten Zustände
und versucht, die Bedienelemente zu entfernen. Die Nachricht bleibt erhalten.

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
- drei getrennte Raw-Env-Dateien unter `/opt/docker/shared/secrets/`;
- explizite Abbildung von `SECRET__...` und `CONFIG__...` auf die vom Image
  erwarteten Variablen;
- explizite Watchtower-Entscheidung für jeden Service.

Die drei Vorlagen `docs/mensa-adenauerring*.env.example` ohne die Endung
`.example` ablegen und nur für den Betriebsbenutzer lesbar machen. Das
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
| `PUBLIC_POSTS_ENABLED` | `true`, für reine Slash-Command-Tests `false` |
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
| `EMBED_COLOR_*` | statusabhängige Hex-Farben |
| `EMOJI_*` | Buttons und Bewertungsstern |
| `LOG_FORMAT` | `json` (alternativ `text`) |
| `LOG_INCLUDE_SOURCE` | `false` |
| `METRICS_ENABLED` | `true` |
| `METRICS_BIND_ADDRESS` | `0.0.0.0` |
| `METRICS_PORT` | `9091` |

## Logging, Metriken und Alarmierung

Der Bot schreibt JSON nach stdout. Über einen Docker-Logsammler wie Vector oder
Grafana Alloy die Zeilen unverändert nach Loki schicken. In Grafana die
Loki-Datenquelle auswählen und beispielsweise mit diesem LogQL-Ausdruck suchen
(das Label `service_name` im Sammler setzen):

```logql
{service_name="mensa-bot"} | json | level=~"WARNING|ERROR|CRITICAL"
```

Die Felder `event`, `interaction_id`, `message_id` und `channel_id` bei Bedarf
aus dem JSON lesen. IDs nicht als Loki-Labels verwenden. Rohlogs können
Discord-IDs und Tracebacks enthalten. Für die Weitergabe nur eine Auswahl
technischer Felder aus Warnungen und Fehlern exportieren und vor Versand prüfen:

```bash
cd deploy
docker compose logs --no-log-prefix --since 24h bot | python3 export_logs.py > bericht.jsonl
```

### Moderation

Bei `/mensa` steht ein klickbarer Nutzerverweis über dem Speiseplan. Erwähnungen
und Benachrichtigungen sind unterdrückt. Es gibt keine eigene Aufrufsperre.
Optional im Bot-Secret `SECRET__MENSA_ADENAUERRING__MODERATION_WEBHOOK_URL`
setzen (direkt im Image `MODERATION_WEBHOOK_URL`). Nur einen Webhook eines
privaten Moderationskanals verwenden. Leer lassen deaktiviert diese Funktion.

Bei mindestens zehn erfolgreichen Aufrufen pro Nutzer innerhalb von 60 Sekunden
meldet der Bot den Nutzer und einen Link zur letzten Nachricht, höchstens einmal
in zehn Minuten pro Nutzer. Die Zähler liegen im Arbeitsspeicher. Bei gleichzeitig
auftretenden Serien können Meldungen entfallen. Kein Versand technischer Logs.
Bei abgelehntem Webhook (4xx außer 429) bleibt der Versand bis zum Neustart aus.
Aufbewahrung und Zugriffsrechte im Moderationskanal separat festlegen.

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

Pull Requests gegen `beta` und `master` durchlaufen das Quality-Gate.
Pushes auf beide Branches veröffentlichen nach Tests und Trivy-Prüfung
`ghcr.io/hartmannlight/mensa-am-adenauerring:sha-<commit>`. Nur `beta`
aktualisiert zusätzlich den gleichnamigen Tag. Für Produktion den Digest
festlegen. Ein Build startet kein Deployment. Der wöchentliche Scan läuft
nach dem Merge auf dem Default-Branch `master`.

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
