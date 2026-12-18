import os

from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).with_name(".env"))


def positive_int(name: str, default: int) -> int:
    value = int(os.getenv(name) or default)
    if value < 1:
        raise ValueError(f"{name} must be a positive integer")
    return value


class Settings:
    default_prefix = os.getenv("BOT_PREFIX", "").strip() or ";"
    db_path = os.getenv("DB_PATH") or "data/sqlite/main.db"
    relay_queue_size = positive_int("RELAY_QUEUE_SIZE", 50)
    relay_concurrency = positive_int("RELAY_CONCURRENCY", 8)

    # Module names relative to the features package.
    features: list[str] = [
        "anon",
        "developer",
    ]


class Color:
    default = 0x2F3136


class Emoji:
    class Context:
        success = "👌"
        error = "👎"
        warning = "⚠️"
