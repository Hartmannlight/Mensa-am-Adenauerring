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

Erstelle im [Discord Developer Portal](https://discord.com/developers/applications)
einen Bot und lade ihn auf deinen Server ein. Im Ankündigungskanal braucht er die
Rechte, den Kanal zu sehen, Nachrichten zu senden, Links einzubetten und den
Nachrichtenverlauf zu lesen.

Lege neben der [compose.yaml](compose.yaml) eine Datei namens `.env` an.

```dotenv
DISCORD_TOKEN=
DISCORD_GUILD_ID=
PUBLIC_CHANNEL_ID=
POSTGRES_PASSWORD=
```

Trage den Bot-Token, die IDs von Server und Ankündigungskanal und ein zufälliges
Datenbankpasswort ein. Mit `openssl rand -hex 32` kannst du ein passendes Passwort
erzeugen. Verwende für das Passwort nur Buchstaben und Ziffern, da es Teil der
Datenbank-URL ist.

Starte den Bot mit `docker compose up -d --build`. PostgreSQL wird mitgestartet.
Wenn du nur `/mensa` nutzen möchtest, ergänze vorher `PUBLIC_POSTS_ENABLED=false`
in der `.env`. Als `PUBLIC_CHANNEL_ID` kannst du dann die ID eines Textkanals angeben.

## Entwickeln

Mit `uv sync --locked --extra dev` installierst du die Abhängigkeiten.
Die Tests kannst du mit `uv run --extra dev pytest` ausführen.

## Danke

Vielen Dank an [Mensa-KA](https://github.com/kronos-et-al/MensaApp) für die API und die Fotos!

## Lizenz

Der Quellcode steht unter der [MIT-Lizenz](LICENSE).
