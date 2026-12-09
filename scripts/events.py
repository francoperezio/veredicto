"""What people did: calls per action, then the latest ones with what they typed.

    make events                 the hosted database (.env.vercel.local), last 7 days
    uv run python -m scripts.events 30      the local one, last 30 days
"""
import sys
import time

from engine import store
from engine.config import DATA_DIR

days = int(sys.argv[1]) if len(sys.argv) > 1 else 7
db = store.connect(DATA_DIR / "veredicto.sqlite")
since = int(time.time()) - days * 86400

print(f"last {days} days\n\ncalls  people  action")
for r in db.execute("SELECT method, route, COUNT(*) AS n, COUNT(DISTINCT who) AS people FROM events WHERE at > ? "
                    "GROUP BY method, route ORDER BY n DESC", (since,)):
    print(f"{r['n']:5}  {r['people']:6}  {r['method']} {r['route']}")

print("\nwhen              who       status  action / what they sent")
for r in db.execute("SELECT * FROM events WHERE at > ? ORDER BY id DESC LIMIT 200", (since,)):
    when = time.strftime("%m-%d %H:%M UTC", time.gmtime(r["at"]))
    print(f"{when}  {r['who'][:8]}  {r['status']}     {r['method']} {r['path']}  {' '.join(r['detail'].split())[:300]}")
