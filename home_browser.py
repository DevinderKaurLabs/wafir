"""Wafir's home browser: the cloud server thinks, a browser on a home connection reads the stores.

Carrefour, LuLu and noon refuse cloud servers (their bot protection blocks data-centre addresses),
but open normally from a home internet connection. Both Wafir servers share one database
(Supabase), so the cloud hands those searches to the laptop through it:

  cloud:  db.job_create(stores, queries)  ->  waits  ->  reads the fresh prices from price_cache
  laptop: run_worker() claims the job, opens the stores in its own browser, saves the prices
          (scraper already saves every search to price_cache), marks the job done

When the laptop is off, the cloud uses the latest saved prices (see scraper.saved_fallback) and
says how old they are, and reads the stores that do open for it (Amazon.ae) itself.
"""
import json
import logging
import socket
import threading
import time

import config
import db

log = logging.getLogger("wafir")

WORKER = "home"
ONLINE_SECONDS = 90  # the worker checks in every few seconds; older than this = offline


def online():
    try:
        seen = db.worker_seen(WORKER)
    except Exception:
        return False
    return bool(seen and time.time() - seen < ONLINE_SECONDS)


def last_seen_minutes():
    try:
        seen = db.worker_seen(WORKER)
    except Exception:
        return None
    return None if not seen else round((time.time() - seen) / 60)


def home_stores(store_keys):
    """Stores the home browser should read for the cloud (only while it is online)."""
    if not (config.IN_CLOUD and db.is_postgres() and online()):
        return []
    return [k for k in store_keys if k in config.HOME_STORES]


def request(stores, queries):
    """Ask the home browser for these searches. Returns the job id."""
    return db.job_create(stores, queries)


def wait(job_id, until):
    """Wait for the home browser until `until` (epoch seconds). Returns the final job row."""
    row = None
    while time.time() < until:
        row = db.job_get(job_id)
        if row and row["status"] in ("done", "failed"):
            return row
        time.sleep(2)
    return row


# ---------------- the laptop side ----------------
def _run_one(job):
    import agent_trace
    import scraper
    stores = json.loads(job["stores"])
    queries = json.loads(job["queries"])
    agent_trace.step("home", f"job {job['id']}: {len(queries)} item(s) at {', '.join(stores)} for the cloud")
    t0 = time.time()
    try:
        scraper.search_all(queries, stores)  # every result is saved to the shared price_cache
        db.job_finish(job["id"], "done")
        agent_trace.step("home", f"job {job['id']} done in {time.time() - t0:.0f} s")
    except Exception as e:
        db.job_finish(job["id"], "failed")
        log.warning("home browser job %s failed: %s", job["id"], type(e).__name__)


def run_worker(stop=None, every=3):
    """Loop forever: check in, take the next job, read the stores, repeat."""
    name = socket.gethostname()
    log.info("Home browser is on: reading %s for the cloud server (shared database).",
             ", ".join(config.HOME_STORES))
    while not (stop and stop.is_set()):
        try:
            db.worker_beat(WORKER, name)
            job = db.job_claim()
            if job:
                _run_one(job)
                continue
        except Exception as e:
            log.warning("home browser: %s (retrying)", type(e).__name__)
        time.sleep(every)


def start_in_background():
    """Started by server.py on the laptop when it shares the cloud's database."""
    if config.IN_CLOUD or not db.is_postgres() or not config.HOME_BROWSER:
        if not config.IN_CLOUD and not db.is_postgres():
            log.info("Home browser is off: it needs the shared Supabase DATABASE_URL in .env.")
        return None
    t = threading.Thread(target=run_worker, daemon=True, name="home-browser")
    t.start()
    return t
