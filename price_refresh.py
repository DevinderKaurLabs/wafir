"""Keeps Wafir's shared price memory fresh.

Some store websites (Carrefour, noon) refuse cloud servers but open normally from a home
connection. Wafir's servers share one database (Supabase), so:
- the laptop runs  python cli.py refresh-prices  once a day (refresh_prices.bat, scheduled with
  schedule_refresh.bat) and saves fresh prices for everyday groceries from every store;
- the cloud server reads those saved prices whenever a store won't open for it live, and says
  how old they are (see scraper.saved_fallback).
The cloud also checks a few everyday items itself each morning and once after it starts, so the
status pages always show which stores answer live.
"""
import logging
import threading
import time

import config
import scraper
from stores import ready, store_name

log = logging.getLogger("wafir")

# Everyday groceries families in Dubai buy every week (what people usually test with, too).
COMMON = [
    "fresh milk 2 litre", "milk 1 litre", "eggs 30 pcs", "eggs 12 pcs", "white bread", "brown bread",
    "basmati rice 5 kg", "sugar 2 kg", "sunflower oil 1.8 litre", "olive oil", "tomatoes 1 kg",
    "onions 1 kg", "potatoes 1 kg", "bananas 1 kg", "apples 1 kg", "cucumber", "frozen chicken",
    "chicken breast", "laban", "yoghurt", "cheddar cheese", "butter", "labneh", "tea bags",
    "instant coffee", "water 1.5 litre 6 pack", "wheat flour atta 5 kg", "toor dal 1 kg", "pasta",
    "orange juice", "cornflakes", "tissue", "laundry detergent", "dishwashing liquid",
]
# Checked by the cloud server itself each morning (kept short: the free server is small).
CLOUD_DAILY = ["fresh milk 2 litre", "eggs 30 pcs", "white bread", "basmati rice 5 kg",
               "sugar 2 kg", "sunflower oil 1.8 litre", "tomatoes 1 kg", "frozen chicken"]


def refresh(items=None, store_keys=None, chunk=None, say=print):
    """Read every item at every store now and save the prices. Returns {store: items_found}."""
    import db
    items = items or COMMON
    stores = [s.key for s in ready(store_keys or config.STORES)]
    chunk = chunk or (2 if config.IN_CLOUD else 6)
    found = {s: 0 for s in stores}
    say(f"Refreshing {len(items)} items at {', '.join(store_name(s) for s in stores)} "
        f"into {'Supabase Postgres (shared with the cloud)' if db.is_postgres() else 'the local database file'}")
    t0 = time.time()
    for i in range(0, len(items), chunk):
        part = items[i:i + chunk]
        res = scraper.search_all(part, stores, fresh=True)
        for q in part:
            for s, r in (res.get(q) or {}).items():
                if r.get("candidates") and r.get("saved_hours") is None:
                    found[s] = found.get(s, 0) + 1
        say(f"  {min(i + chunk, len(items))}/{len(items)} items done ({time.time() - t0:.0f} s)")
    for s, n in found.items():
        say(f"  {store_name(s):<12} {n}/{len(items)} items read live")
    return found


def _quiet(msg):
    log.info("[refresh] %s", msg)


def cloud_daily():
    if scraper.busy():
        log.info("[refresh] skipped: a price check is running")
        return
    refresh(CLOUD_DAILY, say=_quiet)


def probe_after_start(delay=90):
    """Once after the cloud server starts: one live check per store, so /status shows store health."""
    def run():
        time.sleep(delay)
        if scraper.busy():
            return
        try:
            refresh(["fresh milk 2 litre"], say=_quiet)
        except Exception as e:
            log.warning("[refresh] start-up store check failed: %s", type(e).__name__)
    threading.Thread(target=run, daemon=True, name="store-probe").start()


def home_status():
    import home_browser
    return {"online": home_browser.online(), "last_seen_min": home_browser.last_seen_minutes(),
            "stores": config.HOME_STORES}


def store_status():
    """For the status pages: how each store answered last, and how old its saved prices are."""
    import db
    out = []
    now = time.time()
    import home_browser
    home_on = home_browser.online()
    for s in scraper.check_stores(config.STORES) if config.IN_CLOUD else ready(config.STORES):
        h = scraper.HEALTH.get(s.key)
        latest = db.cache_latest(s.key)
        out.append({
            "store": s.name,
            "live": None if not h else bool(h["ok"]),
            "checked_min_ago": None if not h else round((now - h["at"]) / 60),
            "detail": None if not h else h["detail"],
            "saved_hours_ago": None if not latest else round((now - latest) / 3600, 1),
            "home": home_on and s.key in config.HOME_STORES,
        })
    return out
