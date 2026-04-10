import os
from dotenv import load_dotenv

load_dotenv()

TELEGRAM_BOT_TOKEN: str = os.environ["TELEGRAM_BOT_TOKEN"]

ETHERSCAN_API_KEY: str = os.getenv("ETHERSCAN_API_KEY", "")
BSCSCAN_API_KEY: str = os.getenv("BSCSCAN_API_KEY", "")

ACTIVE_CHAINS: list[str] = [
    c.strip() for c in os.getenv("ACTIVE_CHAINS", "eth").split(",") if c.strip()
]

MIN_BUY_USD: float = float(os.getenv("MIN_BUY_USD", "1000"))
POLL_INTERVAL: int = int(os.getenv("POLL_INTERVAL", "30"))
NEW_TOKEN_AGE_DAYS: int = int(os.getenv("NEW_TOKEN_AGE_DAYS", "7"))

DATABASE_PATH: str = os.getenv("DATABASE_PATH", "moonsight.db")

_raw_allowed = os.getenv("ALLOWED_CHAT_IDS", "")
ALLOWED_CHAT_IDS: list[int] = [
    int(x.strip()) for x in _raw_allowed.split(",") if x.strip()
]
