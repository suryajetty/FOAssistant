from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.market_data import groww_options

app = FastAPI()
app.include_router(groww_options.router)
client = TestClient(app)


class FakeGroww:
    EXCHANGE_NSE = "NSE"
    SEGMENT_FNO = "FNO"

    def get_option_chain(self, **kwargs):
        assert kwargs == {
            "exchange": "NSE",
            "underlying": "NIFTY",
            "expiry_date": "2026-12-17",
        }
        return {
            "underlying_ltp": 25000,
            "strikes": {
                "25000": {
                    "CE": {"trading_symbol": "NIFTYTESTCE", "ltp": 100,
                           "open_interest": 1200, "volume": 500,
                           "greeks": {"delta": 0.5, "iv": 14}},
                    "PE": {"trading_symbol": "NIFTYTESTPE", "ltp": 95,
                           "open_interest": 1300, "volume": 600,
                           "greeks": {"delta": -0.5, "iv": 15}},
                }
            },
        }

    def get_quote(self, **kwargs):
        assert kwargs["segment"] == "FNO"
        return {
            "last_price": 101,
            "volume": 900,
            "open_interest": 1800,
            "depth": {
                "buy": [{"price": 100.5, "quantity": 20}],
                "sell": [{"price": 101.5, "quantity": 30}],
            },
        }


def test_option_chain_normalizes_calls_and_puts(monkeypatch):
    monkeypatch.setattr(groww_options, "_get_client", lambda: FakeGroww())
    response = client.get(
        "/api/groww/option-chain?underlying=NIFTY&expiry_date=2026-12-17"
    )
    assert response.status_code == 200
    body = response.json()
    assert body["underlying_ltp"] == 25000
    assert [row["option_type"] for row in body["contracts"]] == ["CE", "PE"]
    assert body["contracts"][0]["iv"] == 14
    assert body["orders_enabled"] is False


def test_option_chain_rejects_invalid_expiry(monkeypatch):
    response = client.get(
        "/api/groww/option-chain?underlying=NIFTY&expiry_date=17-12-2026"
    )
    assert response.status_code == 422


def test_option_chain_rejects_impossible_calendar_date(monkeypatch):
    response = client.get(
        "/api/groww/option-chain?underlying=NIFTY&expiry_date=2026-99-99"
    )
    assert response.status_code == 422


def test_quote_uses_fno_segment_and_normalizes_depth(monkeypatch):
    monkeypatch.setattr(groww_options, "_get_client", lambda: FakeGroww())
    response = client.get("/api/groww/quote?trading_symbol=NIFTYTESTCE")
    assert response.status_code == 200
    body = response.json()
    assert body["last_price"] == 101
    assert body["bid_price"] == 100.5
    assert body["offer_price"] == 101.5
    assert body["orders_enabled"] is False


def test_missing_credentials_returns_configuration_error(monkeypatch):
    monkeypatch.delenv("GROWW_ACCESS_TOKEN", raising=False)
    monkeypatch.delenv("GROWW_API_KEY", raising=False)
    monkeypatch.delenv("GROWW_API_SECRET", raising=False)
    monkeypatch.delenv("GROWW_TOTP_TOKEN", raising=False)
    monkeypatch.delenv("GROWW_TOTP_SECRET", raising=False)
    response = client.get(
        "/api/groww/option-chain?underlying=NIFTY&expiry_date=2026-12-17"
    )
    assert response.status_code == 503
