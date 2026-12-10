import pytest

from backend.backtesting.engine import run_backtest


def candles(count=80):
    rows = []
    price = 22000.0
    for i in range(count):
        # A smooth upward series gives the trend indicators time to initialize.
        price += 12
        rows.append({
            "time": f"2026-01-01T00:{i:02d}:00Z",
            "open": price - 2, "high": price + 8,
            "low": price - 6, "close": price + 4, "volume": 1000,
        })
    return rows


def test_backtest_returns_metrics_and_discloses_limitations():
    result = run_backtest(candles())
    assert result["mode"] == "historical_underlying_points_simulation"
    assert set(("trade_count", "win_rate_pct", "profit_factor",
                "max_drawdown_pct", "max_consecutive_losses")) <= set(result["metrics"])
    assert result["metrics"]["trade_count"] >= 1
    assert any("not CE/PE" in item for item in result["limitations"])


def test_backtest_rejects_short_history():
    with pytest.raises(ValueError, match="At least 27 candles"):
        run_backtest(candles(20))


def test_backtest_rejects_invalid_capital():
    with pytest.raises(ValueError, match="initial_capital"):
        run_backtest(candles(), 0)
