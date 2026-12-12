from pathlib import Path
from dotenv import load_dotenv
import asyncio
import math
from contextlib import suppress
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from backend.market_data.nse_provider import get_quote, get_candles
from backend.market_data.vix_provider import india_vix
from backend.market_data.tradingview_provider import chart_config
from backend.strategies.indicators import enrich
from backend.strategies.signals import evaluate
from backend.risk.position_sizing import calculate_quantity, validate_daily_loss
from backend.brokers.groww import configuration_status
from backend.agents.workflow import run_workflow
from backend.paper.engine import init as init_paper, create as paper_create, listing as paper_listing, get as paper_get, journal as paper_journal, fill as paper_fill, close as paper_close, cancel as paper_cancel, process as paper_process, summary as paper_summary

BASE = Path(__file__).resolve().parent.parent
load_dotenv(BASE / ".env")
app = FastAPI(title="Free-first F&O Trading Assistant", version="0.2.0")
app.mount("/static", StaticFiles(directory=BASE / "frontend"), name="static")

@app.get("/")
def index():
    return FileResponse(BASE / "frontend" / "index.html")

@app.get("/api/status")
def status():
    return {
        "app": "running",
        "market_data": "Yahoo Finance public fallback; indicative/delayed, not exchange-live",
        "groww": configuration_status(),
        "orders_enabled": False
    }

@app.get("/api/market")
def market():
    results = {}
    for key in ("NIFTY", "BANKNIFTY", "INDIA_VIX"):
        try:
            results[key] = get_quote(key)
        except Exception as e:
            results[key] = {"error": f"{type(e).__name__}: {e}", "source": "Yahoo Finance public fallback"}
    return results

@app.get("/api/candles")
def candles(underlying: str = Query("NIFTY", pattern="^(NIFTY|BANKNIFTY)$"),
            interval: str = Query("5m", pattern="^(5m|15m|1d)$")):
    try:
        return {"underlying": underlying, "interval": interval, "candles": get_candles(underlying, interval)}
    except Exception as e:
        raise HTTPException(502, f"Market data unavailable: {type(e).__name__}: {e}")

@app.get("/api/analysis")
def analysis(underlying: str = Query("NIFTY", pattern="^(NIFTY|BANKNIFTY)$"),
             interval: str = Query("5m", pattern="^(5m|15m|1d)$")):
    try:
        raw = get_candles(underlying, interval)
        enriched = enrich(raw)
        return {"underlying": underlying, "interval": interval, "candles_count": len(enriched),
                "latest": enriched[-1] if enriched else None, "analysis": evaluate(enriched),
                "data_status": "indicative / may be delayed; verify independently"}
    except Exception as e:
        raise HTTPException(502, f"Analysis unavailable: {type(e).__name__}: {e}")

@app.get("/api/chart-config")
def chart(underlying: str = "NIFTY", interval: str = "5"):
    try:
        return chart_config(underlying, interval)
    except ValueError as e:
        raise HTTPException(400, str(e))

class RiskRequest(BaseModel):
    capital: float = Field(30000, gt=0)
    risk_amount: float = Field(750, gt=0, le=900)
    entry: float = Field(gt=0)
    stop: float = Field(gt=0)
    lot_size: int = Field(1, gt=0)
    reserve: float = Field(10000, ge=0)

@app.post("/api/risk/calculate")
def risk_calc(req: RiskRequest):
    try:
        return calculate_quantity(req.capital, req.risk_amount, req.entry, req.stop, req.lot_size, req.reserve)
    except ValueError as e:
        raise HTTPException(400, str(e))

@app.get("/api/risk/daily")
def daily_risk(realized_loss: float = Query(0, ge=0)):
    return validate_daily_loss(realized_loss)

@app.get("/api/vix")
def vix():
    try:
        return india_vix()
    except Exception as e:
        raise HTTPException(502, f"India VIX data unavailable: {type(e).__name__}: {e}")


def json_safe(value):
    """Recursively replace NaN/Infinity with null before FastAPI JSON serialization."""
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(v) for v in value]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    # numpy scalar support without making numpy a direct API dependency
    if hasattr(value, "item") and callable(value.item):
        try:
            return json_safe(value.item())
        except Exception:
            pass
    return value


@app.get("/api/workflow")
def agent_workflow(underlying: str = Query("NIFTY", pattern="^(NIFTY|BANKNIFTY)$"),
                   interval: str = Query("5m", pattern="^(5m|15m|1d)$")):
    try:
        raw = get_candles(underlying, interval)
        quote = get_quote(underlying)
        result = run_workflow(underlying, raw,
            market_snapshot={"source": quote.get("source"),
                             "data_status": quote.get("data_status"),
                             "timestamp": quote.get("timestamp")},
            config={"capital": 30000, "risk_per_trade": 750,
                    "daily_loss_limit": 1200, "cash_reserve": 10000})
        return json_safe(result)
    except Exception as e:
        raise HTTPException(502, f"Agent workflow unavailable: {type(e).__name__}: {e}")


from fastapi import Body
from backend.paper.engine import process as paper_process, create as paper_create, listing as paper_listing

@app.on_event("startup")
def init_paper_database():
    init_paper()

@app.get("/api/paper/summary")
def get_paper_summary():
    return paper_summary()

@app.get("/api/paper/trades")
def get_paper_trades(status: str | None = None):
    return paper_listing(status)

@app.get("/api/paper/trades/{trade_id}")
def get_paper_trade(trade_id: str):
    t=paper_get(trade_id)
    if not t: raise HTTPException(404,"Paper trade not found")
    return {"trade":t,"events":paper_journal(trade_id)}

@app.post("/api/paper/trades")
def post_paper_trade(payload: dict = Body(...)):
    try: return paper_create(payload)
    except (ValueError,KeyError) as e: raise HTTPException(400,str(e))

@app.post("/api/paper/trades/{trade_id}/fills")
def post_paper_fill(trade_id: str,payload: dict = Body(...)):
    try: return paper_fill(trade_id,payload["price"],payload["quantity"])
    except KeyError as e: raise HTTPException(404 if str(e).strip("'")=="Trade not found" else 400,str(e))
    except ValueError as e: raise HTTPException(400,str(e))

@app.post("/api/paper/trades/{trade_id}/close")
def post_paper_close(trade_id: str,payload: dict = Body(...)):
    try: return paper_close(trade_id,payload["price"],payload.get("reason","MANUAL_EXIT"),payload.get("quantity"))
    except KeyError as e: raise HTTPException(404 if str(e).strip("'")=="Trade not found" else 400,str(e))
    except ValueError as e: raise HTTPException(400,str(e))

@app.post("/api/paper/trades/{trade_id}/cancel")
def post_paper_cancel(trade_id: str):
    try: return paper_cancel(trade_id)
    except KeyError: raise HTTPException(404,"Paper trade not found")
    except ValueError as e: raise HTTPException(400,str(e))

@app.post("/api/paper/process/{underlying}")
def post_paper_process(underlying: str,payload: dict = Body(...)):
    if underlying not in ("NIFTY","BANKNIFTY"): raise HTTPException(400,"Unsupported underlying")
    try: return {"events":paper_process(underlying,payload)}
    except Exception as e: raise HTTPException(400,str(e))

PAPER_MONITOR_INTERVAL_SECONDS=60
_monitor_task=None
_monitor={"running":False,"last_check":None,"last_error":None,"last_events":[]}

async def paper_monitor_loop():
 from datetime import datetime,timezone
 while True:
  try:
   active=[t for t in paper_listing() if t["status"] in ("ARMED","OPEN")]
   for u in ("NIFTY","BANKNIFTY"):
    if any(t["underlying"]==u for t in active):
     bars=await asyncio.to_thread(get_candles,u,"5m")
     if bars: _monitor["last_events"]=paper_process(u,bars[-1])
   _monitor.update(running=True,last_check=datetime.now(timezone.utc).isoformat(),last_error=None)
  except Exception as ex: _monitor["last_error"]=f"{type(ex).__name__}: {ex}"
  await asyncio.sleep(PAPER_MONITOR_INTERVAL_SECONDS)

@app.on_event("startup")
async def start_paper_monitor():
 global _monitor_task
 _monitor_task=asyncio.create_task(paper_monitor_loop())

@app.on_event("shutdown")
async def stop_paper_monitor():
 global _monitor_task
 if _monitor_task:
  _monitor_task.cancel()
  with suppress(asyncio.CancelledError): await _monitor_task

@app.get("/api/paper/monitor")
def paper_monitor_status():
 return {**_monitor,"interval_seconds":PAPER_MONITOR_INTERVAL_SECONDS,"mode":"paper_only",
         "note":"Public fallback data may be delayed; no broker orders."}

@app.post("/api/paper/approve-workflow")
def approve_workflow(payload: dict = Body(...)):
 u=payload.get("underlying","NIFTY"); interval=payload.get("interval","5m")
 if u not in ("NIFTY","BANKNIFTY") or interval not in ("5m","15m","1d"): raise HTTPException(400,"Invalid market selection.")
 try:
  raw=get_candles(u,interval); q=get_quote(u)
  w=run_workflow(u,raw,market_snapshot={"source":q.get("source"),"data_status":q.get("data_status"),"timestamp":q.get("timestamp")},config={"capital":30000,"risk_per_trade":750,"daily_loss_limit":1200,"cash_reserve":10000})
  if not w.get("plan"): raise HTTPException(409,"No valid plan is available for approval.")
  x=w["plan"]
  t=paper_create({"underlying":u,"side":x["side"],"trigger":x["trigger"],"max_entry":x["worst_acceptable_entry"],"stop":x["stop"],"target":x["target"],"quantity":1,"max_bars":x["time_stop_bars"],"entry_expiry_bars":1})
  return {"trade":t,"workflow":w,"message":"Approved and armed for paper monitoring only."}
 except HTTPException: raise
 except Exception as ex: raise HTTPException(502,f"Approval failed: {type(ex).__name__}: {ex}")


@app.get("/api/backtest")
def historical_backtest(
    underlying: str = Query("NIFTY", pattern="^(NIFTY|BANKNIFTY)$"),
    interval: str = Query("5m", pattern="^(5m|15m|1d)$"),
    initial_capital: float = Query(30000, gt=0),
):
    """Historical underlying-index simulation; does not backtest option premiums."""
    from backend.backtesting.engine import run_backtest
    try:
        history = get_candles(underlying, interval)
        result = run_backtest(history, initial_capital)
        return {
            "underlying": underlying,
            "interval": interval,
            "data_source": "Yahoo Finance public fallback",
            "data_status": "indicative/delayed; verify independently",
            **result,
        }
    except ValueError as exc:
        raise HTTPException(400, str(exc))
    except Exception as exc:
        raise HTTPException(502, f"Backtest unavailable: {type(exc).__name__}: {exc}")


from backend.market_data.groww_options import router as groww_options_router
app.include_router(groww_options_router)
