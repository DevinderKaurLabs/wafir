"""Pick the comparable product at each store for one shopping-list item.

The LLM chooses which scraped product matches (same product type, closest size) and how many
packs are needed. Every price it returns is checked against the real page text, so a made-up
price is thrown away.
"""
import re

import llm

MATCH_SYSTEM = """You help a UAE price-comparison agent. For ONE shopping-list item you get product
boxes scraped from several store websites (text includes name, size and price in AED).
For EACH store pick the single box that is the same kind of product and the closest size to what
was asked, preferring the cheapest when several are equally good. Skip ads for unrelated products.
Use the CURRENT selling price, not the crossed-out old price (the old price is usually the larger
number shown next to "% OFF").
Return JSON:
{"matches": [{"store": "<store key>", "id": <box number>, "product": "<product name as shown>",
  "pack": "<pack size as shown, e.g. '2 L'>", "price": <price of ONE pack, number>,
  "packs": <how many packs to buy to cover the requested quantity and size>,
  "confidence": "high|medium|low"}]}
This is a household shopping list: never pick catering, wholesale or bulk packs (e.g. "1000/Container",
"case of 24", "carton of 12") unless the item asks for that quantity, and never pick a different
product that only shares a word (altar or communion bread, pet food, toys, books, cosmetics, bottles
or containers for the food). If a store has no normal household pack of the same product, leave it
out. Never invent prices; copy them from the box text."""

BULK_RE = re.compile(r"\b\d{2,}\s*/\s*(container|case|box|carton|pack)\b|\b(case|carton|bulk|wholesale) of \d{2,}"
                     r"|\baltar bread\b|\bcommunion\b", re.I)


def _price_in_text(price, text):
    nums = [float(x.replace(",", "")) for x in re.findall(r"\d{1,4}(?:,\d{3})*(?:\.\d{1,2})?", text)]
    return any(abs(n - price) < 0.006 for n in nums)


def build_prompt(item, store_results):
    lines = [f"ITEM: {item['name']} | quantity: {item['qty']} | size wanted: {item.get('size') or 'any normal size'}"]
    for store_key, res in store_results.items():
        cands = res.get("candidates") or []
        if not cands:
            continue
        lines.append(f"\n## store: {store_key}")
        for i, c in enumerate(cands):
            lines.append(f"[{i}] {c['text']}")
    return "\n".join(lines)


def match_item(item, store_results):
    """Return {store_key: offer} where offer = product, pack, price, packs, line_total, url."""
    if not any(r.get("candidates") for r in store_results.values()):
        return {}
    data = llm.chat_json(MATCH_SYSTEM, build_prompt(item, store_results), max_tokens=1500)
    offers = {}
    for m in data.get("matches", []) if isinstance(data, dict) else []:
        store = str(m.get("store", "")).strip().lower()
        res = store_results.get(store)
        if not res:
            continue
        try:
            idx = int(m.get("id"))
            price = round(float(m.get("price")), 2)
            packs = max(1, int(round(float(m.get("packs") or 1))))
        except (TypeError, ValueError):
            continue
        cands = res.get("candidates") or []
        if not (0 <= idx < len(cands)) or price <= 0:
            continue
        cand = cands[idx]
        if not _price_in_text(price, cand["text"]):
            continue  # price not on the page -> reject
        if BULK_RE.search(cand["text"]) and not BULK_RE.search(item.get("name", "")):
            continue  # catering / bulk pack, or a different product that shares a word
        offers[store] = {
            "product": str(m.get("product") or cand["text"][:60]).strip(),
            "pack": str(m.get("pack") or "").strip(),
            "price": price,
            "packs": packs,
            "line_total": round(price * packs, 2),
            "url": cand.get("url", ""),
            "confidence": str(m.get("confidence") or "medium"),
        }
    return offers
