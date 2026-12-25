"""A shareable web page for one grocery comparison: every price for every item at every store,
then the cheapest cart to build. Muse and WhatsApp send a link to it, so the full picture is one
tap away even if a chat app shortens the message.

Baskets live in memory for 24 hours (and in the database when one is set up), under a random id.
"""
import html
import secrets
import threading
import time

import messages
import units
from stores import store_name

TTL = 24 * 3600
_baskets = {}
_lock = threading.Lock()


def save(plan):
    """Keep a plan and return its id for the link."""
    bid = secrets.token_urlsafe(8)
    with _lock:
        now = time.time()
        for k in [k for k, (t, _) in _baskets.items() if now - t > TTL]:
            _baskets.pop(k, None)
        _baskets[bid] = (now, plan)
    return bid


def update(bid, plan):
    """Same link, newer prices (e.g. after Muse adds Careem Quik)."""
    with _lock:
        _baskets[bid] = (time.time(), plan)


def get(bid):
    with _lock:
        item = _baskets.get(bid)
    if not item or time.time() - item[0] > TTL:
        return None
    return item[1]


def link(base_url, bid):
    return f"{base_url}/basket/{bid}" if base_url and bid else None


def _e(x):
    return html.escape(str(x if x is not None else ""))


def _money(x):
    return f"AED {x:,.2f}"


def render(plan):
    items, offers_by_item = plan["items"], plan["offers"]
    searched = plan.get("stores_searched") or plan.get("stores_checked") or []
    errored = plan.get("scrape_errors", {})
    cards = []
    for i, (item, offers) in enumerate(zip(items, offers_by_item), 1):
        size = f" · {_e(item['size'])}" if item.get("size") else ""
        rows = []
        for rank, (s, o) in enumerate(messages._ranked(offers)):
            per = units.per_unit_text(o)
            note = o.get("size_note") or ""
            packs = f" ×{o['packs']}" if o.get("packs", 1) > 1 else ""
            name = _e(f"{o['product']} {o['pack']}".strip()) + packs
            prod = f'<a href="{_e(o["url"])}" target="_blank" rel="noopener">{name}</a>' if o.get("url") else name
            rows.append(
                f'<tr class="{"best" if rank == 0 else ""}"><td class="st">{_e(store_name(s))}'
                f'{" <span class=tag>Cheapest</span>" if rank == 0 else ""}</td>'
                f'<td class="pr">{_money(o["line_total"])}</td>'
                f'<td class="pd">{prod}<div class="sub">{_e(per)}{" · " + _e(note) if note else ""}</div></td></tr>')
        missing = [store_name(s) for s in searched if s not in offers and s not in errored]
        miss = f'<p class="miss">Not found at: {_e(", ".join(missing))}</p>' if missing else ""
        body = "".join(rows) or '<tr><td colspan="3" class="miss">Not found at any store</td></tr>'
        cards.append(f'<section class="card"><h2><span class="n">{i}</span>{_e(item["name"].title())}{size}</h2>'
                     f'<table>{body}</table>{miss}</section>')

    cart, total = messages.cheapest_cart(plan)
    groups = []
    for s, rows in sorted(cart.items(), key=lambda kv: -len(kv[1])):
        sub = sum(o["line_total"] for _, o in rows)
        lis = "".join(
            f'<li><span>{_e(it["name"].title())}: '
            + (f'<a href="{_e(o["url"])}" target="_blank" rel="noopener">{_e(o["product"])}</a>' if o.get("url")
               else _e(o["product"]))
            + f'</span><b>{_money(o["line_total"])}</b></li>' for it, o in rows)
        groups.append(f'<div class="grp"><h3>{_e(store_name(s))}<span>{_money(sub)}</span></h3><ul>{lis}</ul></div>')
    one = ""
    best = plan.get("best")
    if best and len(cart) > 1:
        ps = plan["per_store"][best]
        pay = ps.get("pay_total", ps["total"])
        diff = pay - total
        one = (f'<p class="one">One store only: <b>{_e(store_name(best))}</b> {_money(pay)} '
               f'({len(ps["found"])} of {len(items)} items)'
               + (f'. Splitting saves <b>{_money(diff)}</b>, worth it if the extra delivery fee is less.'
                  if diff > 0 and len(ps["found"]) == len(items) else ".") + "</p>")
    cant = [store_name(k) for k in errored if k not in plan.get("stores_checked", [])]
    cant_html = f'<p class="miss">Couldn\'t check right now: {_e(", ".join(cant))}</p>' if cant else ""

    return PAGE.format(
        n=len(items), s=len(searched), cards="".join(cards), groups="".join(groups), total=_money(total),
        nstores=len(cart), one=one, cant=cant_html)


PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Your grocery prices · Wafir</title>
<style>
:root{{--navy:#13284a;--beige:#f4eee3;--line:#e3d9c8;--sky:#dceaf7;--skyline:#a9c8ea;--blue:#2a62a8;--ink2:#5a6b84;--good:#1f7a4d}}
*{{box-sizing:border-box}}body{{margin:0;font:15px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:var(--beige);color:var(--navy)}}
.hero{{background:var(--navy);color:#fff;padding:22px 16px 54px}}.in{{max-width:760px;margin:0 auto}}
.brand{{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--skyline)}}
h1{{font-size:22px;margin:6px 0 2px}}.hero p{{margin:0;color:#efe6d6}}
.wrap{{max-width:760px;margin:-38px auto 0;padding:0 14px 40px}}
.cart{{background:#fff;border-radius:16px;padding:16px;border-top:4px solid var(--blue);box-shadow:0 1px 3px rgba(19,40,74,.08);margin-bottom:16px}}
.cart h2{{margin:0 0 4px;font-size:18px}}.cart .tot{{font-size:28px;font-weight:700;margin:4px 0 10px}}
.cart .tot small{{font-size:14px;font-weight:400;color:var(--ink2)}}
.grp{{border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin:8px 0}}
.grp h3{{display:flex;justify-content:space-between;margin:0 0 6px;font-size:15px}}
.grp ul{{list-style:none;margin:0;padding:0}}.grp li{{display:flex;justify-content:space-between;gap:10px;padding:4px 0;border-top:1px solid #f1ebe0}}
.one{{background:var(--sky);border-radius:10px;padding:10px 12px;margin:10px 0 0}}
.card{{background:#fff;border-radius:16px;padding:14px;margin:12px 0;box-shadow:0 1px 3px rgba(19,40,74,.07)}}
.card h2{{font-size:16px;margin:0 0 8px;display:flex;align-items:center;gap:8px}}
.n{{background:var(--navy);color:#fff;border-radius:999px;width:24px;height:24px;display:inline-grid;place-items:center;font-size:13px}}
table{{width:100%;border-collapse:collapse}}td{{padding:8px 6px;border-top:1px solid #f1ebe0;vertical-align:top}}
tr.best td{{background:#eef6f0}}.st{{font-weight:600;white-space:nowrap}}.pr{{font-weight:700;white-space:nowrap;text-align:right}}
.pd a,.grp a{{color:var(--blue);text-decoration:none}}.sub{{color:var(--ink2);font-size:13px}}
.tag{{display:inline-block;background:var(--good);color:#fff;font-size:11px;border-radius:999px;padding:1px 7px;margin-left:4px}}
.miss{{color:var(--ink2);font-size:13px;margin:8px 2px 0}}.foot{{color:var(--ink2);font-size:13px;margin-top:16px}}
@media (max-width:520px){{td.pd{{display:block;padding-top:0;border-top:0}}tr{{display:grid;grid-template-columns:1fr auto}}td.st,td.pr{{border-top:1px solid #f1ebe0}}}}
</style></head><body>
<header class="hero"><div class="in"><div class="brand">Wafir · groceries</div>
<h1>Your grocery prices</h1><p>{n} items checked across {s} stores. Cheapest is marked, compared per kg, litre or piece.</p></div></header>
<div class="wrap">
<section class="cart"><h2>🧺 Your cheapest cart</h2>
<div class="tot">{total} <small>from {nstores} store(s), each item where it's cheapest</small></div>
{groups}{one}</section>
{cards}
{cant}
<p class="foot">Prices read from each store's website when you asked. Delivery fees and minimum orders are not included.</p>
</div></body></html>"""
