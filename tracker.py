"""
Main wallet monitoring loop.

Runs as a background asyncio task alongside the Telegram bot.
Every POLL_INTERVAL seconds it:
  1. Loads all active wallets from the DB.
  2. For each wallet / chain pair, fetches the latest token transfers.
  3. Identifies DEX buys and analyses them.
  4. For deployer wallets, also checks for new contract deployments.
  5. Sends Telegram alerts for interesting events.
  6. Marks processed tx hashes as seen to avoid double-alerting.
"""

import asyncio
import logging
import time

import aiohttp
from telegram import Bot

import storage
from analyzer import analyze_token_transfers, analyze_deployer_activity
from blockchain import fetch_token_transfers, fetch_normal_txs
from config import ACTIVE_CHAINS, POLL_INTERVAL
from notifier import send_buy_alert, send_deploy_alert

log = logging.getLogger(__name__)

# How many recent transactions to fetch per wallet per cycle
_TX_PAGE_SIZE = 50

# Score threshold — only alert on buys that meet or exceed this
_MIN_SCORE = 10


async def _process_wallet(
    session: aiohttp.ClientSession,
    bot: Bot,
    wallet: dict,
) -> None:
    chain = wallet["chain"]
    address = wallet["address"]

    # ------------------------------------------------------------------ #
    # 1. Token transfers → buy detection                                   #
    # ------------------------------------------------------------------ #
    try:
        transfers = await fetch_token_transfers(
            session, address, chain, offset=_TX_PAGE_SIZE
        )
    except Exception as exc:
        log.error("Failed to fetch token transfers for %s/%s: %s", chain, address, exc)
        transfers = []

    buy_events = await analyze_token_transfers(session, transfers, wallet)

    for event in buy_events:
        if await storage.is_tx_seen(event.tx_hash, chain):
            continue
        if event.score < _MIN_SCORE:
            log.debug(
                "Skipping low-score buy (score=%d) for %s / %s",
                event.score, address, event.token_symbol,
            )
            await storage.mark_tx_seen(event.tx_hash, chain)
            continue

        log.info(
            "Interesting buy: wallet=%s token=%s value=~$%.0f score=%d chain=%s",
            address, event.token_symbol, event.usd_value, event.score, chain,
        )
        await send_buy_alert(bot, event)
        await storage.mark_tx_seen(event.tx_hash, chain)

    # ------------------------------------------------------------------ #
    # 2. Normal txs → deployer contract creation                           #
    # ------------------------------------------------------------------ #
    if wallet["wallet_type"] == "deployer":
        try:
            normal_txs = await fetch_normal_txs(
                session, address, chain, offset=_TX_PAGE_SIZE
            )
        except Exception as exc:
            log.error(
                "Failed to fetch normal txs for deployer %s/%s: %s", chain, address, exc
            )
            normal_txs = []

        deploy_events = await analyze_deployer_activity(normal_txs, wallet)
        for event in deploy_events:
            if await storage.is_tx_seen(event.tx_hash, chain):
                continue
            log.info(
                "Deployer activity: wallet=%s contract=%s chain=%s",
                address, event.contract_address, chain,
            )
            await send_deploy_alert(bot, event)
            await storage.mark_tx_seen(event.tx_hash, chain)


async def tracker_loop(bot: Bot) -> None:
    """
    Long-running background task. Runs until the event loop is cancelled.
    """
    log.info("Tracker loop started. Active chains: %s", ACTIVE_CHAINS)

    connector = aiohttp.TCPConnector(limit=10)
    async with aiohttp.ClientSession(connector=connector) as session:
        while True:
            cycle_start = time.monotonic()

            wallets = await storage.list_wallets()
            # Filter to only chains we're configured to monitor
            wallets = [w for w in wallets if w["chain"] in ACTIVE_CHAINS]

            if not wallets:
                log.debug("No wallets to track yet.")
            else:
                log.info("Checking %d wallet(s)...", len(wallets))
                tasks = [_process_wallet(session, bot, w) for w in wallets]
                results = await asyncio.gather(*tasks, return_exceptions=True)
                for wallet, result in zip(wallets, results):
                    if isinstance(result, Exception):
                        log.error(
                            "Unhandled error processing %s: %s",
                            wallet["address"], result, exc_info=result,
                        )

            # Prune old seen-tx records weekly
            try:
                await storage.prune_seen_txs(older_than_days=7)
            except Exception as exc:
                log.warning("Failed to prune seen_txs: %s", exc)

            elapsed = time.monotonic() - cycle_start
            sleep_for = max(0.0, POLL_INTERVAL - elapsed)
            log.debug("Cycle done in %.1fs, sleeping %.1fs", elapsed, sleep_for)
            await asyncio.sleep(sleep_for)
