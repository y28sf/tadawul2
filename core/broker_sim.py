"""محاكي حساب XTB حقيقي-القوانين: أسهم/ETF حقيقية فقط، بدون رافعة، بدون بيع مكشوف، كسور مسموحة."""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field

import config as C


class RuleViolation(Exception):
    pass


@dataclass
class Position:
    id: str
    ticker: str
    qty: float
    entry: float
    stop: float
    target: float
    opened: str
    max_hold: int
    purification_ratio: float | None
    regime: str
    reasons: dict
    usd: bool = True
    days_held: int = 0
    features: dict = field(default_factory=dict)


@dataclass
class Account:
    cash: float = C.START_CAPITAL_USD
    positions: dict = field(default_factory=dict)
    closed: list = field(default_factory=list)
    seq: int = 0

    def equity(self, prices: dict) -> float:
        return self.cash + sum(p.qty * prices.get(p.ticker, p.entry) for p in self.positions.values())

    def buy(self, ticker, usd_amount, price, *, instrument_type="STOCK", usd=True, **kw) -> Position:
        if instrument_type not in C.ALLOWED_INSTRUMENT_TYPES:
            raise RuleViolation(f"{ticker}: نوع الأداة {instrument_type} ممنوع (CFD/عقود)")
        if usd_amount > self.cash + 1e-9:
            raise RuleViolation("ما فيه رافعة: المبلغ أكبر من الكاش")
        if usd_amount < C.MIN_ORDER_USD:
            raise RuleViolation(f"أقل من الحد الأدنى للأمر {C.MIN_ORDER_USD}$")
        fill = price * (1 + C.SLIPPAGE_PCT)
        fee = usd_amount * (C.COMMISSION_PCT + (0 if usd else C.FX_FEE_PCT))
        qty = (usd_amount - fee) / fill
        if not C.FRACTIONAL_ALLOWED:
            qty = int(qty)
        self.cash -= usd_amount
        self.seq += 1
        pos = Position(id=f"T{self.seq:04d}", ticker=ticker, qty=qty, entry=fill, usd=usd, **kw)
        self.positions[pos.id] = pos
        return pos

    def sell(self, pid, price, date, why) -> dict:
        pos = self.positions.pop(pid)
        fill = price * (1 - C.SLIPPAGE_PCT)
        gross = pos.qty * fill
        fee = gross * (C.COMMISSION_PCT + (0 if pos.usd else C.FX_FEE_PCT))
        proceeds = gross - fee
        self.cash += proceeds
        cost = pos.qty * pos.entry
        pnl = proceeds - cost
        from agents.mufti import Mufti
        rec = {**{k: v for k, v in asdict(pos).items()}, "exit": fill, "closed": str(date), "exit_reason": why,
               "pnl": pnl, "ret": pnl / cost if cost else 0.0,
               "purification": Mufti.purification_amount(pnl, pos.purification_ratio)}
        self.closed.append(rec)
        return rec

    def to_json(self) -> str:
        return json.dumps({"cash": self.cash, "seq": self.seq,
                           "positions": {k: asdict(v) for k, v in self.positions.items()},
                           "closed": self.closed}, ensure_ascii=False, indent=1, default=str)

    @classmethod
    def from_json(cls, s: str) -> "Account":
        d = json.loads(s)
        a = cls(cash=d["cash"], seq=d["seq"], closed=d["closed"])
        a.positions = {k: Position(**v) for k, v in d["positions"].items()}
        return a
