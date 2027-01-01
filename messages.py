"""WhatsApp message texts. Short, clear, one answer first — written for older users."""
import config
import llm
import units
from stores import store_name

HELP = """👋 Salaam! I'm *Wafir*. I find the cheapest place to buy your groceries in the UAE.

🛒 Send your list as a message, a *voice note*, or a *photo* of your handwritten list, in any language.
   e.g. "milk 2 litre, 30 eggs, basmati rice 5 kg"

Other things you can say:
• *again* – check last week's list again
• *family 05XXXXXXXX Name* – a family member approves before buying
• *cards FAB cashback, ADCB 365* – I pick the card that gives most cashback
• *petrol* – fuel prices + next month forecast
• *alerts off* / *alerts on* – monthly petrol alerts
• *grade 98* / *tank 70* – your petrol type and tank size
• *4* – which credit card suits your salary and spending"""


def localize(text, lang):
    return llm.translate(text, lang) if lang and not lang.startswith("en") else text


def money(x):
    return f"AED {x:,.2f}"


NUM = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣", "6️⃣", "7️⃣", "8️⃣", "9️⃣", "🔟"]


def _ranked(offers):
    """Offers for one item, cheapest first (like-for-like, so pack sizes are fair)."""
    return sorted(offers.items(), key=lambda kv: kv[1]["compare_cost"])


def cheapest_cart(plan):
    """Each item from the store where it is cheapest. Returns {store: [(item, offer)]}, total."""
    cart = {}
    total = 0.0
    for item, offers in zip(plan["items"], plan["offers"]):
        if not offers:
            continue
        s, off = _ranked(offers)[0]
        cart.setdefault(s, []).append((item, off))
        total += off["line_total"]
    return cart, round(total, 2)


def price_board(plan):
    """Every price for every item across every store, then the cheapest cart to build."""
    items, offers_by_item = plan["items"], plan["offers"]
    searched = plan.get("stores_searched") or plan.get("stores_checked") or []
    lines = [f"🛒 Prices for your {len(items)} item{'s' if len(items) != 1 else ''} "
             f"across {len(searched)} store{'s' if len(searched) != 1 else ''}", ""]
    for i, (item, offers) in enumerate(zip(items, offers_by_item)):
        size = f" {item['size']}" if item.get("size") else ""
        lines.append(f"{NUM[i] if i < len(NUM) else str(i + 1) + '.'} *{item['name'].title()}{size}*")
        ranked = _ranked(offers)
        for rank, (s, o) in enumerate(ranked):
            packs = f" ×{o['packs']}" if o.get("packs", 1) > 1 else ""
            per = units.per_unit_text(o)
            extra = ", ".join(x for x in (per, o.get("size_note")) if x)
            mark = " ✅" if rank == 0 else ""
            lines.append(f"• {store_name(s)}: {money(o['line_total'])}{mark}"
                         f" — {o['product']} {o['pack']}{packs}".rstrip()
                         + (f" ({extra})" if extra else ""))
        errored = plan.get("scrape_errors", {})
        missing = [store_name(s) for s in searched if s not in offers and s not in errored]
        if missing:
            lines.append(f"• Not found at: {', '.join(missing)}")
        lines.append("")

    cart, total = cheapest_cart(plan)
    if cart:
        lines.append("🧺 *Your cheapest cart* (each item where it's cheapest)")
        for s, rows in sorted(cart.items(), key=lambda kv: -len(kv[1])):
            sub = sum(o["line_total"] for _, o in rows)
            names = ", ".join(f"{it['name']} {money(o['line_total'])}" for it, o in rows)
            lines.append(f"• *{store_name(s)}*: {names} → {money(sub)}")
        lines.append(f"= *{money(total)}* from {len(cart)} store{'s' if len(cart) != 1 else ''}")
        best = plan.get("best")
        if best and len(cart) > 1:
            ps = plan["per_store"][best]
            n_items = len(ps["found"])
            one = ps.get("pay_total", ps["total"])
            lines.append("")
            lines.append(f"🏪 One store only: *{store_name(best)}* {money(one)} "
                         f"({n_items} of {len(items)} items)")
            if n_items == len(items) and one > total:
                lines.append(f"💡 Splitting saves {money(one - total)}. Worth it if the extra delivery "
                             f"fee is less than that.")
            elif n_items < len(items):
                lines.append("💡 No single store has everything, so the split cart covers the most.")
        if any(o.get("unit_price") for offers in offers_by_item for o in offers.values()):
            lines.append("⚖️ ✅ = cheapest per kg, litre or piece, so pack sizes are fair.")
    if plan.get("not_found"):
        lines.append(f"❓ Couldn't find anywhere: {', '.join(plan['not_found'])}")
    missed = [k for k in plan.get("scrape_errors", {}) if k not in plan.get("stores_checked", [])]
    if missed:
        blocked = [k for k in missed if config.IN_CLOUD and k in config.HOME_STORES]
        lines.append(f"ℹ️ Couldn't check right now: {', '.join(store_name(k) for k in missed)}"
                     + (" (these stores block cloud servers, and Wafir's home browser is offline right now)"
                        if blocked and len(blocked) == len(missed) else ""))
    home = plan.get("home_checked") or []
    if home:
        lines.append(f"🏠 Read live just now by Wafir's home browser: {', '.join(store_name(k) for k in home)} "
                     "(these stores block cloud servers).")
    saved = plan.get("saved_prices") or {}
    if saved:
        ages = ", ".join(f"{store_name(k)} ({_age(h)})" for k, h in sorted(saved.items()))
        lines.append(f"🕒 Saved prices used for {ages}: that website couldn't be read live just now, "
                     "so Wafir used its latest check of the same products.")
    return "\n".join(lines)


def _age(hours):
    if hours < 1:
        return "checked under an hour ago"
    if hours < 48:
        return f"checked {hours:.0f} h ago"
    return f"checked {hours / 24:.0f} days ago"


def summary(plan, family_name=None):
    if not plan.get("best"):
        return ("😕 I couldn't read prices from the stores right now. "
                "Please try again in a few minutes.")
    lines = [price_board(plan)]
    table = basket_link(plan)
    if table:
        lines.append(f"📋 See it as a full table: {table}")
    card = plan.get("card")
    if card and card.get("mine") and card.get("cashback", 0) > 0:
        lines.append(f"💳 Pay with *{card['card']}*: {card['rate'] * 100:.0f}% back ≈ {money(card['cashback'])}")
    elif card and not card.get("mine") and card.get("cashback", 0) > 0:
        lines.append(f"💳 Tip: a card like {card['card']} would give {card['rate'] * 100:.0f}% back. "
                     "Send *cards* + your card names so I can use yours.")
    lines.append("")
    second = f"send to {family_name} for approval" if family_name else "get the shopping links"
    lines.append(f"Reply *1* for one-store details · *2* to {second}")
    lines.append("")
    lines.append("Before you go:")
    lines.append("*3* ⛽ Want next month's petrol price, and whether to fill up now?")
    lines.append("*4* 💳 Want to check which credit card suits your salary and spending best?")
    lines.append(links_line())
    return "\n".join(lines)


def basket_link(plan):
    bid = plan.get("basket_id")
    return f"{config.PUBLIC_BASE_URL}/basket/{bid}" if bid and config.PUBLIC_BASE_URL else None


def follow_ups():
    return ("Before you go:\n"
            "*3* ⛽ Want next month's petrol price, and whether to fill up now?\n"
            "*4* 💳 Want to check which credit card suits your salary and spending best?")


def links_line():
    """Friendly links to see things yourself: the petrol chart and the card app."""
    parts = []
    if config.PUBLIC_BASE_URL:
        parts.append(f"📊 Your petrol chart: {config.PUBLIC_BASE_URL}/petrol")
    parts.append(f"💳 Your card helper: {config.CARD_APP_URL}/")
    return "\nPrefer to look yourself? Just tap:\n" + "\n".join(parts)


CARD_ASK = """💳 Let's find the card that pays you the most.

Send one message like this (AED a month):
*salary 25000, groceries 3000, dining 1500, fuel 800, online 1200, bills 900, cards FAB Cashback, Mashreq*

No card yet? End with *cards none* and I'll show the best ones to get."""


def details(plan):
    best = plan.get("best")
    if not best:
        return "No result to show yet. Send me your shopping list first."
    lines = [f"🧾 Details at {store_name(best)}:"]
    bases = plan.get("bases") or [None] * len(plan["items"])
    for i, (item, offers, basis) in enumerate(zip(plan["items"], plan["offers"], bases), 1):
        off = offers.get(best)
        if off:
            packs = f" ×{off['packs']}" if off["packs"] > 1 else ""
            per = units.per_unit_text(off)
            lines.append(f"{i}. {off['product']} {off['pack']}{packs} — {money(off['line_total'])}"
                         + (f" ({per})" if per else ""))
        else:
            lines.append(f"{i}. {item['name']} — not available here")
        if basis and basis["basis"] == "usual":
            lines.append(f"    compared for {basis['label']}, the usual size (say the size to change it)")
        others = sorted(((s, o) for s, o in offers.items() if s != best), key=lambda x: x[1]["compare_cost"])
        if others:
            parts = []
            for s, o in others[:3]:
                per = units.per_unit_text(o)
                note = f", {o['size_note']}" if o.get("size_note") else ""
                parts.append(f"{store_name(s)} {per or money(o['line_total'])}{note}")
            lines.append("    elsewhere: " + "; ".join(parts))
    return "\n".join(lines)


def shopping_links(plan, header):
    """Links to build the cheapest cart, grouped by store."""
    cart, total = cheapest_cart(plan)
    lines = [header]
    for s, rows in sorted(cart.items(), key=lambda kv: -len(kv[1])):
        sub = sum(o["line_total"] for _, o in rows)
        lines.append(f"\n🏪 *{store_name(s)}* ({money(sub)})")
        for item, off in rows:
            packs = f" ×{off['packs']}" if off["packs"] > 1 else ""
            lines.append(f"• {off['product']} {off['pack']}{packs} — {money(off['line_total'])}\n{off.get('url') or ''}".rstrip())
    lines.append(f"\n= *{money(total)}* in total")
    return "\n".join(lines)


def family_request(plan, elder_name):
    cart, total = cheapest_cart(plan)
    stores = ", ".join(store_name(s) for s in cart)
    head = (f"👵 *{elder_name}* wants to buy groceries.\n"
            f"Cheapest cart: *{money(total)}* from {stores}\n")
    body = shopping_links(plan, head)
    return body + "\n\nReply *YES* to approve or *NO* to decline."
