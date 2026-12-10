def evaluate(candles):
    """Underlying directional bias only; not an option contract recommendation."""
    if len(candles) < 25:
        return {"bias": "WAIT", "reason": "At least 25 candles are required.", "setup": None}
    x = candles[-1]
    close, e9, e21, rsi, vwap, atr = (x.get(k) for k in ("close","ema9","ema21","rsi14","vwap","atr14"))
    if any(v is None for v in (close,e9,e21,rsi,atr)):
        return {"bias": "WAIT", "reason": "Indicator data is incomplete.", "setup": None}
    if e9 > e21 and close > e9 and (rsi or 0) >= 52 and (vwap is None or close >= vwap):
        bias, reason = "BULLISH", "EMA9 above EMA21; price confirms trend and RSI momentum."
    elif e9 < e21 and close < e9 and (rsi or 100) <= 48 and (vwap is None or close <= vwap):
        bias, reason = "BEARISH", "EMA9 below EMA21; price confirms trend and RSI momentum."
    else:
        bias, reason = "WAIT", "Trend and momentum conditions are not aligned."
    return {
        "bias": bias, "reason": reason,
        "reference_price": close,
        "indicative_stop_distance": round(float(atr) * 1.5, 2),
        "note": "Underlying bias only. No CE/PE strike, option premium, entry or live execution instruction."
    }
