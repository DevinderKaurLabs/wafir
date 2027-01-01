"""Wafir in the browser: the same agent as on WhatsApp, for anyone with the link (e.g. judges).

GET  /                 home page with a live chat to Wafir (text, voice note or photo of a list)
POST /api/chat         {"uid": "...", "text": "..."} -> {"job": id}   (runs agent.handle, like WhatsApp)
GET  /api/chat/<job>   live agent steps and Wafir's replies for that message
POST /api/voice        audio file -> {"text": transcript}   (Groq Whisper)
POST /api/photo        image file -> {"text": the list read from it}   (Gemini / Groq vision)
GET  /api/stores       which stores answered live last, and how old their saved prices are
POST /api/wake         wakes the card app (free hosting sleeps)

Nothing here needs a phone number: each browser gets a random id that Wafir stores scrambled,
like a phone number. Family approval and petrol alerts stay WhatsApp-only.
"""
import logging
import re
import secrets
import tempfile
import threading
import time
from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor

from flask import jsonify, request

import agent_trace
import config
import db
import llm
import scraper
from agent import Agent

log = logging.getLogger("wafir")

JOBS = {}
_jobs_lock = threading.Lock()
_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="web")
_tl = threading.local()
_hits = defaultdict(deque)

MAX_TEXT = 700
MAX_OPEN_JOBS = 6
LIMITS = {"chat": (40, 3600), "upload": (15, 3600)}  # per visitor address: (count, seconds)

STEP_WORDS = {"understand": "Understanding your message", "search": "Reading a store website",
              "decide": "Building the cheapest cart", "memory": "Saving to Wafir's memory",
              "petrol": "Checking the petrol forecast", "cards": "Asking the card engine",
              "photo": "Reading your photo", "voice": "Listening"}


def _phone(uid):
    digits = re.sub(r"\D", "", uid or "")[:12]
    if len(digits) < 9:
        return None
    return "+999" + digits  # not a real number: a private id for this browser


def _limited(kind):
    ip = (request.headers.get("X-Forwarded-For") or request.remote_addr or "?").split(",")[0].strip()
    n, window = LIMITS[kind]
    q = _hits[(kind, ip)]
    now = time.time()
    while q and now - q[0] > window:
        q.popleft()
    if len(q) >= n:
        return True
    q.append(now)
    return False


def _cleanup():
    cutoff = time.time() - 3600
    with _jobs_lock:
        for k in [k for k, j in JOBS.items() if j["created"] < cutoff]:
            JOBS.pop(k, None)


def _job():
    return getattr(_tl, "job", None)


def _web_send(phone, text):
    job = _job()
    if job is None or phone != job["phone"]:
        log.info("web demo: message for another number not sent")  # e.g. family approvals
        return
    with _jobs_lock:
        job["messages"].append(text)


def _web_parse(text):
    parsed = llm.parse_list(text)
    parsed["language"] = "en"  # the web demo answers in English only
    items = parsed.get("items") or []
    if parsed.get("is_list") and len(items) > config.WEB_MAX_ITEMS:
        job = _job()
        if job is not None:
            with _jobs_lock:
                job["messages"].append(
                    f"ℹ️ The web demo checks up to {config.WEB_MAX_ITEMS} items at a time, so I'm checking the "
                    f"first {config.WEB_MAX_ITEMS}: {', '.join(i['name'] for i in items[:config.WEB_MAX_ITEMS])}. "
                    "On WhatsApp Wafir takes up to 15.")
        parsed["items"] = items[:config.WEB_MAX_ITEMS]
    return parsed


_agent = Agent(send=_web_send, parse_fn=_web_parse)


def _step(job, name, detail):
    with _jobs_lock:
        job["steps"].append({"t": round(time.time() - job["created"], 1), "step": name,
                             "label": STEP_WORDS.get(name, name.title()), "detail": detail})


def _run(job, text):
    _tl.job = job
    try:
        with agent_trace.listen(lambda n, d: _step(job, n, d)):
            if scraper.busy():
                _step(job, "queue", "Another price check is using the store browser; yours starts right after it.")
            user = db.get_user(job["phone"])
            if user.get("fuel_alerts", 1) or (user.get("lang") or "en") != "en":
                db.update_user(job["phone"], fuel_alerts=0, lang="en")  # English only; alerts by WhatsApp only
            _agent.handle(job["phone"], text)
    except Exception as e:
        log.error("web demo job failed: %s", type(e).__name__)
        with _jobs_lock:
            job["messages"].append("😕 Sorry, something went wrong on my side. Please send it again.")
    finally:
        _tl.job = None
        with _jobs_lock:
            job["state"] = "done"
            job["seconds"] = round(time.time() - job["created"], 1)


def register(app):
    from web_pages import HOME

    @app.get("/")
    def home():
        page = HOME.replace("__BASE__", config.PUBLIC_BASE_URL or "").replace("__CARD_APP__", config.CARD_APP_URL) \
                   .replace("__GITHUB__", config.GITHUB_URL).replace("__MAX_ITEMS__", str(config.WEB_MAX_ITEMS))
        return page, 200, {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-cache"}

    @app.post("/api/chat")
    def chat():
        body = request.get_json(silent=True) or {}
        phone = _phone(str(body.get("uid", "")))
        text = str(body.get("text", "")).strip()[:MAX_TEXT]
        if not phone or not text:
            return jsonify(error="Type a message first."), 400
        if _limited("chat"):
            return jsonify(error="That's a lot of messages from one place. Please try again in a while."), 429
        _cleanup()
        with _jobs_lock:
            open_jobs = sum(1 for j in JOBS.values() if j["state"] != "done")
        if open_jobs >= MAX_OPEN_JOBS:
            return jsonify(error="Wafir is busy with other price checks right now. Please try again in 2 minutes."), 503
        if re.match(r"^family\b", text.lower()):
            jid = secrets.token_urlsafe(8)
            with _jobs_lock:
                JOBS[jid] = {"phone": phone, "created": time.time(), "state": "done", "steps": [], "seconds": 0,
                             "messages": ["👨‍👩‍👧 Family approval sends a WhatsApp message to the family member, "
                                          "so it works on WhatsApp only. Try it there: send *join needle-family* "
                                          "to +1 415 523 8886."]}
            return jsonify(job=jid)
        jid = secrets.token_urlsafe(8)
        job = {"phone": phone, "created": time.time(), "state": "running", "steps": [], "messages": []}
        with _jobs_lock:
            JOBS[jid] = job
        _pool.submit(_run, job, text)
        return jsonify(job=jid)

    @app.get("/api/chat/<jid>")
    def chat_status(jid):
        with _jobs_lock:
            job = JOBS.get(jid)
            if not job:
                return jsonify(error="This message has expired. Please send it again."), 404
            return jsonify(state=job["state"], steps=list(job["steps"]), messages=list(job["messages"]),
                           seconds=job.get("seconds") or round(time.time() - job["created"], 1))

    def _upload(max_mb):
        f = request.files.get("file")
        if not f:
            return None, None, (jsonify(error="No file received."), 400)
        data = f.read(max_mb * 1024 * 1024 + 1)
        if len(data) > max_mb * 1024 * 1024:
            return None, None, (jsonify(error=f"That file is over {max_mb} MB."), 413)
        if _limited("upload"):
            return None, None, (jsonify(error="Too many uploads from one place. Please try again later."), 429)
        return data, (f.mimetype or "").split(";")[0], None

    @app.post("/api/voice")
    def voice_note():
        data, mime, err = _upload(8)
        if err:
            return err
        if not config.GROQ_API_KEY:
            return jsonify(error="Voice notes need the Groq key on this server."), 503
        ext = {"audio/webm": ".webm", "audio/ogg": ".ogg", "audio/mp4": ".m4a", "audio/mpeg": ".mp3",
               "audio/wav": ".wav", "audio/x-m4a": ".m4a", "video/mp4": ".mp4", "video/webm": ".webm"}.get(mime, ".webm")
        import voice
        with tempfile.NamedTemporaryFile(suffix=ext) as tmp:
            tmp.write(data)
            tmp.flush()
            try:
                text, lang = voice.transcribe_groq(tmp.name)
            except Exception as e:
                log.warning("web voice note failed: %s", type(e).__name__)
                return jsonify(error="I couldn't hear that clearly. Please try again or type your list."), 502
        agent_trace.step("voice", f"web voice note transcribed by Groq Whisper ({lang or '?'})")
        if not text:
            return jsonify(error="I couldn't hear that clearly. Please try again or type your list."), 422
        return jsonify(text=text, lang=lang)

    @app.post("/api/photo")
    def photo_list():
        data, mime, err = _upload(10)
        if err:
            return err
        import photo
        try:
            text = photo.read_list_from_bytes(data, mime if mime.startswith("image/") else "image/jpeg")
        except Exception as e:
            log.warning("web photo failed: %s", type(e).__name__)
            text = ""
        if not text:
            return jsonify(error="I couldn't read a shopping list in that photo. Please try a clearer photo "
                                 "or type the list."), 422
        return jsonify(text=text)

    @app.get("/api/stores")
    def stores_now():
        import price_refresh
        return jsonify(stores=price_refresh.store_status(), busy=scraper.busy(), home=price_refresh.home_status())

    @app.post("/api/wake")
    def wake():
        import card_app
        threading.Thread(target=card_app.wake, daemon=True).start()
        return jsonify(ok=True)
