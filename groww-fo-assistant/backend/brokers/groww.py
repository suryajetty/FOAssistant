"""Groww Trading API configuration status (read-only integration)."""
import os


def configuration_status():
    has_token = bool(os.getenv("GROWW_ACCESS_TOKEN", "").strip())
    has_keypair = bool(os.getenv("GROWW_API_KEY", "").strip() and os.getenv("GROWW_API_SECRET", "").strip())
    has_totp = bool(os.getenv("GROWW_TOTP_TOKEN", "").strip() and os.getenv("GROWW_TOTP_SECRET", "").strip())
    configured = has_token or has_keypair or has_totp
    mode = "access_token" if has_token else "api_key_secret" if has_keypair else "totp" if has_totp else "not_configured"
    return {
        "configured": configured,
        "mode": mode,
        "orders_enabled": False,
        "message": "Groww SDK credentials are present; connectivity is verified on a market-data request." if configured
                   else "Configure Groww credentials in the backend environment. Never commit real secrets.",
    }
