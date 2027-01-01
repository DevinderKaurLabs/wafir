"""WhatsApp webhook (Twilio) + daily petrol-alert scheduler.

Run:  python server.py   then expose port 5000 with a tunnel (see README) and paste
      https://<your-tunnel>/whatsapp into Twilio > WhatsApp sandbox > "When a message comes in".
"""
import logging
from concurrent.futures import ThreadPoolExecutor

from flask import Flask, request

import config
import db
import fuel
from privacy import ensure_salt, mask
from agent import Agent

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
log = logging.getLogger("wafir")
logging.getLogger("twilio.http_client").setLevel(logging.WARNING)  # don't print request headers

app = Flask(__name__)
executor = ThreadPoolExecutor(max_workers=2)
_twilio = None


def _client():
    global _twilio
    if _twilio is None:
        from twilio.rest import Client
        _twilio = Client(config.TWILIO_ACCOUNT_SID, config.TWILIO_AUTH_TOKEN)
    return _twilio


def split_message(text, limit=1500):
    parts, cur = [], ""
    for line in text.split("\n"):
        if len(cur) + len(line) + 1 > limit and cur:
            parts.append(cur)
            cur = ""
        cur += line + "\n"
    if cur.strip():
        parts.append(cur)
    return parts


def send(phone, text):
    if (phone or "").startswith("+999"):  # a web-demo visitor, not a WhatsApp number
        return
    for chunk in split_message(text):
        try:
            _client().messages.create(from_=config.TWILIO_WHATSAPP_FROM, to=f"whatsapp:{phone}", body=chunk)
        except Exception as e:  # e.g. family member hasn't joined the sandbox, trial limits
            log.warning("send to %s failed: %s", mask(phone), e)
    log.info("-> %s: %s", mask(phone), text[:120].replace("\n", " | "))


agent = Agent(send=send)


def _job(phone, body, media_url, media_type, profile):
    agent.handle(phone, body, media_url=media_url, media_type=media_type, profile_name=profile)


def signature_ok():
    """Check the X-Twilio-Signature header so only Twilio can talk to Wafir."""
    if not config.TWILIO_VALIDATE:
        return True
    from twilio.request_validator import RequestValidator
    base = config.PUBLIC_BASE_URL or f"{request.headers.get('X-Forwarded-Proto', 'https')}://{request.host}"
    url = base + request.full_path.rstrip("?")
    ok = RequestValidator(config.TWILIO_AUTH_TOKEN).validate(
        url, request.form.to_dict(), request.headers.get("X-Twilio-Signature", ""))
    if not ok:
        log.warning("Rejected a webhook call: Twilio signature didn't match %s. If your tunnel address "
                    "changed, update PUBLIC_BASE_URL in .env and restart (or set TWILIO_VALIDATE=0).", url)
    return ok


@app.post("/whatsapp")
def inbound():
    if not signature_ok():
        return "Forbidden", 403
    f = request.form
    phone = f.get("From", "").replace("whatsapp:", "")
    body = f.get("Body", "")
    media_url = f.get("MediaUrl0") if int(f.get("NumMedia", "0") or 0) > 0 else None
    media_type = f.get("MediaContentType0")
    log.info("<- %s: %s%s", mask(phone), body[:120], " [%s]" % (media_type or "media").split("/")[0] if media_url else "")
    executor.submit(_job, phone, body, media_url, media_type, f.get("ProfileName"))
    return '<?xml version="1.0" encoding="UTF-8"?><Response></Response>', 200, {"Content-Type": "application/xml"}


@app.get("/petrol")
def petrol_dashboard():
    import json as _json
    from petrol_page import PAGE
    data = fuel.dashboard_data(request.args.get("grade", "special95"))
    blob = _json.dumps(data).replace("</", "<\\/")
    return PAGE.replace("__DATA__", blob), 200, {"Content-Type": "text/html; charset=utf-8"}


@app.get("/basket/<bid>")
def basket(bid):
    import basket_page
    plan = basket_page.get(bid)
    if not plan:
        return ("<p style='font:16px system-ui;padding:24px'>This price check has expired. "
                "Send your list to Wafir again for fresh prices.</p>", 404, {"Content-Type": "text/html; charset=utf-8"})
    return basket_page.render(plan), 200, {"Content-Type": "text/html; charset=utf-8"}


@app.get("/status")
def status():
    import status_page
    return status_page.render(), 200, {"Content-Type": "text/html; charset=utf-8"}


@app.get("/api/status")
def status_json():
    import status_page
    return status_page.data()


@app.get("/api/fuel")
def petrol_data():
    return fuel.dashboard_data(request.args.get("grade", "special95"))


@app.get("/health")
def health():
    return {"ok": True, "agent": "Wafir", "stores": config.STORES,
            "webhook": (config.PUBLIC_BASE_URL or "<your tunnel address>") + "/whatsapp",
            "twilio_validate": config.TWILIO_VALIDATE, "collect_live": config.COLLECT_LIVE,
            "database": "postgres" if config.DATABASE_URL else "sqlite"}


import web_demo  # noqa: E402  (the public home page and browser chat)
web_demo.register(app)


def start_scheduler():
    from apscheduler.schedulers.background import BackgroundScheduler
    sched = BackgroundScheduler(timezone=config.TIMEZONE)
    sched.add_job(lambda: log.info("fuel daily: %s", fuel.run_daily(send)),
                  "cron", hour=9, minute=5, id="fuel-daily")
    sched.add_job(lambda: log.info("fuel evening: %s", fuel.run_daily(send)),
                  "cron", hour=20, minute=5, id="fuel-evening")  # prices are often announced in the evening
    if config.IN_CLOUD:
        import price_refresh
        sched.add_job(price_refresh.cloud_daily, "cron", hour=7, minute=20, id="prices-daily")
    sched.start()
    return sched


def startup():
    ensure_salt()
    db.conn()
    db.purge_block_pages()
    fuel.seed_history()
    start_scheduler()
    log.info("Wafir is running on http://localhost:%s", config.PORT)
    if config.PUBLIC_BASE_URL:
        log.info("Twilio webhook should be: %s/whatsapp", config.PUBLIC_BASE_URL)
    if config.TWILIO_VALIDATE and not config.PUBLIC_BASE_URL:
        log.warning("TWILIO_VALIDATE=1 but PUBLIC_BASE_URL is empty: set it to your tunnel address.")


if __name__ == "__main__":
    # WhatsApp only. To also offer Wafir to Meta Muse / AI agents, run server.py instead.
    startup()
    app.run(host="0.0.0.0", port=config.PORT, debug=False)
