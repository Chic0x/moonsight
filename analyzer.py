"""
Buy analysis and interest scoring.

A "buy" is detected when a tracked wallet *receives* an ERC-20 token from a
known DEX router address. We then score the buy on several dimensions and
decide whether it clears the "interesting" bar.
"""

import logging
from dataclasses import dataclass

import aiohttp

from blockchain import TokenTransfer, NormalTx
from chains import is_dex_router, is_stablecoin, CHAINS
from config import MIN_BUY_USD
from dexscreener import TokenInfo, get_token_info

log = logging.getLogger(__name__)


@dataclass
class BuyEvent:
    wallet_address: str
    wallet_label: str
    wallet_type: str           # 'smart_money' | 'deployer'
    chain: str
    tx_hash: str
    timestamp: int
    token_address: str
    token_symbol: str
    token_name: str
    token_amount: float        # human-readable amount (after decimals)
    usd_value: float           # estimated USD value of the buy
    router_label: str          # which DEX was used
    token_info: TokenInfo | None
    is_new_token: bool         # token launched recently
    is_deployer_buy: bool      # deployer wallet buying any token
    score: int                 # 0-100 interest score


@dataclass
class DeployEvent:
    wallet_address: str
    wallet_label: str
    chain: str
    tx_hash: str
    timestamp: int
    contract_address: str


def _human_amount(raw: int, decimals: int) -> float:
    try:
        return raw / (10 ** decimals)
    except ZeroDivisionError:
        return 0.0


def _score_buy(event: BuyEvent) -> int:
    """
    Return an integer interest score 0-100.

    Weights:
      30 pts — USD value of the buy
      20 pts — deployer wallet
      20 pts — new token (< NEW_TOKEN_AGE_DAYS old)
      15 pts — low market cap (< $5M)
      15 pts — high liquidity ratio (liq > 10% of mcap)
    """
    score = 0

    # USD value
    if event.usd_value >= 100_000:
        score += 30
    elif event.usd_value >= 10_000:
        score += 20
    elif event.usd_value >= MIN_BUY_USD:
        score += 10

    if event.is_deployer_buy:
        score += 20

    if event.is_new_token:
        score += 20

    info = event.token_info
    if info:
        mcap = info.market_cap_usd or info.fdv
        if mcap and mcap < 5_000_000:
            score += 15
        liq = info.liquidity_usd
        if liq and mcap and mcap > 0:
            ratio = liq / mcap
            if ratio > 0.10:
                score += 15

    return min(score, 100)


async def analyze_token_transfers(
    session: aiohttp.ClientSession,
    transfers: list[TokenTransfer],
    wallet_info: dict,   # row from storage.list_wallets
) -> list[BuyEvent]:
    """
    Filter token transfers that look like buys via a DEX router,
    enrich with DexScreener data, score, and return interesting events.
    """
    chain = wallet_info["chain"]
    events: list[BuyEvent] = []

    for tx in transfers:
        # Only care about tokens flowing INTO the tracked wallet
        if tx.to_address != wallet_info["address"]:
            continue

        # The sender must be a known DEX router (it's paying out the token we bought)
        is_router, router_label = is_dex_router(chain, tx.from_address)
        if not is_router:
            continue

        # Skip stablecoins — receiving USDC/USDT isn't a token buy
        if is_stablecoin(chain, tx.contract_address):
            continue

        token_amount = _human_amount(tx.value_raw, tx.token_decimals)

        # Fetch token info for price / enrichment
        token_info = await get_token_info(session, tx.contract_address, chain)

        # Estimate USD value
        usd_value = 0.0
        if token_info and token_info.price_usd:
            usd_value = token_amount * token_info.price_usd

        # Skip tiny buys below the configured threshold
        if usd_value < MIN_BUY_USD and token_info is not None:
            continue

        is_new = token_info.is_new_token if token_info else False
        is_deployer = wallet_info["wallet_type"] == "deployer"

        event = BuyEvent(
            wallet_address=wallet_info["address"],
            wallet_label=wallet_info.get("label", ""),
            wallet_type=wallet_info["wallet_type"],
            chain=chain,
            tx_hash=tx.tx_hash,
            timestamp=tx.timestamp,
            token_address=tx.contract_address,
            token_symbol=tx.token_symbol or "???",
            token_name=tx.token_name or "Unknown",
            token_amount=token_amount,
            usd_value=usd_value,
            router_label=router_label,
            token_info=token_info,
            is_new_token=is_new,
            is_deployer_buy=is_deployer,
            score=0,
        )
        event.score = _score_buy(event)
        events.append(event)

    return events


async def analyze_deployer_activity(
    normal_txs: list[NormalTx],
    wallet_info: dict,
) -> list[DeployEvent]:
    """
    For deployer wallets, return any contract deployments found in normal txs.
    """
    if wallet_info["wallet_type"] != "deployer":
        return []

    deploy_events: list[DeployEvent] = []
    for tx in normal_txs:
        if not tx.is_contract_creation:
            continue
        deploy_events.append(
            DeployEvent(
                wallet_address=wallet_info["address"],
                wallet_label=wallet_info.get("label", ""),
                chain=wallet_info["chain"],
                tx_hash=tx.tx_hash,
                timestamp=tx.timestamp,
                contract_address=tx.contract_address,
            )
        )
    return deploy_events
