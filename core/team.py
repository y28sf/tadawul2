"""الفريق: الأربعة وكلاء + قاعدة الإجماع + تسجيل سبب كل موافقة/رفض + دروس بعد كل خسارة."""
from __future__ import annotations

import json

import config as C
from agents.detective import Detective
from agents.mufti import Mufti
from agents.professor import BULL, Professor
from agents.sniper import Sniper

DEFAULT_PARAMS = {
    "whisper_vratio_min": 1.05, "whisper_vratio_max": 1.8, "max_vspike": 4.0,
    "loud_mentions": 60, "whisper_min_mentions": 3, "whisper_growth": 2.0,
    "blackout_days": 1, "min_rel_strength": 0.0,
    "choppy_vol": 0.25, "max_positions": 3, "position_frac": 0.33,
    "rsi_min": 50, "rsi_max": 70, "min_up_vol_days": 3, "max_ret5": 0.08,
    "stop_atr": 2.0, "target_atr": 3.0, "min_rr": 1.4, "max_hold_days": 15, "bear_etf_only": True,
}


class Team:
    def __init__(self, name: str, params: dict | None = None, journal=True, live=False):
        self.name = name
        self.p = {**DEFAULT_PARAMS, **(params or {})}
        self.detective = Detective(self.p, name, journal)
        self.sniper = Sniper(self.p, name, journal)
        self.professor = Professor(self.p, name, journal)
        self.mufti = Mufti(name, journal)
        self.live = live
        self.decisions_path = C.AGENTS_DIR / name / "decisions.jsonl"
        self.decisions_path.parent.mkdir(parents=True, exist_ok=True)
        self.log_decisions = journal

    def _log(self, rec):
        if self.log_decisions:
            with self.decisions_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")

    def decide_hist(self, ticker, d, row, bench_row, regime):
        """قرار الـ backtest. الترتيب: المفتي أولاً (فيتو) ثم الباقي. لازم الأربعة يوافقون."""
        votes = {}
        ok_m, why_m, sh = self.mufti.vote(ticker, float(row["Close"]), d, live=False)
        votes["mufti"] = (ok_m, why_m)
        if ok_m:
            votes["detective"] = self.detective.vote_hist(ticker, row)
            votes["sniper"] = self.sniper.vote_hist(ticker, d, row, bench_row)
            ok_p, why_p, plan = self.professor.vote(ticker, row, regime)
            votes["professor"] = (ok_p, why_p)
        else:
            plan = {}
        approved = len(votes) == 4 and all(v[0] for v in votes.values())
        # نسجل بس الحالات اللي وصلت لأكثر من المفتي، علشان الملف ما يصير ضخم
        if approved or (ok_m and sum(v[0] for v in votes.values()) >= 3):
            self._log({"date": d, "ticker": ticker, "regime": regime, "approved": approved,
                       "votes": {k: {"ok": v[0], "why": v[1]} for k, v in votes.items()}})
        return approved, votes, plan, sh

    def learn_from_loss(self, trade: dict):
        """بعد كل صفقة خاسرة كل وكيل يكتب وش الدرس."""
        f, tid, ts = trade.get("features", {}), trade["id"], trade["closed"]
        ret = trade["ret"]
        self.professor.j.add_lesson(
            f"خسارة {trade['ticker']} {ret:+.1%} ({trade['exit_reason']}) في سوق {trade['regime']}", None, tid, ts)
        if f.get("ret20", 0) > 0.15:
            self.professor.j.add_lesson("دخلت بعد صعود كبير (>15% في 20 يوم) وخسرت — لا تطارد",
                                        {"type": "max_ret20", "value": 0.15}, tid, ts)
        if f.get("rsi14", 100) < 55:
            self.professor.j.add_lesson("الزخم كان ضعيف (RSI<55) — اطلب زخم أقوى",
                                        {"type": "min_rsi", "value": 55}, tid, ts)
        if f.get("vratio", 0) > 1.5:
            self.detective.j.add_lesson("الحجم كان مرتفع أصلاً (>1.5x) — الهمس كان صار صراخ",
                                        {"type": "max_vratio", "value": 1.5}, tid, ts)
        if trade["exit_reason"] == "stop" and trade.get("days_held", 99) <= 2:
            self.sniper.j.add_lesson(f"{trade['ticker']} ضرب الوقف خلال يومين — راجع هل فيه خبر فاتني", None, tid, ts)
        if trade["regime"] != BULL:
            self.professor.j.add_lesson(f"خسارة في سوق {trade['regime']} — الحجم المخفّض كان في محله", None, tid, ts)
