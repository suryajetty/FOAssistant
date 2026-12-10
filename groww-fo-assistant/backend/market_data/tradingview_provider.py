"""TradingView chart embed configuration; no scraping or indicator-value extraction."""
TV_SYMBOLS = {"NIFTY": "NSE:NIFTY", "BANKNIFTY": "NSE:BANKNIFTY"}

def chart_config(underlying: str, interval: str = "5"):
    if underlying not in TV_SYMBOLS:
        raise ValueError("Unsupported underlying")
    if interval not in ("5", "15", "60", "D"):
        raise ValueError("Unsupported TradingView interval")
    return {
        "symbol": TV_SYMBOLS[underlying],
        "interval": interval,
        "theme": "dark",
        "style": "1",
        "locale": "en",
        "hide_top_toolbar": False,
        "allow_symbol_change": False
    }
