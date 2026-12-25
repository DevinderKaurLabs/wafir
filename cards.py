"""Credit-card optimizer: which of YOUR cards gives the most cashback for this purchase.

Deterministic (no AI guessing): rates come from data/cards.json, which lists a source for
every card. Edit that file when a bank changes its terms.
"""
import json
import re

import config

_catalog = None


def catalog():
    global _catalog
    if _catalog is None:
        with open(config.DATA_DIR / "cards.json", encoding="utf-8") as f:
            _catalog = {c["id"]: c for c in json.load(f)["cards"]}
    return _catalog


def find_cards(text):
    """Map free text like 'I have FAB cashback and lulu card' to card ids (longest alias wins)."""
    t = " " + re.sub(r"[^a-z0-9+ ]", " ", text.lower()) + " "
    hits = []
    for cid, c in catalog().items():
        for alias in sorted(c["aliases"], key=len, reverse=True):
            a = " " + alias.lower() + " "
            if a in t:
                hits.append((len(alias), cid, alias))
                break
    # drop short generic aliases (e.g. 'adcb') shadowed by a longer one for another card
    hits.sort(reverse=True)
    chosen, used = [], []
    for _, cid, alias in hits:
        if any(alias in u for u in used):
            continue
        chosen.append(cid)
        used.append(alias)
    return chosen


def rate_for(card, store_key, category):
    bonus = (card.get("merchant_bonus") or {}).get(store_key)
    base = (card.get("rates") or {}).get(category)
    other = (card.get("rates") or {}).get("other")
    candidates = [r for r in (bonus, base, other) if r]
    return max(candidates) if candidates else 0.0


def cashback(card, store_key, category, amount, spent_before=0.0):
    """Cashback on `amount`, counting what was already spent this month toward the cap."""
    rate = rate_for(card, store_key, category)
    caps = [c for c in ((card.get("category_caps_aed") or {}).get(category), card.get("monthly_cap_aed")) if c]
    cap = min(caps) if caps else None
    before = rate * max(0.0, spent_before)
    total = rate * (max(0.0, spent_before) + amount)
    if cap is not None:
        before, total = min(before, cap), min(total, cap)
    value = total - before
    capped = cap is not None and rate * (spent_before + amount) > cap
    return rate, round(value, 2), capped


def best_card(card_ids, store_key, category, amount, spent_before=0.0):
    """Best of the user's own cards. Returns dict or None."""
    best = None
    for cid in card_ids:
        card = catalog().get(cid)
        if not card:
            continue
        rate, value, capped = cashback(card, store_key, category, amount, spent_before)
        if best is None or value > best["cashback"]:
            best = {"card": card["name"], "id": cid, "rate": rate, "cashback": value, "capped": capped}
    return best if best and best["cashback"] > 0 else best


def best_in_market(store_key, category, amount, exclude=()):
    """Best card in the whole catalog (for 'a card you could get')."""
    return best_card([c for c in catalog() if c not in exclude], store_key, category, amount)


def card_names(card_ids):
    return [catalog()[c]["name"] for c in card_ids if c in catalog()]
