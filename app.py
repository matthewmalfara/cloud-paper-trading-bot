import os, time, sqlite3
from datetime import datetime, timezone
import pandas as pd
import streamlit as st
import yfinance as yf

DB_URL = os.getenv("DATABASE_URL", "")
DB_PATH = os.getenv("SQLITE_PATH", "paper_bot.db")
STARTING_CASH = float(os.getenv("STARTING_CASH", "10000"))
WATCHLIST = {
    "NVDA": "NVDA",
    "SNDK": "SNDK",
    "SPX (index data; synthetic paper asset)": "^GSPC",
    "XRP": "XRP-USD",
    "BTC": "BTC-USD",
    "QNTUSD": "QNT-USD",
    "SPCX (SpaceX U.S. listing)": "SPCX",
    "CBRS (Cerebras U.S. listing)": "CBRS",
}
# SQLite is the simple local fallback. For cloud, configure DATABASE_URL to PostgreSQL
# and use a hosted Postgres service; this starter uses SQLite unless DATABASE_URL is set.
def conn():
    return sqlite3.connect(DB_PATH, check_same_thread=False)

def init_db():
    c=conn()
    c.execute("""CREATE TABLE IF NOT EXISTS account (
        id INTEGER PRIMARY KEY CHECK(id=1), cash REAL NOT NULL, start_cash REAL NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS positions (
        symbol TEXT PRIMARY KEY, qty REAL NOT NULL, entry REAL NOT NULL,
        stop REAL NOT NULL, target REAL NOT NULL, opened TEXT NOT NULL)""")
    c.execute("""CREATE TABLE IF NOT EXISTS trades (
        id INTEGER PRIMARY KEY AUTOINCREMENT, time TEXT, symbol TEXT, side TEXT,
        qty REAL, price REAL, reason TEXT, pnl REAL DEFAULT 0)""")
    row=c.execute("SELECT cash FROM account WHERE id=1").fetchone()
    if not row: c.execute("INSERT INTO account(id,cash,start_cash) VALUES(1,?,?)",(STARTING_CASH,STARTING_CASH))
    c.commit(); c.close()

def get_account():
    c=conn(); row=c.execute("SELECT cash,start_cash FROM account WHERE id=1").fetchone(); c.close()
    return row

def get_positions():
    c=conn(); rows=c.execute("SELECT symbol,qty,entry,stop,target,opened FROM positions").fetchall(); c.close()
    return pd.DataFrame(rows,columns=["symbol","qty","entry","stop","target","opened"])

def get_trades():
    c=conn(); rows=c.execute("SELECT time,symbol,side,qty,price,reason,pnl FROM trades ORDER BY id DESC LIMIT 200").fetchall(); c.close()
    return pd.DataFrame(rows,columns=["time","symbol","side","qty","price","reason","pnl"])

def price_data(ticker, period="5d", interval="5m"):
    try:
        df=yf.download(ticker,period=period,interval=interval,progress=False,auto_adjust=True)
        if df is None or df.empty: return None
        if isinstance(df.columns,pd.MultiIndex): df.columns=df.columns.get_level_values(0)
        return df.dropna()
    except Exception:
        return None

def signal_for(ticker):
    d=price_data(ticker)
    if d is None or len(d)<60: return None,"Not enough recent candles"
    # 5m entry, 15m trend confirmation
    close=d["Close"].astype(float)
    ema20=close.ewm(span=20).mean()
    ema50=close.ewm(span=50).mean()
    rsi_delta=close.diff()
    gain=rsi_delta.clip(lower=0).rolling(14).mean()
    loss=(-rsi_delta.clip(upper=0)).rolling(14).mean()
    rs=gain/(loss.replace(0,1e-9))
    rsi=100-(100/(1+rs))
    macd=close.ewm(span=12).mean()-close.ewm(span=26).mean()
    macd_sig=macd.ewm(span=9).mean()
    # approximate 15m trend from 5m closes (3-candle resample)
    trend=close.resample("15min").last().dropna()
    if len(trend)<50: return None,"15m trend data unavailable"
    t20=trend.ewm(span=20).mean(); t50=trend.ewm(span=50).mean()
    checks=[
        close.iloc[-1]>ema20.iloc[-1],
        ema20.iloc[-1]>ema50.iloc[-1],
        macd.iloc[-1]>macd_sig.iloc[-1],
        45<=rsi.iloc[-1]<=72,
        t20.iloc[-1]>t50.iloc[-1],
        trend.iloc[-1]>t20.iloc[-1],
    ]
    score=sum(checks)
    price=float(close.iloc[-1])
    return {"price":price,"score":score,"rsi":float(rsi.iloc[-1]),"checks":checks}, f"{score}/6 conditions; RSI {rsi.iloc[-1]:.1f}"

def buy(symbol, price, risk_pct=1.0, stop_pct=3.0, target_pct=6.0):
    c=conn(); cash,start=c.execute("SELECT cash,start_cash FROM account WHERE id=1").fetchone()
    if c.execute("SELECT 1 FROM positions WHERE symbol=?",(symbol,)).fetchone():
        c.close(); return "Already holding"
    # Size capped at 10% equity; risk budget controls shares against stop distance
    equity=cash
    qty=min((equity*risk_pct/100)/(price*stop_pct/100), equity*0.10/price)
    qty=max(0,qty)
    cost=qty*price
    if qty<=0 or cost>cash: c.close(); return "Insufficient cash"
    now=datetime.now(timezone.utc).isoformat()
    c.execute("UPDATE account SET cash=cash-? WHERE id=1",(cost,))
    c.execute("INSERT INTO positions VALUES(?,?,?,?,?,?)",(symbol,qty,price,price*(1-stop_pct/100),price*(1+target_pct/100),now))
    c.execute("INSERT INTO trades(time,symbol,side,qty,price,reason,pnl) VALUES(?,?,?,?,?,?,0)",(now,symbol,"BUY",qty,price,"Auto signal"))
    c.commit(); c.close(); return f"Paper BUY {qty:.6f} @ {price:.4f}"

def sell(symbol, price, reason):
    c=conn(); row=c.execute("SELECT qty,entry FROM positions WHERE symbol=?",(symbol,)).fetchone()
    if not row: c.close(); return
    qty,entry=row; proceeds=qty*price; pnl=(price-entry)*qty
    now=datetime.now(timezone.utc).isoformat()
    c.execute("UPDATE account SET cash=cash+? WHERE id=1",(proceeds,))
    c.execute("DELETE FROM positions WHERE symbol=?",(symbol,))
    c.execute("INSERT INTO trades(time,symbol,side,qty,price,reason,pnl) VALUES(?,?,?,?,?,?,?)",(now,symbol,"SELL",qty,price,reason,pnl))
    c.commit(); c.close()

def scan(auto_trade=False, score_min=5, risk_pct=1, stop_pct=3, target_pct=6):
    results=[]
    pos=get_positions()
    held=set(pos.symbol.tolist()) if not pos.empty else set()
    for label,ticker in WATCHLIST.items():
        sig,reason=signal_for(ticker)
        if sig is None:
            results.append({"asset":label,"price":"—","signal":"DATA WAIT","reason":reason})
            continue
        price=sig["price"]; action="HOLD"
        if label in held:
            p=pos[pos.symbol==label].iloc[0]
            if price<=p.stop: sell(label,price,"Stop loss"); action="SELL - stop"
            elif price>=p.target: sell(label,price,"Take profit"); action="SELL - target"
        elif sig["score"]>=score_min:
            action="BUY signal"
            if auto_trade: action=buy(label,price,risk_pct,stop_pct,target_pct)
        results.append({"asset":label,"price":round(price,4),"signal":action,"reason":reason})
    return pd.DataFrame(results)

init_db()
st.set_page_config(page_title="Cloud Paper Trading Bot V6",layout="wide")
st.title("Paper Trading Bot V6 — Intraday")
st.caption("Paper-only prototype • 5-minute entries + 15-minute trend filter • no real orders")
st.warning("Market-data availability can vary by ticker/provider. SPX is an index and is treated as a synthetic paper asset. This bot does not guarantee profit, model fees/slippage, or submit real orders.")
cash,start=get_account()
positions=get_positions()
equity=cash
if not positions.empty:
    for _,p in positions.iterrows():
        s=signal_for(WATCHLIST.get(p.symbol,p.symbol))[0]
        equity+=p.qty*(s["price"] if s else p.entry)
m1,m2,m3=st.columns(3)
m1.metric("Portfolio value",f"${equity:,.2f}")
m2.metric("Cash",f"${cash:,.2f}")
m3.metric("Open positions",len(positions))
with st.sidebar:
    st.header("Bot controls")
    auto=st.toggle("Auto paper trading",value=False)
    score=st.slider("Minimum entry score (of 6)",4,6,5)
    risk=st.slider("Risk budget per trade (%)",0.25,2.0,1.0,0.25)
    stop=st.slider("Stop loss (%)",1.0,6.0,3.0,0.5)
    target=st.slider("Take profit (%)",2.0,12.0,6.0,0.5)
    st.info("For continuous scanning, run the separate worker service in the cloud deployment guide. This dashboard refreshes only when opened/refreshed.")
if st.button("Scan watchlist now",type="primary"):
    with st.spinner("Fetching recent candles and checking signals…"):
        st.session_state["scan"]=scan(auto,score,risk,stop,target)
if "scan" in st.session_state: st.dataframe(st.session_state["scan"],use_container_width=True)
st.subheader("Open paper positions")
if positions.empty: st.info("No open positions yet.")
else:
    rows=[]
    for _,p in positions.iterrows():
        s,reason=signal_for(WATCHLIST.get(p.symbol,p.symbol)); px=s["price"] if s else p.entry
        rows.append({"asset":p.symbol,"quantity":p.qty,"entry":p.entry,"latest":px,"unrealized P/L":(px-p.entry)*p.qty,"stop":p.stop,"target":p.target})
    st.dataframe(pd.DataFrame(rows),use_container_width=True)
st.subheader("Trade history")
tr=get_trades()
if tr.empty: st.info("No trades logged yet.")
else: st.dataframe(tr,use_container_width=True)
st.caption("Data source: Yahoo Finance via yfinance. Intraday feeds may be delayed, restricted, or missing. Do not rely on this for financial decisions.")
