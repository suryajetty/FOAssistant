from .nse_provider import get_quote

def india_vix():
    return get_quote("INDIA_VIX")
