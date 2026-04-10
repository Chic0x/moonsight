"""
Telegram bot command handlers.

Commands:
  /start          — welcome + registration
  /help           — list all commands
  /subscribe      — receive alerts in this chat
  /unsubscribe    — stop receiving alerts
  /add <address> [chain] [label] [type]  — track a wallet
  /remove <address> [chain]             — stop tracking
  /list [chain]   — show tracked wallets
  /status         — bot + tracker health
"""

import logging
from typing import TYPE_CHECKING

from telegram import Update
from telegram.constants import ParseMode
from telegram.ext import ContextTypes

import storage
from chains import CHAINS
from config import ALLOWED_CHAT_IDS

if TYPE_CHECKING:
    pass  # avoid circular imports

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Auth guard
# ---------------------------------------------------------------------------

def _is_allowed(update: Update) -> bool:
    if not ALLOWED_CHAT_IDS:
        return True
    return update.effective_chat.id in ALLOWED_CHAT_IDS


def _auth_error() -> str:
    return "⛔ You are not authorised to use this bot."


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _chain_list() -> str:
    return ", ".join(f"<code>{c}</code>" for c in CHAINS)


def _validate_chain(chain: str) -> bool:
    return chain.lower() in CHAINS


def _validate_address(address: str) -> bool:
    """Basic Ethereum-style address validation (0x + 40 hex chars)."""
    import re
    return bool(re.fullmatch(r"0x[0-9a-fA-F]{40}", address))


# ---------------------------------------------------------------------------
# Handlers
# ---------------------------------------------------------------------------

async def cmd_start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_allowed(update):
        await update.message.reply_text(_auth_error())
        return

    text = (
        "👁️ <b>Moonsight</b> — Smart Wallet Tracker\n\n"
        "I monitor tracked wallets and deployers on-chain and alert you when "
        "they make interesting buys.\n\n"
        "Use /subscribe to start receiving alerts in this chat, "
        "then /add to add your first wallet.\n\n"
        "Type /help for the full command list."
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)


async def cmd_help(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_allowed(update):
        await update.message.reply_text(_auth_error())
        return

    text = (
        "<b>Commands</b>\n\n"
        "/subscribe — receive alerts in this chat\n"
        "/unsubscribe — stop alerts in this chat\n\n"
        "/add <code>&lt;address&gt; [chain] [label] [type]</code>\n"
        "  Add a wallet to track.\n"
        f"  chain: one of {_chain_list()} (default: <code>eth</code>)\n"
        "  type:  <code>smart_money</code> | <code>deployer</code> (default: <code>smart_money</code>)\n"
        "  Example: <code>/add 0xabc...123 eth MyWallet deployer</code>\n\n"
        "/remove <code>&lt;address&gt; [chain]</code>\n"
        "  Stop tracking a wallet.\n\n"
        "/list [chain] — list tracked wallets\n"
        "/status — show bot status\n"
        "/help — show this message"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)


async def cmd_subscribe(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_allowed(update):
        await update.message.reply_text(_auth_error())
        return

    chat_id = update.effective_chat.id
    added = await storage.add_alert_chat(chat_id)
    if added:
        await update.message.reply_text(
            "✅ This chat will now receive buy alerts.",
            parse_mode=ParseMode.HTML,
        )
    else:
        await update.message.reply_text(
            "ℹ️ This chat is already subscribed to alerts.",
        )


async def cmd_unsubscribe(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_allowed(update):
        await update.message.reply_text(_auth_error())
        return

    chat_id = update.effective_chat.id
    removed = await storage.remove_alert_chat(chat_id)
    if removed:
        await update.message.reply_text("🔕 Alerts disabled for this chat.")
    else:
        await update.message.reply_text("ℹ️ This chat was not subscribed.")


async def cmd_add(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_allowed(update):
        await update.message.reply_text(_auth_error())
        return

    args = context.args or []
    if not args:
        await update.message.reply_text(
            "Usage: /add <code>&lt;address&gt; [chain] [label] [type]</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    address = args[0]
    chain = args[1].lower() if len(args) > 1 else "eth"
    label = args[2] if len(args) > 2 else ""
    wallet_type = args[3].lower() if len(args) > 3 else "smart_money"

    if not _validate_address(address):
        await update.message.reply_text(
            "❌ Invalid address. Must be a 0x-prefixed 40-character hex string."
        )
        return

    if not _validate_chain(chain):
        await update.message.reply_text(
            f"❌ Unknown chain <code>{chain}</code>. Available: {_chain_list()}",
            parse_mode=ParseMode.HTML,
        )
        return

    if wallet_type not in ("smart_money", "deployer"):
        await update.message.reply_text(
            "❌ Type must be <code>smart_money</code> or <code>deployer</code>.",
            parse_mode=ParseMode.HTML,
        )
        return

    added = await storage.add_wallet(address, chain, label, wallet_type)
    chain_name = CHAINS[chain]["name"]
    type_emoji = "🤖" if wallet_type == "deployer" else "🧠"
    label_str = f" ({label})" if label else ""

    if added:
        await update.message.reply_text(
            f"✅ Now tracking {type_emoji} <code>{address}</code>{label_str} on {chain_name}.",
            parse_mode=ParseMode.HTML,
        )
    else:
        await update.message.reply_text(
            f"ℹ️ <code>{address}</code> on {chain_name} is already being tracked (re-activated if it was paused).",
            parse_mode=ParseMode.HTML,
        )


async def cmd_remove(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_allowed(update):
        await update.message.reply_text(_auth_error())
        return

    args = context.args or []
    if not args:
        await update.message.reply_text(
            "Usage: /remove <code>&lt;address&gt; [chain]</code>",
            parse_mode=ParseMode.HTML,
        )
        return

    address = args[0]
    chain = args[1].lower() if len(args) > 1 else "eth"

    if not _validate_address(address):
        await update.message.reply_text("❌ Invalid address format.")
        return

    if not _validate_chain(chain):
        await update.message.reply_text(
            f"❌ Unknown chain <code>{chain}</code>.",
            parse_mode=ParseMode.HTML,
        )
        return

    removed = await storage.remove_wallet(address, chain)
    chain_name = CHAINS[chain]["name"]
    if removed:
        await update.message.reply_text(
            f"🗑️ Removed <code>{address}</code> from {chain_name} tracking.",
            parse_mode=ParseMode.HTML,
        )
    else:
        await update.message.reply_text(
            f"ℹ️ <code>{address}</code> was not found in the {chain_name} watchlist.",
            parse_mode=ParseMode.HTML,
        )


async def cmd_list(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_allowed(update):
        await update.message.reply_text(_auth_error())
        return

    args = context.args or []
    chain_filter = args[0].lower() if args else None

    if chain_filter and not _validate_chain(chain_filter):
        await update.message.reply_text(
            f"❌ Unknown chain <code>{chain_filter}</code>.",
            parse_mode=ParseMode.HTML,
        )
        return

    wallets = await storage.list_wallets(chain=chain_filter)
    if not wallets:
        await update.message.reply_text("📭 No wallets tracked yet. Use /add to add one.")
        return

    # Group by chain
    by_chain: dict[str, list[dict]] = {}
    for w in wallets:
        by_chain.setdefault(w["chain"], []).append(w)

    lines = ["<b>Tracked Wallets</b>\n"]
    for chain, entries in by_chain.items():
        chain_name = CHAINS[chain]["name"]
        lines.append(f"<b>{chain_name}</b>")
        for w in entries:
            type_emoji = "🤖" if w["wallet_type"] == "deployer" else "🧠"
            label = f" {w['label']}" if w["label"] else ""
            lines.append(f"  {type_emoji} <code>{w['address']}</code>{label}")
        lines.append("")

    await update.message.reply_text(
        "\n".join(lines).strip(),
        parse_mode=ParseMode.HTML,
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if not _is_allowed(update):
        await update.message.reply_text(_auth_error())
        return

    from config import ACTIVE_CHAINS, MIN_BUY_USD, POLL_INTERVAL

    wallets = await storage.list_wallets()
    alert_chats = await storage.get_alert_chats()
    chat_id = update.effective_chat.id
    subscribed = chat_id in alert_chats

    deployers = sum(1 for w in wallets if w["wallet_type"] == "deployer")
    smart = len(wallets) - deployers

    text = (
        "👁️ <b>Moonsight Status</b>\n\n"
        f"Chains:        <code>{', '.join(ACTIVE_CHAINS)}</code>\n"
        f"Wallets:       <code>{smart} smart money</code>\n"
        f"Deployers:     <code>{deployers}</code>\n"
        f"Alert chats:   <code>{len(alert_chats)}</code>\n"
        f"Min buy:       <code>${MIN_BUY_USD:,.0f}</code>\n"
        f"Poll interval: <code>{POLL_INTERVAL}s</code>\n\n"
        f"This chat:     {'✅ subscribed' if subscribed else '🔕 not subscribed'}"
    )
    await update.message.reply_text(text, parse_mode=ParseMode.HTML)
