"""Bridge to the UAE card optimisation app (https://uae-credit-card-intelligence.onrender.com).

The card app owns the maths (deterministic engine, verified card terms). Wafir only forwards the
person's cards and spending and turns the answer into short text, so Muse, WhatsApp and the web
app all give the same advice.
"""
import difflib
import re
import threading
import time

import requests

import config

CATEGORIES = ["groceries", "dining", "fuel", "travel", "online", "utilities", "government",
              "fashion", "entertainment", "education", "telecom", "other"]
# everyday words people use -> the card app's categories
ALIASES = {
    "grocery": "groceries", "supermarket": "groceries", "food": "groceries", "restaurants": "dining",
    "restaurant": "dining", "eating out": "dining", "delivery": "dining", "petrol": "fuel", "gas": "fuel",
    "flights": "travel", "hotels": "travel", "shopping online": "online", "online shopping": "online",
    "amazon": "online", "noon": "online", "bills": "utilities", "dewa": "utilities", "electricity": "utilities",
    "water": "utilities", "school": "education", "school fees": "education", "mobile": "telecom",
    "phone": "telecom", "internet": "telecom", "etisalat": "telecom", "du": "telecom", "clothes": "fashion",
    "movies": "entertainment", "abroad": "international", "foreign": "international", "international": "international",
}
EMIRATES = ["Dubai", "Abu Dhabi", "Sharjah", "Ajman", "Umm Al Quwain", "Ras Al Khaimah", "Fujairah"]

_cards_cache = {"at": 0.0, "cards": []}
_lock = threading.Lock()


class CardAppError(Exception):
    pass


def _get(path, timeout=None):
    r = requests.get(config.CARD_APP_URL + path, timeout=timeout or config.CARD_APP_TIMEOUT)
    r.raise_for_status()
    return r.json()


def wake():
    """Ping the app so Render's free instance is awake before Muse needs it."""
    try:
        _get("/api/v1/health", timeout=config.CARD_APP_TIMEOUT)
        return True
    except Exception:
        return False


def keep_awake(every_minutes=10):
    def loop():
        while True:
            wake()
            time.sleep(every_minutes * 60)
    threading.Thread(target=loop, daemon=True, name="card-app-keepalive").start()


def all_cards():
    with _lock:
        if _cards_cache["cards"] and time.time() - _cards_cache["at"] < 6 * 3600:
            return _cards_cache["cards"]
    try:
        cards = _get("/api/v1/cards")
    except Exception as e:
        raise CardAppError(f"card app not reachable at {config.CARD_APP_URL}: {e}") from e
    with _lock:
        _cards_cache.update(at=time.time(), cards=cards)
    return cards


def _norm(s):
    return re.sub(r"[^a-z0-9 ]+", " ", str(s).lower()).replace(" credit card", " ").split()


def match_cards(names):
    """'FAB cashback, adcb 365' -> card ids. Returns (ids, unknown_names)."""
    cards = all_cards()
    if isinstance(names, str):
        names = [n for n in re.split(r",|;| and |\n", names) if n.strip()]
    ids, unknown = [], []
    for raw in names:
        words = set(_norm(raw))
        best, score = None, 0.0
        for c in cards:
            target = set(_norm(c["card_name"] + " " + c["issuer"] + " " + c["card_id"].replace("-", " ")))
            overlap = len(words & target) / max(1, len(words))
            fuzzy = difflib.SequenceMatcher(None, " ".join(_norm(raw)), " ".join(_norm(c["card_name"]))).ratio()
            s = max(overlap, fuzzy)
            if s > score:
                best, score = c, s
        if best and score >= 0.6 and best["card_id"] not in ids:
            ids.append(best["card_id"])
        elif not best or score < 0.6:
            unknown.append(raw.strip())
    return ids, unknown


def normalise_spend(spend):
    """{'groceries': 3000, 'petrol': 800, 'abroad': 500} -> (category spend, international)."""
    out, intl = {}, 0.0
    for k, v in (spend or {}).items():
        key = str(k).strip().lower()
        key = ALIASES.get(key, key)
        try:
            amount = float(v)
        except (TypeError, ValueError):
            continue
        if amount <= 0:
            continue
        if key == "international":
            intl += amount
        elif key in CATEGORIES:
            out[key] = out.get(key, 0) + amount
        else:
            out["other"] = out.get("other", 0) + amount
    return out, intl


def wallet(my_cards, monthly_spend, monthly_salary=None, emirate="Dubai", card_used_most=""):
    ids, unknown = match_cards(my_cards)
    if not ids:
        known = ", ".join(c["card_name"] for c in all_cards())
        return {"ok": False, "error": "none of the cards were recognised", "unknown_cards": unknown,
                "cards_the_app_knows": known}
    spend, intl = normalise_spend(monthly_spend)
    if not spend and not intl:
        return {"ok": False, "error": "monthly_spend is empty: give amounts per category in AED a month",
                "categories": CATEGORIES + ["international"]}
    current = match_cards([card_used_most])[0] if card_used_most else []
    em = next((e for e in EMIRATES if e.lower() == str(emirate or "").strip().lower()), "Dubai")
    salary_assumed = monthly_salary in (None, "", 0)
    profile = {
        "emirate": em,
        "salary_monthly": float(monthly_salary or 20000),
        "monthly_category_spend": spend,
        "international_monthly_spend": intl,
        "current_card_id": (current[0] if current and current[0] in ids else None),
    }
    try:
        r = requests.post(config.CARD_APP_URL + "/api/v1/wallet",
                          json={"profile": profile, "owned_card_ids": ids[:6]}, timeout=config.CARD_APP_TIMEOUT)
    except Exception as e:
        raise CardAppError(f"card app not reachable at {config.CARD_APP_URL}: {e}") from e
    if r.status_code != 200:
        raise CardAppError(f"card app answered {r.status_code}: {r.text[:300]}")
    w = r.json()
    return {"ok": True, "unknown_cards": unknown, "salary_assumed": salary_assumed, "profile_sent": profile,
            "wallet": w, "summary": summary_text(w, unknown, salary_assumed),
            "open_in_browser": config.CARD_APP_URL + "/"}


def _aed(x):
    return f"AED {x:,.0f}"


def summary_text(w, unknown=(), salary_assumed=False):
    """Short plain text for WhatsApp and for Muse to read out."""
    lines = [f"💳 Your cards can earn about {_aed(w['wallet_net_value'])} a year after fees."]
    if w.get("baseline") and w.get("left_on_table", 0) >= 1:
        lines.append(f"That's {_aed(w['left_on_table'])} more than {w['baseline']['label']} "
                     f"({w['baseline']['card_name']}).")
    if w.get("actions"):
        lines.append("")
        lines.append("Top moves:")
        for i, a in enumerate(w["actions"], 1):
            lines.append(f"{i}. {a['title']}: +{_aed(a['annual_value'])} a year")
    lines.append("")
    lines.append("Which card to tap:")
    for r in w["routing"]:
        backup = f" (backup: {r['backup_card_name']})" if r.get("backup_card_name") else ""
        lines.append(f"• {r['category'].title()}: {r['card_name']}{backup}")
    watch = (w.get("watch_list") or []) + (w.get("fee_watch") or [])
    if watch:
        lines.append("")
        lines.append("Keep an eye on:")
        lines += [f"• {x['card_name']}: {x['text']}" for x in watch[:3]]
    if unknown:
        lines.append(f"\nI didn't recognise: {', '.join(unknown)}.")
    if salary_assumed:
        lines.append("I assumed a salary of AED 20,000 a month for card eligibility.")
    lines.append("Rates from the banks' published terms; confirm before applying.")
    return "\n".join(lines)


def recommend(monthly_spend, monthly_salary=None, emirate="Dubai"):
    """Best cards to GET, for someone with no card yet (or who wants to compare the market)."""
    spend, intl = normalise_spend(monthly_spend)
    if not spend and not intl:
        return {"ok": False, "error": "monthly_spend is empty: give amounts per category in AED a month",
                "categories": CATEGORIES + ["international"]}
    em = next((e for e in EMIRATES if e.lower() == str(emirate or "").strip().lower()), "Dubai")
    salary_assumed = monthly_salary in (None, "", 0)
    profile = {"emirate": em, "salary_monthly": float(monthly_salary or 20000),
               "monthly_category_spend": spend, "international_monthly_spend": intl}
    try:
        r = requests.post(config.CARD_APP_URL + "/api/v1/recommend", json=profile, timeout=config.CARD_APP_TIMEOUT)
    except Exception as e:
        raise CardAppError(f"card app not reachable at {config.CARD_APP_URL}: {e}") from e
    if r.status_code != 200:
        raise CardAppError(f"card app answered {r.status_code}: {r.text[:300]}")
    d = r.json()
    top = d.get("top_cards", [])[:3]
    lines = ["💳 Best cards for your salary and spending (a year, after fees):"]
    for i, c in enumerate(top, 1):
        lines.append(f"{i}. {c['card_name']}: about {_aed(c['net_annual_value'])}")
    s = d.get("best_strategy")
    if s and s.get("recommended"):
        lines.append(f"💡 Two cards together: {s['primary_card_name']} + {s['secondary_card_name']} = "
                     f"{_aed(s['combined_net_annual_value'])} ({_aed(s['incremental_value'])} more).")
    if not top:
        lines.append("No card fits this profile yet (salary or eligibility rules).")
    if salary_assumed:
        lines.append("I assumed a salary of AED 20,000 a month for eligibility.")
    lines.append("Rates from the banks' published terms; confirm before applying.")
    return {"ok": True, "salary_assumed": salary_assumed, "profile_sent": profile,
            "top_cards": [{"card": c["card_name"], "net_value_aed_a_year": c["net_annual_value"],
                           "annual_fee_aed": c["annual_fee"]} for c in top],
            "two_card_option": s if s and s.get("recommended") else None,
            "summary": "\n".join(lines), "open_in_browser": config.CARD_APP_URL + "/"}


_SPEND_WORDS = sorted(set(CATEGORIES) | set(ALIASES) | {"salary", "income"}, key=len, reverse=True)
_PAIR = re.compile(r"(" + "|".join(re.escape(w) for w in _SPEND_WORDS) + r")\s*[:=-]?\s*(?:aed\s*)?(\d[\d,]*)", re.I)


def parse_chat_profile(text):
    """'salary 25000, groceries 3000, petrol 800, cards FAB, Mashreq' ->
    (salary, spend dict, card names). Card names come after the word 'cards'."""
    t = text or ""
    cards = []
    m = re.search(r"\bcards?\s*[:=-]?\s*(.+)$", t, re.I)
    if m:
        tail = m.group(1)
        t = t[: m.start()]
        if not re.match(r"\s*(none|no|nothing|لا)\b", tail, re.I):
            cards = [c.strip() for c in re.split(r",|;| and ", tail) if c.strip()]
    salary, spend = None, {}
    for word, num in _PAIR.findall(t):
        amount = float(num.replace(",", ""))
        if word.lower() in ("salary", "income"):
            salary = amount
        else:
            spend[word.lower()] = spend.get(word.lower(), 0) + amount
    return salary, spend, cards
