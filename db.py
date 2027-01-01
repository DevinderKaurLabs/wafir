"""Storage (SQLite by default, Postgres/Supabase if DATABASE_URL is set): users, shopping lists, family approvals, price cache, fuel history.

Phone numbers are stored only as scrambled IDs + encrypted copies (see privacy.py).
The rest of the app passes real numbers in and gets real numbers back.
"""
import json
import logging
import sqlite3
import threading
import time

import config
from privacy import dec, enc, hid

log = logging.getLogger("wafir")

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    uid TEXT PRIMARY KEY,
    phone_enc TEXT,
    name TEXT,
    lang TEXT DEFAULT 'en',
    family_uid TEXT,
    family_phone_enc TEXT,
    family_name TEXT,
    cards TEXT DEFAULT '[]',
    fuel_alerts INTEGER DEFAULT 1,
    fuel_grade TEXT DEFAULT 'special95',
    tank_litres REAL DEFAULT 60,
    last_result TEXT,
    created REAL
);
CREATE TABLE IF NOT EXISTS lists (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    uid TEXT, items TEXT, raw TEXT, created REAL
);
CREATE TABLE IF NOT EXISTS pending (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    elder_uid TEXT, elder_phone_enc TEXT, family_uid TEXT, summary TEXT,
    status TEXT DEFAULT 'waiting', created REAL
);
CREATE TABLE IF NOT EXISTS price_cache (
    key TEXT PRIMARY KEY, data TEXT, ts REAL
);
CREATE TABLE IF NOT EXISTS fuel_prices (
    month TEXT PRIMARY KEY,
    super98 REAL, special95 REAL, eplus91 REAL, diesel REAL,
    source TEXT
);
CREATE TABLE IF NOT EXISTS alerts_sent (
    key TEXT PRIMARY KEY, ts REAL
);
CREATE TABLE IF NOT EXISTS browse_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    stores TEXT, queries TEXT, status TEXT DEFAULT 'pending', created REAL, picked REAL, done REAL
);
CREATE TABLE IF NOT EXISTS workers (
    name TEXT PRIMARY KEY, ts REAL, info TEXT
);
"""


def is_postgres():
    return bool(config.DATABASE_URL)


def _pg_schema():
    return (SCHEMA.replace("INTEGER PRIMARY KEY AUTOINCREMENT", "SERIAL PRIMARY KEY")
                  .replace(" REAL", " DOUBLE PRECISION"))


def connect():
    if is_postgres():
        import psycopg
        from psycopg.rows import dict_row
        return psycopg.connect(config.DATABASE_URL, autocommit=True, row_factory=dict_row)
    config.DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(config.DB_PATH, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def _user_columns(c):
    if is_postgres():
        rows = c.execute("SELECT column_name FROM information_schema.columns WHERE table_name='users'").fetchall()
        return [r["column_name"] for r in rows]
    return [r[1] for r in c.execute("PRAGMA table_info(users)").fetchall()]


_conn = None
FALLBACK_REASON = ""  # set when DATABASE_URL was given but Postgres could not be reached


def _first_connect():
    """Connect; if Supabase can't be reached, keep the agent running on the local file and say why.
    The error text is not logged: it can contain parts of the connection string (the password)."""
    global FALLBACK_REASON
    if not is_postgres():
        return connect()
    try:
        return connect()
    except Exception as e:
        FALLBACK_REASON = ("Supabase connection failed (%s). Check DATABASE_URL: use the Session pooler "
                           "string, and a password with letters and numbers only." % type(e).__name__)
        log.error(FALLBACK_REASON + " Using the local database file for now.")
        config.DATABASE_URL = ""
        return connect()


def conn():
    global _conn
    if _conn is None:
        _conn = _first_connect()
        cols = _user_columns(_conn)
        if cols and "uid" not in cols:  # database from the earlier version with plain phone numbers
            log.warning("Old database with plain phone numbers found: removing it and starting fresh.")
            for t in ("users", "lists", "pending"):
                _conn.execute(f"DROP TABLE IF EXISTS {t}")
            _conn.commit()
        if is_postgres():
            for stmt in _pg_schema().split(";"):
                if stmt.strip():
                    _conn.execute(stmt)
        else:
            _conn.executescript(SCHEMA)
            _conn.commit()
        log.info("Database: %s", "Postgres (DATABASE_URL)" if is_postgres() else config.DB_PATH)
    return _conn


def reset_for_tests(path):
    """Point the module at a fresh database file (used by tests)."""
    global _conn
    config.DB_PATH = path
    _conn = None
    conn()


def _sql(sql):
    return sql.replace("?", "%s") if is_postgres() else sql


def _run(fn):
    """Run with one reconnect attempt (cloud Postgres connections can drop)."""
    global _conn
    with _lock:
        try:
            return fn(conn())
        except Exception as e:
            if not is_postgres() or "connection" not in str(e).lower():
                raise
            _conn = None
            return fn(conn())


def _exec(sql, args=()):
    def go(c):
        cur = c.execute(_sql(sql), args)
        if not is_postgres():
            c.commit()
        return cur
    return _run(go)


def _one(sql, args=()):
    row = _run(lambda c: c.execute(_sql(sql), args).fetchone())
    return dict(row) if row else None


def _all(sql, args=()):
    return [dict(r) for r in _run(lambda c: c.execute(_sql(sql), args).fetchall())]


def _insert_id(sql, args):
    if is_postgres():
        return _run(lambda c: c.execute(_sql(sql) + " RETURNING id", args).fetchone()["id"])
    return _exec(sql, args).lastrowid


def _upsert(table, cols, key, values):
    ph = ",".join("?" * len(cols))
    if is_postgres():
        sets = ",".join(f"{c}=EXCLUDED.{c}" for c in cols if c != key)
        sql = f"INSERT INTO {table} ({','.join(cols)}) VALUES ({ph}) ON CONFLICT ({key}) DO UPDATE SET {sets}"
    else:
        sql = f"INSERT OR REPLACE INTO {table} ({','.join(cols)}) VALUES ({ph})"
    _exec(sql, values)


# ---------------- users ----------------
def _to_user(row):
    u = dict(row)
    u["phone"] = dec(u.pop("phone_enc", None))
    u["family_phone"] = dec(u.pop("family_phone_enc", None))
    u["cards"] = json.loads(u.get("cards") or "[]")
    u["last_result"] = json.loads(u["last_result"]) if u.get("last_result") else None
    return u


def get_user(phone):
    uid = hid(phone)
    row = _one("SELECT * FROM users WHERE uid=?", (uid,))
    if not row:
        _exec("INSERT INTO users (uid, phone_enc, created) VALUES (?, ?, ?)", (uid, enc(phone), time.time()))
        row = _one("SELECT * FROM users WHERE uid=?", (uid,))
    u = _to_user(row)
    u["phone"] = u["phone"] or phone
    return u


ALLOWED = {"name", "lang", "family_phone", "family_name", "cards", "fuel_alerts", "fuel_grade",
           "tank_litres", "last_result"}


def update_user(phone, **fields):
    get_user(phone)
    uid = hid(phone)
    for k, v in fields.items():
        if k not in ALLOWED:
            raise ValueError(f"unknown user field {k}")
        if k == "family_phone":
            _exec("UPDATE users SET family_uid=?, family_phone_enc=? WHERE uid=?", (hid(v), enc(v), uid))
            continue
        if k in ("cards", "last_result"):
            v = json.dumps(v)
        _exec(f"UPDATE users SET {k}=? WHERE uid=?", (v, uid))


def users_with_fuel_alerts():
    return [u for u in (_to_user(r) for r in _all("SELECT * FROM users WHERE fuel_alerts=1")) if u["phone"]]


# ---------------- lists ----------------
def save_list(phone, items, raw):
    _exec("INSERT INTO lists (uid, items, raw, created) VALUES (?,?,?,?)",
          (hid(phone), json.dumps(items), raw, time.time()))


def last_list(phone):
    r = _one("SELECT * FROM lists WHERE uid=? ORDER BY id DESC LIMIT 1", (hid(phone),))
    if r:
        r["items"] = json.loads(r["items"])
    return r


# ---------------- family approvals ----------------
def create_pending(elder_phone, family_phone, summary):
    euid = hid(elder_phone)
    _exec("UPDATE pending SET status='replaced' WHERE elder_uid=? AND status='waiting'", (euid,))
    return _insert_id("INSERT INTO pending (elder_uid, elder_phone_enc, family_uid, summary, created) "
                      "VALUES (?,?,?,?,?)", (euid, enc(elder_phone), hid(family_phone), summary, time.time()))


def waiting_for_family(family_phone):
    r = _one("SELECT * FROM pending WHERE family_uid=? AND status='waiting' ORDER BY id DESC LIMIT 1",
             (hid(family_phone),))
    if r:
        r["elder_phone"] = dec(r.pop("elder_phone_enc"))
    return r


def set_pending(pid, status):
    _exec("UPDATE pending SET status=? WHERE id=?", (status, pid))


# ---------------- price cache ----------------
def _is_block(data):
    return any("cloudflare ray id" in (c.get("text") or "").lower() for c in (data.get("candidates") or []))


def cache_get(key, max_age_hours, with_ts=False):
    """max_age_hours=None returns the newest cached result whatever its age."""
    r = _one("SELECT * FROM price_cache WHERE key=?", (key,))
    if r and (max_age_hours is None or time.time() - r["ts"] < max_age_hours * 3600):
        data = json.loads(r["data"])
        if _is_block(data):
            return None
        return (data, r["ts"]) if with_ts else data
    return None


def purge_block_pages():
    """Remove saved 'prices' that were really bot-check pages (saved by older versions)."""
    try:
        _exec("DELETE FROM price_cache WHERE data LIKE ?", ("%Cloudflare Ray ID%",))
        # Amazon.ae searches saved before product cards were read whole (1 Jan 2027) lack names
        _exec("DELETE FROM price_cache WHERE key LIKE ? AND ts < ?", ("amazon|%", 1798815000))
    except Exception as e:
        log.warning("purge of saved bot-check pages failed: %s", type(e).__name__)


def cache_near(store_key, words, max_age_hours):
    """Closest saved search for this store: most shared key words, then newest.
    Returns (data, ts, saved_query) or None."""
    if not words:
        return None
    since = time.time() - max_age_hours * 3600
    rows = _all("SELECT key, ts FROM price_cache WHERE key LIKE ? AND ts > ?", (store_key + "|%", since))
    best = None
    for r in rows:
        q = r["key"].split("|", 1)[1]
        score = sum(1 for w in words if w in q)
        if score and (best is None or (score, r["ts"]) > (best[0], best[1])):
            best = (score, r["ts"], r["key"], q)
    if not best:
        return None
    r = _one("SELECT data, ts FROM price_cache WHERE key=?", (best[2],))
    if not r:
        return None
    data = json.loads(r["data"])
    if not data.get("candidates") or _is_block(data):
        return None
    return data, r["ts"], best[3]


def cache_latest(store_key):
    """When this store's prices were last saved (by any server sharing the database), or None."""
    r = _one("SELECT MAX(ts) AS ts FROM price_cache WHERE key LIKE ?", (store_key + "|%",))
    return r["ts"] if r and r["ts"] else None


# ---------------- home browser (laptop) relay ----------------
def job_create(stores, queries):
    return _insert_id("INSERT INTO browse_jobs (stores, queries, status, created) VALUES (?, ?, 'pending', ?)",
                      (json.dumps(stores), json.dumps(queries), time.time()))


def job_get(job_id):
    return _one("SELECT * FROM browse_jobs WHERE id=?", (job_id,))


def job_claim():
    """Oldest waiting job (younger than 5 minutes), marked as taken. Returns the row or None."""
    r = _one("SELECT * FROM browse_jobs WHERE status='pending' AND created > ? ORDER BY id LIMIT 1",
             (time.time() - 300,))
    if not r:
        return None
    _exec("UPDATE browse_jobs SET status='working', picked=? WHERE id=? AND status='pending'", (time.time(), r["id"]))
    r2 = job_get(r["id"])
    return r2 if r2 and r2["status"] == "working" and abs((r2["picked"] or 0) - time.time()) < 30 else None


def job_finish(job_id, status="done"):
    _exec("UPDATE browse_jobs SET status=?, done=? WHERE id=?", (status, time.time(), job_id))
    _exec("DELETE FROM browse_jobs WHERE created < ?", (time.time() - 86400,))


def worker_beat(name, info=""):
    _upsert("workers", ["name", "ts", "info"], "name", (name, time.time(), info))


def worker_seen(name="home"):
    r = _one("SELECT ts FROM workers WHERE name=?", (name,))
    return r["ts"] if r else None


def cache_set(key, data):
    _upsert("price_cache", ["key", "data", "ts"], "key", (key, json.dumps(data), time.time()))


# ---------------- fuel ----------------
def fuel_upsert(month, super98, special95, eplus91, diesel, source):
    old = _one("SELECT * FROM fuel_prices WHERE month=?", (month,))
    if old:
        # keep known values, fill gaps
        super98 = super98 if super98 is not None else old["super98"]
        special95 = special95 if special95 is not None else old["special95"]
        eplus91 = eplus91 if eplus91 is not None else old["eplus91"]
        diesel = diesel if diesel is not None else old["diesel"]
    _upsert("fuel_prices", ["month", "super98", "special95", "eplus91", "diesel", "source"], "month",
            (month, super98, special95, eplus91, diesel, source))


def fuel_all():
    return _all("SELECT * FROM fuel_prices ORDER BY month")


def alert_done(key):
    return _one("SELECT key FROM alerts_sent WHERE key=?", (key,)) is not None


def mark_alert(key):
    _upsert("alerts_sent", ["key", "ts"], "key", (key, time.time()))


def stats():
    """Counts for the /status page (no personal data)."""
    out = {}
    for name, table in (("users", "users"), ("saved_lists", "lists"), ("cached_prices", "price_cache"),
                        ("fuel_months", "fuel_prices")):
        try:
            out[name] = _one(f"SELECT COUNT(*) AS n FROM {table}")["n"]
        except Exception:
            out[name] = None
    return out
