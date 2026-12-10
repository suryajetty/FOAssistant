def calculate_quantity(capital: float, risk_amount: float, entry: float,
                       stop: float, lot_size: int = 1, reserve: float = 10000):
    if capital <= 0 or risk_amount <= 0 or entry <= 0 or stop <= 0 or lot_size <= 0:
        raise ValueError("All inputs must be positive.")
    if risk_amount > 900:
        raise ValueError("Configured risk exceeds the user's ₹900 per-trade ceiling.")
    if abs(entry - stop) <= 0:
        raise ValueError("Entry and stop must be different.")
    usable = max(0, capital - reserve)
    risk_per_unit = abs(entry - stop)
    qty_by_risk = int(risk_amount // risk_per_unit)
    qty_by_capital = int(usable // entry)
    units = min(qty_by_risk, qty_by_capital)
    lots = units // lot_size
    qty = lots * lot_size
    return {
        "quantity": qty, "lots": lots, "lot_size": lot_size,
        "estimated_risk": round(qty * risk_per_unit, 2),
        "estimated_notional": round(qty * entry, 2),
        "usable_capital": round(usable, 2),
        "warning": "Illustrative calculator. For options, use option premium and premium stop distance; verify current lot size, margin, slippage and charges."
    }

def validate_daily_loss(realized_loss: float, daily_limit: float = 1200):
    remaining = max(0.0, daily_limit - max(0.0, realized_loss))
    return {"daily_limit": daily_limit, "realized_loss": realized_loss,
            "remaining_loss_budget": remaining, "trading_locked": realized_loss >= daily_limit}
