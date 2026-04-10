"""
DexScreener API client — free, no auth required.

Fetches token price, market cap, liquidity, age, and social links.
"""

import asyncio
import logging
import time
from dataclasses import dataclass, field

import aiohttp

log = logging.getLogger(__name__)

_BASE = "https://api.dexscreener.com/latest/dex/tokens"
_PAIRS_BASE = "https://api.dexscreener.com/latest/dex/pairs"

# DexScreener public rate limit is generous but we stay polite
_RATE_DELAY = 0.5
_last_call: float = 0.0


@dataclass
class TokenInfo:
    address: str
    chain: str
    name: str
    symbol: str
    price_usd: float
    market_cap_usd: float | None
    liquidity_usd: float | None
    volume_24h_usd: float | None
    pair_created_at: int | None      # unix timestamp
    pair_address: str
    dex_id: str
    fdv: float | None
    url: str

    @property
    def age_days(self) -> float | None:
        if self.pair_created_at is None:
            return None
        return (time.time() - self.pair_created_at / 1000) / 86400

    @property
    def is_new_token(self) -> bool:
        from config import NEW_TOKEN_AGE_DAYS
        age = self.age_days
        return age is not None and age < NEW_TOKEN_AGE_DAYS


# DexScreener chain slugs differ from our internal chain IDs
_CHAIN_MAP = {
    "eth": "ethereum",
    "bsc": "bsc",
}


async def _safe_get(session: aiohttp.ClientSession, url: str) -> dict | None:
    global _last_call
    wait = _RATE_DELAY - (time.monotonic() - _last_call)
    if wait > 0:
        await asyncio.sleep(wait)
    _last_call = time.monotonic()

    for attempt in range(3):
        try:
            async with session.get(url, timeout=aiohttp.ClientTimeout(total=10)) as resp:
                if resp.status != 200:
                    log.warning("DexScreener returned HTTP %d for %s", resp.status, url)
                    return None
                return await resp.json()
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            log.warning("DexScreener request failed (attempt %d): %s", attempt + 1, exc)
            if attempt < 2:
                await asyncio.sleep(2 ** attempt)
    return None


def _parse_pair(pair: dict, chain: str) -> TokenInfo | None:
    try:
        base = pair.get("baseToken", {})
        price_raw = pair.get("priceUsd") or "0"
        liq = pair.get("liquidity") or {}
        volume = pair.get("volume") or {}
        return TokenInfo(
            address=base.get("address", "").lower(),
            chain=chain,
            name=base.get("name", ""),
            symbol=base.get("symbol", ""),
            price_usd=float(price_raw),
            market_cap_usd=pair.get("marketCap"),
            fdv=pair.get("fdv"),
            liquidity_usd=liq.get("usd"),
            volume_24h_usd=volume.get("h24"),
            pair_created_at=pair.get("pairCreatedAt"),
            pair_address=pair.get("pairAddress", "").lower(),
            dex_id=pair.get("dexId", ""),
            url=pair.get("url", ""),
        )
    except (KeyError, ValueError, TypeError) as exc:
        log.debug("Failed to parse DexScreener pair: %s", exc)
        return None


def _pick_best_pair(pairs: list[dict], chain: str) -> dict | None:
    """
    From all pairs for a token, pick the one on our target chain
    with the highest liquidity.
    """
    ds_chain = _CHAIN_MAP.get(chain, chain)
    matching = [p for p in pairs if p.get("chainId", "").lower() == ds_chain]
    if not matching:
        matching = pairs  # fall back to any chain
    if not matching:
        return None
    return max(matching, key=lambda p: (p.get("liquidity") or {}).get("usd") or 0)


async def get_token_info(
    session: aiohttp.ClientSession, token_address: str, chain: str
) -> TokenInfo | None:
    """Look up a token by contract address. Returns the best-liquidity pair."""
    url = f"{_BASE}/{token_address}"
    data = await _safe_get(session, url)
    if not data:
        return None

    pairs = data.get("pairs") or []
    if not pairs:
        return None

    best = _pick_best_pair(pairs, chain)
    if not best:
        return None

    return _parse_pair(best, chain)


async def get_pair_info(
    session: aiohttp.ClientSession, pair_address: str, chain: str
) -> TokenInfo | None:
    """Look up a specific pair by address."""
    ds_chain = _CHAIN_MAP.get(chain, chain)
    url = f"{_PAIRS_BASE}/{ds_chain}/{pair_address}"
    data = await _safe_get(session, url)
    if not data:
        return None
    pairs = data.get("pairs") or []
    if not pairs:
        return None
    return _parse_pair(pairs[0], chain)
