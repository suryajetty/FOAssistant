import json
import math
from backend.strategies.indicators import enrich
from backend.agents.workflow import run_workflow

def sample_candles(n=40):
    rows=[]
    for i in range(n):
        base=22000+i*2
        rows.append({"time":f"2026-01-01T00:{i:02d}:00Z","open":base,
                     "high":base+5,"low":base-4,"close":base+2,"volume":1000})
    return rows

def test_enrich_has_no_nonfinite_values():
    rows=sample_candles()
    rows[0]["volume"]=0
    result=enrich(rows)
    for row in result:
        for value in row.values():
            if isinstance(value,float):
                assert math.isfinite(value)
    json.dumps(result,allow_nan=False)

def test_workflow_json_serializable():
    result=run_workflow("NIFTY",sample_candles(),
        {"source":"test","data_status":"ok"},
        {"capital":30000,"risk_per_trade":750})
    json.dumps(result,allow_nan=False)
