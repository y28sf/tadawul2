"""القائمة السوداء: أسهم فيها تلاعب، الحسابات اللي روّجت لها، والأسهم اللي طاحت في فحص AAOIFI."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from config import DATA

PATH = DATA / "blacklist.json"


def load() -> dict:
    if PATH.exists():
        return json.loads(PATH.read_text(encoding="utf-8"))
    return {"tickers": {}, "accounts": {}}


def save(bl: dict):
    PATH.write_text(json.dumps(bl, ensure_ascii=False, indent=1), encoding="utf-8")


def add_ticker(ticker: str, reason: str, promoters: list[str] | None = None):
    bl = load()
    now = datetime.now(timezone.utc).isoformat()
    bl["tickers"][ticker.upper()] = {"reason": reason, "ts": now, "promoters": promoters or []}
    for acc in promoters or []:
        a = bl["accounts"].setdefault(acc, {"tickers": [], "ts": now})
        if ticker.upper() not in a["tickers"]:
            a["tickers"].append(ticker.upper())
    save(bl)


def is_blocked(ticker: str, promoters: list[str] | None = None) -> tuple[bool, str]:
    bl = load()
    t = ticker.upper()
    if t in bl["tickers"]:
        return True, f"{t} في القائمة السوداء: {bl['tickers'][t]['reason']}"
    bad = [p for p in (promoters or []) if p in bl["accounts"]]
    if bad:
        return True, f"يروّج له حسابات في القائمة السوداء: {', '.join(bad[:5])}"
    return False, ""


def detect_pump_and_dump(df, window_up=5, up_pct=0.40, window_down=10, down_pct=0.30) -> bool:
    """طلوع +40% خلال 5 أيام ثم نزول -30% من القمة خلال 10 أيام = نمط pump & dump."""
    c = df["Close"].tail(60)
    if len(c) < window_up + window_down:
        return False
    for i in range(window_up, len(c) - 1):
        rise = c.iloc[i] / c.iloc[i - window_up] - 1
        if rise >= up_pct:
            after = c.iloc[i + 1:i + 1 + window_down]
            if len(after) and after.min() / c.iloc[i] - 1 <= -down_pct:
                return True
    return False
