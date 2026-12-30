# Mensa am Adenauerring

Produktiver Stack für den Discord-Bot. Dieser Ordner ist vollständig nach
`/opt/docker/apps/mensa-adenauerring/` zu übernehmen.

Voraussetzungen:

- externes Docker-Netzwerk `monitoring`;
- drei getrennte Secret-Dateien
  `/opt/docker/shared/secrets/mensa-adenauerring*.env`;
- veröffentlichtes Bot-Image; für Produktion in `docker-compose.yml` per
  Digest pinnen.

Der Stack veröffentlicht keine Host-Ports. Prometheus erreicht den Bot im
Netzwerk `monitoring` unter `bot:9091`. PostgreSQL ist ausschließlich im
stackinternen Netzwerk erreichbar. Alle Services sind bewusst von
automatischen Watchtower-Updates ausgenommen, damit Image- und
Datenbankmigration gemeinsam ausgerollt werden.

Rollout:

```bash
docker compose config --quiet
docker compose pull
docker compose up -d
docker compose ps
docker compose logs --since 10m migrate bot
```

Der Service `migrate` muss erfolgreich mit Exit-Code 0 enden; danach muss
`bot` den Zustand `healthy` erreichen.
