"""Test Wafir without WhatsApp.

  python cli.py setup-browser                # ONCE: set your delivery area for Talabat Mart / InstaShop
  python cli.py set-area talabat "https://www.talabat.com/uae/groceries/1272/dubai-marina"
                                             # set an area by pasting its address (no clicking needed)
  python cli.py doctor                       # which stores return live prices on your network
  python cli.py compare "milk 2L, 30 eggs, basmati rice 5kg"
  python cli.py chat                          # talk to Wafir in the terminal like WhatsApp
  python cli.py fuel                          # prices + forecast
  python cli.py fuel --backfill               # fill missing past months from official announcements
  python cli.py fuel --run-alerts             # run the daily alert job now (prints instead of sending)
  python cli.py fuel --news                   # what Khaleej Times / Gulf News / government sources say
  python cli.py card --store lulu --amount 200 --cards "FAB cashback, lulu 247"
"""
import argparse
import json
import sys

import cards as cardmod
import config
import db
import fuel
import messages
import scraper
from agent import Agent
from stores import ALL_STORES, store_name

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")  # emojis/Arabic on Windows terminals


def printer(phone, text):
    print(f"\n────── WhatsApp to {phone} ──────\n{text}\n")


def cmd_setup_browser(args):
    saved = scraper.setup_browser()
    print("\nSaved delivery-area pages:" if saved else "\nNo delivery-area page saved (still on the start page?).")
    for line in saved:
        print("  " + line)
    print("Now run:  python cli.py doctor")


def cmd_set_area(args):
    from stores import ALL_STORES, area_ok, save_url
    st = ALL_STORES.get(args.store)
    if not st:
        print(f"Unknown store '{args.store}'. Use one of: {', '.join(ALL_STORES)}")
        return
    if not area_ok(st, args.url):
        print(f"That doesn't look like an area page for {st.name}. "
              "For Talabat it should look like https://www.talabat.com/uae/groceries/1272/dubai-marina")
        return
    save_url(st.key, args.url)
    print(f"Saved {st.name}: {args.url}\nNow run:  python cli.py doctor")


def cmd_inspect(args):
    info = scraper.inspect(args.store)
    print(f"Page: {info['url']}\nTitle: {info['title']}\nLinks on page: {info['products_on_page']}")
    print("\nInput boxes:")
    for line in info["inputs"] or ["(none)"]:
        print("  " + line)
    print("\nSearch-related elements:")
    for line in info["search_bits"] or ["(none)"]:
        print("  " + line)
    if "category_count" in info:
        print(f"\nCategory pages found: {info['category_count']}")
        for line in info["category_pages"]:
            print("  " + line)
    print("\nPaste this whole output to Claude to adapt Wafir to this store.")


def cmd_doctor(args):
    from stores import ALL_STORES, area_ok, saved_urls
    print(f"Testing {len(config.STORES)} stores with '{args.query}' (headless={config.HEADLESS})…\n")
    config.CACHE_HOURS = 0
    config.COLLECT_LIVE = True  # doctor always checks the live websites
    res = scraper.search_all([args.query])[args.query]
    for key in config.STORES:
        st = ALL_STORES.get(key)
        if st and st.mode == "muse":
            print(f"[MUSE] {st.name:<12} app-only: Muse looks these prices up and sends them to Wafir")
            continue
        if st and st.needs_location and not area_ok(st, saved_urls().get(key, "")):
            print(f"[SET ] {st.name:<12} delivery area not set: run  python cli.py setup-browser")
            continue
        r = res.get(key, {})
        n = len(r.get("candidates") or [])
        status = "OK " if n else "FAIL"
        print(f"[{status}] {store_name(key):<12} {n:>2} products  {r.get('error') or ''}")
        for c in (r.get("candidates") or [])[:2]:
            print(f"        · {c['text'][:110]}")
    print("\nTip: if a store FAILs, try HEADLESS=false and/or BROWSER_CHANNEL=chrome in .env, "
          "or remove it from STORES.")


def cmd_compare(args):
    import llm
    agent = Agent(send=printer)
    user = db.get_user(args.phone)
    parsed = llm.parse_list(args.text)
    print("Parsed list:", json.dumps(parsed["items"], ensure_ascii=False, indent=1))
    plan = agent.compare_items(user, parsed["items"])
    print("\n" + messages.summary(plan))
    print("\n" + messages.details(plan))
    if plan.get("scrape_errors"):
        print("\nStores with problems:", plan["scrape_errors"])
    print("\nTotals per store:")
    for s, v in sorted(plan["per_store"].items(), key=lambda x: x[1]["total"]):
        print(f"  {store_name(s):<11} AED {v['total']:>8.2f}  ({len(v['found'])}/{len(plan['items'])} items)")


def cmd_chat(args):
    agent = Agent(send=printer)
    print(f"Chatting as {args.phone}. Type 'quit' to exit. Prefix with '@+9715xxxxxxx ' to speak as another number.")
    while True:
        try:
            line = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if line.lower() in ("quit", "exit"):
            break
        phone = args.phone
        if line.startswith("@"):
            phone, _, line = line[1:].partition(" ")
        agent.handle(phone, line)


def cmd_fuel(args):
    fuel.seed_history()
    if args.backfill:
        print("Filled months:", fuel.backfill() or "none (nothing new found)")
    if args.run_alerts:
        db.update_user(args.phone)  # make sure test user exists with alerts on
        print("Actions:", fuel.run_daily(printer))
        return
    if args.news:
        import fuel_news
        m, _ = fuel.current_prices(fuel.today_dubai())
        nxt = fuel.add_months(m, 1)
        label = fuel_news.MONTHS[int(nxt[5:]) - 1] + " " + nxt[:4]
        print(f"Searching Khaleej Times, Gulf News and government sources for {label} …")
        found = fuel_news.trusted_results(f"UAE petrol fuel prices {label}")
        print(f"  {len(found)} articles from trusted sources")
        for r in found[:8]:
            print(f"     - {r['source']}: {r['title'][:90]}")
        out = fuel_news.media_outlook(nxt, use_cache=False)
        print("\nUsed:", out["summary"])
        for a in out["articles"]:
            print(f"  {a['source']}: {a['direction']} {a['fils_range'] or ''} {a['url']}")
        return
    oil = fuel.forecast()
    if oil:
        print("Oil-price model:", {g: v["predicted"] for g, v in oil["grades"].items()},
              "Brent this month", oil["brent_mtd"], "last month", oil.get("brent_last_month"))
    fc = fuel.forecast_or_fallback()
    print("Final forecast method:", (fc or {}).get("method"))
    print("\n" + fuel.fuel_message(db.get_user(args.phone), fc=fc))


def cmd_card(args):
    ids = cardmod.find_cards(args.cards)
    category = ALL_STORES[args.store].card_category if args.store in ALL_STORES else args.category
    print("Your cards:", cardmod.card_names(ids))
    for cid in ids:
        c = cardmod.catalog()[cid]
        rate, val, capped = cardmod.cashback(c, args.store, category, args.amount)
        print(f"  {c['name']:<45} {rate * 100:4.1f}%  AED {val:.2f}{'  (capped)' if capped else ''}")
    best = cardmod.best_card(ids, args.store, category, args.amount)
    print("Best:", best)


def cmd_refresh(args):
    import price_refresh
    import scraper
    # own browser profile, so this also works while server.py is running on the same laptop
    scraper.PROFILE_DIR = config.DATA_DIR / "browser_profile_refresh"
    items = [x.strip() for x in args.items.split(",")] if args.items else None
    stores_ = [x.strip() for x in args.stores.split(",")] if args.stores else None
    price_refresh.refresh(items, stores_)


def main():
    p = argparse.ArgumentParser(description="Wafir test tools")
    p.add_argument("--phone", default="+971500000001")
    sub = p.add_subparsers(dest="cmd", required=True)
    sb = sub.add_parser("setup-browser"); sb.set_defaults(fn=cmd_setup_browser)
    ins = sub.add_parser("inspect"); ins.add_argument("store"); ins.set_defaults(fn=cmd_inspect)
    sa = sub.add_parser("set-area"); sa.add_argument("store"); sa.add_argument("url"); sa.set_defaults(fn=cmd_set_area)
    d = sub.add_parser("doctor"); d.add_argument("--query", default="fresh milk 1 litre"); d.set_defaults(fn=cmd_doctor)
    c = sub.add_parser("compare"); c.add_argument("text"); c.set_defaults(fn=cmd_compare)
    ch = sub.add_parser("chat"); ch.set_defaults(fn=cmd_chat)
    f = sub.add_parser("fuel"); f.add_argument("--backfill", action="store_true")
    f.add_argument("--run-alerts", action="store_true")
    f.add_argument("--news", action="store_true", help="show what Khaleej Times / Gulf News / government searches find")
    f.set_defaults(fn=cmd_fuel)
    k = sub.add_parser("card"); k.add_argument("--store", default="lulu"); k.add_argument("--amount", type=float, default=200)
    k.add_argument("--cards", default="FAB cashback, ADCB 365, lulu 247"); k.add_argument("--category", default="grocery")
    k.set_defaults(fn=cmd_card)
    r = sub.add_parser("refresh-prices", help="read everyday groceries at every store now and save the prices "
                                              "(run daily on the laptop so the cloud has Carrefour and noon)")
    r.add_argument("--items", default="", help="comma-separated, default: the everyday list")
    r.add_argument("--stores", default="", help="comma-separated store keys, default: STORES")
    r.set_defaults(fn=cmd_refresh)
    args = p.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
