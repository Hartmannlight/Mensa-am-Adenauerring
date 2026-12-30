# Discord Mensa Bot

Ein Discord-Bot, der über das Angebot der Mensa am Adenauerring am KIT informiert.
Montags bis freitags postet er um 9:30 Uhr den Speiseplan und aktualisiert ihn im Laufe des Tages.
Hat die Mensa geschlossen, wird nichts gepostet.

Wenn du den Speiseplan auf deinem Server haben möchtest, kannst du einfach den
Ankündigungskanal auf dem KIT Mathe-Info-Server abonnieren.

## Befehle

### `/mensa`

Zeigt den aktuellen Speiseplan an. Mit **Zurück** und **Weiter** kannst du dir auch
das Angebot anderer Tage ansehen.

Unter **Details** findest du zu den einzelnen Gerichten unter anderem die Beilagen,
Nährwerte und Allergene. Pizza und Salate findest du unter **[pizza]werk**,
die übrigen Ausgaben unter **Mehr**.

Über **Vegan** kannst du auch „Vegetarisch“ oder „Ohne Schwein“ auswählen.
Die Auswahl siehst nur du.

## Aufsetzen

Wenn du den Bot selbst betreiben möchtest, findest du im Ordner [deploy](deploy/)
eine [Docker-Compose-Datei](deploy/docker-compose.yml). PostgreSQL ist dabei.

Du brauchst einen Bot-Token aus dem [Discord Developer Portal](https://discord.com/developers/applications),
die ID deines Servers und für die täglichen Nachrichten die ID eines Ankündigungskanals.
Wie du den Bot einrichtest, steht in der [Anleitung](OPERATIONS.md).

Falls du noch die alte Version mit `/mensa embed` verwendest, lies dir vorher die
[Hinweise zum Umstieg](docs/UMSTIEG.md) durch.

## Entwickeln

Mit `uv sync --locked --extra dev` installierst du die Abhängigkeiten.
Die Tests kannst du mit `uv run --extra dev pytest` ausführen.

Mehr zur Konfiguration und zur Verwendung der API in Python findest du
[in der technischen Dokumentation](docs/TECHNIK.md).

## Danke

Vielen Dank an [Mensa-KA](https://github.com/kronos-et-al/MensaApp) für die API und die Fotos!

## Lizenz

Der Quellcode steht unter der [MIT-Lizenz](LICENSE).
