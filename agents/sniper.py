"""القنّاص (The Sniper) — الصيّاد.
يتأكد إن وراء الحركة سبب حقيقي (أخبار، نتائج، إعلانات رسمية) مو مجرد كلام،
ويوقف الدخول قبل الأخبار الكبيرة: قرار الفائدة الأمريكية ونتائج الشركات الكبيرة.
مصادر حية مجانية: Google News RSS، Yahoo RSS، إعلانات SEC 8-K.
في الـ backtest: حجب الفيدرالي/النتائج من التواريخ الحقيقية + "سبب حقيقي" = قوة نسبية
مستمرة مقابل SPUS ورد فعل إيجابي لآخر نتائج (بديل عن أرشيف الأخبار غير المتوفر مجاناً).
"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from datetime import date, timedelta

import pandas as pd
import requests

import config as C
from core.journal import Journal

FOMC = [date.fromisoformat(d) for d in C.FOMC_DATES]
REAL = re.compile(r"beat|beats|raises guidance|record revenue|contract|approval|approved|partnership|"
                  r"acquir|buyback|upgrade|outperform|8-K|award|launch", re.I)
HYPE = re.compile(r"to the moon|squeeze|🚀|next nvidia|could soar|1000%|millionaire|penny|meme", re.I)
EARN_DIR = C.DATA / "earnings"
EARN_DIR.mkdir(parents=True, exist_ok=True)


def earnings_dates(ticker: str) -> list[date]:
    """تواريخ النتائج (تاريخية + القادمة) من Yahoo، محفوظة في كاش."""
    p = EARN_DIR / f"{ticker}.csv"
    if p.exists():
        return [date.fromisoformat(x) for x in p.read_text().split()]
    try:
        import yfinance as yf
        df = yf.Ticker(ticker).get_earnings_dates(limit=40)
        ds = sorted({pd.Timestamp(i).date() for i in df.index}) if df is not None else []
    except Exception:  # noqa: BLE001
        ds = []
    p.write_text("\n".join(d.isoformat() for d in ds))
    return ds


class Sniper:
    name = "القنّاص"

    def __init__(self, params: dict, team="main", journal=True):
        self.p = params
        self.j = Journal("sniper", team)
        self.j.enabled = journal
        self._earn = {}

    def _earn_dates(self, t):
        if t not in self._earn:
            self._earn[t] = [] if t in C.CERTIFIED_HALAL_ETFS else earnings_dates(t)
        return self._earn[t]

    def blackout(self, ticker: str, d: date) -> str | None:
        days = self.p["blackout_days"]
        for f in FOMC:
            if 0 <= (f - d).days <= days:
                return f"قرار الفائدة الأمريكية {f} — ما ندخل قبله"
        for t in [ticker] + C.MARKET_MOVING_EARNINGS:
            for e in self._earn_dates(t):
                if 0 <= (e - d).days <= days + 1:
                    return f"نتائج {t} يوم {e} — ما ندخل قبلها"
        return None

    def vote_hist(self, ticker: str, d: date, row, bench_row) -> tuple[bool, str]:
        b = self.blackout(ticker, d)
        if b:
            return False, b
        rs = row["ret20"] - bench_row["ret20"]
        if ticker == C.BENCHMARK or ticker in C.CERTIFIED_HALAL_ETFS:
            ok = row["ret20"] > 0
            return ok, ("صندوق: اتجاه 20 يوم إيجابي" if ok else "صندوق: اتجاه 20 يوم سلبي")
        if rs < self.p["min_rel_strength"]:
            return False, f"ما فيه سبب حقيقي واضح: القوة النسبية مقابل SPUS {rs:+.1%}"
        # آخر نتائج: لازم رد فعل السوق ما كان سلبي
        past = [e for e in self._earn_dates(ticker) if e < d and (d - e).days <= 70]
        if past and "earn_react" in row and row["earn_react"] < -0.03:
            return False, f"آخر نتائج ({past[-1]}) كان رد فعلها سلبي {row['earn_react']:+.1%}"
        return True, f"سبب حقيقي محتمل: يتفوق على SPUS بـ {rs:+.1%} في 20 يوم بدون أخبار كبيرة قريبة"

    # ---------------- الوضع الحي ----------------
    def news(self, ticker: str) -> list[str]:
        titles = []
        for url in (f"https://news.google.com/rss/search?q={ticker}+stock&hl=en-US&gl=US&ceid=US:en",
                    f"https://feeds.finance.yahoo.com/rss/2.0/headline?s={ticker}&region=US&lang=en-US"):
            try:
                r = requests.get(url, headers={"User-Agent": C.HTTP_USER_AGENT}, timeout=20)
                root = ET.fromstring(r.content)
                titles += [i.findtext("title") or "" for i in root.iter("item")][:25]
            except (requests.RequestException, ET.ParseError):
                continue
        return titles

    def vote_live(self, ticker: str, today: date) -> tuple[bool, str]:
        b = self.blackout(ticker, today)
        if b:
            return False, b
        titles = self.news(ticker)
        real = [t for t in titles if REAL.search(t)]
        hype = [t for t in titles if HYPE.search(t)]
        self.j.think(f"{ticker}: {len(real)} خبر حقيقي، {len(hype)} خبر ضجة", sample=real[:3])
        if len(hype) > len(real):
            return False, f"الضجة أكثر من الأخبار الحقيقية ({len(hype)} مقابل {len(real)})"
        if not real and ticker not in C.CERTIFIED_HALAL_ETFS:
            return False, "ما لقيت سبب حقيقي في الأخبار"
        return True, f"سبب حقيقي: {real[0][:120]}" if real else "صندوق حلال بدون أخبار سلبية"
