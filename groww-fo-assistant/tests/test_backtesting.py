import pytest

from backend.backtesting.engine import run_backtest


def candles(count=90):
    rows = []
    price = 22000.0
    for i in range(count):
        # A repeating pullback followed by a strong continuation creates
        # momentum swings while retaining an upward drift.
        phase = i % 12
        change = 18 if phase < 8 else -5
        price += change
        rows.append({
            "time": f"2026-01-{1 + i // 48:02d}T{(i // 2) % 24:02d}:{(i % 2) * 30:02d}:00Z",
            "open": price - 1,
            "high": price + 10,
            "low": price - 8,
            "close": price + 3,
            "volume": 1000 + (i % 5) * 100,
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
