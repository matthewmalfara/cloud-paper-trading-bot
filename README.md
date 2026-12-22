# Paper Trading Bot V6 — cloud-ready starter

## Features
- Watchlist: NVDA, SNDK, SPX index data, XRP, BTC, QNTUSD, SPCX (SpaceX U.S. listing), CBRS (Cerebras U.S. listing)
- 5-minute entry checks with a 15-minute trend filter
- EMA, MACD, RSI and price confirmation score (6 checks)
- Paper entries, stop-loss / take-profit exits, sizing, SQLite trade history
- Streamlit mobile-friendly dashboard
- Worker script intended to run independently of the dashboard

## Important limitations
This is a prototype, not a proven profitable strategy. Yahoo Finance intraday history/quotes can be delayed, unavailable or rate-limited; tickers may be missing or have listing ambiguity. SPX is an index and the bot paper-trades it synthetically, not as a directly purchasable share. Fees, spreads, slippage, tax, corporate actions and exchange calendars are not modeled. Stop/target logic runs only when the scanner runs. No real orders are placed.

## Run locally
1. Install Python 3.11+.
2. In this folder, run `pip install -r requirements.txt`
3. Run `streamlit run app.py`
4. Open the local URL Streamlit prints.
5. Leave Auto paper trading OFF until you're comfortable with the signals.

## Cloud deployment (Render + GitHub)
1. Create a GitHub repository and upload these files.
2. In Render, choose **New > Blueprint**, connect the repository, and deploy `render.yaml`.
3. The blueprint creates a dashboard web service and a scanner worker.
4. This starter currently uses SQLite. For separate cloud web/worker services, they must share a persistent database. Configure a managed PostgreSQL database and adapt the app database layer to PostgreSQL before relying on cloud persistence. Do not treat independent service SQLite files as shared.
5. Keep `AUTO_TRADE=false` while testing. Enable only after checking the behavior; this setting means paper orders only.

## User-selected ticker notes
- SPX is index data (`^GSPC`) and is a synthetic paper asset. Use SPY if you prefer an ETF that represents the S&P 500.
- SPCX and CBRS are configured as U.S. listing symbols in the starter; confirm market/provider ticker availability before use.
- Crypto symbols use Yahoo Finance formats `XRP-USD`, `BTC-USD`, and `QNT-USD`.
- A data wait/empty chart for a symbol means the provider may not serve that asset's 5-minute candles reliably.

## Safety / realism
No profit guarantee. Paper results can differ materially from live execution. Test data quality, trading rules, persistence and risk controls before any real-money use.
