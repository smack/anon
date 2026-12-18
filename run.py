import logging
import os
import sys

from logging.handlers import RotatingFileHandler
from os.path import dirname, join

# importing the bot loads config, and with it .env
from bot import Bot

LOGS = join(dirname(__file__), "logs")


def setup_logging() -> None:
    os.makedirs(LOGS, exist_ok=True)

    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO").upper(),
        format="%(asctime)s - %(levelname)s - %(name)s - %(message)s",
        handlers=[
            # a few files that replace each other, instead of one that grows
            RotatingFileHandler(
                join(LOGS, "bot.log"),
                maxBytes=10 * 1024 * 1024,
                backupCount=5,
                encoding="utf-8",
            ),
            logging.StreamHandler(),
        ],
    )


if __name__ == "__main__":
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        sys.exit("BOT_TOKEN is missing from .env")

    setup_logging()
    Bot().run(token, log_handler=None)
