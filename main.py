"""
Entry point for Moonsight — Telegram smart wallet tracker bot.

Starts the Telegram bot (polling) and the on-chain tracker loop as concurrent
asyncio tasks. Both share the same event loop via python-telegram-bot's
Application runner.
"""

import asyncio
import logging

from telegram.ext import Application, CommandHandler

import storage
from bot_handlers import (
    cmd_add,
    cmd_help,
    cmd_list,
    cmd_remove,
    cmd_start,
    cmd_status,
    cmd_subscribe,
    cmd_unsubscribe,
)
from config import TELEGRAM_BOT_TOKEN
from tracker import tracker_loop

logging.basicConfig(
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    level=logging.INFO,
)
log = logging.getLogger(__name__)


async def post_init(application: Application) -> None:
    """Called once after the Application is initialised, before polling starts."""
    await storage.init_db()
    log.info("Database initialised.")

    # Launch the tracker loop as a background task bound to the bot
    asyncio.create_task(tracker_loop(application.bot), name="tracker")
    log.info("Tracker loop scheduled.")


def build_application() -> Application:
    app = (
        Application.builder()
        .token(TELEGRAM_BOT_TOKEN)
        .post_init(post_init)
        .build()
    )

    app.add_handler(CommandHandler("start", cmd_start))
    app.add_handler(CommandHandler("help", cmd_help))
    app.add_handler(CommandHandler("subscribe", cmd_subscribe))
    app.add_handler(CommandHandler("unsubscribe", cmd_unsubscribe))
    app.add_handler(CommandHandler("add", cmd_add))
    app.add_handler(CommandHandler("remove", cmd_remove))
    app.add_handler(CommandHandler("list", cmd_list))
    app.add_handler(CommandHandler("status", cmd_status))

    return app


def main() -> None:
    log.info("Starting Moonsight...")
    app = build_application()
    # run_polling blocks until interrupted; the tracker loop runs inside the same loop
    app.run_polling(drop_pending_updates=True)


if __name__ == "__main__":
    main()
