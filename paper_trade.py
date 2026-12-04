"""التداول الوهمي الحي: أسعار حقيقية، فلوس وهمية (65$)، نفس قوانين حساب XTB التجريبي.

  python paper_trade.py --prepare                  # خارج وقت السوق: المرشحين + فحص شرعي + مراجعة الدروس
  python paper_trade.py --cycle                    # دورة وحدة (إدارة الصفقات + بحث عن دخول)
  python paper_trade.py --loop --max-minutes 330   # تشغيل متواصل طول وقت السوق:
                                                   #   فحص الوقف/الهدف كل دقيقة، بحث عن دخول كل 10 دقائق
  أضف --version V2 لتشغيل نسخة محددة بدل الـ 10 فرق.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import time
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
CHECK_EVERY_SEC = 60        # فحص الوقف والهدف
SCAN_EVERY_SEC = 600        # بحث عن صفقات جديدة
SAVE_EVERY_SEC = 1800       # حفظ الحالة في المستودع


def market_open(now=None) -> bool:
    now = (now or datetime.now(NY)).astimezone(NY)
    if now.weekday() >= 5:
        return False
    t = now.hour * 60 + now.minute
    return 9 * 60 + 30 <= t < 16 * 60


def minutes_to_open(now=None) -> float:
    now = (now or datetime.now(NY)).astimezone(NY)
    opening = now.replace(hour=9, minute=30, second=0, microsecond=0)
    return (opening - now).total_seconds() / 60


def teams_to_run(version: str | None):
    if version:
        v = json.loads((C.VERSIONS / f"{version}.json").read_text(encoding="utf-8"))
        return [(version, v["params"])]
    alive_p = C.STATE_DIR / "alive_teams.json"
    alive = json.loads(alive_p.read_text()) if alive_p.exists() \
        else [f"team{i:02d}" for i in range(1, C.N_TEAMS_PHASE1 + 1)]
    return [(n, TEAM_VARIANTS[int(n[4:]) - 1]) for n in alive]


def load_acct(name) -> Account:
    p = C.STATE_DIR / f"{name}.json"
    return Account.from_json(p.read_text(encoding="utf-8")) if p.exists() else Account()


def save_acct(name, a: Account):
    (C.STATE_DIR / f"{name}.json").write_text(a.to_json(), encoding="utf-8")


def live_frame(t: str) -> pd.DataFrame:
    df = D.get_history(t, start=(pd.Timestamp.now() - pd.Timedelta(days=420)).strftime("%Y-%m-%d"), refresh=True)
    return add_indicators(df)


def prepare():
    """خارج وقت السوق: المحقق يجمع الهمس، المفتي يفحص، والقائمة تنحفظ."""
    team = Team("prep", live=True)
    universe = set(UNIVERSE["stocks"] + UNIVERSE["etfs"])
    social = team.detective.scan(UNIVERSE["stocks"][:20], universe)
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


class Trader:
    def __init__(self, version: str | None):
        self.version = version
        self.teams = [(n, Team(n, p, live=True)) for n, p in teams_to_run(version)]
        self.accts = {n: load_acct(n) for n, _ in self.teams}
        cands = json.loads(CANDS.read_text(encoding="utf-8")) if CANDS.exists() else {"social": [], "sharia": {}}
        if not cands["sharia"]:
            prepare()
            cands = json.loads(CANDS.read_text(encoding="utf-8"))
        self.halal = [t for t, v in cands["sharia"].items() if v == "حلال"]
        self.social = {s["ticker"]: s for s in cands["social"]}
        self.frames = {}

    def save(self):
        for n, a in self.accts.items():
            save_acct(n, a)

    def manage(self):
        """فحص الوقف والهدف ومدة الاحتفاظ لكل الصفقات المفتوحة."""
        today = datetime.now(NY).date()
        held = {p.ticker for a in self.accts.values() for p in a.positions.values()}
        if not held:
            return
        px = D.latest_prices(held)
        for name, team in self.teams:
            acct = self.accts[name]
            for pid, pos in list(acct.positions.items()):
                if pos.ticker not in px:
                    continue
                p = px[pos.ticker]
                why = "stop" if p <= pos.stop else "target" if p >= pos.target else None
                if not why and pos.opened != str(today):
                    pos.days_held = len(pd.bdate_range(pos.opened, today)) - 1
                    if pos.days_held >= pos.max_hold:
                        why = "time"
                if why:
                    tr = acct.sell(pid, p, today, why)
                    print(f"[{name}] إغلاق {tr['ticker']} {tr['ret']:+.1%} ({why})", flush=True)
                    if tr["pnl"] <= 0:
                        team.learn_from_loss(tr)

    def scan(self):
        """بحث عن دخول جديد: لازم الأربعة يوافقون."""
        today = datetime.now(NY).date()
        self.frames = {}
        for t in set(self.halal) | {C.BENCHMARK}:
            try:
                self.frames[t] = live_frame(t)
            except D.DataUnavailable as e:
                print(e)
        if C.BENCHMARK not in self.frames:
            print("ما فيه سعر SPUS — ما ندخل شي هالدورة")
            return
        bench = self.frames[C.BENCHMARK].iloc[-1]
        live_px = D.latest_prices(self.frames)
        sniper_cache = {}
        for name, team in self.teams:
            acct = self.accts[name]
            regime = team.professor.regime(bench)
            max_n, frac = team.professor.limits(regime)
            held = {p.ticker for p in acct.positions.values()}
            for t in self.halal:
                if len(acct.positions) >= max_n or t in held or t not in self.frames:
                    continue
                row = self.frames[t].iloc[-1].copy()
                row["is_etf"] = t in C.CERTIFIED_HALAL_ETFS
                ok_p, why_p, plan = team.professor.vote(t, row, regime)
                votes = {"mufti": team.mufti.vote(t, float(row["Close"]))[:2]}
                sc = self.social.get(t)
                votes["detective"] = team.detective.vote_live(sc) if sc else team.detective.vote_hist(t, row)
                if t not in sniper_cache:      # الأخبار نفسها لكل الفرق — نجيبها مرة
                    sniper_cache[t] = team.sniper.vote_live(t, today)
                votes["sniper"] = sniper_cache[t]
                votes["professor"] = (ok_p, why_p)
                approved = all(v[0] for v in votes.values())
                team._log({"date": today, "time": datetime.now(OMAN).strftime("%H:%M"), "ticker": t,
                           "regime": regime, "approved": approved,
                           "votes": {k: {"ok": v[0], "why": v[1]} for k, v in votes.items()}})
                if not approved:
                    continue
                px = live_px.get(t, float(row["Close"]))
                eq = acct.equity({**live_px, t: px})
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
                    print(f"[{name}] شراء {t} {pos.qty:.4f} @ {px:.2f} وقف {pos.stop:.2f} هدف {pos.target:.2f}",
                          flush=True)
                except RuleViolation as e:
                    print(f"[{name}] {t}: {e}")


def git_checkpoint(msg: str):
    """يحفظ الحالة في المستودع أثناء التشغيل الطويل (لو انقطع الـ job ما نخسر شي)."""
    cmds = [["git", "add", "data", "reports", "versions"],
            ["git", "commit", "-qm", msg],
            ["git", "pull", "-q", "--rebase", "-X", "theirs"],
            ["git", "push", "-q"]]
    for c in cmds:
        r = subprocess.run(c, capture_output=True, text=True)
        if r.returncode and c[1] == "commit":
            return   # ما فيه تغيير
        if r.returncode:
            print("checkpoint:", r.stderr.strip()[:200])
            return


def cycle(version):
    if not market_open():
        print("السوق مسكّر — شغّل --prepare بدالها")
        return
    tr = Trader(version)
    tr.manage()
    tr.scan()
    tr.save()


def loop(version, max_minutes: float, checkpoint: bool):
    """يشتغل من فتح السوق لين الإغلاق أو لين ينتهي وقته (حد GitHub للـ job 6 ساعات)."""
    deadline = time.time() + max_minutes * 60
    wait = minutes_to_open()
    if 0 < wait and wait * 60 < deadline - time.time():
        print(f"ننتظر فتح السوق: {wait:.0f} دقيقة", flush=True)
        time.sleep(wait * 60 + 5)
    if not market_open():
        print("السوق مسكّر")
        return
    tr = Trader(version)
    last_scan = last_save = 0.0
    while market_open() and time.time() < deadline:
        t0 = time.time()
        try:
            tr.manage()
            if t0 - last_scan >= SCAN_EVERY_SEC:
                tr.scan()
                last_scan = t0
        except Exception as e:  # noqa: BLE001 — خطأ مصدر بيانات ما يوقف التداول كله
            print("خطأ في الدورة:", repr(e)[:300], flush=True)
        tr.save()
        if checkpoint and t0 - last_save >= SAVE_EVERY_SEC:
            git_checkpoint(f"paper trading checkpoint {datetime.now(OMAN):%F %H:%M} Oman")
            last_save = t0
        time.sleep(max(0, CHECK_EVERY_SEC - (time.time() - t0)))
    tr.save()
    print("انتهى التشغيل:", "السوق سكّر" if not market_open() else "انتهى وقت الـ job", flush=True)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--prepare", action="store_true")
    ap.add_argument("--cycle", action="store_true")
    ap.add_argument("--loop", action="store_true")
    ap.add_argument("--max-minutes", type=float, default=330)
    ap.add_argument("--checkpoint", action="store_true", help="git commit/push كل 30 دقيقة")
    ap.add_argument("--version")
    a = ap.parse_args()
    C.STATE_DIR.mkdir(parents=True, exist_ok=True)
    if a.prepare:
        prepare()
    if a.cycle:
        cycle(a.version)
    if a.loop:
        loop(a.version, a.max_minutes, a.checkpoint)
