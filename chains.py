"""
Static chain configuration: RPC details, known DEX router addresses,
stablecoin contract addresses, and explorer URLs.
"""

from typing import TypedDict


class ChainConfig(TypedDict):
    name: str
    api_url: str
    api_key_env: str          # env var name that holds the API key
    native_symbol: str
    native_decimals: int
    dex_routers: dict[str, str]   # label -> checksummed-lower address
    stablecoins: dict[str, str]   # lower address -> symbol
    explorer_url: str


CHAINS: dict[str, ChainConfig] = {
    "eth": {
        "name": "Ethereum",
        "api_url": "https://api.etherscan.io/api",
        "api_key_env": "ETHERSCAN_API_KEY",
        "native_symbol": "ETH",
        "native_decimals": 18,
        "dex_routers": {
            "Uniswap V2":   "0x7a250d5630b4cf539739df2c5dacb4c659f2488d",
            "Uniswap V3":   "0xe592427a0aece92de3edee1f18e0157c05861564",
            "Uniswap V3 Universal": "0x3fc91a3afd70395cd496c647d5a6cc9d4b2b7fad",
            "SushiSwap":    "0xd9e1ce17f2641f24ae83637ab66a2cca9c378b9f",
            "1inch V5":     "0x1111111254eeb25477b68fb85ed929f73a960582",
        },
        "stablecoins": {
            "0xdac17f958d2ee523a2206206994597c13d831ec7": "USDT",
            "0xa0b86991c6218b36c1d19d4a2e9eb0ce3606eb48": "USDC",
            "0x6b175474e89094c44da98b954eedeac495271d0f": "DAI",
        },
        "explorer_url": "https://etherscan.io",
    },
    "bsc": {
        "name": "BSC",
        "api_url": "https://api.bscscan.com/api",
        "api_key_env": "BSCSCAN_API_KEY",
        "native_symbol": "BNB",
        "native_decimals": 18,
        "dex_routers": {
            "PancakeSwap V2": "0x10ed43c718714eb63d5aa57b78b54704e256024e",
            "PancakeSwap V3": "0x13f4ea83d0bd40e75c8222255bc855a974568dd4",
            "1inch V5":       "0x1111111254eeb25477b68fb85ed929f73a960582",
        },
        "stablecoins": {
            "0x55d398326f99059ff775485246999027b3197955": "USDT",
            "0x8ac76a51cc950d9822d68b83fe1ad97b32cd580d": "USDC",
            "0xe9e7cea3dedca5984780bafc599bd69add087d56": "BUSD",
        },
        "explorer_url": "https://bscscan.com",
    },
}


def get_api_key(chain_id: str) -> str:
    import os
    cfg = CHAINS[chain_id]
    return os.getenv(cfg["api_key_env"], "")


def is_dex_router(chain_id: str, address: str) -> tuple[bool, str]:
    """Return (True, router_label) if address is a known DEX router."""
    addr_lower = address.lower()
    routers = CHAINS[chain_id]["dex_routers"]
    for label, router_addr in routers.items():
        if router_addr == addr_lower:
            return True, label
    return False, ""


def is_stablecoin(chain_id: str, address: str) -> bool:
    return address.lower() in CHAINS[chain_id]["stablecoins"]
