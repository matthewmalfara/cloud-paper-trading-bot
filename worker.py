"""Independent background scanner for cloud worker service.
Set DATABASE_URL only after configuring a shared persistent database.
This starter uses SQLite and is suitable for one local process; Render web+worker
must share a persistent disk or be upgraded to PostgreSQL for durable shared state.
"""
import time, os
from app import scan
while True:
    try:
        print("Worker scan starting", flush=True)
        print(scan(auto_trade=os.getenv("AUTO_TRADE","false").lower()=="true"), flush=True)
    except Exception as e:
        print("Scan error:",repr(e),flush=True)
    time.sleep(int(os.getenv("SCAN_SECONDS","300")))
