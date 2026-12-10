import json
from backend.agents.workflow import run_workflow


def flat_candles(n=40):
    rows = []
    for i in range(n):
        price = 22000.0
        rows.append({
            "time": f"2026-01-01T00:{i:02d}:00Z",
            "open": price, "high": price + 2, "low": price - 2,
            "close": price, "volume": 1000
        })
    return rows


def test_wait_workflow_has_no_plan_and_is_json_safe():
    result = run_workflow(
        "NIFTY", flat_candles(),
        {"source": "test", "data_status": "ok"},
        {"capital": 30000, "risk_per_trade": 750}
    )
    assert result["workflow_status"] == "wait"
    assert result["market_bias"] == "WAIT"
    assert result["plan"] is None
    json.dumps(result, allow_nan=False)


def test_insufficient_candles_block_workflow():
    result = run_workflow("NIFTY", flat_candles(10))
    assert result["workflow_status"] == "wait"
    assert result["plan"] is None
    assert result["agents"][0]["status"] == "blocked"
