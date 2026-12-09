"""Who signed in: one row per account, newest first.

    make users                  the hosted database (.env.vercel.local)
    uv run python -m scripts.users      the local one
"""
import time

from engine import store
from engine.config import DATA_DIR

day = lambda ts: time.strftime("%Y-%m-%d", time.gmtime(ts)) if ts else "-"
rows = store.users(store.connect(DATA_DIR / "veredicto.sqlite"))
print(f"{len(rows)} accounts\n\nsince       last active  studies  verdicts  who")
for u in rows:
    print(f"{day(u['created_at'])}  {day(u['last_active']):11}  {u['studies']:7}  {u['verdicts']:8}  {u['email'] or u['name'] or u['wallet'] or u['id']}")
