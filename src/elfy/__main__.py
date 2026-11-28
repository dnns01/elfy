"""Start Elfy: ``python -m elfy`` (or ``elfy`` after installation)."""

from __future__ import annotations

import logging
import signal
import sys

from elfy.config import load_config
from elfy.db.database import run_migrations
from elfy.texts import Texts


def _stop(_signal: int, _frame: object) -> None:
    # discord.py shuts down cleanly on KeyboardInterrupt; "docker stop" sends SIGTERM.
    raise KeyboardInterrupt


def main() -> None:
    signal.signal(signal.SIGTERM, _stop)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-8s %(name)s: %(message)s")
    logging.getLogger("discord.http").setLevel(logging.WARNING)

    try:
        config = load_config()
    except FileNotFoundError as error:
        sys.exit(f"Datei nicht gefunden: {error.filename} (siehe README, Abschnitt „Installieren und starten“).")
    except (KeyError, ValueError) as error:
        sys.exit(f"Fehler in der Konfiguration: {error}")
    if not config.token:
        sys.exit("DISCORD_TOKEN ist nicht gesetzt (Umgebungsvariable oder .env-Datei).")

    run_migrations(config.database_url)
    try:
        texts = Texts.load(config.texts_path)
    except FileNotFoundError:
        sys.exit(f"Textdatei nicht gefunden: {config.texts_path}")

    import discord

    from elfy.bot.client import Elfy

    bot = Elfy(config, texts)
    try:
        bot.run(config.token, log_handler=None)
    except discord.LoginFailure:
        sys.exit("Anmeldung bei Discord fehlgeschlagen: DISCORD_TOKEN ist ungültig.")


if __name__ == "__main__":
    main()
