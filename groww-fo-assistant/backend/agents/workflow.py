from datetime import datetime, timezone
from uuid import uuid4
import math
from backend.strategies.indicators import enrich
from backend.strategies.signals import evaluate

def role(name, status, summary, details=None):
    return {"agent": name, "status": status, "summary": summary, "details": details or {}}

def blocked(pid, underlying, now, roles, reason):
    roles += [
        role("Gemini · Market Verifier", "not_run", "No qualifying setup to verify."),
        role("DeepSeek · Paper Execution", "not_run", "No simulated execution; no orders are sent."),
        role("Kimi · Portfolio", "not_run", "No position proposed.")
    ]
    return {"plan_id": pid, "created_at": now, "underlying": underlying,
            "workflow_status": "wait", "market_bias": "WAIT", "plan": None,
            "agents": roles, "reason": reason,
            "disclaimer": "Paper research only; not an options contract recommendation."}

def run_workflow(underlying, candles, market_snapshot=None, config=None):
    market_snapshot, config = market_snapshot or {}, config or {}
    now, pid = datetime.now(timezone.utc).isoformat(), "P-" + uuid4().hex[:8].upper()
    scout = role("Grok · Market Scout", "complete" if len(candles) >= 25 else "blocked",
                 "Collected available candles and source metadata.",
                 {"candle_count": len(candles), "source": market_snapshot.get("source"),
                  "data_status": market_snapshot.get("data_status")})
    if len(candles) < 25:
        return blocked(pid, underlying, now, [scout], "At least 25 candles are required.")
    enriched = enrich(candles)
    research = evaluate(enriched)
    claude = role("Claude · Strategy Research", "complete", research.get("reason", ""),
                  {"bias": research.get("bias"),
                   "indicators": {k: enriched[-1].get(k) for k in ("ema9","ema21","rsi14","vwap","atr14")}})
    if research.get("bias") not in ("BULLISH", "BEARISH"):
        gpt = role("GPT · Trade Planner", "no_plan", "No aligned setup; wait for a fresh completed bar.")
        return blocked(pid, underlying, now, [scout, claude, gpt], "No qualifying setup.")
    last, prev = enriched[-1], enriched[-2]
    side = "LONG" if research["bias"] == "BULLISH" else "SHORT"
    trigger = prev.get("high") if side == "LONG" else prev.get("low")
    stop = last.get("low") if side == "LONG" else last.get("high")
    atr = last.get("atr14")
    if (any(v is None for v in (trigger, stop, atr))
            or not all(math.isfinite(float(v)) for v in (trigger, stop, atr))
            or atr <= 0):
        return blocked(pid, underlying, now, [scout, claude,
            role("GPT · Trade Planner", "no_plan", "Invalid trigger, stop or ATR.")],
            "Invalid plan levels.")
    risk = trigger - stop if side == "LONG" else stop - trigger
    if risk <= 0:
        return blocked(pid, underlying, now, [scout, claude,
            role("GPT · Trade Planner", "no_plan", "Stop is not on the protective side.")],
            "Non-positive stop distance.")
    cap = trigger + .25*risk if side == "LONG" else trigger - .25*risk
    target = trigger + 2*risk if side == "LONG" else trigger - 2*risk
    gpt = role("GPT · Trade Planner", "conditional_plan",
               "Conditional underlying-index plan; not an executable options order.",
               {"side": side, "trigger": round(trigger,2),
                "worst_acceptable_entry": round(cap,2), "stop": round(stop,2),
                "target_2R": round(target,2), "risk_per_unit": round(risk,2),
                "entry_expires": "next bar close", "time_stop_bars": 12,
                "entry_slippage_cap_R": .25,
                "invalid_if": ["close returns through trigger before fill",
                               "data is stale/unavailable", "spread/liquidity fails"]})
    src = str(market_snapshot.get("source", "")).lower()
    status = str(market_snapshot.get("data_status", "")).lower()
    unofficial = any(x in src for x in ("yahoo", "unofficial", "public"))
    gemini = role("Gemini · Market Verifier", "warning" if unofficial or "stale" in status else "checked",
                  "Indicative/unofficial data: independently verify before any trade." if unofficial
                  else "Basic source metadata checked.",
                  {"source": market_snapshot.get("source"), "data_status": market_snapshot.get("data_status"),
                   "live_execution_allowed": False})
    deepseek = role("DeepSeek · Paper Execution", "paper_only",
                    "No order submitted. Paper simulation only.",
                    {"order_type_concept": "stop-limit", "gap_rule": "use next executable quote; flag slippage",
                     "partial_fill_recalculation": "planned, not implemented", "broker_orders_enabled": False})
    kimi = role("Kimi · Portfolio", "review",
                "Check actual option premium, lot size, costs and margin before sizing.",
                {"capital_inr": config.get("capital",30000),
                 "risk_budget_inr": config.get("risk_per_trade",750),
                 "daily_loss_limit_inr": config.get("daily_loss_limit",1200),
                 "cash_reserve_inr": config.get("cash_reserve",10000),
                 "option_contract_selected": False})
    return {"plan_id": pid, "created_at": now, "underlying": underlying,
            "workflow_status": "conditional_paper_plan", "market_bias": research["bias"],
            "plan": {"side": side, "trigger": round(trigger,2),
                     "worst_acceptable_entry": round(cap,2), "stop": round(stop,2),
                     "target": round(target,2), "risk_per_unit": round(risk,2),
                     "reward_risk": "2R", "entry_expiry": "next bar close",
                     "time_stop_bars": 12, "entry_slippage_cap_R": .25,
                     "native_market_id": underlying, "expiry": None,
                     "trigger_bar_time": last.get("time"),
                     "invalid_if": ["close returns through trigger before fill",
                                    "data is stale/unavailable", "spread/liquidity fails"]},
            "agents": [scout, claude, gpt, gemini, deepseek, kimi],
            "disclaimer": "Paper research only. Underlying-index setup, not a CE/PE strike or live order recommendation."}
