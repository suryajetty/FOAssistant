"""Historical backtest for the underlying-index signal only.

This is a research simulator, not an options strategy or execution engine.
Signals are evaluated on a completed candle and entries occur at the next
candle open to avoid look-ahead bias. If stop and target are both touched
within one candle, the stop is assumed to fill first (conservative ordering).
"""
from __future__ import annotations

from typing import Any

from backend.strategies.indicators import enrich
from backend.strategies.signals import evaluate


def _number(value: Any, name: str) -> float:
    try:
        result = float(value)
    except (TypeError, ValueError):
        raise ValueError(f"Invalid {name} value.") from None
    if result != result or result in (float("inf"), float("-inf")):
        raise ValueError(f"Invalid {name} value.")
    return result


def run_backtest(candles: list[dict], initial_capital: float = 30000.0) -> dict:
    """Run a one-unit, long/short underlying points simulation."""
    capital = _number(initial_capital, "initial_capital")
    if capital <= 0:
        raise ValueError("initial_capital must be greater than zero.")
    if not isinstance(candles, list) or len(candles) < 27:
        raise ValueError("At least 27 candles are required for a backtest.")

    rows = enrich(candles)
    trades: list[dict] = []
    equity = capital
    peak = capital
    max_drawdown = 0.0
    consecutive_losses = 0
    max_consecutive_losses = 0
    i = 24

    while i < len(rows) - 1:
        signal = evaluate(rows[: i + 1])
        side = signal.get("bias")
        if side not in ("BULLISH", "BEARISH"):
            i += 1
            continue

        atr = rows[i].get("atr14")
        if atr is None or float(atr) <= 0:
            i += 1
            continue

        entry_bar = rows[i + 1]
        entry = _number(entry_bar.get("open"), "open")
        distance = float(atr) * 1.5
        direction = 1.0 if side == "BULLISH" else -1.0
        stop = entry - direction * distance
        target = entry + direction * distance * 2.0
        exit_price = None
        exit_index = None
        exit_reason = None

        for j in range(i + 1, len(rows)):
            bar = rows[j]
            high = _number(bar.get("high"), "high")
            low = _number(bar.get("low"), "low")
            if direction > 0:
                stop_hit, target_hit = low <= stop, high >= target
            else:
                stop_hit, target_hit = high >= stop, low <= target
            if stop_hit:
                exit_price, exit_index, exit_reason = stop, j, "STOP"
                break
            if target_hit:
                exit_price, exit_index, exit_reason = target, j, "TARGET"
                break

        if exit_price is None:
            last = rows[-1]
            exit_price = _number(last.get("close"), "close")
            exit_index, exit_reason = len(rows) - 1, "END_OF_DATA"

        pnl = (exit_price - entry) * direction
        equity += pnl
        peak = max(peak, equity)
        drawdown = (peak - equity) / peak if peak > 0 else 0.0
        max_drawdown = max(max_drawdown, drawdown)
        if pnl < 0:
            consecutive_losses += 1
            max_consecutive_losses = max(max_consecutive_losses, consecutive_losses)
        else:
            consecutive_losses = 0

        trades.append({
            "side": side, "signal_time": rows[i].get("time"),
            "entry_time": entry_bar.get("time"), "exit_time": rows[exit_index].get("time"),
            "entry_price": round(entry, 4), "exit_price": round(exit_price, 4),
            "stop": round(stop, 4), "target": round(target, 4),
            "pnl_points": round(pnl, 4), "exit_reason": exit_reason,
            "equity": round(equity, 4),
        })
        i = exit_index + 1

    wins = sum(1 for trade in trades if trade["pnl_points"] > 0)
    gross_profit = sum(t["pnl_points"] for t in trades if t["pnl_points"] > 0)
    gross_loss = abs(sum(t["pnl_points"] for t in trades if t["pnl_points"] < 0))
    losses = len(trades) - wins
    return {
        "mode": "historical_underlying_points_simulation",
        "trades": trades,
        "metrics": {
            "trade_count": len(trades),
            "wins": wins,
            "losses": losses,
            "win_rate_pct": round(wins / len(trades) * 100, 2) if trades else 0.0,
            "net_pnl_points": round(sum(t["pnl_points"] for t in trades), 4),
            "profit_factor": round(gross_profit / gross_loss, 4) if gross_loss else (None if gross_profit == 0 else "inf"),
            "max_drawdown_pct": round(max_drawdown * 100, 2),
            "max_consecutive_losses": max_consecutive_losses,
            "ending_equity_points_basis": round(equity, 4),
        },
        "limitations": [
            "Underlying index points only; not CE/PE option premium returns.",
            "One unit per trade; no lot sizing, brokerage, taxes, slippage or spread model.",
            "Signals use completed candles; entries occur at the following candle open.",
            "When stop and target are both touched in one candle, stop is assumed first.",
            "Public fallback history may be delayed or incomplete; results are not predictive.",
        ],
    }
