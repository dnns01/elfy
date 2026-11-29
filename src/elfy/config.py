"""Loading of the bot configuration (config/config.json + environment variables)."""

from __future__ import annotations

import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DEFAULT_CONFIG_PATH = Path("config/config.json")
DEFAULT_TEXTS_PATH = Path("config/texts.json")
DEFAULT_DATABASE_URL = "sqlite+aiosqlite:///data/elfy.sqlite"

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Config:
    token: str
    database_url: str
    texts_path: Path
    timezone: ZoneInfo
    max_message_length: int
    max_user_exclusions: int
    registration_reminder_hours: float
    """How long before the registration deadline the reminder is sent; 0 disables it."""
    moderation_channel_id: int
    moderation_role_id: int
    allowed_countries: tuple[str, ...]

    @property
    def max_short_message_length(self) -> int:
        return self.max_message_length // 2

    def normalise_country(self, value: str) -> str | None:
        """Return the configured spelling of a country, or None if it is not allowed."""
        lowered = value.strip().casefold()
        for country in self.allowed_countries:
            if country.casefold() == lowered:
                return country
        return None

    def to_datetime(self, unix_time: int) -> datetime:
        return datetime.fromtimestamp(unix_time, tz=self.timezone)

    @classmethod
    def from_dict(cls, data: dict, *, token: str, database_url: str) -> Config:
        if "currentEvent" in data or "eventHistory" in data:
            # Events used to be configured here; they are now created with /orga event-anlegen.
            log.warning("config: 'currentEvent' and 'eventHistory' are ignored. Events are managed with /orga event-anlegen.")

        countries = tuple(str(c) for c in data.get("allowedCountries", []))
        if not countries:
            raise ValueError("config: 'allowedCountries' must contain at least one country.")
        if len(countries) > 25:
            raise ValueError("config: Discord select menus allow at most 25 countries.")

        return cls(
            token=token,
            database_url=database_url,
            texts_path=Path(str(data.get("textsFile", DEFAULT_TEXTS_PATH))),
            timezone=ZoneInfo(str(data.get("timezone", "Europe/Berlin"))),
            max_message_length=int(data.get("maxMessageLength", 2000)),
            max_user_exclusions=int(data.get("maxUserExclusions", 3)),
            registration_reminder_hours=float(data.get("registrationReminderHours", 24)),
            moderation_channel_id=int(data["moderationChannelId"]),
            moderation_role_id=int(data["moderationRoleId"]),
            allowed_countries=countries,
        )


def load_config(path: Path | None = None) -> Config:
    """Load the config file and the secrets from the environment (a .env file is read if present)."""
    from dotenv import load_dotenv

    load_dotenv()

    config_path = path or Path(os.environ.get("ELFY_CONFIG", DEFAULT_CONFIG_PATH))
    data = json.loads(config_path.read_text(encoding="utf-8"))

    token = os.environ.get("DISCORD_TOKEN", "")
    database_url = os.environ.get("ELFY_DATABASE_URL", DEFAULT_DATABASE_URL)

    return Config.from_dict(data, token=token, database_url=database_url)
