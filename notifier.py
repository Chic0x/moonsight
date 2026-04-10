"""
Formats BuyEvent / DeployEvent data into Telegram HTML messages
and dispatches them to all registered alert chats.
"""

import logging
from datetime import datetime, timezone

from telegram import Bot
from telegram.constants import ParseMode
from telegram.error import TelegramError

from analyzer import BuyEvent, DeployEvent
from chains import CHAINS
from storage import get_alert_chats

log = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _short_addr(addr: str) -> str:
    return f"{addr[:6]}...{addr[-4:]}"


def _fmt_usd(value: float) -> str:
    if value >= 1_000_000:
        return f"${value / 1_000_000:.2f}M"
    if value >= 1_000:
        return f"${value / 1_000:.1f}K"
    return f"${value:.2f}"


def _fmt_amount(amount: float, symbol: str) -> str:
    if amount >= 1_000_000:
        return f"{amount / 1_000_000:.2f}M {symbol}"
    if amount >= 1_000:
        return f"{amount / 1_000:.1f}K {symbol}"
    return f"{amount:.4f} {symbol}"


def _score_bar(score: int) -> str:
    filled = round(score / 10)
    return "█" * filled + "░" * (10 - filled)


def _chain_emoji(chain: str) -> str:
    return {"eth": "⟠", "bsc": "🥞"}.get(chain, "🔗")


def _type_emoji(wallet_type: str) -> str:
    return "🤖" if wallet_type == "deployer" else "🧠"


def _ts_to_str(ts: int) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


# ---------------------------------------------------------------------------
# Message builders
# ---------------------------------------------------------------------------

def build_buy_message(event: BuyEvent) -> str:
    chain_cfg = CHAINS[event.chain]
    explorer = chain_cfg["explorer_url"]

    wallet_display = event.wallet_label or _short_addr(event.wallet_address)
    wallet_link = f'<a href="{explorer}/address/{event.wallet_address}">{wallet_display}</a>'
    tx_link = f'<a href="{explorer}/tx/{event.tx_hash}">View Tx</a>'

    # Token display
    token_display = f"${event.token_symbol}"
    ds_url = event.token_info.url if event.token_info else ""
    if ds_url:
        token_link = f'<a href="{ds_url}">{token_display}</a>'
    else:
        token_link = token_display

    # Determine alert level
    if event.score >= 70:
        alert_header = "🚨 <b>HIGH CONVICTION BUY</b>"
    elif event.score >= 40:
        alert_header = "🟡 <b>Interesting Buy</b>"
    else:
        alert_header = "🟢 <b>Buy Detected</b>"

    # Flags
    flags: list[str] = []
    if event.is_new_token:
        flags.append("🆕 New Token")
    if event.is_deployer_buy:
        flags.append("🤖 Deployer")

    info = event.token_info
    token_block_lines: list[str] = []
    if info:
        if info.price_usd:
            token_block_lines.append(f"Price: <code>${info.price_usd:.8g}</code>")
        if info.market_cap_usd or info.fdv:
            mc = info.market_cap_usd or info.fdv
            token_block_lines.append(f"MCap: <code>{_fmt_usd(mc)}</code>")
        if info.liquidity_usd:
            token_block_lines.append(f"Liq:  <code>{_fmt_usd(info.liquidity_usd)}</code>")
        if info.volume_24h_usd:
            token_block_lines.append(f"Vol24h: <code>{_fmt_usd(info.volume_24h_usd)}</code>")
        if info.age_days is not None:
            age = info.age_days
            age_str = f"{age:.1f}d" if age >= 1 else f"{age * 24:.1f}h"
            token_block_lines.append(f"Age:  <code>{age_str}</code>")
        token_block_lines.append(
            f'Contract: <a href="{explorer}/token/{event.token_address}">'
            f'{_short_addr(event.token_address)}</a>'
        )

    lines: list[str] = [
        alert_header,
        "",
        f"{_chain_emoji(event.chain)} <b>{chain_cfg['name']}</b>  |  "
        f"{_type_emoji(event.wallet_type)} {wallet_link}",
        "",
        f"Token:  {token_link} — {event.token_name}",
        f"Amount: <code>{_fmt_amount(event.token_amount, event.token_symbol)}</code>",
    ]
    if event.usd_value > 0:
        lines.append(f"Value:  <code>{_fmt_usd(event.usd_value)}</code>")
    lines.append(f"DEX:    <code>{event.router_label}</code>")
    lines.append(f"Time:   <code>{_ts_to_str(event.timestamp)}</code>")

    if flags:
        lines.append("")
        lines.extend(flags)

    if token_block_lines:
        lines.append("")
        lines.append("<b>Token Info</b>")
        lines.extend(token_block_lines)

    lines.append("")
    lines.append(f"Score:  {_score_bar(event.score)} {event.score}/100")
    lines.append(tx_link)

    return "\n".join(lines)


def build_deploy_message(event: DeployEvent) -> str:
    chain_cfg = CHAINS[event.chain]
    explorer = chain_cfg["explorer_url"]

    wallet_display = event.wallet_label or _short_addr(event.wallet_address)
    wallet_link = f'<a href="{explorer}/address/{event.wallet_address}">{wallet_display}</a>'
    contract_link = f'<a href="{explorer}/address/{event.contract_address}">{_short_addr(event.contract_address)}</a>'
    tx_link = f'<a href="{explorer}/tx/{event.tx_hash}">View Tx</a>'

    lines = [
        "🏗️ <b>Deployer Activity</b>",
        "",
        f"{_chain_emoji(event.chain)} <b>{chain_cfg['name']}</b>  |  🤖 {wallet_link}",
        "",
        f"Contract:  {contract_link}",
        f"Time:      <code>{_ts_to_str(event.timestamp)}</code>",
        "",
        tx_link,
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Dispatcher
# ---------------------------------------------------------------------------

async def send_buy_alert(bot: Bot, event: BuyEvent) -> None:
    message = build_buy_message(event)
    await _broadcast(bot, message)


async def send_deploy_alert(bot: Bot, event: DeployEvent) -> None:
    message = build_deploy_message(event)
    await _broadcast(bot, message)


async def _broadcast(bot: Bot, text: str) -> None:
    chat_ids = await get_alert_chats()
    for chat_id in chat_ids:
        try:
            await bot.send_message(
                chat_id=chat_id,
                text=text,
                parse_mode=ParseMode.HTML,
                disable_web_page_preview=True,
            )
        except TelegramError as exc:
            log.error("Failed to send alert to chat %d: %s", chat_id, exc)
