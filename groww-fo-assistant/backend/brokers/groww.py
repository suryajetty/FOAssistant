"""Optional Groww broker connector. Market-data dashboard does not depend on it."""
import os

def configuration_status():
    has_token = bool(os.getenv("GROWW_ACCESS_TOKEN", "").strip())
    has_totp = bool(os.getenv("GROWW_API_KEY", "").strip() and os.getenv("GROWW_TOTP_SECRET", "").strip())
    return {
        "configured": has_token or has_totp,
        "mode": "configured but not connected" if (has_token or has_totp) else "not configured",
        "orders_enabled": False,
        "message": "Groww Trading API subscription and permissions may be required. No orders are placed by this application."
    }
