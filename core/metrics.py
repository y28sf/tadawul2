"""مقاييس كل نسخة + اختبار "حظ ولا استراتيجية"."""
from __future__ import annotations

import math

import numpy as np
import pandas as pd


def summarize(trades: list[dict], equity: pd.Series, bench: pd.Series, rng_seed=7,
              random_trade_returns: np.ndarray | None = None) -> dict:
    n = len(trades)
    out = {"trades": n}
    if equity is not None and len(equity) > 1:
        out["final_equity"] = float(equity.iloc[-1])
        out["total_return"] = float(equity.iloc[-1] / equity.iloc[0] - 1)
        out["max_drawdown"] = float((equity / equity.cummax() - 1).min())
    if bench is not None and len(bench) > 1:
        out["spus_buy_hold_return"] = float(bench.iloc[-1] / bench.iloc[0] - 1)
        out["beats_spus"] = out.get("total_return", -9) > out["spus_buy_hold_return"]
    if n == 0:
        return out
    r = np.array([t["ret"] for t in trades])
    pnl = np.array([t["pnl"] for t in trades])
    wins, losses = r[r > 0], r[r <= 0]
    out.update({
        "hit_rate": float(len(wins) / n),
        "avg_win": float(wins.mean()) if len(wins) else 0.0,
        "avg_loss": float(losses.mean()) if len(losses) else 0.0,
        "win_loss_ratio": float(wins.mean() / -losses.mean()) if len(wins) and len(losses) and losses.mean() < 0 else None,
        "biggest_loss_pct": float(r.min()),
        "biggest_loss_usd": float(pnl.min()),
        "expectancy_per_trade": float(r.mean()),
        "profit_factor": float(pnl[pnl > 0].sum() / -pnl[pnl < 0].sum()) if (pnl < 0).any() else None,
        "purification_total_usd": float(sum(t.get("purification", 0) for t in trades)),
        "trades_in_bear_or_choppy": int(sum(t.get("regime") != "صاعد" for t in trades)),
    })
    # 1) هل متوسط العائد أكبر من صفر بشكل معنوي؟ (t-test)
    if n > 2 and r.std(ddof=1) > 0:
        t = r.mean() / (r.std(ddof=1) / math.sqrt(n))
        out["t_stat"] = float(t)
        out["p_value_mean_gt_0"] = float(0.5 * math.erfc(t / math.sqrt(2)))
    # 2) مقارنة بصفقات عشوائية بنفس المدة على نفس الأسهم (Monte Carlo)
    if random_trade_returns is not None and len(random_trade_returns) >= n:
        rng = np.random.default_rng(rng_seed)
        sims = np.array([rng.choice(random_trade_returns, n, replace=False).mean() for _ in range(2000)])
        out["p_value_vs_random"] = float((sims >= r.mean()).mean())
        sims_hit = np.array([(rng.choice(random_trade_returns, n, replace=False) > 0).mean() for _ in range(2000)])
        out["random_hit_rate_avg"] = float(sims_hit.mean())
    pv = out.get("p_value_vs_random", 1.0)
    if n < 30:
        verdict = "عدد الصفقات قليل جداً — ما نقدر نحكم"
    elif pv < 0.05 and out.get("p_value_mean_gt_0", 1) < 0.05:
        verdict = "استراتيجية (أفضل من العشوائي بشكل معنوي)"
    elif pv < 0.2:
        verdict = "مؤشرات إيجابية لكن غير حاسمة — يحتاج صفقات أكثر"
    else:
        verdict = "غالباً حظ / ما يختلف عن الدخول العشوائي"
    out["luck_or_strategy"] = verdict
    return out


def fmt(m: dict) -> str:
    def pc(x):
        return "—" if x is None else f"{x:+.1%}"
    lines = [
        f"الصفقات: {m.get('trades', 0)}  (منها في سوق هابط/متقلب: {m.get('trades_in_bear_or_choppy', 0)})",
        f"نسبة النجاح: {m.get('hit_rate', 0):.1%}  (العشوائي: {m.get('random_hit_rate_avg', float('nan')):.1%})",
        f"متوسط الربح: {pc(m.get('avg_win'))}  متوسط الخسارة: {pc(m.get('avg_loss'))}  النسبة: {m.get('win_loss_ratio') or 0:.2f}",
        f"أكبر خسارة: {pc(m.get('biggest_loss_pct'))} ({m.get('biggest_loss_usd', 0):+.2f}$)",
        f"العائد الكلي: {pc(m.get('total_return'))}  أقصى تراجع: {pc(m.get('max_drawdown'))}",
        f"SPUS شراء واحتفاظ: {pc(m.get('spus_buy_hold_return'))}  ← يسبقه؟ {'نعم' if m.get('beats_spus') else 'لا'}",
        f"التطهير المستحق: {m.get('purification_total_usd', 0):.4f}$",
        f"حظ ولا استراتيجية: {m.get('luck_or_strategy', '—')}",
    ]
    return "\n".join(lines)
