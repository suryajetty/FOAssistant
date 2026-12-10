"""Public-market-data adapter.

This does NOT scrape NSE website pages or claim an exchange-authorized live feed.
Yahoo Finance symbols are used as a development fallback; availability, delay,
accuracy and permitted use are controlled by that provider. Treat data as
indicative and verify quotes with an authorized broker/exchange feed before trading.
"""
from datetime import datetime, timezone
import pandas as pd
import yfinance as yf

SYMBOLS = {"NIFTY": "^NSEI", "BANKNIFTY": "^NSEBANK", "INDIA_VIX": "^INDIAVIX"}

def _clean(df):
    if df is None or df.empty:
        return []
    if isinstance(df.columns, pd.MultiIndex):
        df.columns = df.columns.get_level_values(0)
    df = df.reset_index()
    out = []
    for _, r in df.iterrows():
        stamp = r.get("Datetime", r.get("Date"))
        out.append({
            "time": stamp.isoformat() if hasattr(stamp, "isoformat") else str(stamp),
            "open": _num(r.get("Open")), "high": _num(r.get("High")),
            "low": _num(r.get("Low")), "close": _num(r.get("Close")),
            "volume": _num(r.get("Volume")) or 0
        })
    return out

def _num(v):
    try:
        n = float(v)
        return n if pd.notna(n) else None
    except (TypeError, ValueError):
        return None

def get_quote(key: str):
    if key not in SYMBOLS:
        raise ValueError(f"Unsupported symbol: {key}")
    ticker = yf.Ticker(SYMBOLS[key])
    hist = ticker.history(period="5d", interval="5m" if key != "INDIA_VIX" else "1d", auto_adjust=False)
    rows = _clean(hist)
    if not rows:
        raise RuntimeError(f"No quote data returned for {key}. Provider may be unavailable or market closed.")
    last = rows[-1]
    return {
        "symbol": key, "price": last["close"], "timestamp": last["time"],
        "source": "Yahoo Finance public data (unofficial fallback)",
        "data_status": "indicative / may be delayed",
        "is_exchange_live": False
    }

def get_candles(key: str, interval: str = "5m"):
    if key not in ("NIFTY", "BANKNIFTY"):
        raise ValueError("Candles are supported for NIFTY and BANKNIFTY only.")
    if interval not in ("5m", "15m", "1d"):
        raise ValueError("Supported intervals: 5m, 15m, 1d")
    period = "5d" if interval in ("5m", "15m") else "1y"
    df = yf.Ticker(SYMBOLS[key]).history(period=period, interval=interval, auto_adjust=False)
    return _clean(df)
