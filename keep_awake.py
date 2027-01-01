"""Keep the free Render server awake in the hours people use it, within the free allowance.

Render's free plan sleeps after 15 minutes without visits, and the first message after a nap
takes about a minute (Twilio gives up sooner, so that WhatsApp message gets no reply). A visit
to our own address every 10 minutes keeps it awake. But Render gives 750 free hours a month for
ALL free services together, and using them up switches every free service off until the next
month. So Wafir stays awake only from AWAKE_FROM to AWAKE_TO (Dubai time) and until AWAKE_UNTIL:
about 18 h a day, roughly 540 h a month, which leaves room for the card app. The card app is
no longer kept awake all the time: Wafir wakes it when someone opens the demo or asks about cards.
"""
import datetime as dt
import logging
import threading
import time
from zoneinfo import ZoneInfo

import config

log = logging.getLogger("wafir")


def awake_now(now=None):
    now = now or dt.datetime.now(ZoneInfo(config.TIMEZONE))
    try:
        if now.date() > dt.date.fromisoformat(config.AWAKE_UNTIL):
            return False
    except ValueError:
        pass
    f, t, h = config.AWAKE_FROM, config.AWAKE_TO, now.hour
    if f == t:
        return True
    return f <= h < t if f < t else (h >= f or h < t)


def start(every_minutes=10):
    import requests

    def loop():
        while True:
            time.sleep(every_minutes * 60)
            if not awake_now():
                continue
            try:
                requests.get(config.PUBLIC_BASE_URL + "/health", timeout=30)
            except Exception:
                pass
    log.info("Keeping awake %02d:00-%02d:00 Dubai time until %s (Render free hours)",
             config.AWAKE_FROM, config.AWAKE_TO, config.AWAKE_UNTIL)
    threading.Thread(target=loop, daemon=True, name="stay-awake").start()
