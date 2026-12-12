"""Read-only Groww Python SDK adapter for option-chain research.

Supports SDK authentication using either:
- GROWW_API_KEY + GROWW_API_SECRET (daily approval may be required), or
- GROWW_TOTP_TOKEN + GROWW_TOTP_SECRET (TOTP flow).

A pre-generated GROWW_ACCESS_TOKEN is also accepted for short-lived testing.
No order-placement methods are exposed here.
"""
import os
from functools import lru_cache

from fastapi import APIRouter, HTTPException, Query

router = APIRouter(prefix="/api/groww", tags=["Groww market data"])


def _get_client():
    try:
        from growwapi import GrowwAPI
    except ImportError:
        raise HTTPException(503, "Groww SDK is missing. Install requirements.txt (growwapi).")

    access_token = os.getenv("GROWW_ACCESS_TOKEN", "").strip()
    api_key = os.getenv("GROWW_API_KEY", "").strip()
    api_secret = os.getenv("GROWW_API_SECRET", "").strip()
    totp_token = os.getenv("GROWW_TOTP_TOKEN", "").strip()
    totp_secret = os.getenv("GROWW_TOTP_SECRET", "").strip()

    try:
        if access_token:
            token = access_token
        elif api_key and api_secret:
            token = GrowwAPI.get_access_token(api_key=api_key, secret=api_secret)
        elif totp_token and totp_secret:
            import pyotp
            otp = pyotp.TOTP(totp_secret).now()
            token = GrowwAPI.get_access_token(api_key=totp_token, totp=otp)
        else:
            raise HTTPException(
                503,
                "Groww credentials missing. Configure access token, API key/secret, or TOTP token/secret in backend environment."
            )
        return GrowwAPI(token)
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(502, f"Groww authentication failed: {type(exc).__name__}. Check credentials, daily approval and API subscription.")


def _sdk_call(method_name, **kwargs):
    client = _get_client()
    method = getattr(client, method_name, None)
    if not callable(method):
        raise HTTPException(502, f"Installed Groww SDK does not expose {method_name}; upgrade growwapi.")
    try:
        return method(**kwargs)
    except Exception as exc:
        message = str(exc).lower()
        if "rate" in message or "429" in message:
            raise HTTPException(503, "Groww API rate limit reached. Retry after the limit window.")
        if "auth" in message or "token" in message or "401" in message or "403" in message:
            raise HTTPException(502, "Groww authentication or API permission failed.")
        raise HTTPException(502, f"Groww {method_name} request failed: {type(exc).__name__}.")


@router.get("/status")
def groww_data_status():
    has_token = bool(os.getenv("GROWW_ACCESS_TOKEN", "").strip())
    has_keypair = bool(os.getenv("GROWW_API_KEY", "").strip() and os.getenv("GROWW_API_SECRET", "").strip())
    has_totp = bool(os.getenv("GROWW_TOTP_TOKEN", "").strip() and os.getenv("GROWW_TOTP_SECRET", "").strip())
    return {
        "provider": "Groww Python SDK",
        "configured": has_token or has_keypair or has_totp,
        "auth_mode": "access_token" if has_token else "api_key_secret" if has_keypair else "totp" if has_totp else "not_configured",
        "data_mode": "read_only",
        "orders_enabled": False,
    }


@router.get("/option-chain")
def option_chain(
    underlying: str = Query("NIFTY", pattern="^(NIFTY|BANKNIFTY)$"),
    expiry_date: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"),
):
    from datetime import date
    try:
        date.fromisoformat(expiry_date)
    except ValueError:
        raise HTTPException(422, "expiry_date must be a valid YYYY-MM-DD date.")
    client = _get_client()
    try:
        raw = client.get_option_chain(
            exchange=client.EXCHANGE_NSE,
            underlying=underlying,
            expiry_date=expiry_date,
        )
    except Exception as exc:
        # Expose only the SDK's documented diagnostic fields; never serialize
        # exception reprs, request headers, or authentication data.
        error_code = getattr(exc, "code", None)
        error_message = getattr(exc, "msg", None)
        detail = {
            "message": "Groww option-chain request was rejected.",
            "exception": type(exc).__name__,
        }
        if error_code is not None:
            detail["groww_code"] = str(error_code)[:80]
        if error_message:
            detail["groww_message"] = str(error_message)[:300]
        raise HTTPException(502, detail)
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
        "provider": "Groww Python SDK",
        "exchange": "NSE",
        "underlying": underlying,
        "expiry_date": expiry_date,
        "underlying_ltp": raw.get("underlying_ltp"),
        "contracts": rows,
        "data_status": "Groww SDK response; verify timestamp and market session",
        "orders_enabled": False,
    }


@router.get("/quote")
def contract_quote(trading_symbol: str = Query(..., min_length=3, max_length=64)):
    client = _get_client()
    raw = _sdk_call(
        "get_quote",
        exchange=client.EXCHANGE_NSE,
        segment=client.SEGMENT_FNO,
        trading_symbol=trading_symbol,
    )
    depth = raw.get("depth") or {}
    buy = (depth.get("buy") or [{}])[0]
    sell = (depth.get("sell") or [{}])[0]
    return {
        "provider": "Groww Python SDK",
        "trading_symbol": trading_symbol,
        "last_price": raw.get("last_price"),
        "bid_price": raw.get("bid_price", buy.get("price")),
        "bid_quantity": raw.get("bid_quantity", buy.get("quantity")),
        "offer_price": raw.get("offer_price", sell.get("price")),
        "offer_quantity": raw.get("offer_quantity", sell.get("quantity")),
        "volume": raw.get("volume"),
        "open_interest": raw.get("open_interest"),
        "oi_day_change": raw.get("oi_day_change"),
        "last_trade_time": raw.get("last_trade_time"),
        "data_status": "Groww SDK response; verify timestamp and market session",
        "orders_enabled": False,
    }
