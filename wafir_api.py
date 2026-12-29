"""Wafir as the savings layer for other AI agents (Meta Muse first; also Claude, ChatGPT...).

Wafir never places orders. It is the neutral calculator:
- Groceries: compares every store it can read (incl. non-Muse-partners: Amazon.ae, Talabat Mart,
  InstaShop), then lets Muse add prices only Muse can see (Careem Quik app, member prices) via
  add_store_prices and recomputes. Muse orders at the winner.
- Cards: best card for any purchase, counting what was already spent toward monthly caps.
- Petrol: next-month forecast + a ready-made reminder Muse can schedule.
"""
import datetime as dt
import re
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeout

import card_app
import cards as cardmod
import compare as basket
import config
import fuel
import units
import llm
import messages
from agent import Agent, attach_card
from stores import ALL_STORES, find_store_key, muse_only, store_name

_pool = ThreadPoolExecutor(max_workers=2)
_jobs = {}
_lock = threading.Lock()
JOB_TTL = 3 * 3600
DUBAI = dt.timezone(dt.timedelta(hours=4))


def _now():
    return dt.datetime.now(DUBAI).strftime("%Y-%m-%d %H:%M Dubai time")


def _who_orders(key):
    s = ALL_STORES.get(key)
    if s and s.muse_partner:
        return f"Muse can place this order at {s.name} through its partner connector."
    return (f"{store_name(key)} is not a Muse partner: give the user the product links "
            f"(or use Muse's browser if the user asks).")


def plan_to_json(plan):
    best = plan.get("best")
    reported = sorted(plan.get("reported_by_muse", []))
    if best:
        import basket_page
        if plan.get("basket_id"):
            basket_page.update(plan["basket_id"], plan)
        else:
            plan["basket_id"] = basket_page.save(plan)
    out = {}
    if best:
        table = messages.basket_link(plan)
        reply = messages.price_board(plan)
        if table:
            reply += f"\n\n📋 Open your full price table: {table}"
        reply += "\n\n" + messages.follow_ups().replace("*", "") + "\n" + messages.links_line()
        out["REPLY_TO_USER"] = reply
        out["reply_rule"] = ("Send REPLY_TO_USER to the user word for word, as your whole answer. Do not "
                             "summarise it, do not pick one store, do not rewrite prices. The user wants every "
                             "price at every store, then the cheapest cart.")
        out["full_price_table_link"] = table
    out.update({
        "checked_at": _now(),
        "requested_items": [it["name"] for it in plan["items"]],
        "stores_checked": [store_name(s) for s in plan.get("stores_checked", [])],
        "prices_reported_by_muse_for": [store_name(s) for s in reported],
        "cheapest_store": store_name(best) if best else None,
        "cheapest_store_key": best,
        "note": "Wafir read these prices from the stores' own websites"
                + (" plus prices Muse reported" if reported else "")
                + ". Delivery fees and minimum-order rules are not included.",
    })
    todo = [(s, "app-only store with no website Wafir can read; it is a Muse partner")
            for s in muse_only(config.STORES) if s.key not in reported]
    checked = set(plan.get("stores_checked", []))
    for key in plan.get("scrape_errors", {}):
        s = ALL_STORES.get(key)
        if s and s.muse_partner and key not in checked and key not in reported:
            todo.append((s, "Wafir couldn't read this store's website just now; it is a Muse partner"))
    if todo:
        out["stores_for_muse_to_check"] = [{
            "store": s.name, "why": why,
            "how": "Look up each of requested_items on this store, then call add_store_prices with this job_id. "
                   "Wafir will recompute the cheapest option.",
        } for s, why in todo]
    if not best:
        out["message"] = "Could not read prices from the stores right now. Try again in a few minutes."
        out["stores_with_problems"] = plan.get("scrape_errors", {})
        return out
    ps = plan["per_store"][best]
    out.update({
        "total_aed": ps["total"],
        "items_available": len(ps["found"]),
        "items_requested": len(plan["items"]),
        "saving_aed": plan.get("saving"),
        "saving_compared_with": store_name(plan["compared_with"]) if plan.get("compared_with") else None,
        "who_can_order": _who_orders(best),
        "all_stores": [
            {"store": store_name(s), "total_aed": v["total"], "pay_at_till_aed": v.get("pay_total", v["total"]),
             "items_available": len(v["found"]),
             "missing": v["missing"], "source": "muse" if s in reported else "website"}
            for s, v in sorted(plan["per_store"].items(), key=lambda kv: (-len(kv[1]["found"]), kv[1]["total"]))
        ],
        "basket_at_cheapest_store": [],
        "not_available_at_cheapest_store": ps["missing"],
        "not_found_anywhere": plan.get("not_found", []),
    })
    # the full picture: every price for every item, then the cheapest cart to build
    out["message_for_user"] = messages.price_board(plan)
    out["price_table"] = [
        {"item": item["name"], "size": item.get("size") or None,
         "prices": [{"store": store_name(s), "price_aed": o["line_total"], "product": o["product"],
                     "pack": o["pack"], "packs": o.get("packs", 1),
                     "price_per_unit": units.per_unit_text(o) or None, "url": o.get("url"),
                     "cheapest": rank == 0}
                    for rank, (s, o) in enumerate(messages._ranked(offers))],
         "not_found_at": [store_name(s) for s in plan.get("stores_searched", [])
                          if s not in offers and s not in plan.get("scrape_errors", {})]}
        for item, offers in zip(plan["items"], plan["offers"])
    ]
    cart, cart_total = messages.cheapest_cart(plan)
    out["cheapest_cart"] = {
        "total_aed": cart_total, "stores": len(cart),
        "by_store": [{"store": store_name(s), "subtotal_aed": round(sum(o["line_total"] for _, o in rows), 2),
                      "items": [{"item": it["name"], "product": o["product"], "pack": o["pack"],
                                 "price_aed": o["line_total"], "url": o.get("url")} for it, o in rows]}
                     for s, rows in cart.items()],
    }
    out["ask_user_next"] = NEXT_QUESTIONS
    out["links_for_user"] = links_for_user()
    out["how_compared"] = ("Like-for-like: every store priced for the same amount using its price per kg, "
                           "litre or piece, so different pack sizes are fair. total_aed is that comparison; "
                           "pay_at_till_aed is what whole packs cost.")
    bases = plan.get("bases") or [None] * len(plan["items"])
    out["per_unit_by_item"] = []
    for item, offers, basis in zip(plan["items"], plan["offers"], bases):
        off = offers.get(best)
        if off:
            out["basket_at_cheapest_store"].append({
                "requested": item["name"], "product": off["product"], "pack": off["pack"],
                "packs": off["packs"], "price_per_pack_aed": off["price"], "line_total_aed": off["line_total"],
                "price_per_unit": units.per_unit_text(off) or None,
                "url": off["url"],
            })
        out["per_unit_by_item"].append({
            "requested": item["name"],
            "compared_for": basis["label"] if basis else None,
            "size_was": (basis or {}).get("basis"),  # "asked" or "usual"
            "stores": [{"store": store_name(s), "price_per_unit": units.per_unit_text(o) or None,
                        "cost_for_compared_amount_aed": o["compare_cost"], "pack": o["pack"],
                        "note": o.get("size_note")}
                       for s, o in sorted(offers.items(), key=lambda kv: kv[1]["compare_cost"])],
        })
    sp = plan.get("split")
    if sp:
        out["cheaper_split_option"] = {
            "stores": [store_name(s) for s in sp["stores"]], "total_aed": sp["total"],
            "extra_saving_aed": sp["saving"],
            "lines": [{"item": ln["item"], "store": store_name(ln["store"]), "line_total_aed": ln["line_total"]}
                      for ln in sp["lines"]],
        }
    card = plan.get("card")
    if card and card.get("cashback", 0) > 0:
        out["card_advice"] = {
            "card": card["card"], "cashback_rate": card["rate"], "cashback_aed": card["cashback"],
            "is_users_own_card": bool(card.get("mine")),
            "note": "Rates from data/cards.json; confirm on the bank's Key Facts Statement.",
        }
    out["summary"] = messages.summary(plan).rsplit("\n\n", 1)[0]
    return out


# ---------------- jobs ----------------
def _run_compare(shopping_list, my_cards):
    parsed = llm.parse_list(shopping_list)
    if not parsed["is_list"]:
        return {"status": "error", "message": "No grocery products found in shopping_list."}
    card_ids = cardmod.find_cards(my_cards or "")
    plan = Agent(send=lambda p, t: None).compare_items({"phone": None, "cards": card_ids}, parsed["items"])
    plan["reported_by_muse"] = []
    return {"status": "done", "_plan": plan, "_cards": card_ids}


def _cleanup():
    cutoff = time.time() - JOB_TTL
    with _lock:
        for k in [k for k, j in _jobs.items() if j["started"] < cutoff]:
            _jobs.pop(k, None)


def compare_list(shopping_list, my_cards="", wait_seconds=45):
    _cleanup()
    job_id = uuid.uuid4().hex[:12]
    fut = _pool.submit(_run_compare, shopping_list, my_cards)
    with _lock:
        _jobs[job_id] = {"future": fut, "started": time.time()}
    return _wait(job_id, wait_seconds)


compare = compare_list  # older name


def _wait(job_id, wait_seconds):
    with _lock:
        job = _jobs.get(job_id)
    if not job:
        return {"status": "error", "message": "Unknown or expired job_id. Start a new comparison."}
    try:
        res = job["future"].result(timeout=max(0, min(int(wait_seconds or 0), 55)))
    except FutureTimeout:
        return {"status": "running", "job_id": job_id,
                "message": "Still checking store websites (usually 1-2 minutes). "
                           "Call get_comparison_result with this job_id in about 30 seconds."}
    except llm.AllProvidersFailed:
        return {"status": "error", "job_id": job_id, "message": "Wafir's AI providers are busy. Try again shortly."}
    except Exception as e:
        return {"status": "error", "job_id": job_id, "message": f"{type(e).__name__}: {str(e)[:200]}"}
    if res.get("status") != "done":
        return dict(res, job_id=job_id)
    with _lock:
        job.setdefault("plan", res["_plan"])
        job.setdefault("cards", res["_cards"])
        plan = job["plan"]
    return dict(plan_to_json(plan), status="done", job_id=job_id)


def result(job_id, wait_seconds=30):
    return _wait(job_id, wait_seconds)


def _match_item(name, items):
    n = (name or "").strip().lower()
    for i, it in enumerate(items):
        if n == it["name"].lower():
            return i
    for i, it in enumerate(items):
        a = it["name"].lower()
        if n and (n in a or a in n or n in it.get("search", "").lower()):
            return i
    return None


def add_store_prices(job_id, store, items):
    """Muse reports prices it can see (e.g. Careem Quik in-app, member prices); Wafir recomputes."""
    first = _wait(job_id, 55)
    if first.get("status") != "done":
        return first
    with _lock:
        job = _jobs[job_id]
        plan = job["plan"]
    key = find_store_key(store) or re.sub(r"[^a-z0-9]+", "_", (store or "").lower()).strip("_")
    if not key:
        return {"status": "error", "message": "store is required"}
    accepted, rejected = [], []
    for row in items or []:
        try:
            price = round(float(row.get("price_aed")), 2)
            packs = max(1, int(round(float(row.get("packs") or 1))))
        except (TypeError, ValueError, AttributeError):
            rejected.append({"row": row, "reason": "price_aed must be a number"})
            continue
        idx = _match_item(row.get("requested") or row.get("product"), plan["items"])
        if idx is None:
            rejected.append({"row": row, "reason": "doesn't match any requested item"})
            continue
        if not (0 < price < 5000):
            rejected.append({"row": row, "reason": "price out of range"})
            continue
        plan["offers"][idx][key] = {
            "product": str(row.get("product") or plan["items"][idx]["name"]), "pack": str(row.get("pack") or ""),
            "price": price, "packs": packs, "line_total": round(price * packs, 2),
            "url": str(row.get("url") or ""), "confidence": "reported", "source": "muse",
        }
        accepted.append(plan["items"][idx]["name"])
    new = basket.build_plan(plan["items"], plan["offers"])
    new["scrape_errors"] = plan.get("scrape_errors", {})
    new["basket_id"] = plan.get("basket_id")
    new["stores_searched"] = sorted(set(plan.get("stores_searched", [])) | ({key} if accepted else set()))
    new["reported_by_muse"] = sorted(set(plan.get("reported_by_muse", [])) | ({key} if accepted else set()))
    attach_card(new, job.get("cards") or [])
    with _lock:
        job["plan"] = new
    out = dict(plan_to_json(new), status="done", job_id=job_id)
    out["added"] = {"store": store_name(key), "items_accepted": accepted, "rejected": rejected}
    return out


# ---------------- cards ----------------
def best_card(store, amount_aed, my_cards="", category="", spent_this_month_aed=0.0):
    key = find_store_key(store) or ("fuel_station" if "fuel" in (store or "").lower() else (store or "").lower())
    cat = category or (ALL_STORES[key].card_category if key in ALL_STORES else
                       "fuel" if key == "fuel_station" else "grocery")
    mine = cardmod.find_cards(my_cards or "")
    spent = float(spent_this_month_aed or 0)
    out = {"store": store_name(key), "category": cat, "amount_aed": amount_aed,
           "spent_this_month_aed": spent, "your_cards_recognised": cardmod.card_names(mine)}
    b = cardmod.best_card(mine, key, cat, float(amount_aed), spent) if mine else None
    if b:
        out["best_of_your_cards"] = {"card": b["card"], "rate": b["rate"], "cashback_aed": b["cashback"],
                                     "hit_monthly_cap": b["capped"]}
        ranked = []
        for cid in mine:
            c = cardmod.catalog()[cid]
            r, v, capped = cardmod.cashback(c, key, cat, float(amount_aed), spent)
            ranked.append({"card": c["name"], "rate": r, "cashback_aed": v, "hit_monthly_cap": capped})
        out["all_your_cards"] = sorted(ranked, key=lambda x: -x["cashback_aed"])
    m = cardmod.best_in_market(key, cat, float(amount_aed))
    if m:
        out["best_card_in_market"] = {"card": m["card"], "rate": m["rate"], "cashback_aed": m["cashback"]}
    out["note"] = ("Rates from bank and comparison sites (sources in data/cards.json); confirm with the bank. "
                   "spent_this_month_aed counts toward monthly cashback caps.")
    return out


# ---------------- petrol ----------------
def _reminder(fc, grade, tank, today):
    if not fc or grade not in fc["grades"]:
        return None
    g = fc["grades"][grade]
    first = dt.date(*map(int, fc["for_month"].split("-")), 1)
    label = fuel.GRADES[grade]
    if g["direction"] == "up":
        when = first - dt.timedelta(days=2)
        if when < today:
            when = today
        extra = round((g["predicted"] - g["now"]) * tank, 2)
        return {"when": f"{when.isoformat()} 18:00 Asia/Dubai",
                "text": f"⛽ Fill up before 1 {first.strftime('%b')}: {label} likely up ~{abs(g['change_pct'])}% "
                        f"(≈ AED {extra} more per {tank:.0f} L tank).",
                "advice": "fill_up_before_the_1st"}
    if g["direction"] == "down":
        return {"when": f"{first.isoformat()} 09:00 Asia/Dubai",
                "text": f"⛽ {label} is likely cheaper from today (~{abs(g['change_pct'])}% down). Good day to fill up.",
                "advice": "wait_until_the_1st"}
    return {"when": None, "text": "Petrol likely about the same next month: fill up whenever convenient.",
            "advice": "no_change"}


def fuel_outlook(grade="special95", tank_litres=60, my_cards=""):
    grade = grade if grade in fuel.GRADES else "special95"
    today = fuel.today_dubai()
    user = {"fuel_grade": grade, "tank_litres": tank_litres, "cards": cardmod.find_cards(my_cards or "")}
    month, row = fuel.current_prices(today)
    fc = fuel.forecast_or_fallback(today)
    return {
        "month": month,
        "prices_aed_per_litre": {fuel.GRADES[g]: row.get(g) for g in fuel.GRADES} if row else None,
        "six_month_weighted_average": fuel.weighted_average(grade, month) if month else None,
        "forecast": fc,
        "reminder_for_muse": _reminder(fc, grade, float(tank_litres or 60), today),
        "news": (fc or {}).get("news") or fuel.news_outlook(today),
        "dashboard": fuel.dashboard_data(grade, today, fc=fc),
        "dashboard_url": (f"{config.PUBLIC_BASE_URL}/petrol?grade={grade}" if config.PUBLIC_BASE_URL else None),
        "message": fuel.fuel_message(user, today=today, fc=fc),
    }


def links_for_user():
    out = {"card_helper_app": config.CARD_APP_URL + "/"}
    if config.PUBLIC_BASE_URL:
        out["petrol_chart"] = config.PUBLIC_BASE_URL + "/petrol"
    return out


NEXT_QUESTIONS = [
    {"question": "Do you want to know next month's petrol price, and whether you should fill up before the 1st?",
     "if_yes": "call uae_fuel_outlook (use the user's petrol grade if known) and offer reminder_for_muse"},
    {"question": "Do you want to check which credit card suits you best for your salary and monthly spending?",
     "if_yes": ("ask for their monthly salary, rough monthly spending (groceries, dining, fuel, online, travel, "
                "bills) and the cards they already have (or none), then call my_card_wallet")},
]


def card_wallet(my_cards, monthly_spend_aed, monthly_salary_aed=0, emirate="Dubai", card_used_most=""):
    out = _card_wallet(my_cards, monthly_spend_aed, monthly_salary_aed, emirate, card_used_most)
    out["links_for_user"] = links_for_user()
    return out


def _card_wallet(my_cards, monthly_spend_aed, monthly_salary_aed=0, emirate="Dubai", card_used_most=""):
    """Personal card advice from the card optimisation app (one source of truth for card maths).
    With cards: a plan for the cards they hold. Without: the best cards to get."""
    try:
        if not my_cards or (isinstance(my_cards, str) and not my_cards.strip()):
            return card_app.recommend(monthly_spend_aed, monthly_salary_aed, emirate)
        return card_app.wallet(my_cards, monthly_spend_aed, monthly_salary_aed, emirate, card_used_most)
    except card_app.CardAppError as e:
        return {"ok": False, "error": str(e),
                "what_to_do": "The card app may be waking up (free hosting sleeps). Try again in a minute.",
                "open_in_browser": config.CARD_APP_URL + "/"}
