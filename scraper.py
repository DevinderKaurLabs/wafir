"""Live price scraping with Playwright.

Instead of hard-coded CSS selectors (which break every time a store redesigns), we use one
generic rule that works on any shop: find every product link, climb up to the smallest box
around it that also contains a price, and keep that box's text + link. The LLM then reads
those boxes (see matcher.py). Prices are always taken from the real page text.
"""
import asyncio
import re
import threading
import urllib.parse

import config
import db
from stores import area_ok, ready, saved_urls, scrapable, start_url

PRICE_RE = re.compile(r"\d{1,4}(?:,\d{3})*\.\d{1,2}")
# Text of bot-check pages (Cloudflare, Akamai...). Such a page is a block, never a product.
BLOCK_RE = re.compile(r"cloudflare ray id|attention required|verify you are human|just a moment|"
                      r"checking your browser|access denied|enable javascript and cookies|are you a robot", re.I)


def is_block_text(text):
    return bool(BLOCK_RE.search(text or ""))

EXTRACT_JS = r"""
() => {
  const hasPrice = (t) => /\d+\s*\.\s*\d{2}/.test(t) || /(AED|د\.إ|Dhs?)\s*\d/i.test(t);
  const anchors = Array.from(document.querySelectorAll('a[href]'));
  const out = [];
  const seen = new Set();
  for (const a of anchors) {
    const href = a.href || '';
    if (!href.startsWith('http')) continue;
    let el = a, card = null;
    for (let i = 0; i < 7 && el; i++) {
      // a product box links to one product; if it holds links to several, we climbed too far
      const hrefs = new Set(Array.from(el.querySelectorAll ? el.querySelectorAll('a[href]') : []).map(x => x.href));
      if (hrefs.size > 2) break;
      const t = (el.innerText || '').trim();
      if (t.length > 12 && t.length < 700 && hasPrice(t)) { card = el; break; }
      if (t.length >= 700) break;
      el = el.parentElement;
    }
    if (!card) continue;
    // join every text piece with a space, so "2L" + "AED" + "12.75" doesn't become "2LAED12.75"
    const parts = [];
    const walker = document.createTreeWalker(card, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) { const v = walker.currentNode.nodeValue.trim(); if (v) parts.push(v); }
    const text = parts.join(' ').trim() || card.innerText.trim();
    const key = text.slice(0, 90);
    if (seen.has(key)) continue;
    seen.add(key);
    out.push({ text: text, href: href });
    if (out.length >= 30) break;
  }
  return out;
}
"""

CARDS_JS = r"""
(sel) => Array.from(document.querySelectorAll(sel)).slice(0, 30).map(el => {
  const a = el.querySelector('h2 a[href], a.a-link-normal[href*="/dp/"], a[href]');
  const parts = [];
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
  while (walker.nextNode()) { const v = walker.currentNode.nodeValue.trim(); if (v) parts.push(v); }
  return { text: parts.join(' '), href: a ? a.href : '' };
}).filter(c => c.href)
"""

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


def normalize(text):
    # Carrefour splits prices like "14\n.79\nAED"; join them back to "14.79"
    t = re.sub(r"(\d)\s*\n\s*\.\s*\n?\s*(\d{1,2})", r"\1.\2", text)
    t = re.sub(r"(\d)\s*\.\s*(\d{2})\b", r"\1.\2", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t[:320]


def clean_cards(raw_cards, limit=12):
    out = []
    for c in raw_cards:
        t = normalize(c.get("text", ""))
        if is_block_text(t):
            continue
        if PRICE_RE.search(t) and len(t) > 12:
            out.append({"text": t, "url": c.get("href", "")})
        if len(out) >= limit:
            break
    return out


SEARCH_INPUTS = ['input[type="search"]', '[role="searchbox"]', 'input[placeholder*="earch" i]',
                 'input[placeholder*="بحث"]', 'input[name*="search" i]', 'input[aria-label*="search" i]',
                 'input[id*="search" i]']
SEARCH_TRIGGERS = ['[aria-label*="search" i]', 'button:has-text("Search")', '[data-testid*="search" i]',
                   'text=/search for/i', 'text=/^search$/i', '[class*="search" i]', 'a[href*="search"]']


async def _visible(page, selectors):
    for sel in selectors:
        loc = page.locator(sel)
        try:
            for i in range(min(await loc.count(), 4)):
                el = loc.nth(i)
                if await el.is_visible():
                    return el
        except Exception:
            continue
    return None


async def use_search_box(page, query):
    """Type the query into the site's own search box (for sites without a search address)."""
    box = await _visible(page, SEARCH_INPUTS)
    if not box:
        trig = await _visible(page, SEARCH_TRIGGERS)
        if trig:
            await trig.click()
            await page.wait_for_timeout(900)
            box = await _visible(page, SEARCH_INPUTS)
            if not box:  # the opened box may have no "search" label: use the focused or first text box
                focused = await page.evaluate(
                    "() => { const e = document.activeElement; return !!e && e.tagName === 'INPUT' }")
                box = page.locator(":focus") if focused else await _visible(
                    page, ['input[type="text"]', 'input:not([type])'])
    if not box:
        return False
    try:
        await box.click(timeout=4000)
    except Exception:  # a pop-up is covering it: close pop-ups and focus the box directly
        await page.keyboard.press("Escape")
        try:
            await box.focus(timeout=3000)
        except Exception:
            pass
    try:
        await box.fill(query, timeout=6000)
    except Exception:
        await page.keyboard.type(query, delay=40)
    await page.wait_for_timeout(700)
    try:
        await box.press("Enter", timeout=4000)
    except Exception:
        await page.keyboard.press("Enter")
    return True


async def _try_search_addresses(page, store, query):
    """No search box: try the shop's likely search addresses (e.g. …/grocery/<id>/<area>/search?query=)."""
    import re
    if not (store.shop_base and store.search_suffixes):
        return []
    m = re.search(store.shop_base, page.url)
    if not m:
        return []
    base = m.group(1)
    q = urllib.parse.quote_plus(query)
    for suffix in store.search_suffixes:
        try:
            await page.goto(base + suffix.format(q=q), wait_until="domcontentloaded", timeout=30000)
            await page.wait_for_timeout(2000)
            await _settle(page)
            cards = clean_cards(await page.evaluate(EXTRACT_JS))
            # the page must actually be about the query, not just the shop's front page
            words = [w for w in re.findall(r"[a-z]{3,}", query.lower())][:3]
            if cards and any(w in " ".join(c["text"].lower() for c in cards) for w in words):
                return cards
        except Exception:
            continue
    return []


async def _close_popups(page):
    """Cookie banners and 'choose your location' dialogs often cover the page."""
    await page.keyboard.press("Escape")
    for sel in ['button:has-text("Accept")', 'button:has-text("Accept all")', 'button:has-text("Got it")',
                'button:has-text("OK")', '[aria-label="Close"]', 'button:has-text("Close")']:
        try:
            btn = page.locator(sel).first
            if await btn.count() and await btn.is_visible():
                await btn.click(timeout=2000)
                await page.wait_for_timeout(300)
        except Exception:
            pass


async def _go_to_shop_page(page, store):
    """From an area page (e.g. Talabat groceries in Dubai Marina) follow the link into the shop itself."""
    import re
    if not store.store_pattern or re.search(store.store_pattern, page.url):
        return
    links = page.locator(store.follow_link)
    scored = []
    for i in range(min(await links.count(), 60)):
        href = await links.nth(i).get_attribute("href") or ""
        try:
            text = (await links.nth(i).inner_text(timeout=2000) or "").lower()
        except Exception:
            text = ""
        blob = href.lower() + " " + text
        score = 3 if any(w in blob for w in store.prefer_link_words) else 0
        if "mini" in blob:
            score -= 1
        scored.append((score, -i, href))
    if scored:
        best = max(scored)[2]
        await page.goto(urllib.parse.urljoin(page.url, best), wait_until="domcontentloaded")
        await page.wait_for_timeout(2000)


async def _settle(page):
    try:
        await page.wait_for_load_state("networkidle", timeout=8000)
    except Exception:
        pass
    for _ in range(3):
        await page.mouse.wheel(0, 1400)
        await page.wait_for_timeout(500)


CATEGORY_SYSTEM = """You pick grocery shop categories. Given ONE product and a numbered list of category
pages of an online shop, return JSON {"pick": [<up to 2 numbers>]} with the categories most likely to
list that product (most specific first, e.g. "Milk" before "Dairy & Eggs"). Return {"pick": []} if none fit."""

_category_cache = {}


async def _category_links(page, store):
    import re
    base = re.search(store.shop_base, page.url)
    key = base.group(1) if base else page.url
    if key in _category_cache:
        return _category_cache[key]
    raw = await page.evaluate("""() => Array.from(document.querySelectorAll('a[href]'))
        .map(a => [a.href, (a.innerText || a.getAttribute('aria-label') || '').trim().replace(/\\s+/g, ' ')])""")
    seen, out = set(), []
    for href, text in raw:
        path = href.split("?")[0].rstrip("/")
        if not re.search(store.category_regex, path) or path in seen or "/p/" in path:
            continue
        seen.add(path)
        label = text or path.rsplit("/", 1)[-1].replace("-", " ")
        out.append((label[:60], href))
    _category_cache[key] = out[:150]
    return _category_cache[key]


GENERIC_WORDS = {"fresh", "full", "fat", "low", "litre", "liter", "litres", "liters", "pack", "pcs", "pieces",
                 "large", "small", "medium", "big", "kg", "gram", "grams", "ml", "the", "and", "with", "of"}


def _key_words(query):
    import re
    words = re.findall(r"[a-z]{3,}", query.lower())
    key = [w for w in words if w not in GENERIC_WORDS]
    return key or words


def _relevance(text, key):
    t = text.lower()
    return sum(1 for w in key if w in t)


async def _pick_categories(store, query, cats, limit=2):
    import llm
    listing = "\n".join(f"[{i}] {label} ({href.split('?')[0].split('/grocery/')[-1]})"
                         for i, (label, href) in enumerate(cats))
    try:
        pick = await asyncio.to_thread(llm.chat_json, CATEGORY_SYSTEM,
                                       f"PRODUCT: {query}\n\nCATEGORIES:\n{listing}", 200)
        idxs = [int(i) for i in (pick.get("pick") or [])] if isinstance(pick, dict) else []
    except Exception:
        idxs = []
    return [cats[i] for i in idxs if 0 <= i < len(cats)][:limit]


async def _read_category(page, url):
    await page.goto(url, wait_until="domcontentloaded", timeout=30000)
    await page.wait_for_timeout(1500)
    await _settle(page)
    return clean_cards(await page.evaluate(EXTRACT_JS), limit=40)


async def _browse_categories(page, store, query):
    """No search on the website: let the AI pick the right category pages and read prices there.
    If a category page mostly shows other products (e.g. eggs on 'Dairy & Eggs'), go one level
    deeper into its sub-categories (e.g. 'Milk')."""
    import re
    if not store.category_regex:
        return []
    cats = await _category_links(page, store)
    if not cats:
        return []
    key = _key_words(query)
    cards = []
    for label, href in await _pick_categories(store, query, cats):
        try:
            found = await _read_category(page, href)
        except Exception:
            continue
        if sum(_relevance(c["text"], key) > 0 for c in found) < 2:
            # look for sub-categories on this page that weren't in the shop's main list
            known = {h.split("?")[0].rstrip("/") for _, h in cats}
            raw = await page.evaluate("""() => Array.from(document.querySelectorAll('a[href]'))
                .map(a => [a.href, (a.innerText || '').trim().replace(/\\s+/g, ' ')])""")
            subs, seen = [], set()
            for h, t in raw:
                path = h.split("?")[0].rstrip("/")
                if (re.search(store.category_regex, path) and path not in known and path not in seen
                        and "/p/" not in path):
                    seen.add(path)
                    subs.append(((t or path.rsplit("/", 1)[-1].replace("-", " "))[:60], h))
            for _, sub_href in await _pick_categories(store, query, subs[:80], limit=1):
                try:
                    found += await _read_category(page, sub_href)
                except Exception:
                    pass
        cards += found
    seen_txt, unique = set(), []
    for c in cards:
        if c["text"] not in seen_txt:
            seen_txt.add(c["text"])
            unique.append(c)
    unique.sort(key=lambda c: -_relevance(c["text"], key))
    return unique[:15]


# Last live check per store (for the status pages): {store: {"ok", "detail", "at"}}
HEALTH = {}


async def _search_one(context, store, query, sem, fresh=False):
    import time as _t
    import agent_trace as trace
    clock = trace.Timer()
    cache_key = f"{store.key}|{query.lower()}"
    cached = None if fresh else db.cache_get(cache_key, config.CACHE_HOURS)
    if cached is not None:
        trace.step("search", f"{store.key} · {query} → {len(cached.get('candidates') or [])} products "
                             f"from memory (found in the last {config.CACHE_HOURS:g} h)")
        return {**cached, "store": store.key, "query": query}  # saved under another spelling, e.g. "Milk"
    h = HEALTH.get(store.key)
    if (h and not h["ok"] and "refused" in h["detail"] and not fresh
            and _t.time() - h["at"] < config.REFUSED_RETRY_MINUTES * 60):
        saved = saved_fallback(store, query)  # it refused us minutes ago: don't wait for it again
        if saved:
            return saved
    result = await _search_live(context, store, query, sem, cache_key)
    n = len(result.get("candidates") or [])
    trace.step("search", f"{store.key} · {query} → " + (f"{n} products live in {clock.s()} s" if n
                         else f"nothing ({result.get('error')}) after {clock.s()} s"))
    HEALTH[store.key] = {"ok": bool(n), "at": _t.time(),
                         "detail": f"{n} products for '{query}' in {clock.s()} s" if n else str(result.get("error"))}
    if not n:
        saved = saved_fallback(store, query)
        if saved:
            return saved
    return result


def saved_fallback(store, query):
    """The store's website couldn't be read right now (e.g. it blocks cloud servers). Use the
    closest search any Wafir server saved for this store in the last SAVED_FALLBACK_DAYS days,
    and say how old it is. The matcher still picks the right product and size from it."""
    import time as _t
    import agent_trace as trace
    hit = db.cache_near(store.key, _key_words(query), config.SAVED_FALLBACK_DAYS * 24)
    if not hit:
        return None
    data, ts, saved_query = hit
    hours = max(0.0, (_t.time() - ts) / 3600)
    trace.step("search", f"{store.key} · {query} → {len(data.get('candidates') or [])} products from "
                         f"saved prices for '{saved_query}' ({hours:.0f} h old)")
    return {**data, "store": store.key, "query": query, "error": None,
            "saved_hours": round(hours, 1), "saved_query": saved_query}


async def _search_live(context, store, query, sem, cache_key):
    last_err = "no products found"
    if store.mode == "searchbox":
        attempts = [("box", start_url(store))]
        if store.needs_location and not area_ok(store, saved_urls().get(store.key, "")):
            return {"store": store.key, "query": query, "url": None, "candidates": [],
                    "error": "delivery area not set: run  python cli.py setup-browser"}
    else:
        attempts = [("url", t.format(q=urllib.parse.quote_plus(query))) for t in store.search_urls]
        if store.home_url:  # if the search address changed, use the site's own search box
            attempts.append(("box", store.home_url))
    async with sem:
        for how, url in attempts:
            page = await context.new_page()
            page.set_default_timeout(15000)
            try:
                await page.goto(url, wait_until="domcontentloaded", timeout=25000 if config.IN_CLOUD else 40000)
                if how == "box":
                    await page.wait_for_timeout(2500)
                    await _close_popups(page)
                    await _go_to_shop_page(page, store)
                    if not await use_search_box(page, query):
                        last_err = "couldn't find the search box on the page"
                        shop_url = page.url
                        found = await _try_search_addresses(page, store, query)
                        if not found and store.category_regex:
                            if page.url != shop_url:
                                await page.goto(shop_url, wait_until="domcontentloaded", timeout=30000)
                                await page.wait_for_timeout(1500)
                            found = await _browse_categories(page, store, query)
                        if found:
                            result = {"store": store.key, "query": query, "url": page.url,
                                      "candidates": found, "error": None}
                            db.cache_set(cache_key, result)
                            return result
                        continue
                    await page.wait_for_timeout(2500)
                await _settle(page)
                title = (await page.title()) or ""
                head = (await page.inner_text("body"))[:1500]
                if is_block_text(title + " " + head):
                    last_err = "the store's bot protection refused this server (bot check page)"
                    break  # every address on this site will show the same check
                raw = await page.evaluate(CARDS_JS, store.card_selector) if store.card_selector else []
                raw = raw or await page.evaluate(EXTRACT_JS)
                cards = clean_cards(raw)
                if cards:
                    result = {"store": store.key, "query": query, "url": page.url,
                              "candidates": cards, "error": None}
                    db.cache_set(cache_key, result)
                    return result
                title = (await page.title()) or ""
                body = (await page.inner_text("body"))[:400].lower() if title else ""
                if "access denied" in (title.lower() + body) or "forbidden" in title.lower():
                    last_err = "blocked by the store's bot protection (Access Denied)"
                    break  # every address on this site will be blocked too
                last_err = f"no products on page ({title[:60]})"
            except Exception as e:  # timeouts, blocks, network
                last_err = f"{type(e).__name__}: {str(e)[:120]}"
                if "ERR_HTTP2_PROTOCOL_ERROR" in str(e) or "ERR_CONNECTION_RESET" in str(e):
                    last_err = "the store's bot protection refused this server (connection reset)"
                    break  # every address on this site is refused the same way
            finally:
                await page.close()
    return {"store": store.key, "query": query, "url": None, "candidates": [], "error": last_err}


PROFILE_DIR = config.DATA_DIR / "browser_profile"
_browser_lock = threading.Lock()  # one saved browser profile can only be open once at a time


async def open_context(p, headless=None, http1=False):
    """Chrome with a saved profile, so delivery areas, cookies and logins are remembered.
    http1=True: talk HTTP/1.1 (some stores' bot protection resets cloud HTTP/2 connections)."""
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    show = not (config.HEADLESS if headless is None else headless)
    args = ["--disable-blink-features=AutomationControlled"] + (["--start-maximized"] if show else [])
    if http1:
        args.append("--disable-http2")
    if config.IN_CLOUD:
        # keep Chromium small on a 512 MB server
        args += ["--disable-dev-shm-usage", "--disable-gpu", "--no-zygote", "--renderer-process-limit=1",
                 "--disable-extensions", "--disable-background-networking", "--mute-audio",
                 "--js-flags=--max-old-space-size=192"]
    opts = {"headless": not show,
            "args": args,
            "locale": "en-AE", "timezone_id": "Asia/Dubai"}
    if show:
        opts["no_viewport"] = True  # page fits the real window, so pop-up buttons are never cut off
    else:
        opts["viewport"] = {"width": 1366, "height": 900}
    if config.BROWSER_CHANNEL:
        opts["channel"] = config.BROWSER_CHANNEL
    else:
        opts["user_agent"] = UA
    if config.DELIVERY_LAT and config.DELIVERY_LNG:
        opts["geolocation"] = {"latitude": config.DELIVERY_LAT, "longitude": config.DELIVERY_LNG}
        opts["permissions"] = ["geolocation"]
    return await p.chromium.launch_persistent_context(str(PROFILE_DIR), **opts)


async def _search_all(queries, store_keys, fresh=False):
    from playwright.async_api import async_playwright

    stores = ready(store_keys)
    sem = asyncio.Semaphore(max(1, config.SCRAPE_CONCURRENCY))
    async with async_playwright() as p:
        context = await open_context(p)

        heavy = ("image", "media", "font") + (("stylesheet",) if config.IN_CLOUD else ())
        trackers = ("google-analytics", "googletagmanager", "doubleclick", "facebook.net", "hotjar",
                    "clarity.ms", "segment.io", "tiktok", "snapchat", "criteo", "branch.io")

        async def block_heavy(route):
            req = route.request
            if req.resource_type in heavy or any(t in req.url for t in trackers):
                await route.abort()
            else:
                await route.continue_()

        await context.route("**/*", block_heavy)
        jobs = [(s, q) for q in queries for s in stores]
        if config.IN_CLOUD:
            # small cloud server: one store at a time, with a fresh browser for each store so
            # memory is handed back between stores
            try:  # the first browser is opened per store below, with that store's settings
                await asyncio.wait_for(context.close(), timeout=20)
            except Exception:
                pass
            context = None

            async def store_run(store, qs):
                nonlocal context
                out = got.setdefault(store.key, {})
                context = await open_context(p, http1=store.key in config.HTTP1_STORES)
                await context.route("**/*", block_heavy)
                try:
                    for q in qs:
                        out[q] = await _search_one(context, store, q, sem, fresh)
                finally:
                    try:
                        await asyncio.wait_for(context.close(), timeout=20)
                    except Exception:
                        pass
                    context = None
                return out

            got = {}  # filled as each store finishes, so a deadline keeps what is already done

            async def all_stores():
                for st in stores:
                    got[st.key] = await store_run(st, queries)
            whole = asyncio.ensure_future(all_stores())
            await asyncio.wait([whole], timeout=config.SEARCH_DEADLINE)
            if not whole.done():
                whole.cancel()
                try:
                    await asyncio.wait_for(whole, timeout=15)
                except BaseException:
                    pass
            results = [got.get(s.key, {}).get(q) or saved_fallback(s, q) or {"store": s.key, "query": q,
                       "url": None, "candidates": [], "error": "too slow to answer in time"} for s, q in jobs]
            if context is not None:
                try:
                    await asyncio.wait_for(context.close(), timeout=20)
                except Exception:
                    pass
            by_query = {q: {} for q in queries}
            for (s_, q), r in zip(jobs, results):
                by_query[q][s_.key] = {**r, "store": s_.key, "query": q}
            return by_query
        tasks = [asyncio.ensure_future(_search_one(context, s, q, sem, fresh)) for s, q in jobs]
        try:
            # always answer: whatever isn't done by the deadline is reported as "too slow"
            done, pending = await asyncio.wait(tasks, timeout=config.SEARCH_DEADLINE)
            for t in pending:
                t.cancel()
            results = []
            for (s, q), t in zip(jobs, tasks):
                if t in done and not t.cancelled() and t.exception() is None:
                    results.append(t.result())
                else:
                    results.append({"store": s.key, "query": q, "url": None, "candidates": [],
                                    "error": "too slow to answer in time"})
        finally:
            try:
                await asyncio.wait_for(context.close(), timeout=30)
            except Exception:
                pass

    by_query = {q: {} for q in queries}
    for (s, q), r in zip(jobs, results):
        by_query[q][s.key] = {**r, "store": s.key, "query": q}
    return by_query


def _cached_only(queries, store_keys):
    out = {}
    for q in queries:
        out[q] = {}
        for s in scrapable(store_keys):
            hit = db.cache_get(f"{s.key}|{q.lower()}", None)
            out[q][s.key] = hit or {"store": s.key, "query": q, "url": None, "candidates": [],
                                    "error": "no saved prices (COLLECT_LIVE=0)"}
    return out


def search_all(queries, store_keys=None, fresh=False):
    """Return {query: {store_key: {"candidates": [...], "error": ..., "url": ...}}}.
    fresh=True: always read the websites (used to refresh saved prices)."""
    store_keys = store_keys or config.STORES
    queries = list(dict.fromkeys(queries))
    if not config.COLLECT_LIVE:
        return _cached_only(queries, store_keys)
    if config.IN_CLOUD and not fresh:
        import home_browser
        home = home_browser.home_stores(store_keys)
        if home:
            return _search_with_home(queries, store_keys, home)
    with _browser_lock:
        return asyncio.run(_search_all(queries, store_keys, fresh))


def check_stores(store_keys=None):
    """The stores a price check covers right now (the home browser adds the ones the cloud can't open)."""
    from stores import ALL_STORES
    store_keys = store_keys or config.STORES
    out = ready(store_keys)
    if config.IN_CLOUD:
        import home_browser
        extra = [ALL_STORES[k] for k in home_browser.home_stores(store_keys) if k in ALL_STORES]
        out = [s for s in scrapable(store_keys) if s in out or s in extra]
    return out


def _search_with_home(queries, store_keys, home):
    """Cloud + home browser: the cloud reads the stores that open for it, the laptop the rest."""
    import time as _t
    import agent_trace as trace
    import home_browser
    from stores import ALL_STORES, store_name
    t0 = _t.time()
    need = [q for q in queries if any(db.cache_get(f"{s}|{q.lower()}", 24) is None for s in home)]
    job = home_browser.request(home, need) if need else None
    if job:
        trace.step("home", f"asked Wafir's home browser to read {', '.join(store_name(s) for s in home)} "
                           f"for {len(need)} item(s)")
    res = {q: {} for q in queries}
    own = [k for k in store_keys if k not in home]
    if ready(own):
        with _browser_lock:
            part = asyncio.run(_search_all(queries, own, False))
        for q in queries:
            res[q].update(part.get(q, {}))
    row = home_browser.wait(job, t0 + config.SEARCH_DEADLINE) if job else None
    late = bool(job) and not (row and row["status"] == "done")
    for s in home:
        st = ALL_STORES.get(s)
        if not st:
            continue
        for q in queries:
            hit = db.cache_get(f"{s}|{q.lower()}", 24, with_ts=True)
            if hit:
                data, ts = hit
                n = len(data.get("candidates") or [])
                live = ts >= t0 - 1
                trace.step("search", f"{s} · {q} → {n} products " + ("read live by the home browser" if live
                                     else f"from memory ({(_t.time() - ts) / 3600:.0f} h old)"))
                res[q][s] = {**data, "store": s, "query": q, "error": None, "home_live": live}
            else:
                res[q][s] = saved_fallback(st, q) or {
                    "store": s, "query": q, "url": None, "candidates": [],
                    "error": "the home browser didn't answer in time" if late else "no products found"}
    return res


def busy():
    """True while a price check holds the browser (the next one waits for it)."""
    return _browser_lock.locked()


async def _setup_browser(store_keys):
    """Open the saved browser so the user can set their delivery area once."""
    from playwright.async_api import async_playwright
    import stores as st
    targets = [s for s in st.enabled_stores(store_keys) if s.mode != "muse"]
    async with async_playwright() as p:
        context = await open_context(p, headless=False)
        for s in targets:
            page = await context.new_page()
            try:
                await page.goto(st.start_url(s) if s.mode == "searchbox" else (s.home_url or s.search_urls[0]),
                                timeout=45000)
            except Exception:
                pass
        print("\nA Chrome window opened with one tab per store.")
        print("In EACH tab: accept cookies and set your DELIVERY AREA (e.g. Dubai Marina).")
        keys = {s.key for s in targets}
        if "talabat" in keys:
            print("  • Talabat: choose your area, then open *talabat mart* (tmart → Shop now).")
        if "instashop" in keys:
            print("  • InstaShop: choose your area, then open the supermarket you want compared.")
        print("  • If a pop-up's buttons are cut off, press Ctrl and - to zoom out.")
        print("  • Carrefour / LuLu: set the area too. If you see 'Access Denied', just leave that tab.")
        print("Logging in is optional (only if you want member prices). Keep the tabs open.")
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, input, "\nPress Enter here when done… ")
        saved = []
        pending = [s for s in targets if s.mode == "searchbox"]
        for attempt in range(4):
            still = []
            for s in pending:
                urls = [pg.url for pg in context.pages if s.domain and s.domain in pg.url]
                good = [u for u in urls if st.area_ok(s, u)]
                if good:
                    st.save_url(s.key, good[-1])
                    saved.append(f"{s.name}: {good[-1]}")
                else:
                    still.append(s)
            if not still:
                break
            for s in still:
                print(f"  ! {s.name}: no area page yet (tab shows {([pg.url for pg in context.pages if s.domain in pg.url] or ['no tab'])[-1]}).")
                if s.key == "talabat":
                    print("    In the Talabat tab pick your area (the address should change to …/groceries/<number>/<area>),")
                    print("    then click tmart / talabat mart 'Shop now'.")
            ans = await loop.run_in_executor(None, input, "  Press Enter to check again, or type skip: ")
            if ans.strip().lower() == "skip":
                break
            pending = still
        await context.close()
    return saved


def setup_browser(store_keys=None):
    with _browser_lock:
        return asyncio.run(_setup_browser(store_keys or config.STORES))


async def _inspect(store_key):
    """Print what a store page contains (inputs, search links), to adapt Wafir to it."""
    from playwright.async_api import async_playwright
    import stores as st
    s = st.ALL_STORES[store_key]
    async with async_playwright() as p:
        context = await open_context(p)
        page = await context.new_page()
        page.set_default_timeout(15000)
        await page.goto(st.start_url(s) if s.mode == "searchbox" else (s.home_url or s.search_urls[0]),
                        wait_until="domcontentloaded", timeout=45000)
        await page.wait_for_timeout(3000)
        await _close_popups(page)
        await _go_to_shop_page(page, s)
        await page.wait_for_timeout(2000)
        cats = await _category_links(page, s) if s.category_regex else []
        info = await page.evaluate("""() => ({
          url: location.href, title: document.title,
          inputs: Array.from(document.querySelectorAll('input, [role=searchbox], [contenteditable=true]')).slice(0, 15)
            .map(e => [e.tagName, e.type || '', e.name || '', e.id || '', e.placeholder || '',
                       e.getAttribute('aria-label') || '', (e.className || '').toString().slice(0, 40),
                       e.offsetParent !== null ? 'visible' : 'hidden'].join(' | ')),
          search_bits: Array.from(document.querySelectorAll('a[href*=search], button, [class*=search i], [data-testid*=search i]'))
            .map(e => (e.tagName + ' ' + (e.getAttribute('href') || '') + ' ' + (e.getAttribute('aria-label') || '') + ' '
                       + (e.innerText || '').trim().slice(0, 40) + ' ' + (e.className || '').toString().slice(0, 40)).trim())
            .filter(t => /search|بحث/i.test(t)).slice(0, 15),
          products_on_page: document.querySelectorAll('a[href]').length
        })""")
        info["category_pages"] = [f"{label} -> {href}" for label, href in cats[:12]]
        info["category_count"] = len(cats)
        await context.close()
    return info


def inspect(store_key):
    with _browser_lock:
        return asyncio.run(_inspect(store_key))
