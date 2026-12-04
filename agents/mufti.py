"""المفتي (The Sharia Checker) — حلال وحرام فقط، وعنده حق الفيتو.

يحسب نسب AAOIFI بنفسه من القوائم المالية المنشورة في SEC EDGAR (مجاني):
  1) النشاط الأساسي مباح (من كود SIC للشركة)
  2) الديون بفائدة / القيمة السوقية < 30%
  3) النقد والأوراق المالية بفائدة / القيمة السوقية < 30%
  4) الدخل المحرم / الإيرادات < 5%
أي بيانات ناقصة = "مشكوك" = رفض. الفحص "point-in-time": في الـ backtest يستخدم بس
القوائم اللي كانت منشورة في ذاك التاريخ (بدون نظر للمستقبل).
"""
from __future__ import annotations

import json
import time
from datetime import date, datetime, timedelta

import requests

import config as C
from core import blacklist
from core.journal import Journal

HALAL, HARAM, DOUBT = "حلال", "حرام", "مشكوك"
CACHE = C.DATA / "sharia_cache.json"
FACTS_DIR = C.DATA / "sec_facts"
FACTS_DIR.mkdir(parents=True, exist_ok=True)

# أكواد SIC المحرمة صراحة
HARAM_SIC = set(range(2082, 2086)) | set(range(2100, 2200)) | set(range(6000, 6200)) | \
    set(range(6300, 6412)) | {5180, 5813, 5921, 6211, 6798}
# أكواد تحتاج نظر (قمار/فنادق كازينو/ترفيه/لحوم) — مشكوك
DOUBT_SIC = {7011, 7990, 7993, 7999, 7812, 7819, 7822, 7829, 2011, 2013, 4841, 6770, 6199, 6726}

DEBT_TAGS = ["LongTermDebt", "LongTermDebtNoncurrent", "LongTermDebtCurrent", "DebtCurrent",
             "ShortTermBorrowings", "CommercialPaper", "LongTermDebtAndCapitalLeaseObligations",
             "ConvertibleNotesPayable", "NotesPayable"]
CASH_TAGS = ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
             "ShortTermInvestments", "MarketableSecuritiesCurrent", "MarketableSecuritiesNoncurrent",
             "AvailableForSaleSecuritiesDebtSecurities", "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
             "AvailableForSaleSecuritiesDebtSecuritiesNoncurrent", "HeldToMaturitySecurities"]
IMPURE_TAGS = ["InvestmentIncomeInterest", "InterestIncomeOther", "InvestmentIncomeInterestAndDividend",
               "InterestAndOtherIncome", "InterestIncomeOperating"]
REV_TAGS = ["Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
            "RevenueFromContractWithCustomerIncludingAssessedTax"]
FLOW_FORMS = {"10-K", "10-Q", "20-F", "40-F", "10-K/A", "10-Q/A"}


def _get(url: str) -> dict:
    for i in range(3):
        try:
            r = requests.get(url, headers={"User-Agent": C.SEC_USER_AGENT}, timeout=30)
            if r.status_code == 200:
                return r.json()
            if r.status_code == 404:
                return {}
        except requests.RequestException:
            pass
        time.sleep(1 + i)
    raise RuntimeError(f"SEC unreachable: {url}")


_TICKERS: dict | None = None


def cik_for(ticker: str) -> str | None:
    global _TICKERS
    path = C.DATA / "sec_company_tickers.json"
    if _TICKERS is None:
        if not path.exists() or (time.time() - path.stat().st_mtime) > 30 * 86400:
            path.write_text(json.dumps(_get("https://www.sec.gov/files/company_tickers.json")))
        raw = json.loads(path.read_text())
        _TICKERS = {v["ticker"].upper(): str(v["cik_str"]).zfill(10) for v in raw.values()}
    return _TICKERS.get(ticker.upper().replace(".", "-"))


_FACTS_MEM: dict = {}
_HIST_SCREEN: dict = {}   # كاش الفحص التاريخي (backtest) مشترك بين الفرق


def _facts(cik: str) -> dict:
    if cik in _FACTS_MEM:
        return _FACTS_MEM[cik]
    _FACTS_MEM[cik] = _facts_load(cik)
    return _FACTS_MEM[cik]


def _facts_load(cik: str) -> dict:
    p = FACTS_DIR / f"{cik}.json"
    if p.exists() and (time.time() - p.stat().st_mtime) < 7 * 86400:
        return json.loads(p.read_text())
    d = _get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json")
    sub = _get(f"https://data.sec.gov/submissions/CIK{cik}.json")
    d["_sic"] = sub.get("sic")
    d["_sicDescription"] = sub.get("sicDescription")
    p.write_text(json.dumps(d))
    return d


def _points(facts: dict, tag: str, asof: date, ns="us-gaap", unit="USD"):
    try:
        rows = facts["facts"][ns][tag]["units"][unit]
    except KeyError:
        return []
    out = [r for r in rows if r.get("form") in FLOW_FORMS and r.get("filed") and
           date.fromisoformat(r["filed"]) <= asof]
    return out


def _latest_instant(facts, tag, asof):
    pts = [p for p in _points(facts, tag, asof) if "start" not in p]
    if not pts:
        return None
    pts.sort(key=lambda p: (p["end"], p["filed"]))
    last = pts[-1]
    if (asof - date.fromisoformat(last["end"])).days > 400:
        return None
    return float(last["val"]), last["end"]


def _ttm_flow(facts, tag, asof):
    """دخل/إيراد آخر 12 شهر: من التقرير السنوي الأحدث (مدة ~سنة)."""
    pts = [p for p in _points(facts, tag, asof) if "start" in p]
    annual = [p for p in pts if 340 <= (date.fromisoformat(p["end"]) - date.fromisoformat(p["start"])).days <= 380]
    if not annual:
        return None
    annual.sort(key=lambda p: (p["end"], p["filed"]))
    last = annual[-1]
    if (asof - date.fromisoformat(last["end"])).days > 500:
        return None
    return float(last["val"]), last["end"]


def _shares(facts, asof):
    for ns, tag in (("dei", "EntityCommonStockSharesOutstanding"),
                    ("us-gaap", "CommonStockSharesOutstanding")):
        try:
            rows = facts["facts"][ns][tag]["units"]["shares"]
        except KeyError:
            continue
        rows = [r for r in rows if r.get("filed") and date.fromisoformat(r["filed"]) <= asof]
        if rows:
            rows.sort(key=lambda r: (r["end"], r["filed"]))
            # بعض الشركات تبلّغ عن أكثر من فئة أسهم بنفس التاريخ — نجمعها
            last_end = rows[-1]["end"]
            same = {r["val"] for r in rows if r["end"] == last_end and r["filed"] == rows[-1]["filed"]}
            return float(sum(same))
    return None


class Mufti:
    name = "المفتي"

    def __init__(self, team="main", journal: bool = True):
        self.j = Journal("mufti", team)
        self.j.enabled = journal
        self.cache = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}

    def _save(self):
        CACHE.write_text(json.dumps(self.cache, ensure_ascii=False, indent=1), encoding="utf-8")

    def screen(self, ticker: str, price: float, asof: date | None = None, live: bool = True) -> dict:
        """يرجع {verdict, reason, ratios, purification_ratio}. live=True يحفظ ويضيف للقائمة السوداء."""
        asof = asof or date.today()
        t = ticker.upper()
        key = t if live else f"{t}@{asof.isoformat()[:7]}"   # backtest: كاش شهري
        cached = self.cache.get(key) if live else _HIST_SCREEN.get(key)
        if cached and (asof - date.fromisoformat(cached["asof"])).days < C.SHARIA_RESCREEN_DAYS:
            return cached

        if t in C.CERTIFIED_HALAL_ETFS:
            res = {"verdict": HALAL, "reason": f"ETF معتمد شرعياً: {C.CERTIFIED_HALAL_ETFS[t]}",
                   "ratios": {}, "purification_ratio": 0.0, "purification_note":
                   "الصندوق يطهّر داخلياً أو ينشر نسبة التطهير — راجعها من موقع الصندوق"}
        else:
            res = self._screen_stock(t, price, asof)
        res["asof"] = asof.isoformat()
        res["ticker"] = t
        if live:
            self.cache[key] = res
        else:
            _HIST_SCREEN[key] = res
        if live:
            self._save()
            if res["verdict"] != HALAL:
                blacklist.add_ticker(t, f"فشل فحص AAOIFI ({res['verdict']}): {res['reason']}")
        self.j.think(f"فحص {t}: {res['verdict']} — {res['reason']}", ts=str(asof), ratios=res.get("ratios"))
        return res

    def _screen_stock(self, t, price, asof) -> dict:
        try:
            cik = cik_for(t)
        except RuntimeError as e:
            return {"verdict": DOUBT, "reason": f"ما قدرت أوصل لـ SEC: {e}", "ratios": {}, "purification_ratio": None}
        if not cik:
            return {"verdict": DOUBT, "reason": "ما لقيت الشركة في SEC (ليست أمريكية أو أداة غير سهم)",
                    "ratios": {}, "purification_ratio": None}
        try:
            f = _facts(cik)
        except RuntimeError as e:
            return {"verdict": DOUBT, "reason": str(e), "ratios": {}, "purification_ratio": None}

        sic = int(f["_sic"]) if f.get("_sic") else None
        sicd = f.get("_sicDescription")
        if sic in HARAM_SIC:
            return {"verdict": HARAM, "reason": f"النشاط الأساسي محرم: SIC {sic} {sicd}", "ratios": {"sic": sic},
                    "purification_ratio": None}
        if sic in DOUBT_SIC or sic is None:
            return {"verdict": DOUBT, "reason": f"النشاط يحتاج مراجعة يدوية: SIC {sic} {sicd}", "ratios": {"sic": sic},
                    "purification_ratio": None}

        shares = _shares(f, asof)
        if not shares or not price:
            return {"verdict": DOUBT, "reason": "عدد الأسهم أو السعر غير متوفر", "ratios": {}, "purification_ratio": None}
        mcap = shares * price

        def instant_sum(tags):
            vals = {}
            for tg in tags:
                v = _latest_instant(f, tg, asof)
                if v:
                    vals[tg] = v[0]
            return vals

        dv = instant_sum(DEBT_TAGS)
        # تجنب الحساب المزدوج: LongTermDebt (إجمالي) أو (Noncurrent + Current)
        lt = dv.get("LongTermDebt") or dv.get("LongTermDebtAndCapitalLeaseObligations") or \
            (dv.get("LongTermDebtNoncurrent", 0) + dv.get("LongTermDebtCurrent", 0))
        st = max(dv.get("DebtCurrent", 0) - dv.get("LongTermDebtCurrent", 0), 0) + \
            dv.get("ShortTermBorrowings", 0) + dv.get("CommercialPaper", 0)
        debt = lt + st + dv.get("ConvertibleNotesPayable", 0) + (dv.get("NotesPayable", 0) if not lt else 0)

        cv = instant_sum(CASH_TAGS)
        cash = max(cv.get("CashAndCashEquivalentsAtCarryingValue", 0),
                   cv.get("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents", 0))
        secs = max(cv.get("ShortTermInvestments", 0), cv.get("MarketableSecuritiesCurrent", 0),
                   cv.get("AvailableForSaleSecuritiesDebtSecuritiesCurrent", 0)) + \
            max(cv.get("MarketableSecuritiesNoncurrent", 0), cv.get("AvailableForSaleSecuritiesDebtSecuritiesNoncurrent", 0)) + \
            cv.get("HeldToMaturitySecurities", 0)
        interest_assets = cash + secs   # تحفّظ: نعتبر كل النقد بفائدة لأن التفصيل غير منشور

        rev = None
        for tg in REV_TAGS:
            rev = _ttm_flow(f, tg, asof)
            if rev:
                break
        impure = 0.0
        for tg in IMPURE_TAGS:
            v = _ttm_flow(f, tg, asof)
            if v:
                impure = max(impure, v[0])
        if not rev or rev[0] <= 0:
            return {"verdict": DOUBT, "reason": "الإيرادات غير متوفرة في القوائم", "ratios": {}, "purification_ratio": None}

        r = {"debt_to_mcap": debt / mcap, "interest_assets_to_mcap": interest_assets / mcap,
             "impure_to_revenue": impure / rev[0], "mcap": mcap, "sic": sic}
        fails = []
        if r["debt_to_mcap"] >= C.AAOIFI_MAX_DEBT_TO_MCAP:
            fails.append(f"الديون {r['debt_to_mcap']:.1%} ≥ 30%")
        if r["interest_assets_to_mcap"] >= C.AAOIFI_MAX_INTEREST_SECURITIES_TO_MCAP:
            fails.append(f"الودائع/الأوراق بفائدة {r['interest_assets_to_mcap']:.1%} ≥ 30%")
        if r["impure_to_revenue"] >= C.AAOIFI_MAX_IMPURE_INCOME_TO_REVENUE:
            fails.append(f"الدخل المحرم {r['impure_to_revenue']:.2%} ≥ 5%")
        if fails:
            return {"verdict": HARAM, "reason": "؛ ".join(fails), "ratios": r, "purification_ratio": r["impure_to_revenue"]}
        return {"verdict": HALAL,
                "reason": f"ديون {r['debt_to_mcap']:.1%}، نقد/أوراق {r['interest_assets_to_mcap']:.1%}، "
                          f"دخل محرم {r['impure_to_revenue']:.2%} — {sicd}",
                "ratios": r, "purification_ratio": r["impure_to_revenue"]}

    def vote(self, ticker: str, price: float, asof: date | None = None, live=True) -> tuple[bool, str, dict]:
        res = self.screen(ticker, price, asof, live)
        ok = res["verdict"] == HALAL
        return ok, ("موافق: " if ok else "فيتو: ") + res["reason"], res

    @staticmethod
    def purification_amount(profit: float, purification_ratio: float | None) -> float:
        """مبلغ التطهير = نسبة الدخل المحرم × الربح (فقط للصفقات الرابحة)."""
        if profit <= 0:
            return 0.0
        return round(profit * (purification_ratio or 0.0), 4)
