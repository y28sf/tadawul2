"""البروفيسور (The Professor) — المحلل وصاحب القرار الأخير.
- قبل كل يوم يحدد نوع السوق: صاعد / هابط / متقلب (من SPUS).
- في الهابط والمتقلب: عدد وحجم الصفقات ينقص للنص.
- يتأكد إن الزخم حقيقي (موزّع على أيام مع حجم) مو اصطناعي (قفزة وحدة).
- يقارن الربح المتوقع بالخسارة المتوقعة، وكل صفقة لها وقف خسارة إجباري.
"""
from __future__ import annotations

from core.journal import Journal, market_rules

BULL, BEAR, CHOPPY = "صاعد", "هابط", "متقلب"


class Professor:
    name = "البروفيسور"

    def __init__(self, params: dict, team="main", journal=True):
        self.p = params
        self.j = Journal("professor", team)
        self.j.enabled = journal
        self.mrules = market_rules()

    def regime(self, b) -> str:
        """b = صف SPUS مع المؤشرات."""
        if b["Close"] > b["sma200"] and b["sma50"] > b["sma200"] and b["vol20"] < self.p["choppy_vol"]:
            return BULL
        if b["Close"] < b["sma200"] and b["sma50"] < b["sma200"]:
            return BEAR
        return CHOPPY

    def limits(self, regime: str) -> tuple[int, float]:
        """(أقصى عدد صفقات مفتوحة، نسبة حجم الصفقة)."""
        n, size = self.p["max_positions"], self.p["position_frac"]
        if regime in (BEAR, CHOPPY):
            n, size = max(1, n // 2), size / 2
        for r in self.mrules:
            if r.get("type") == "no_new_entries_in" and r["value"] == regime:
                n = 0
        return n, size

    def vote(self, ticker: str, row, regime: str) -> tuple[bool, str, dict]:
        p = self.p
        c, atr = row["Close"], row["atr14"]
        if any(x != x for x in (c, atr, row["sma50"], row["sma20"], row["rsi14"])):
            return False, "بيانات غير كافية", {}
        if regime == BEAR and p.get("bear_etf_only", True) and not row.get("is_etf", False):
            return False, "السوق هابط: ما ندخل أسهم فردية", {}
        trend = c > row["sma20"] > row["sma50"]
        if not trend:
            return False, "ما فيه اتجاه صاعد (السعر تحت المتوسطات)", {}
        if not (p["rsi_min"] <= row["rsi14"] <= p["rsi_max"]):
            return False, f"RSI {row['rsi14']:.0f} خارج النطاق", {}
        if row["up_vol_days10"] < p["min_up_vol_days"]:
            return False, f"الزخم غير موزّع ({int(row['up_vol_days10'])} أيام صعود بحجم) — ممكن اصطناعي", {}
        if row["ret5"] > p["max_ret5"]:
            return False, f"طلع {row['ret5']:.1%} في 5 أيام — متأخر/مطاردة", {}
        for rule in self.j.active_rules():
            if rule.get("type") == "max_ret20" and row["ret20"] > rule["value"]:
                return False, f"درس سابق: ما ندخل بعد صعود 20 يوم > {rule['value']:.0%}", {}
            if rule.get("type") == "min_rsi" and row["rsi14"] < rule["value"]:
                return False, f"درس سابق: RSI أقل من {rule['value']}", {}
        stop = c - p["stop_atr"] * atr
        target = c + p["target_atr"] * atr
        rr = (target - c) / (c - stop)
        if rr < p["min_rr"]:
            return False, f"الربح المتوقع/الخسارة {rr:.2f} أقل من {p['min_rr']}", {}
        plan = {"stop": stop, "target": target, "rr": rr, "max_hold": p["max_hold_days"]}
        return True, f"زخم حقيقي، RR {rr:.2f}، وقف {stop:.2f} هدف {target:.2f}", plan
