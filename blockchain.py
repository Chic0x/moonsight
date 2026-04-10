"""
Async client for Etherscan-compatible block explorer APIs.

Provides:
  - fetch_token_transfers()   — ERC-20 transfers for a wallet (buys)
  - fetch_normal_txs()        — Normal ETH transactions (deployer detection)
  - fetch_internal_txs()      — Internal ETH transactions
"""

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any

import aiohttp

from chains import CHAINS, get_api_key

log = logging.getLogger(__name__)

# Etherscan free-tier: 5 calls/sec per API key
_RATE_LIMIT_DELAY = 0.22   # seconds between requests per chain


@dataclass
class TokenTransfer:
    tx_hash: str
    block_number: int
    timestamp: int
    from_address: str
    to_address: str          # wallet that received the token
    contract_address: str    # ERC-20 token contract
    token_name: str
    token_symbol: str
    token_decimals: int
    value_raw: int           # raw integer amount (before decimals)
    chain: str


@dataclass
class NormalTx:
    tx_hash: str
    block_number: int
    timestamp: int
    from_address: str
    to_address: str
    value_wei: int
    is_contract_creation: bool
    contract_address: str    # only set when is_contract_creation=True
    input_data: str
    chain: str


_last_request: dict[str, float] = {}


async def _get(session: aiohttp.ClientSession, url: str, params: dict, chain: str) -> dict | None:
    """Rate-limited GET with basic retry logic."""
    now = time.monotonic()
    wait = _RATE_LIMIT_DELAY - (now - _last_request.get(chain, 0))
    if wait > 0:
        await asyncio.sleep(wait)

    _last_request[chain] = time.monotonic()

    for attempt in range(3):
        try:
            async with session.get(url, params=params, timeout=aiohttp.ClientTimeout(total=15)) as resp:
                data = await resp.json()
                if data.get("status") == "0" and data.get("message") == "NOTOK":
                    err = data.get("result", "unknown error")
                    if "rate limit" in err.lower():
                        await asyncio.sleep(2 ** attempt)
                        continue
                    log.warning("API error for %s: %s", chain, err)
                    return None
                return data
        except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
            log.warning("Request failed (attempt %d): %s", attempt + 1, exc)
            if attempt < 2:
                await asyncio.sleep(2 ** attempt)
    return None


async def fetch_token_transfers(
    session: aiohttp.ClientSession,
    wallet: str,
    chain: str,
    start_block: int = 0,
    page: int = 1,
    offset: int = 100,
) -> list[TokenTransfer]:
    """Fetch ERC-20 token transfer events for a wallet address."""
    cfg = CHAINS[chain]
    api_key = get_api_key(chain)
    params: dict[str, Any] = {
        "module": "account",
        "action": "tokentx",
        "address": wallet.lower(),
        "startblock": start_block,
        "endblock": 99999999,
        "page": page,
        "offset": offset,
        "sort": "desc",
    }
    if api_key:
        params["apikey"] = api_key

    data = await _get(session, cfg["api_url"], params, chain)
    if not data or not isinstance(data.get("result"), list):
        return []

    transfers: list[TokenTransfer] = []
    for tx in data["result"]:
        try:
            transfers.append(
                TokenTransfer(
                    tx_hash=tx["hash"],
                    block_number=int(tx["blockNumber"]),
                    timestamp=int(tx["timeStamp"]),
                    from_address=tx["from"].lower(),
                    to_address=tx["to"].lower(),
                    contract_address=tx["contractAddress"].lower(),
                    token_name=tx.get("tokenName", ""),
                    token_symbol=tx.get("tokenSymbol", ""),
                    token_decimals=int(tx.get("tokenDecimal", 18)),
                    value_raw=int(tx["value"]),
                    chain=chain,
                )
            )
        except (KeyError, ValueError) as exc:
            log.debug("Skipping malformed token transfer record: %s", exc)
    return transfers


async def fetch_normal_txs(
    session: aiohttp.ClientSession,
    wallet: str,
    chain: str,
    start_block: int = 0,
    page: int = 1,
    offset: int = 100,
) -> list[NormalTx]:
    """Fetch normal (non-internal) transactions for a wallet."""
    cfg = CHAINS[chain]
    api_key = get_api_key(chain)
    params: dict[str, Any] = {
        "module": "account",
        "action": "txlist",
        "address": wallet.lower(),
        "startblock": start_block,
        "endblock": 99999999,
        "page": page,
        "offset": offset,
        "sort": "desc",
    }
    if api_key:
        params["apikey"] = api_key

    data = await _get(session, cfg["api_url"], params, chain)
    if not data or not isinstance(data.get("result"), list):
        return []

    txs: list[NormalTx] = []
    for tx in data["result"]:
        try:
            is_creation = tx.get("to", "") == "" or tx.get("to") is None
            txs.append(
                NormalTx(
                    tx_hash=tx["hash"],
                    block_number=int(tx["blockNumber"]),
                    timestamp=int(tx["timeStamp"]),
                    from_address=tx["from"].lower(),
                    to_address=(tx.get("to") or "").lower(),
                    value_wei=int(tx["value"]),
                    is_contract_creation=is_creation,
                    contract_address=tx.get("contractAddress", "").lower(),
                    input_data=tx.get("input", ""),
                    chain=chain,
                )
            )
        except (KeyError, ValueError) as exc:
            log.debug("Skipping malformed tx record: %s", exc)
    return txs
