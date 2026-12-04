"""تقييم الفرق/النسخ في التداول الوهمي الحي + تقرير التطهير الشهري.

  python evaluate.py               # جدول كل الفرق/النسخ مقابل SPUS
  python evaluate.py --prune       # المرحلة 1: حذف الفرق الخاسرة، والأفضل يصير V1
  python evaluate.py --purification 2026-12
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict

import pandas as pd

import config as C
from core import data as D
from core.broker_sim import Account
from core.metrics import fmt, summarize


def accounts():
    for p in sorted(C.STATE_DIR.glob("*.json")):
        if p.stem != "alive_teams":
            yield p.stem, Account.from_json(p.read_text(encoding="utf-8"))


def evaluate_one(name, acct: Account) -> dict:
    tr = acct.closed
    if not tr:
        return {"trades": 0}
    start, end = min(t["opened"] for t in tr), max(t["closed"] for t in tr)
    bench = D.get_history(C.BENCHMARK, start=start, refresh=True)["Close"].loc[start:end]
    eq = pd.Series([C.START_CAPITAL_USD, C.START_CAPITAL_USD + sum(t["pnl"] for t in tr)],
                   index=[pd.Timestamp(start), pd.Timestamp(end)])
    m = summarize(tr, eq, bench)
    m["ready_for_verdict"] = len(tr) >= C.TRADES_PER_VERSION and m.get("trades_in_bear_or_choppy", 0) > 0
    m["eligible_for_real_money"] = bool(m["ready_for_verdict"] and m.get("beats_spus"))
    return m


def report():
    lines = ["# مقارنة الفرق / النسخ مقابل SPUS\n"]
    for name, a in accounts():
        m = evaluate_one(name, a)
        lines += [f"## {name}", "```", fmt(m) if m.get("trades") else "ما فيه صفقات مغلقة بعد", "```",
                  f"جاهز للحكم (100 صفقة + أيام هبوط): {'نعم' if m.get('ready_for_verdict') else 'لا'} — "
                  f"مؤهل للفلوس الحقيقية: {'نعم' if m.get('eligible_for_real_money') else 'لا'}\n"]
    (C.REPORTS / "versions_compare.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


def prune(min_trades=20):
    """الفرق اللي عائدها سالب أو أقل من SPUS (بعد عدد صفقات كافي) تنحذف."""
    from backtest import TEAM_VARIANTS
    from core.team import DEFAULT_PARAMS
    scores = {}
    for name, a in accounts():
        if not name.startswith("team"):
            continue
        m = evaluate_one(name, a)
        if m.get("trades", 0) < min_trades:
            scores[name] = None
            continue
        scores[name] = (m.get("total_return", 0) - m.get("spus_buy_hold_return", 0), m)
    alive = [n for n, s in scores.items() if s is None or (s[1].get("total_return", 0) > 0)]
    (C.STATE_DIR / "alive_teams.json").write_text(json.dumps(alive))
    ranked = sorted([(s[0], n) for n, s in scores.items() if s], reverse=True)
    if ranked and all(s is not None for s in scores.values()):
        best = ranked[0][1]
        params = {**DEFAULT_PARAMS, **TEAM_VARIANTS[int(best[4:]) - 1]}
        (C.VERSIONS / "V1.json").write_text(json.dumps({"version": "V1", "source": best, "params": params},
                                                        ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"V1 = {best}")
    print(f"الفرق الباقية: {alive}")


def purification(month: str):
    rows, per_t = [], defaultdict(float)
    for name, a in accounts():
        for t in a.closed:
            if str(t["closed"]).startswith(month) and t.get("purification", 0) > 0:
                rows.append(f"| {name} | {t['ticker']} | {t['closed']} | {t['pnl']:.4f}$ | "
                            f"{(t.get('purification_ratio') or 0):.2%} | {t['purification']:.4f}$ |")
                per_t[name] += t["purification"]
    md = [f"# تقرير التطهير — {month}", "",
          "مبلغ التطهير = نسبة الدخل المحرم للشركة × ربح الصفقة (للصفقات الرابحة فقط).", "",
          "| الحساب | السهم | تاريخ الإغلاق | الربح | نسبة الدخل المحرم | التطهير |", "|---|---|---|---|---|---|",
          *rows, "", "**المجموع لكل حساب:** " + "، ".join(f"{k}: {v:.4f}$" for k, v in per_t.items()),
          "", "ملاحظة: في التداول الوهمي المبلغ للتعلّم؛ في الحساب الحقيقي هذا المبلغ اللي تتبرع فيه."]
    (C.REPORTS / f"purification_{month}.md").write_text("\n".join(md), encoding="utf-8")
    print("\n".join(md))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--prune", action="store_true")
    ap.add_argument("--purification")
    a = ap.parse_args()
    C.REPORTS.mkdir(exist_ok=True)
    if a.prune:
        prune()
    elif a.purification:
        purification(a.purification)
    else:
        report()
