import sqlite3
from pathlib import Path
from datetime import datetime, timezone
from uuid import uuid4
DB=Path(__file__).resolve().parents[2]/"paper_trades.db"
def ts(): return datetime.now(timezone.utc).isoformat()
def db():
 c=sqlite3.connect(DB); c.row_factory=sqlite3.Row; return c
def init():
 with db() as c:
  c.execute("""CREATE TABLE IF NOT EXISTS trades(
   id TEXT PRIMARY KEY, underlying TEXT, side TEXT, status TEXT,
   trigger REAL, max_entry REAL, stop REAL, target REAL, quantity REAL,
   filled REAL DEFAULT 0, avg_entry REAL, exit_price REAL, pnl REAL DEFAULT 0,
   bars INTEGER DEFAULT 0, max_bars INTEGER DEFAULT 12, expiry_bars INTEGER DEFAULT 1,
   created TEXT, updated TEXT, reason TEXT)""")
  cols={x[1] for x in c.execute("PRAGMA table_info(trades)").fetchall()}
  if "last_bar_time" not in cols: c.execute("ALTER TABLE trades ADD COLUMN last_bar_time TEXT")
  c.execute("""CREATE TABLE IF NOT EXISTS events(
   id INTEGER PRIMARY KEY, trade_id TEXT, event TEXT, time TEXT,
   price REAL, qty REAL, details TEXT)""")
def event(c,tid,ev,price=None,qty=None,details=""):
 c.execute("INSERT INTO events(trade_id,event,time,price,qty,details) VALUES(?,?,?,?,?,?)",(tid,ev,ts(),price,qty,details))
def create(x):
 init(); side=x["side"].upper()
 if side not in ("LONG","SHORT"): raise ValueError("Side must be LONG or SHORT")
 a,b,s,t=[float(x[k]) for k in ("trigger","max_entry","stop","target")]
 q=float(x.get("quantity",1))
 if q<=0: raise ValueError("Quantity must be positive")
 if side=="LONG" and not (s<a<t and b>=a):
  raise ValueError("LONG requires stop < trigger < target and max entry >= trigger")
 if side=="SHORT" and not (t<a<s and b<=a): raise ValueError("SHORT requires target < trigger < stop and max entry <= trigger")
 tid="PT-"+uuid4().hex[:10].upper(); now=ts()
 with db() as c:
  c.execute("INSERT INTO trades(id,underlying,side,status,trigger,max_entry,stop,target,quantity,created,updated,max_bars,expiry_bars) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
   (tid,x["underlying"],side,"ARMED",a,b,s,t,q,now,now,int(x.get("max_bars",12)),int(x.get("entry_expiry_bars",1))))
  event(c,tid,"ARMED",details="Conditional paper plan")
 return get(tid)
def get(tid):
 init()
 with db() as c:
  r=c.execute("SELECT * FROM trades WHERE id=?",(tid,)).fetchone()
 return dict(r) if r else None
def listing(status=None):
 init()
 with db() as c:
  rows=c.execute("SELECT * FROM trades"+(" WHERE status=?" if status else "")+" ORDER BY created DESC",((status.upper(),) if status else ())).fetchall()
 return [dict(r) for r in rows]
def journal(tid):
 init()
 with db() as c:
  rows=c.execute("SELECT * FROM events WHERE trade_id=? ORDER BY id",(tid,)).fetchall()
 return [dict(r) for r in rows]
def fill(tid,price,qty):
 init(); price=float(price); qty=float(qty)
 if price<=0 or qty<=0: raise ValueError("Fill price and quantity must be positive")
 with db() as c:
  r=c.execute("SELECT * FROM trades WHERE id=?",(tid,)).fetchone()
  if not r: raise KeyError("Trade not found")
  if r["status"] not in ("ARMED","OPEN"): raise ValueError("Trade is not fillable")
  if qty>r["quantity"]-r["filled"]+1e-9: raise ValueError("Fill exceeds remaining quantity")
  if (r["side"]=="LONG" and price>r["max_entry"]) or (r["side"]=="SHORT" and price<r["max_entry"]): raise ValueError("Fill exceeds worst acceptable entry")
  total=r["filled"]+qty; avg=((r["avg_entry"] or 0)*r["filled"]+price*qty)/total
  c.execute("UPDATE trades SET status='OPEN',filled=?,avg_entry=?,updated=? WHERE id=?",(total,avg,ts(),tid))
  event(c,tid,"PARTIAL_FILL" if total<r["quantity"] else "FILL",price,qty,f"average={avg}")
 return get(tid)
def close(tid,price,reason="MANUAL_EXIT",qty=None):
 init(); price=float(price)
 with db() as c:
  r=c.execute("SELECT * FROM trades WHERE id=?",(tid,)).fetchone()
  if not r: raise KeyError("Trade not found")
  if r["status"]!="OPEN": raise ValueError("Only OPEN trades can be exited")
  q=float(qty if qty is not None else r["filled"])
  if q<=0 or q>r["filled"]+1e-9: raise ValueError("Invalid exit quantity")
  pnl=((price-r["avg_entry"]) if r["side"]=="LONG" else (r["avg_entry"]-price))*q
  rem=r["filled"]-q; status="CLOSED" if rem<=1e-9 else "OPEN"
  c.execute("UPDATE trades SET status=?,filled=?,exit_price=?,pnl=pnl+?,updated=?,reason=? WHERE id=?",(status,rem,price,pnl,ts(),reason,tid))
  event(c,tid,"EXIT" if status=="CLOSED" else "PARTIAL_EXIT",price,q,f"{reason}; pnl={pnl}")
 return get(tid)
def cancel(tid):
 init()
 with db() as c:
  r=c.execute("SELECT * FROM trades WHERE id=?",(tid,)).fetchone()
  if not r: raise KeyError("Trade not found")
  if r["status"] not in ("ARMED","OPEN"): raise ValueError("Cannot cancel closed trade")
  c.execute("UPDATE trades SET status='CANCELLED',updated=? WHERE id=?",(ts(),tid)); event(c,tid,"CANCELLED")
 return get(tid)
def process(underlying,bar):
 init(); out=[]; bt=str(bar.get("time") or ts())
 with db() as c:
  rows=c.execute("SELECT * FROM trades WHERE underlying=? AND status IN ('ARMED','OPEN')",(underlying,)).fetchall()
  for r in rows:
   if r["last_bar_time"]==bt: continue
   op,hi,lo,cl=[bar.get(k) for k in ("open","high","low","close")]
   if any(v is None for v in (op,hi,lo,cl)): continue
   if r["status"]=="ARMED":
    bars=r["bars"]+1; hit=hi>=r["trigger"] if r["side"]=="LONG" else lo<=r["trigger"]
    if hit:
     px=max(float(op),r["trigger"]) if r["side"]=="LONG" else min(float(op),r["trigger"])
     ok=px<=r["max_entry"] if r["side"]=="LONG" else px>=r["max_entry"]
     st="OPEN" if ok else "EXPIRED"
     c.execute("UPDATE trades SET status=?,filled=?,avg_entry=?,bars=?,last_bar_time=?,updated=? WHERE id=?",(st,r["quantity"] if ok else 0,px if ok else None,bars,bt,ts(),r["id"]))
     event(c,r["id"],"AUTO_PAPER_FILL" if ok else "SKIPPED_SLIPPAGE",px,r["quantity"] if ok else 0,"bar="+bt)
     out.append({"trade_id":r["id"],"event":"AUTO_PAPER_FILL" if ok else "SKIPPED_SLIPPAGE","price":px})
    elif bars>=r["expiry_bars"]:
     c.execute("UPDATE trades SET status='EXPIRED',bars=?,last_bar_time=?,updated=? WHERE id=?",(bars,bt,ts(),r["id"]))
     event(c,r["id"],"ENTRY_EXPIRED",details="bar="+bt); out.append({"trade_id":r["id"],"event":"ENTRY_EXPIRED"})
    else: c.execute("UPDATE trades SET bars=?,last_bar_time=?,updated=? WHERE id=?",(bars,bt,ts(),r["id"]))
   else:
    bars=r["bars"]+1; sh=lo<=r["stop"] if r["side"]=="LONG" else hi>=r["stop"]; th=hi>=r["target"] if r["side"]=="LONG" else lo<=r["target"]
    if sh or th or bars>=r["max_bars"]:
     if sh: px=min(float(op),r["stop"]) if r["side"]=="LONG" else max(float(op),r["stop"]); reason="STOP_OR_GAP"
     elif th: px=max(float(op),r["target"]) if r["side"]=="LONG" else min(float(op),r["target"]); reason="TARGET"
     else: px=float(cl); reason="TIME_STOP"
     pnl=((px-r["avg_entry"]) if r["side"]=="LONG" else (r["avg_entry"]-px))*r["filled"]
     c.execute("UPDATE trades SET status='CLOSED',filled=0,exit_price=?,pnl=pnl+?,bars=?,last_bar_time=?,updated=?,reason=? WHERE id=?",(px,pnl,bars,bt,ts(),reason,r["id"]))
     event(c,r["id"],reason,px,r["filled"],f"pnl={pnl}; bar={bt}"); out.append({"trade_id":r["id"],"event":reason,"price":px,"pnl":pnl})
    else: c.execute("UPDATE trades SET bars=?,last_bar_time=?,updated=? WHERE id=?",(bars,bt,ts(),r["id"]))
 return out
def summary():
 init()
 with db() as c:
  counts={r["status"]:r["n"] for r in c.execute("SELECT status,COUNT(*) n FROM trades GROUP BY status")}
  pnl=c.execute("SELECT COALESCE(SUM(pnl),0) p FROM trades").fetchone()["p"]
 return {"counts":counts,"realized_pnl":round(pnl,2),"mode":"paper_only"}
