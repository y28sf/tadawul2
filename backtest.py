"""Backtest لاستراتيجية الوكلاء الأربعة على بيانات حقيقية 2021 → اليوم.

الاستخدام:
  python backtest.py                       # النسخة الافتراضية، الفترة كاملة
  python backtest.py --params versions/V1.json --start 2025-01-01
  python backtest.py --tournament          # 10 فرق: اختيار على 2021-2024 واختبار على 2025-2026

قوانين لمنع الغش:
- الإشارة تنحسب على إغلاق اليوم، والدخول على افتتاح اليوم اللي بعده.
- المفتي يستخدم بس القوائم المالية المنشورة قبل تاريخ الصفقة.
- لو البيانات الحقيقية ما توفرت، البرنامج يوقف — ما فيه بيانات مصطنعة.
"""
from __future__ import annotations

import argparse
import json
import random
from datetime import date

import numpy as np
import pandas as pd

import config as C
from agents.professor import BULL
from agents.sniper import earnings_dates
from core import data as D
from core.broker_sim import Account
from core.indicators import add_indicators
from core.metrics import fmt, summarize
from core.team import DEFAULT_PARAMS, Team

UNIVERSE = json.loads((C.DATA / "universe.json").read_text(encoding="utf-8"))

STRESS_WINDOWS = {
    "هبوط 2022 كامل": ("2022-01-01", "2022-12-31"),
    "رسوم أبريل 2025": ("2025-02-15", "2025-05-31"),
    "أزمة Nvidia نوفمبر 2026": ("2026-10-15", "2026-12-31"),
}


def load_prices(start="2020-01-01", end=None):
    tickers = UNIVERSE["etfs"] + UNIVERSE["stocks"]
    raw = D.get_many(tickers, start, end)
    if C.BENCHMARK not in raw:
        raise D.DataUnavailable("ما قدرنا نجيب أسعار SPUS الحقيقية — وقفنا بدون ما نخترع بيانات.")
    out = {}
    for t, df in raw.items():
        df = add_indicators(df)
        df["is_etf"] = t in C.CERTIFIED_HALAL_ETFS
        df["earn_react"] = np.nan
        if t not in C.CERTIFIED_HALAL_ETFS:
            for e in earnings_dates(t):
                e = pd.Timestamp(e)
                try:
                    i = df.index.searchsorted(e)
                    if 1 <= i < len(df) - 2:
                        react = df["Close"].iloc[i + 2] / df["Close"].iloc[i - 1] - 1
                        df.loc[df.index[i + 2]:df.index[min(i + 50, len(df) - 1)], "earn_react"] = react
                except (IndexError, KeyError):
                    pass
        out[t] = df
    return out


def simulate_exit(df: pd.DataFrame, i: int, stop: float, target: float, max_hold: int):
    """يرجع (index الخروج، السعر، السبب). يُستخدم للاستراتيجية وللصفقات العشوائية."""
    for k in range(i, min(i + max_hold, len(df))):
        o, h, l = df["Open"].iloc[k], df["High"].iloc[k], df["Low"].iloc[k]
        if l <= stop:
            return k, min(o, stop), "stop"
        if h >= target:
            return k, max(o, target), "target"
    k = min(i + max_hold, len(df)) - 1
    return k, df["Close"].iloc[k], "time"


def run(params: dict, start: str, end: str | None, prices: dict, team_name="backtest", journal=True,
        verbose=True) -> dict:
    import shutil
    shutil.rmtree(C.AGENTS_DIR / team_name, ignore_errors=True)   # كل backtest يبدأ بدروس نظيفة
    team = Team(team_name, params, journal=journal)
    p = team.p
    acct = Account()
    bench = prices[C.BENCHMARK]
    days = bench.loc[start:end].index
    pending = []          # أوامر تتنفذ افتتاح اليوم الجاي
    equity = []
    for d in days:
        today = d.date()
        # 1) تنفيذ الأوامر المعلقة على الافتتاح
        for (t, frac, plan, sh, regime, votes, feats) in pending:
            df = prices[t]
            if d not in df.index:
                continue
            o = float(df.at[d, "Open"])
            eq = acct.equity({k: float(prices[k]["Close"].asof(d)) for k in prices})
            amt = min(acct.cash, eq * frac)
            if amt < C.MIN_ORDER_USD or len(acct.positions) >= max_n_today:
                continue
            # نعيد ضبط الوقف والهدف نسبةً لسعر الدخول الفعلي
            shift = o - feats["close"]
            acct.buy(t, amt, o, instrument_type="ETF" if t in C.CERTIFIED_HALAL_ETFS else "STOCK",
                     stop=plan["stop"] + shift, target=plan["target"] + shift, opened=str(today),
                     max_hold=plan["max_hold"], purification_ratio=sh.get("purification_ratio") or 0.0,
                     regime=regime, reasons={k: v[1] for k, v in votes.items()}, features=feats)
        pending = []
        max_n_today = p["max_positions"]
        # 2) إدارة الصفقات المفتوحة
        for pid, pos in list(acct.positions.items()):
            df = prices[pos.ticker]
            if d not in df.index:
                continue
            o, h, l, c = (float(df.at[d, x]) for x in ("Open", "High", "Low", "Close"))
            why = px = None
            if l <= pos.stop:
                why, px = "stop", min(o, pos.stop)
            elif h >= pos.target:
                why, px = "target", max(o, pos.target)
            else:
                pos.days_held += 1
                if pos.days_held >= pos.max_hold:
                    why, px = "time", c
            if why:
                tr = acct.sell(pid, px, today, why)
                if tr["pnl"] <= 0:
                    team.learn_from_loss(tr)
        # 3) إشارات جديدة على الإغلاق
        b = bench.loc[d]
        if b[["sma200", "sma50"]].isna().any():
            equity.append((d, acct.equity({k: float(prices[k]["Close"].asof(d)) for k in prices})))
            continue
        regime = team.professor.regime(b)
        max_n, frac = team.professor.limits(regime)
        max_n_today = max_n
        open_tickers = {x.ticker for x in acct.positions.values()}
        slots = max_n - len(acct.positions)
        if slots > 0:
            cands = []
            for t, df in prices.items():
                if t in open_tickers or d not in df.index:
                    continue
                row = df.loc[d]
                if row[["sma50", "atr14", "rsi14", "vratio"]].isna().any():
                    continue
                # فلتر سريع قبل استدعاء الوكلاء (توفير وقت): اتجاه صاعد فقط
                if not (row["Close"] > row["sma20"] > row["sma50"]):
                    continue
                ok, votes, plan, sh = team.decide_hist(t, today, row, b, regime)
                if ok:
                    cands.append((plan["rr"] * (1 + row["ret20"]), t, plan, sh, votes, row))
            cands.sort(reverse=True)
            for _, t, plan, sh, votes, row in cands[:slots]:
                feats = {k: float(row[k]) for k in ("ret20", "rsi14", "vratio", "vspike", "Close")}
                feats["close"] = feats.pop("Close")
                pending.append((t, frac, plan, sh, regime, votes, feats))
        equity.append((d, acct.equity({k: float(prices[k]["Close"].asof(d)) for k in prices})))

    eq = pd.Series(dict(equity))
    bench_px = bench["Close"].loc[eq.index[0]:eq.index[-1]]
    rnd = random_baseline(prices, p, start, end)
    m = summarize(acct.closed, eq, bench_px, random_trade_returns=rnd)
    m["per_year"] = per_year(acct.closed, eq, bench["Close"])
    m["stress"] = {name: window_stats(acct.closed, eq, bench["Close"], a, z) for name, (a, z) in STRESS_WINDOWS.items()}
    if verbose:
        print(fmt(m))
    return {"metrics": m, "trades": acct.closed, "equity": eq}


def random_baseline(prices, p, start, end, n=3000, seed=11) -> np.ndarray:
    """صفقات عشوائية (نفس الأسهم، نفس قوانين الوقف/الهدف/المدة) — المقياس لـ"حظ ولا استراتيجية"."""
    rng = random.Random(seed)
    tick = list(prices)
    out = []
    for _ in range(n * 3):
        if len(out) >= n:
            break
        df = prices[rng.choice(tick)].loc[start:end]
        if len(df) < 60:
            continue
        i = rng.randrange(1, len(df) - 2)
        atr = df["atr14"].iloc[i - 1]
        if atr != atr:
            continue
        o = df["Open"].iloc[i]
        _, px, _ = simulate_exit(df, i, o - p["stop_atr"] * atr, o + p["target_atr"] * atr, p["max_hold_days"])
        out.append(px / o - 1)
    return np.array(out)


def per_year(trades, eq, bench_close):
    res = {}
    for y in sorted({d.year for d in eq.index}):
        e = eq[eq.index.year == y]
        bc = bench_close[bench_close.index.year == y]
        tr = [t for t in trades if str(t["closed"]).startswith(str(y))]
        res[y] = {"bot_return": float(e.iloc[-1] / e.iloc[0] - 1) if len(e) > 1 else None,
                  "spus_return": float(bc.iloc[-1] / bc.iloc[0] - 1) if len(bc) > 1 else None,
                  "trades": len(tr), "hit_rate": (sum(t["ret"] > 0 for t in tr) / len(tr)) if tr else None}
    return res


def window_stats(trades, eq, bench_close, a, z):
    e, bc = eq.loc[a:z], bench_close.loc[a:z]
    tr = [t for t in trades if a <= str(t["opened"]) <= z]
    if len(e) < 2:
        return {"note": "خارج فترة البيانات"}
    return {"bot_return": float(e.iloc[-1] / e.iloc[0] - 1), "bot_max_dd": float((e / e.cummax() - 1).min()),
            "spus_return": float(bc.iloc[-1] / bc.iloc[0] - 1), "spus_max_dd": float((bc / bc.cummax() - 1).min()),
            "trades": len(tr), "losers": sum(t["ret"] <= 0 for t in tr)}


TEAM_VARIANTS = [
    {},                                                                     # 1 الأساسي
    {"stop_atr": 3.0, "target_atr": 1.5, "min_rr": 0.4},                    # 2 نسبة نجاح عالية
    {"stop_atr": 1.5, "target_atr": 4.0},                                   # 3 ربح كبير/خسارة صغيرة
    {"max_positions": 1, "position_frac": 0.9},                             # 4 مركّز
    {"min_rel_strength": 0.03, "rsi_min": 55},                              # 5 انتقائي
    {"whisper_vratio_max": 1.4, "max_ret5": 0.05},                          # 6 همس فقط
    {"max_hold_days": 30, "target_atr": 5.0, "stop_atr": 2.5},              # 7 نفَس طويل
    {"blackout_days": 3, "choppy_vol": 0.20},                               # 8 حذِر من الأحداث
    {"stop_atr": 2.5, "target_atr": 2.0, "min_rr": 0.7, "max_hold_days": 10},  # 9 متوازن-عالي النجاح
    {"bear_etf_only": False, "max_positions": 4, "position_frac": 0.25},    # 10 جريء
]


def tournament(prices, end=None):
    """10 فرق: كل فرق يتداول 2021-2024 (اختيار)، الأفضل يُختبر على 2025-اليوم (بيانات ما شافها)."""
    rows = []
    for i, v in enumerate(TEAM_VARIANTS, 1):
        r = run(v, "2021-01-01", "2024-12-31", prices, f"backtest_teams/team{i:02d}", journal=False, verbose=False)
        m = r["metrics"]
        score = (m.get("total_return", -1) - m.get("spus_buy_hold_return", 0)) + 0.5 * m.get("hit_rate", 0) \
            + 0.5 * m.get("max_drawdown", -1)
        rows.append((score, i, v, m))
        print(f"فريق {i:02d}: عائد {m.get('total_return', 0):+.1%} | SPUS {m.get('spus_buy_hold_return', 0):+.1%} | "
              f"نجاح {m.get('hit_rate', 0):.0%} | صفقات {m.get('trades', 0)} | تراجع {m.get('max_drawdown', 0):.1%}")
    rows.sort(key=lambda x: x[0], reverse=True)
    best = rows[0]
    print(f"\nالفريق الأفضل في فترة الاختيار: {best[1]:02d} {best[2]}")
    print("اختبار على 2025 → اليوم (خارج العينة):")
    oos = run(best[2], "2025-01-01", end, prices, "V1_oos", journal=True)
    return rows, best, oos


def print_details(m):
    from agents.mufti import _HIST_SCREEN
    from collections import Counter
    v = Counter(r["verdict"] for r in _HIST_SCREEN.values())
    print(f"\n[المفتي] فحوصات تاريخية: {dict(v)}")
    last = {}
    for k, r in _HIST_SCREEN.items():
        t = k.split("@")[0]
        if t not in last or k > last[t][0]:
            last[t] = (k, r)
    for t, (k, r) in sorted(last.items()):
        print(f"  {k}: {r['verdict']} — {r['reason'][:110]}")
    print("\n[كل سنة] البوت مقابل SPUS:")
    pc = lambda x, f="+.1%": "—" if x is None else format(x, f)  # noqa: E731
    for y, r in m.get("per_year", {}).items():
        print(f"  {y}: البوت {pc(r['bot_return'])} | SPUS {pc(r['spus_return'])} | "
              f"صفقات {r['trades']} | نجاح {pc(r['hit_rate'], '.0%')}")
    print("\n[الأزمات]:")
    for n, r in m.get("stress", {}).items():
        if "bot_return" in r:
            print(f"  {n}: البوت {r['bot_return']:+.1%} (أقصى تراجع {r['bot_max_dd']:.1%}) | SPUS {r['spus_return']:+.1%} "
                  f"(أقصى تراجع {r['spus_max_dd']:.1%}) | صفقات {r['trades']} خاسرة {r['losers']}")
        else:
            print(f"  {n}: {r}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--params")
    ap.add_argument("--start", default="2021-01-01")
    ap.add_argument("--end")
    ap.add_argument("--tournament", action="store_true")
    a = ap.parse_args()
    prices = load_prices("2020-01-01", a.end)
    C.REPORTS.mkdir(exist_ok=True)
    C.VERSIONS.mkdir(exist_ok=True)
    print(f"[بيانات] {len(prices)} أداة محمّلة من {len(UNIVERSE['etfs']) + len(UNIVERSE['stocks'])}: "
          f"{', '.join(sorted(prices))}")
    for t, df in sorted(prices.items()):
        print(f"  {t}: {df.index.min().date()} → {df.index.max().date()} ({len(df)} يوم)")
    if a.tournament:
        rows, best, oos = tournament(prices, a.end)
        params = {**DEFAULT_PARAMS, **best[2]}
        (C.VERSIONS / "V1.json").write_text(json.dumps({"version": "V1", "source": f"team{best[1]:02d}",
                                                         "params": params, "oos_metrics": oos["metrics"]},
                                                        ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        res = oos
        tag = "tournament_V1_oos"
    else:
        params = json.loads(open(a.params, encoding="utf-8").read())["params"] if a.params else {}
        res = run(params, a.start, a.end, prices)
        tag = f"backtest_{a.start}"
    print_details(res["metrics"])
    (C.REPORTS / f"{tag}_metrics.json").write_text(json.dumps(res["metrics"], ensure_ascii=False, indent=1, default=str),
                                                  encoding="utf-8")
    pd.DataFrame(res["trades"]).to_csv(C.REPORTS / f"{tag}_trades.csv", index=False)
    res["equity"].to_csv(C.REPORTS / f"{tag}_equity.csv")
    print(f"\nانحفظ التقرير في reports/{tag}_*")


if __name__ == "__main__":
    main()
