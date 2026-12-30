# Produktionsbetrieb

## Einmalige Vorbereitung

1. Das externe Docker-Netzwerk muss bereits zentral vorhanden sein:

   ```bash
   docker network inspect monitoring
   ```

2. Der Inhalt von `deploy/` wird nach
   `/opt/docker/apps/mensa-adenauerring/` kopiert. Der Zielordner enthält
   ausschließlich diese Stack-Dateien:

   ```text
   /opt/docker/apps/mensa-adenauerring/
   ├── configs/
   │   ├── prometheus-rules.yml
   │   └── prometheus-scrape.example.yml
   ├── export_logs.py
   ├── docker-compose.yml
   └── README.md
   ```

3. Alle drei Vorlagen `docs/mensa-adenauerring*.env.example` ohne die Endung
   `.example` nach `/opt/docker/shared/secrets/` kopieren. Für die Aufteilung
   siehe [Umstieg](docs/UMSTIEG.md). Dateirechte auf den Betriebsbenutzer begrenzen.

4. Vor dem Kopieren in `deploy/docker-compose.yml` das Bot-Image auf den
   veröffentlichten,
   verifizierten Digest pinnen:

   ```yaml
   image: ghcr.io/hartmannlight/mensa-am-adenauerring@sha256:DIGEST
   ```

## Rollout

Im Stack-Ordner:

```bash
docker compose config --quiet
docker compose pull
docker compose up -d
docker compose ps
docker compose logs --since 10m migrate bot
```

Der einmalige Service `migrate` muss erfolgreich mit Exit-Code 0 enden. Der
Bot muss anschließend `healthy` werden. PostgreSQL und Bot erhalten keine
Host-Ports.

## Monitoring einbinden

Die Prometheus-Konfiguration muss das Scrape-Beispiel aus `configs/` übernehmen
und die Regeldatei laden. Prometheus muss ebenfalls mit dem externen Netzwerk
`monitoring` verbunden sein. Nach der dateibasierten Änderung Prometheus mit
dem zentral vorgesehenen Verfahren neu laden.

## Konfigurationsänderungen

Nach einer Änderung an
`/opt/docker/shared/secrets/mensa-adenauerring*.env`:

```bash
docker compose run --rm migrate
docker compose up -d --force-recreate postgres bot
docker compose ps
```

Änderungen an Datenbankname, Datenbankbenutzer oder Datenbankpasswort ändern
keine bereits initialisierte PostgreSQL-Datenbank. Solche Änderungen benötigen
einen separaten Migrations- und Backup-Plan.

## Rollback

Das Bot-Image auf den vorherigen bekannten Digest zurücksetzen und anschließend
gezielt neu erstellen:

```bash
docker compose pull bot migrate
docker compose up -d --no-deps bot
docker compose ps
docker compose logs --since 10m bot
```

Ein Image-Rollback führt keine Datenbankmigration zurück. Weitere
Sicherheitsanforderungen stehen in `docs/ROLLBACK.md`.
