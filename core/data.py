"""بيانات الأسعار من مصادر مجانية فقط: Yahoo Finance (yfinance) ثم Stooq كبديل.
كل شي ينحفظ في data/prices/ علشان ما نعيد التحميل.
"""
from __future__ import annotations

import io
import time
from pathlib import Path

import pandas as pd
import requests

from config import DATA, HTTP_USER_AGENT

PRICE_DIR = DATA / "prices"
PRICE_DIR.mkdir(parents=True, exist_ok=True)


class DataUnavailable(RuntimeError):
    """ما قدرنا نجيب بيانات حقيقية. ممنوع نكمّل ببيانات مصطنعة."""


def _cache_path(ticker: str) -> Path:
    return PRICE_DIR / f"{ticker.upper()}.csv"


def _from_yahoo(ticker: str, start: str, end: str | None) -> pd.DataFrame:
    import yfinance as yf
    df = yf.download(ticker, start=start, end=end, auto_adjust=True, progress=False, threads=False)
    if df is None or df.empty:
        raise DataUnavailable(f"yahoo empty for {ticker}")
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.rename(columns=str.title)[["Open", "High", "Low", "Close", "Volume"]]
    df.index = pd.to_datetime(df.index).tz_localize(None)
    return df


def _from_stooq(ticker: str, start: str, end: str | None) -> pd.DataFrame:
    url = f"https://stooq.com/q/d/l/?s={ticker.lower()}.us&i=d"
    r = requests.get(url, headers={"User-Agent": HTTP_USER_AGENT}, timeout=30)
    r.raise_for_status()
    df = pd.read_csv(io.StringIO(r.text))
    if "Date" not in df.columns or df.empty:
        raise DataUnavailable(f"stooq empty for {ticker}")
    df["Date"] = pd.to_datetime(df["Date"])
    df = df.set_index("Date")[["Open", "High", "Low", "Close", "Volume"]]
    df = df.loc[start:end] if end else df.loc[start:]
    return df


def get_history(ticker: str, start: str = "2020-06-01", end: str | None = None,
                refresh: bool = False) -> pd.DataFrame:
    """أسعار يومية معدّلة (OHLCV). ترفع DataUnavailable لو كل المصادر فشلت."""
    path = _cache_path(ticker)
    if path.exists() and not refresh:
        df = pd.read_csv(path, index_col=0, parse_dates=True)
        last = df.index.max()
        if end is not None or (pd.Timestamp.now() - last).days <= 1:
            return df.loc[start:end] if end else df.loc[start:]
    errors = []
    for fn in (_from_yahoo, _from_stooq):
        for attempt in range(3):
            try:
                df = fn(ticker, start, end)
                df = df[~df.index.duplicated()].sort_index().dropna(subset=["Close"])
                df.to_csv(path)
                return df
            except Exception as e:  # noqa: BLE001 — نجرب المصدر الثاني
                errors.append(f"{fn.__name__}#{attempt}: {e}")
                time.sleep(1.5 * (attempt + 1))
    raise DataUnavailable(f"{ticker}: " + " | ".join(errors[-2:]))


def get_many(tickers, start="2020-06-01", end=None) -> dict[str, pd.DataFrame]:
    out, failed = {}, []
    for t in tickers:
        try:
            out[t] = get_history(t, start, end)
        except DataUnavailable as e:
            failed.append(str(e))
    if failed:
        print(f"[data] {len(failed)} tickers failed:\n  " + "\n  ".join(failed[:10]))
    return out


def latest_price(ticker: str) -> float:
    """آخر سعر حقيقي (للتداول الوهمي الحي)."""
    import yfinance as yf
    try:
        fi = yf.Ticker(ticker).fast_info
        p = float(fi["last_price"])
        if p > 0:
            return p
    except Exception:  # noqa: BLE001
        pass
    df = get_history(ticker, start=(pd.Timestamp.now() - pd.Timedelta(days=10)).strftime("%Y-%m-%d"), refresh=True)
    return float(df["Close"].iloc[-1])


def latest_prices(tickers) -> dict[str, float]:
    """أسعار اللحظة لعدة أسهم بطلب واحد (أسرع وأخف على Yahoo)."""
    import yfinance as yf
    tickers = sorted(set(tickers))
    out = {}
    if not tickers:
        return out
    try:
        df = yf.download(tickers, period="1d", interval="1m", progress=False, threads=False, auto_adjust=True)
        close = df["Close"] if "Close" in df else df
        if isinstance(close, pd.Series):
            close = close.to_frame(tickers[0])
        for t in tickers:
            if t in close and close[t].dropna().size:
                out[t] = float(close[t].dropna().iloc[-1])
    except Exception:  # noqa: BLE001
        pass
    for t in tickers:
        if t not in out:
            try:
                out[t] = latest_price(t)
            except DataUnavailable:
                pass
    return out
