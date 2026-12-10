"""Read-only Groww market-data adapter for option-chain research.

Credentials are read only from GROWW_ACCESS_TOKEN in the server environment.
This module deliberately exposes no order-placement methods.
"""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/api/groww", tags=["Groww market data"])
BASE_URL = "https://api.groww.in/v1"


def _get(path: str, params: dict):
    token = os.getenv("GROWW_ACCESS_TOKEN", "").strip()
    if not token:
        raise HTTPException(503, "Groww is not configured. Set GROWW_ACCESS_TOKEN in the backend environment; never commit it.")
    url = f"{BASE_URL}{path}?{urlencode(params)}"
    request = Request(url, headers={
        "Accept": "application/json",
        "Authorization": f"Bearer {token}",
        "X-API-VERSION": "1.0",
    })
    try:
        with urlopen(request, timeout=12) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as exc:
        if exc.code in (401, 403):
            raise HTTPException(502, "Groww authentication/permission failed. Check token validity and Trading API subscription.")
        if exc.code == 429:
            raise HTTPException(503, "Groww rate limit reached; retry after the limit window.")
        raise HTTPException(502, f"Groww API returned HTTP {exc.code}.")
    except (URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise HTTPException(502, f"Groww market-data request failed: {type(exc).__name__}.")
    if payload.get("status") != "SUCCESS":
        error = payload.get("error") or {}
        raise HTTPException(502, error.get("message", "Groww returned an unsuccessful response."))
    return payload.get("payload", {})


@router.get("/status")
def groww_data_status():
    configured = bool(os.getenv("GROWW_ACCESS_TOKEN", "").strip())
    return {
        "provider": "Groww Trading API",
        "configured": configured,
        "data_mode": "read_only",
        "orders_enabled": False,
        "message": "Configured; API connectivity is checked when a market-data request is made." if configured
                   else "Set GROWW_ACCESS_TOKEN in the backend environment. Do not put credentials in GitHub or the browser."
    }


@router.get("/option-chain")
def option_chain(
    underlying: str = Query("NIFTY", pattern="^(NIFTY|BANKNIFTY)$"),
    expiry_date: str = Query(..., pattern=r"^\\d{4}-\\d{2}-\\d{2}$"),
):
    raw = _get(f"/option-chain/exchange/NSE/underlying/{underlying}", {"expiry_date": expiry_date})
    strikes = raw.get("strikes") or {}
    rows = []
    for strike, sides in strikes.items():
        for option_type in ("CE", "PE"):
            contract = sides.get(option_type)
            if not contract:
                continue
            greeks = contract.get("greeks") or {}
            rows.append({
                "strike": float(strike),
                "option_type": option_type,
                "trading_symbol": contract.get("trading_symbol"),
                "ltp": contract.get("ltp"),
                "open_interest": contract.get("open_interest"),
                "volume": contract.get("volume"),
                "iv": greeks.get("iv"),
                "delta": greeks.get("delta"),
                "gamma": greeks.get("gamma"),
                "theta": greeks.get("theta"),
                "vega": greeks.get("vega"),
                "rho": greeks.get("rho"),
            })
    return {
        "provider": "Groww Trading API",
        "exchange": "NSE",
        "underlying": underlying,
        "expiry_date": expiry_date,
        "underlying_ltp": raw.get("underlying_ltp"),
        "contracts": rows,
        "data_status": "Groww API response; verify freshness and market session",
        "orders_enabled": False,
    }


@router.get("/quote")
def contract_quote(trading_symbol: str = Query(..., min_length=3, max_length=64)):
    raw = _get("/live-data/quote", {
        "exchange": "NSE", "segment": "FNO", "trading_symbol": trading_symbol
    })
    return {
        "provider": "Groww Trading API",
        "trading_symbol": trading_symbol,
        "last_price": raw.get("last_price"),
        "bid_price": raw.get("bid_price"),
        "bid_quantity": raw.get("bid_quantity"),
        "offer_price": raw.get("offer_price"),
        "offer_quantity": raw.get("offer_quantity"),
        "volume": raw.get("volume"),
        "open_interest": raw.get("open_interest"),
        "oi_day_change": raw.get("oi_day_change"),
        "last_trade_time": raw.get("last_trade_time"),
        "data_status": "Groww API response; verify freshness and market session",
        "orders_enabled": False,
    }
