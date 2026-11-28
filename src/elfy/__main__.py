"""Start Elfy: ``python -m elfy`` (or ``elfy`` after installation)."""

from __future__ import annotations

import logging
import sys

from elfy.config import load_config
from elfy.db.database import run_migrations
from elfy.texts import Texts


def main() -> None:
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

    from elfy.bot.client import Elfy

    bot = Elfy(config, texts)
    bot.run(config.token, log_handler=None)


if __name__ == "__main__":
    main()
