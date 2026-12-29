"""UAE petrol prices: history, next-month forecast and WhatsApp alerts.

How the forecast works
- The UAE Fuel Price Committee sets next month's price from global oil prices of the current
  month. So we learn the link between last month's average Brent crude price and this month's
  UAE pump price (a straight-line fit over past months), then apply it to the Brent average
  so far this month. Confidence grows as the month goes on.
- We also show the 6-month weighted average (recent months count more) as a reference.
All prices come from real sources: official monthly announcements (via news search snippets)
and Brent futures from Yahoo Finance / Stooq. No made-up numbers.
"""
import calendar
import datetime as dt
import json
import logging
import math
import re
import statistics
from zoneinfo import ZoneInfo

import requests

log = logging.getLogger("wafir.fuel")

import config
import db

GRADES = {"super98": "Super 98", "special95": "Special 95", "eplus91": "E-Plus 91", "diesel": "Diesel"}
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"}


# ---------------- months ----------------
def today_dubai():
    return dt.datetime.now(ZoneInfo(config.TIMEZONE)).date()


def month_key(d):
    return f"{d.year:04d}-{d.month:02d}"


def add_months(key, n):
    y, m = map(int, key.split("-"))
    m += n
    y += (m - 1) // 12
    m = (m - 1) % 12 + 1
    return f"{y:04d}-{m:02d}"


def month_label(key):
    y, m = map(int, key.split("-"))
    return f"{calendar.month_name[m]} {y}"


def month_short(key):
    return calendar.month_abbr[int(key.split("-")[1])]


# ---------------- history ----------------
def seed_history():
    if db.fuel_all():
        return
    with open(config.DATA_DIR / "fuel_history.json", encoding="utf-8") as f:
        months = json.load(f)["months"]
    for k, v in months.items():
        db.fuel_upsert(k, v.get("super98"), v.get("special95"), v.get("eplus91"), v.get("diesel"), "seed")


def history():
    seed_history()
    return {r["month"]: r for r in db.fuel_all()}


def current_prices(today=None):
    """Latest announced month that is not in the future."""
    today = today or today_dubai()
    h = history()
    cur = month_key(today)
    months = sorted(m for m in h if m <= cur)
    if not months:
        return None, None
    m = months[-1]
    return m, h[m]


def weighted_average(grade, upto_month, n=6):
    h = history()
    vals = []
    for i in range(n - 1, -1, -1):
        k = add_months(upto_month, -i)
        if k in h and h[k].get(grade):
            vals.append(h[k][grade])
    if not vals:
        return None
    weights = list(range(1, len(vals) + 1))
    return round(sum(v * w for v, w in zip(vals, weights)) / sum(weights), 2)


# ---------------- Brent crude ----------------
def brent_daily():
    """List of (date, close) for ~1 year. Yahoo first, Stooq as backup."""
    try:
        r = requests.get("https://query1.finance.yahoo.com/v8/finance/chart/BZ=F",
                         params={"range": "1y", "interval": "1d"}, headers=UA, timeout=20)
        r.raise_for_status()
        res = r.json()["chart"]["result"][0]
        closes = res["indicators"]["quote"][0]["close"]
        out = [(dt.datetime.fromtimestamp(t, dt.timezone.utc).date(), c)
               for t, c in zip(res["timestamp"], closes) if c]
        if len(out) > 20:
            return out
    except Exception:
        pass
    try:
        r = requests.get("https://stooq.com/q/d/l/", params={"s": "cb.f", "i": "d"}, headers=UA, timeout=20)
        rows = [line.split(",") for line in r.text.strip().splitlines()[1:]]
        out = [(dt.date.fromisoformat(x[0]), float(x[4])) for x in rows if len(x) >= 5 and x[4]]
        cutoff = dt.date.today() - dt.timedelta(days=400)
        return [x for x in out if x[0] >= cutoff]
    except Exception:
        return []


def brent_monthly(daily):
    by = {}
    for d, c in daily:
        by.setdefault(month_key(d), []).append(c)
    return {k: (round(statistics.mean(v), 2), len(v)) for k, v in by.items()}


# ---------------- forecast ----------------
def _fit(xs, ys):
    """Least-squares line y = a + b*x. Falls back to ratio if too few points."""
    if len(xs) >= 4:
        mx, my = statistics.mean(xs), statistics.mean(ys)
        sxx = sum((x - mx) ** 2 for x in xs)
        if sxx > 0:
            b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
            a = my - b * mx
            if b > 0:
                return a, b
    ratio = statistics.median(y / x for x, y in zip(xs, ys))
    return 0.0, ratio


def forecast(today=None, daily=None):
    """Forecast next month's prices. Returns dict or None if data is missing."""
    today = today or today_dubai()
    cur_month, cur = current_prices(today)
    if not cur_month:
        return None
    daily = daily if daily is not None else brent_daily()
    if not daily:
        return None
    brent = brent_monthly(daily)
    this_month = month_key(today)
    if this_month not in brent:
        return None
    mtd_avg, mtd_days = brent[this_month]
    h = history()
    result = {"for_month": add_months(cur_month, 1), "based_on": cur_month,
              "brent_mtd": mtd_avg, "brent_days": mtd_days, "grades": {}}
    # Change model: next month's price = this month's price + slope x (change in monthly oil price).
    # Each month's pump price follows the PREVIOUS month's Brent average, so a month's price change
    # pairs with the change between the two Brent months before it. Working with changes (not
    # levels) keeps one unusual month from dragging the forecast the wrong way.
    prev_brent = brent.get(add_months(this_month, -1))
    for g in GRADES:
        if not cur.get(g) or not prev_brent:
            continue
        dxs, dys = [], []
        for m in sorted(h):
            p = add_months(m, -1)
            b1, b2 = add_months(m, -1), add_months(m, -2)
            if (h[m].get(g) and h.get(p, {}).get(g) and b1 in brent and b2 in brent
                    and b1 != this_month):
                dxs.append(brent[b1][0] - brent[b2][0])
                dys.append(h[m][g] - h[p][g])
        if len(dxs) >= 3 and sum(x * x for x in dxs) > 0:
            slope = sum(x * y for x, y in zip(dxs, dys)) / sum(x * x for x in dxs)
            resid = [y - slope * x for x, y in zip(dxs, dys)]
            sd = round(math.sqrt(sum(r * r for r in resid) / max(1, len(resid) - 1)), 2)
        else:
            # too little history: about 1% of the pump price per 1% move in oil
            slope = cur[g] / prev_brent[0]
            sd = _typical_monthly_move(g)
        if slope <= 0:
            # history too noisy to trust: oil up never means petrol down, so assume ~1% per 1% in oil
            slope = cur[g] / prev_brent[0]
        pred = round(cur[g] + slope * (mtd_avg - prev_brent[0]), 2)
        change = (pred - cur[g]) / cur[g]
        result["grades"][g] = {"now": cur[g], "predicted": pred, "change_pct": round(change * 100, 1),
                               "direction": "up" if change > 0.015 else "down" if change < -0.015 else "same",
                               "sd": sd, "low": round(pred - sd, 2), "high": round(pred + sd, 2),
                               "months_used": len(dxs)}
    result["brent_last_month"] = prev_brent[0] if prev_brent else None
    result["method"] = "Oil price change (Brent this month vs last month)"
    day = today.day
    result["confidence"] = "low" if day < 10 else "medium" if day < 20 else "high"
    return result if result["grades"] else None


def fallback_forecast(grade, today=None):
    """No oil data: predict next month as the 6-month weighted average, ± the SD of those 6 months."""
    today = today or today_dubai()
    m, row = current_prices(today)
    if not row or not row.get(grade):
        return None
    vals = [history()[k][grade] for k in (add_months(m, -i) for i in range(5, -1, -1))
            if k in history() and history()[k].get(grade)]
    if len(vals) < 2:
        return None
    pred = weighted_average(grade, m)
    sd = round(statistics.stdev(vals), 2)
    change = (pred - row[grade]) / row[grade]
    return {"now": row[grade], "predicted": pred, "sd": sd, "low": round(pred - sd, 2), "high": round(pred + sd, 2),
            "change_pct": round(change * 100, 1), "months_used": len(vals),
            "direction": "up" if change > 0.015 else "down" if change < -0.015 else "same"}


def news_outlook(today=None, search=None):
    """What trusted UAE media and WAM say about next month (see fuel_news.py)."""
    import fuel_news
    today = today or today_dubai()
    m, _ = current_prices(today)
    if not m:
        return None
    try:
        return fuel_news.media_outlook(add_months(m, 1), search=search)
    except Exception as e:  # never let a news lookup break the petrol answer
        log.warning("fuel news lookup failed: %s", e)
        return None


def _typical_monthly_move(grade):
    """SD of month-to-month changes over the last 12 months: how much prices usually move."""
    h = history()
    months = sorted(h)[-13:]
    diffs = [h[b][grade] - h[a][grade] for a, b in zip(months, months[1:])
             if h[a].get(grade) and h[b].get(grade) and add_months(a, 1) == b]
    return round(statistics.pstdev(diffs), 2) if len(diffs) >= 2 else 0.1


def _news_grades(row, news):
    """Next month per grade from a trusted news estimate (e.g. Gulf News '5 to 15 fils' cut)."""
    grades = {}
    for g in GRADES:
        now = row.get(g)
        if not now:
            continue
        if news.get("fils_range") and news["consensus"] in ("down", "up"):
            lo_f, hi_f = news["fils_range"]
            sign = -1 if news["consensus"] == "down" else 1
            pred = round(now + sign * (lo_f + hi_f) / 200, 2)
            low, high = sorted((round(now + sign * lo_f / 100, 2), round(now + sign * hi_f / 100, 2)))
            spread = round((high - low) / 2, 2)
        else:
            sd = _typical_monthly_move(g)
            pred, spread, low, high = now, sd, round(now - sd, 2), round(now + sd, 2)
        change = (pred - now) / now
        grades[g] = {"now": now, "predicted": pred, "sd": spread, "low": low, "high": high,
                     "change_pct": round(change * 100, 1), "direction": news["consensus"], "months_used": 0}
    return grades


def forecast_or_fallback(today=None, news=None):
    """Next month's forecast. Khaleej Times, Gulf News and UAE government sources have the final say:
    - oil model agrees with them -> oil model numbers, marked "agrees with ..."
    - they disagree, or no oil data -> their estimate, with the oil model mentioned
    - no trusted news yet -> oil model; with no oil data either, "about the same" (low confidence)."""
    today = today or today_dubai()
    m, row = current_prices(today)
    if not m or not row:
        return None
    fc = forecast(today)
    news = news if news is not None else news_outlook(today)
    has_news = bool(news and news.get("consensus") in ("down", "up", "same"))
    names = ", ".join(a["source"] for a in (news or {}).get("articles", [])[:3])
    if fc:
        fc["news"] = news
        if not has_news:
            return fc
        oil_dir = (fc["grades"].get("special95") or next(iter(fc["grades"].values())))["direction"]
        if oil_dir == news["consensus"]:
            fc["method"] += f" · agrees with {names}"
            return fc
    if has_news:
        out = {"for_month": add_months(m, 1), "based_on": m, "grades": _news_grades(row, news),
               "confidence": "medium" if len(news["articles"]) >= 2 else "low", "news": news,
               "method": f"Trusted news estimate ({names})" + ("" if news.get("fils_range") else ", no figure given")}
        if fc:
            oil = fc["grades"].get("special95") or next(iter(fc["grades"].values()))
            out["method"] += f" · oil-price model said {oil['direction']}, news preferred"
        return out
    grades = {}
    for g in GRADES:
        if row.get(g):
            sd = _typical_monthly_move(g)
            grades[g] = {"now": row[g], "predicted": row[g], "sd": sd, "low": round(row[g] - sd, 2),
                         "high": round(row[g] + sd, 2), "change_pct": 0.0, "direction": "same", "months_used": 0}
    return {"for_month": add_months(m, 1), "based_on": m, "grades": grades, "confidence": "low", "news": news,
            "method": "No change expected yet (oil data and trusted news forecasts unavailable)"}


def dashboard_data(grade="special95", today=None, fc=None, window=6):
    """Everything the petrol dashboard draws: actual monthly prices, their mean and SD,
    and next month's prediction with a ±1 SD range."""
    today = today or today_dubai()
    grade = grade if grade in GRADES else "special95"
    m, row = current_prices(today)
    h = history()
    months = [add_months(m, -i) for i in range(window - 1, -1, -1)] if m else []
    points = [{"month": k, "label": f"{month_short(k)} {k[2:4]}", "price": (h.get(k) or {}).get(grade)}
              for k in months]
    known = [p["price"] for p in points if p["price"] is not None]
    fc = fc if fc is not None else forecast_or_fallback(today)
    g = (fc or {}).get("grades", {}).get(grade)
    method = (fc or {}).get("method")
    confidence = (fc or {}).get("confidence")
    news = (fc or {}).get("news") if fc and "news" in fc else news_outlook(today)
    nxt = add_months(m, 1) if m else None
    return {
        "grade": grade, "grade_name": GRADES[grade], "grades": [[k, v] for k, v in GRADES.items()],
        "current_month": m, "current_price": row.get(grade) if row else None,
        "points": points,
        # the same 6-month moving average used in chat and in the backup forecast
        # (each month weighted by how recent it is: oldest x1 ... this month x6)
        "mean": weighted_average(grade, m, window) if m else None,
        "mean_kind": f"{window}-month moving average",
        "window": window,
        "sd_prices": round(statistics.stdev(known), 2) if len(known) > 1 else None,
        "months_with_data": len(known),
        "next": ({"month": nxt, "label": f"{month_short(nxt)} {nxt[2:4]}", **g, "method": method,
                  "confidence": confidence} if g and nxt else None),
        "news": news,
        "generated": today.isoformat(),
        "source": ("UAE Fuel Price Committee monthly prices (via official announcements); Brent crude from "
                   "Yahoo Finance/Stooq; news only from Khaleej Times, Gulf News and UAE government sources (WAM, Ministry of Energy, Dubai Media Office, ADNOC, ENOC)."),
    }


# ---------------- official announcements ----------------
EXTRACT_SYSTEM = """You read web search snippets about UAE retail fuel prices.
Return JSON for the requested month only:
{"found": true|false, "super98": number|null, "special95": number|null, "eplus91": number|null,
 "diesel": number|null}
found=true only if the snippets clearly state the prices that apply IN the requested month
(careful: snippets also mention the previous month's prices). Prices are AED per litre."""


def _search_snippets(query):
    from bs4 import BeautifulSoup
    texts = []
    try:
        r = requests.post("https://html.duckduckgo.com/html/", data={"q": query}, headers=UA, timeout=20)
        soup = BeautifulSoup(r.text, "html.parser")
        for res in soup.select(".result")[:8]:
            texts.append(res.get_text(" ", strip=True))
    except Exception:
        pass
    if len(texts) < 2:
        try:
            r = requests.get("https://www.bing.com/search", params={"q": query}, headers=UA, timeout=20)
            soup = BeautifulSoup(r.text, "html.parser")
            for res in soup.select("li.b_algo")[:8]:
                texts.append(res.get_text(" ", strip=True))
        except Exception:
            pass
    return texts


def _valid(p):
    vals = [p.get(g) for g in GRADES]
    if p.get("special95") is None:
        return False
    if any(v is not None and not (1.0 <= float(v) <= 8.0) for v in vals):
        return False
    s98, s95, e91 = p.get("super98"), p.get("special95"), p.get("eplus91")
    if s98 and s95 and s98 < s95:
        return False
    if s95 and e91 and s95 < e91:
        return False
    return True


def fetch_announced(month):
    """Find the official prices for `month` (YYYY-MM). Only Khaleej Times, Gulf News and UAE
    government sources are read (see fuel_news.SOURCES). Returns dict or None."""
    import fuel_news
    import llm
    label = month_label(month)
    found = fuel_news.trusted_results(f"UAE petrol diesel prices {label} announced Super 98 Special 95")
    found = [r for r in found if calendar.month_name[int(month[5:])] in f"{r['title']} {r['snippet']}"]
    snippets = [f"{r['source']}: {r['title']}. {r['snippet']}" for r in found]
    if not snippets:
        return None
    data = llm.chat_json(EXTRACT_SYSTEM, f"Requested month: {label}\n\n" + "\n\n".join(snippets)[:9000],
                         max_tokens=300)
    if not isinstance(data, dict) or not data.get("found"):
        return None
    prices = {g: (float(data[g]) if data.get(g) not in (None, "") else None) for g in GRADES}
    if not _valid(prices):
        return None
    # every number must appear in the snippets text
    blob = " ".join(snippets)
    for g, v in prices.items():
        if v is not None and f"{v:.2f}" not in blob:
            prices[g] = None
    if prices["special95"] is None:
        return None
    db.fuel_upsert(month, prices["super98"], prices["special95"], prices["eplus91"], prices["diesel"],
                   ", ".join(sorted({r["source"] for r in found}))[:120])
    return prices


def backfill(months_back=13, today=None):
    today = today or today_dubai()
    h = history()
    filled = []
    for i in range(months_back, -1, -1):
        m = add_months(month_key(today), -i)
        row = h.get(m)
        if not row or any(row.get(g) is None for g in GRADES):
            got = fetch_announced(m)
            if got:
                filled.append(m)
    return filled


# ---------------- messages ----------------
def fuel_message(user, today=None, fc=None, include_forecast=True):
    import cards as cardmod
    today = today or today_dubai()
    grade = user.get("fuel_grade") or "special95"
    tank = float(user.get("tank_litres") or 60)
    m, row = current_prices(today)
    if not row:
        return "⛽ I don't have UAE fuel prices yet. Try again later."
    lines = [f"⛽ Petrol prices for {month_label(m)} (per litre)"]
    for g, name in GRADES.items():
        if row.get(g):
            mark = " ◀ yours" if g == grade else ""
            lines.append(f"• {name}: AED {row[g]:.2f}{mark}")
    if row.get(grade):
        lines.append(f"Full {tank:.0f} L tank of {GRADES[grade]}: AED {row[grade] * tank:.2f}")
    wavg = weighted_average(grade, m)
    if wavg:
        lines.append(f"6-month average: AED {wavg:.2f}")
    if include_forecast:
        fc = fc if fc is not None else forecast_or_fallback(today)
        if fc and grade in fc["grades"]:
            g = fc["grades"][grade]
            nm = month_short(fc["for_month"])
            if g["direction"] == "up":
                extra = (g["predicted"] - g["now"]) * tank
                lines.append(f"\n📈 Forecast for {nm}: likely UP about {abs(g['change_pct'])}% "
                             f"(≈ AED {g['predicted']:.2f} ± {g.get('sd', 0):.2f}). Confidence: {fc['confidence']}.")
                sure = g.get("low", g["predicted"]) > g["now"]
                lines.append(f"👉 {'Fill up' if sure else 'Leaning up: fill up'} before 1 {nm}"
                             f"{'' if sure else ' if it is easy'}. A full tank could cost ≈ AED {extra:.2f} more after.")
            elif g["direction"] == "down":
                saved = (g["now"] - g["predicted"]) * tank
                lines.append(f"\n📉 Forecast for {nm}: likely DOWN about {abs(g['change_pct'])}% "
                             f"(≈ AED {g['predicted']:.2f} ± {g.get('sd', 0):.2f}). Confidence: {fc['confidence']}.")
                sure = g.get("high", g["predicted"]) < g["now"]
                lines.append(f"👉 {'If you can' if sure else 'Leaning down: if you can'}, wait until 1 {nm}. "
                             f"A full tank could save ≈ AED {saved:.2f}.")
            else:
                lines.append(f"\n➖ Forecast for {nm}: about the same. Confidence: {fc['confidence']}.")
            if fc.get("method"):
                lines.append(f"   Based on: {fc['method']}")
        elif include_forecast:
            lines.append("\n(Forecast unavailable right now: oil price data could not be loaded.)")
        news = (fc or {}).get("news") if fc and "news" in fc else news_outlook(today)
        lines += news_lines(news) or ["\n📰 No Khaleej Times, Gulf News or government forecast for next month yet."]
    if config.PUBLIC_BASE_URL:
        lines.append(f"📊 See your petrol chart: {config.PUBLIC_BASE_URL}/petrol?grade={grade}")
    if row.get(grade):
        amount = row[grade] * tank
        best = cardmod.best_card(user.get("cards") or [], "fuel_station", "fuel", amount)
        if best and best["cashback"] > 0:
            lines.append(f"💳 Pay with {best['card']}: {best['rate'] * 100:.0f}% back ≈ AED {best['cashback']:.2f} per tank")
        elif not user.get("cards"):
            lines.append("💳 Tell me your cards (e.g. 'cards FAB cashback, ADCB 365') and I'll pick the best one.")
    return "\n".join(lines)


def news_lines(news, limit=3):
    """'📰 What the news says' block with a link per source (Khaleej Times, Gulf News, WAM…)."""
    if not news or not news.get("articles"):
        return []
    out = [f"\n📰 What the news says: {news['summary']}"]
    for a in news["articles"][:limit]:
        tag = " (official)" if a.get("official") else ""
        out.append(f"• {a['source']}{tag}: {a['title']}\n  {a['url']}")
    return out


def run_daily(send, today=None, daily=None):
    """Call once a day (scheduler). `send(phone, text)` delivers WhatsApp messages."""
    import messages
    today = today or today_dubai()
    actions = []
    next_m = add_months(month_key(today), 1)
    last_day = calendar.monthrange(today.year, today.month)[1]

    # 1) Forecast alert around the 26th
    key = f"forecast-{next_m}"
    if today.day >= 26 and not db.alert_done(key):
        fc = forecast(today, daily)
        if fc:
            for u in db.users_with_fuel_alerts():
                send(u["phone"], messages.localize(fuel_message(u, today, fc), u.get("lang")))
            db.mark_alert(key)
            actions.append(key)

    # 2) New official prices (announced on the last days of the month)
    target = next_m if today.day >= last_day - 3 else month_key(today) if today.day <= 2 else None
    if target and target not in history():
        key = f"announce-{target}"
        if not db.alert_done(key) and fetch_announced(target):
            for u in db.users_with_fuel_alerts():
                text = f"🆕 Official prices for {month_label(target)} are out.\n\n" + \
                       fuel_message(u, today if today.day <= 2 else dt.date(*map(int, target.split("-")), 1),
                                    include_forecast=False)
                send(u["phone"], messages.localize(text, u.get("lang")))
            db.mark_alert(key)
            actions.append(key)
    return actions
