"""المحقق (The Detective) — الكشّاف.
يسمع وش الأسهم اللي الناس بدت تتكلم عنها بصوت واطي قبل لا تنتشر.
- المصدر الأساسي X؛ API حق X مدفوع ← نستخدم Reddit و StockTwits المجانية بداله.
- كلام قليل يتزايد = "همس" = مرشح. كلام كثير = تحذير (مرشح بس، مو إشارة شراء).
- في الـ backtest ما فيه أرشيف مجاني للسوشال ميديا، فيستخدم بديل من السوق نفسه:
  تزايد تدريجي في حجم التداول (vratio) بدون قفزة يوم واحد = "همس".
"""
from __future__ import annotations

import json
import re
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone

import requests

import config as C
from core import blacklist
from core.journal import Journal

SUBREDDITS = ["stocks", "investing", "StockMarket", "wallstreetbets", "options", "pennystocks"]
TICKER_RE = re.compile(r"(?:\$([A-Z]{1,5})\b)|\b([A-Z]{2,5})\b")
STOP = set("""A I THE AND FOR YOU ALL ARE CEO CFO IPO ETF USA USD EPS GDP FED SEC IMO YOLO DD ATH
LOL WSB EOD AI IT ON OR IN AT TO BE SO DO NO GO UP OUT NOW NEW ONE TWO BUY SELL HOLD PUT CALL
OTM ITM API FOMO CPI PCE FOMC RSI ATR SMA EMA PE PS USA UK EU TLDR EDIT YTD""".split())
HISTORY = C.DATA / "social_mentions.jsonl"


class Detective:
    name = "المحقق"

    def __init__(self, params: dict, team="main", journal=True):
        self.p = params
        self.j = Journal("detective", team)
        self.j.enabled = journal

    # ---------------- وضع الـ backtest ----------------
    def vote_hist(self, ticker: str, row) -> tuple[bool, str]:
        vr, vs = row["vratio"], row["vspike"]
        lo, hi, spike = self.p["whisper_vratio_min"], self.p["whisper_vratio_max"], self.p["max_vspike"]
        for rule in self.j.active_rules():
            if rule.get("type") == "max_vratio":
                hi = min(hi, rule["value"])
        if vs > spike:
            return False, f"قفزة حجم {vs:.1f}x في يوم واحد = صوت عالي/مصطنع، تحذير"
        if lo <= vr <= hi:
            return True, f"همس: الحجم يتزايد تدريجياً {vr:.2f}x بدون ضجة"
        if vr > hi:
            return False, f"الكلام صار عالي (الحجم {vr:.2f}x) — مرشح بس، مو إشارة"
        return False, f"ما فيه اهتمام متزايد (الحجم {vr:.2f}x)"

    # ---------------- الوضع الحي ----------------
    def _reddit(self) -> list[dict]:
        posts = []
        for sub in SUBREDDITS:
            for kind in ("new", "rising"):
                url = f"https://www.reddit.com/r/{sub}/{kind}.json?limit=100"
                try:
                    r = requests.get(url, headers={"User-Agent": C.HTTP_USER_AGENT}, timeout=20)
                    if r.status_code != 200:
                        continue
                    for ch in r.json()["data"]["children"]:
                        d = ch["data"]
                        posts.append({"src": f"reddit:{sub}", "author": f"reddit:{d.get('author')}",
                                      "text": f"{d.get('title', '')} {d.get('selftext', '')[:2000]}",
                                      "ts": d.get("created_utc")})
                except (requests.RequestException, KeyError, ValueError):
                    continue
                time.sleep(1)
        return posts

    def _stocktwits(self, symbols: list[str]) -> list[dict]:
        posts = []
        try:
            r = requests.get("https://api.stocktwits.com/api/2/trending/symbols.json", timeout=20,
                             headers={"User-Agent": C.HTTP_USER_AGENT})
            trending = [s["symbol"] for s in r.json().get("symbols", [])] if r.ok else []
        except (requests.RequestException, ValueError):
            trending = []
        for s in list(dict.fromkeys(symbols + trending))[:40]:
            try:
                r = requests.get(f"https://api.stocktwits.com/api/2/streams/symbol/{s}.json", timeout=20,
                                 headers={"User-Agent": C.HTTP_USER_AGENT})
                if not r.ok:
                    continue
                for m in r.json().get("messages", []):
                    posts.append({"src": "stocktwits", "author": f"stocktwits:{m['user']['username']}",
                                  "text": f"${s} " + m.get("body", ""), "ts": m.get("created_at")})
            except (requests.RequestException, ValueError, KeyError):
                continue
            time.sleep(1)
        return posts

    def scan(self, watch: list[str], universe: set[str] | None = None) -> list[dict]:
        """يرجع المرشحين مع عدد الذكر والحسابات اللي روّجت لهم. يحفظ السجل لقياس "التزايد"."""
        posts = self._reddit() + self._stocktwits(watch)
        counts, authors = Counter(), defaultdict(set)
        for p in posts:
            for a, b in TICKER_RE.findall(p["text"]):
                t = a or b
                if t in STOP or (universe and t not in universe):
                    continue
                if not a and t not in (universe or set()):
                    continue   # كلمة كبيرة بدون $ نقبلها بس لو هي سهم معروف
                counts[t] += 1
                authors[t].add(p["author"])
        now = datetime.now(timezone.utc).isoformat()
        with HISTORY.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": now, "counts": counts, "authors": {k: sorted(v)[:50] for k, v in authors.items()}},
                               ensure_ascii=False) + "\n")
        prev = self._previous_counts()
        out = []
        for t, n in counts.items():
            base = prev.get(t, 0.5)
            growth = n / base
            loud = n >= self.p["loud_mentions"]
            whisper = self.p["whisper_min_mentions"] <= n < self.p["loud_mentions"] and growth >= self.p["whisper_growth"]
            blocked, why = blacklist.is_blocked(t, sorted(authors[t]))
            out.append({"ticker": t, "mentions": n, "growth": round(growth, 2), "whisper": whisper,
                        "loud": loud, "promoters": sorted(authors[t]), "blocked": blocked, "block_reason": why})
        out.sort(key=lambda x: (x["whisper"], x["growth"]), reverse=True)
        self.j.think(f"مسح السوشال: {len(posts)} منشور، {sum(o['whisper'] for o in out)} همس، "
                     f"{sum(o['loud'] for o in out)} صوت عالي")
        return out

    def _previous_counts(self) -> Counter:
        if not HISTORY.exists():
            return Counter()
        lines = HISTORY.read_text(encoding="utf-8").strip().splitlines()[-25:-1]
        agg = Counter()
        for ln in lines:
            agg.update(json.loads(ln)["counts"])
        n = max(len(lines), 1)
        return Counter({k: v / n for k, v in agg.items()})

    def vote_live(self, cand: dict) -> tuple[bool, str]:
        if cand["blocked"]:
            return False, cand["block_reason"]
        if cand["loud"]:
            return False, f"{cand['mentions']} ذكر — الكل يتكلم عنه، تحذير ومرشح بس"
        if cand["whisper"]:
            return True, f"همس: {cand['mentions']} ذكر، نمو {cand['growth']}x"
        return False, "ما فيه همس كافي"
