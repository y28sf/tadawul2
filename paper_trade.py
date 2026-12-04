"""التداول الوهمي الحي: أسعار حقيقية، فلوس وهمية (65$)، نفس قوانين حساب XTB التجريبي.

  python paper_trade.py --prepare            # خارج وقت السوق: المرشحين + فحص شرعي + مراجعة الدروس
  python paper_trade.py --cycle              # وقت السوق: إدارة الصفقات + دخول جديد (المرحلة 1: 10 فرق)
  python paper_trade.py --cycle --version V2 # نسخة محددة من versions/
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pandas as pd

import config as C
from backtest import TEAM_VARIANTS, UNIVERSE
from core import blacklist
from core import data as D
from core.broker_sim import Account, RuleViolation
from core.indicators import add_indicators
from core.team import Team

NY, OMAN = ZoneInfo("America/New_York"), ZoneInfo("Asia/Muscat")
CANDS = C.DATA / "candidates.json"


def market_open(now=None) -> bool:
    now = (now or datetime.now(NY)).astimezone(NY)
    if now.weekday() >= 5:
        return False
    t = now.hour * 60 + now.minute
    return 9 * 60 + 30 <= t < 16 * 60


def teams_to_run(version: str | None):
    if version:
        v = json.loads((C.VERSIONS / f"{version}.json").read_text(encoding="utf-8"))
        return [(version, v["params"])]
    alive = json.loads((C.STATE_DIR / "alive_teams.json").read_text()) if (C.STATE_DIR / "alive_teams.json").exists() \
        else [f"team{i:02d}" for i in range(1, C.N_TEAMS_PHASE1 + 1)]
    return [(n, TEAM_VARIANTS[int(n[4:]) - 1]) for n in alive]


def load_acct(name) -> Account:
    p = C.STATE_DIR / f"{name}.json"
    return Account.from_json(p.read_text(encoding="utf-8")) if p.exists() else Account()


def save_acct(name, a: Account):
    (C.STATE_DIR / f"{name}.json").write_text(a.to_json(), encoding="utf-8")


def live_frame(t: str) -> pd.DataFrame:
    """تاريخ يومي + سعر اللحظة كصف اليوم (لو السوق مفتوح)."""
    df = D.get_history(t, start=(pd.Timestamp.now() - pd.Timedelta(days=420)).strftime("%Y-%m-%d"), refresh=True)
    return add_indicators(df)


def prepare():
    """خارج وقت السوق: المحقق يجمع الهمس، المفتي يفحص، والقائمة تنحفظ."""
    team = Team("prep", live=True)
    universe = set(UNIVERSE["stocks"] + UNIVERSE["etfs"])
    social = team.detective.scan(UNIVERSE["stocks"][:20], universe)
    # كشف pump & dump للأسهم اللي صار عليها صوت عالي → القائمة السوداء مع مروّجيها
    for c in [s for s in social if s["loud"]][:15]:
        try:
            if blacklist.detect_pump_and_dump(D.get_history(c["ticker"], refresh=True)):
                blacklist.add_ticker(c["ticker"], "نمط pump & dump", c["promoters"])
        except D.DataUnavailable:
            pass
    out = {"ts": datetime.now(OMAN).isoformat(), "social": social[:60], "sharia": {}}
    for t in sorted(universe | {s["ticker"] for s in social if s["whisper"]}):
        try:
            px = float(D.get_history(t)["Close"].iloc[-1])
        except D.DataUnavailable:
            continue
        out["sharia"][t] = team.mufti.screen(t, px)["verdict"]
    CANDS.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for ag in (team.detective, team.sniper, team.professor, team.mufti):
        ag.j.think(f"مراجعة قبل السوق: {len(ag.j.lessons())} درس عندي، و market_lessons.md مقروء")
    print(f"المرشحين: {sum(v == 'حلال' for v in out['sharia'].values())} حلال من {len(out['sharia'])}")


def cycle(version: str | None):
    if not market_open():
        print("السوق مسكّر — شغّل --prepare بدالها")
        return
    today = datetime.now(NY).date()
    cands = json.loads(CANDS.read_text(encoding="utf-8")) if CANDS.exists() else {"social": [], "sharia": {}}
    halal = [t for t, v in cands["sharia"].items() if v == "حلال"]
    frames = {}
    for t in set(halal) | {C.BENCHMARK}:
        try:
            frames[t] = live_frame(t)
        except D.DataUnavailable as e:
            print(e)
    bench = frames[C.BENCHMARK].iloc[-1]
    social = {s["ticker"]: s for s in cands["social"]}
    for name, params in teams_to_run(version):
        team, acct = Team(name, params, live=True), load_acct(name)
        prices = {t: D.latest_price(t) for t in {p.ticker for p in acct.positions.values()}}
        # إدارة الصفقات
        for pid, pos in list(acct.positions.items()):
            px = prices[pos.ticker]
            why = "stop" if px <= pos.stop else "target" if px >= pos.target else None
            if not why and pos.opened != str(today):
                pos.days_held = len(pd.bdate_range(pos.opened, today)) - 1
                if pos.days_held >= pos.max_hold:
                    why = "time"
            if why:
                tr = acct.sell(pid, px, today, why)
                print(f"[{name}] إغلاق {tr['ticker']} {tr['ret']:+.1%} ({why})")
                if tr["pnl"] <= 0:
                    team.learn_from_loss(tr)
        # دخول جديد
        regime = team.professor.regime(bench)
        max_n, frac = team.professor.limits(regime)
        held = {p.ticker for p in acct.positions.values()}
        for t in halal:
            if len(acct.positions) >= max_n or t in held or t not in frames:
                continue
            row = frames[t].iloc[-1].copy()
            row["is_etf"] = t in C.CERTIFIED_HALAL_ETFS
            votes = {}
            votes["mufti"] = team.mufti.vote(t, float(row["Close"]))[:2]
            sc = social.get(t)
            votes["detective"] = team.detective.vote_live(sc) if sc else team.detective.vote_hist(t, row)
            votes["sniper"] = team.sniper.vote_live(t, today)
            ok_p, why_p, plan = team.professor.vote(t, row, regime)
            votes["professor"] = (ok_p, why_p)
            approved = all(v[0] for v in votes.values())
            team._log({"date": today, "ticker": t, "regime": regime, "approved": approved,
                       "votes": {k: {"ok": v[0], "why": v[1]} for k, v in votes.items()}})
            if not approved:
                continue
            px = D.latest_price(t)
            eq = acct.equity({**prices, t: px})
            shift = px - float(row["Close"])
            try:
                sh = team.mufti.screen(t, px)
                pos = acct.buy(t, min(acct.cash, eq * frac), px,
                               instrument_type="ETF" if t in C.CERTIFIED_HALAL_ETFS else "STOCK",
                               stop=plan["stop"] + shift, target=plan["target"] + shift, opened=str(today),
                               max_hold=plan["max_hold"], purification_ratio=sh.get("purification_ratio") or 0.0,
                               regime=regime, reasons={k: v[1] for k, v in votes.items()},
                               features={k: float(row[k]) for k in ("ret20", "rsi14", "vratio", "vspike")})
                held.add(t)
                print(f"[{name}] شراء {t} {pos.qty:.4f} @ {px:.2f} وقف {pos.stop:.2f}")
            except RuleViolation as e:
                print(f"[{name}] {t}: {e}")
        save_acct(name, acct)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--cycle", action="store_true")
    ap.add_argument("--version")
    a = ap.parse_args()
    C.STATE_DIR.mkdir(parents=True, exist_ok=True)
    if a.prepare:
        prepare()
    if a.cycle:
        cycle(a.version)
