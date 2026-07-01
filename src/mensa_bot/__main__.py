"""Executable entry point."""

from __future__ import annotations

from .bot import MensaBot
from .config import Settings
from .observability import configure_logging


def main() -> None:
    settings = Settings()  # pyright: ignore[reportCallIssue]
    configure_logging(settings)
    bot = MensaBot(settings)
    bot.run(settings.discord_token.get_secret_value(), log_handler=None)


if __name__ == "__main__":
    main()
