"""مؤشرات فنية بسيطة بدون مكتبات مدفوعة."""
import numpy as np
import pandas as pd


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    d = df.copy()
    c, h, l, v = d["Close"], d["High"], d["Low"], d["Volume"]
    d["sma20"] = c.rolling(20).mean()
    d["sma50"] = c.rolling(50).mean()
    d["sma200"] = c.rolling(200).mean()
    d["ret1"] = c.pct_change()
    d["ret5"] = c.pct_change(5)
    d["ret20"] = c.pct_change(20)
    d["vol20"] = d["ret1"].rolling(20).std() * np.sqrt(252)
    prev_c = c.shift(1)
    tr = pd.concat([h - l, (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    d["atr14"] = tr.rolling(14).mean()
    delta = c.diff()
    up = delta.clip(lower=0).ewm(alpha=1 / 14, adjust=False).mean()
    dn = (-delta.clip(upper=0)).ewm(alpha=1 / 14, adjust=False).mean()
    d["rsi14"] = 100 - 100 / (1 + up / dn.replace(0, np.nan))
    d["vavg20"] = v.rolling(20).mean()
    d["vavg50"] = v.rolling(50).mean()
    d["vratio"] = d["vavg20"] / d["vavg50"]          # تصاعد الحجم التدريجي ("الهمس")
    d["vspike"] = v / d["vavg20"]                    # قفزة حجم يوم واحد (تحذير اصطناعي)
    # كم يوم من آخر 10 كان الإغلاق فوق الافتتاح مع حجم فوق المتوسط = زخم موزّع وحقيقي
    d["up_vol_days10"] = ((c > d["Open"]) & (v > d["vavg20"])).astype(int).rolling(10).sum()
    d["high20"] = h.rolling(20).max()
    d["dd_from_high60"] = c / c.rolling(60).max() - 1
    return d
