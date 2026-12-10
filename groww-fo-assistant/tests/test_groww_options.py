from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.market_data import groww_options


app = FastAPI()
app.include_router(groww_options.router)
client = TestClient(app)


def test_option_chain_normalizes_calls_and_puts(monkeypatch):
    monkeypatch.setattr(groww_options, "_get", lambda path, params: {
        "underlying_ltp": 25000,
        "strikes": {
            "25000": {
                "CE": {"trading_symbol": "NIFTYTESTCE", "ltp": 100, "open_interest": 1200,
                       "volume": 500, "greeks": {"delta": 0.5, "iv": 14}},
                "PE": {"trading_symbol": "NIFTYTESTPE", "ltp": 95, "open_interest": 1300,
                       "volume": 600, "greeks": {"delta": -0.5, "iv": 15}},
            }
        },
    })
    response = client.get("/api/groww/option-chain?underlying=NIFTY&expiry_date=2026-12-17")
    assert response.status_code == 200
    body = response.json()
    assert body["underlying_ltp"] == 25000
    assert [row["option_type"] for row in body["contracts"]] == ["CE", "PE"]
    assert body["contracts"][0]["iv"] == 14
    assert body["orders_enabled"] is False


def test_option_chain_rejects_invalid_expiry():
    response = client.get("/api/groww/option-chain?underlying=NIFTY&expiry_date=17-12-2026")
    assert response.status_code == 422


def test_missing_token_returns_configuration_error(monkeypatch):
    monkeypatch.delenv("GROWW_ACCESS_TOKEN", raising=False)
    response = client.get("/api/groww/option-chain?underlying=NIFTY&expiry_date=2026-12-17")
    assert response.status_code == 503
