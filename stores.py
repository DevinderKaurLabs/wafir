"""UAE stores Wafir compares.

How each store is read
- mode "url":       open a search address directly (Carrefour, LuLu, noon, Amazon.ae...)
- mode "searchbox": open the store page for YOUR delivery area, type into its search box
                    (Talabat Mart, InstaShop: their prices and stock depend on the area).
                    Set the area once with:  python cli.py setup-browser
- mode "muse":      app-only stores with no website to read (Careem Quik). Meta Muse, which has
                    Careem as a partner, looks up those prices and sends them back to Wafir
                    (tool add_store_prices), so the comparison still includes them.

card_category decides which credit-card cashback rate applies. Supermarkets usually code as
'grocery'; marketplaces and delivery apps usually code as 'online' (check your card's terms).
muse_partner = Muse can place the order there itself (UAE launch partners).
"""
import json
import os
from dataclasses import dataclass, field

import config


@dataclass
class Store:
    key: str
    name: str
    card_category: str
    search_urls: list = field(default_factory=list)
    mode: str = "url"
    start_url: str = ""
    needs_location: bool = False
    muse_partner: bool = False
    kind: str = "supermarket"  # supermarket | quick-commerce | marketplace
    home_url: str = ""  # if search addresses fail, Wafir types into the search box here
    domain: str = ""    # used by setup-browser to recognise the store's tabs
    area_pattern: str = ""   # a saved page must match this to count as "area set"
    store_pattern: str = ""  # the actual shop page; if we land elsewhere, follow a link to it
    follow_link: str = ""    # link to follow from the area page to the shop page
    shop_base: str = ""      # regex picking the shop's base address out of the current page address
    search_suffixes: list = field(default_factory=list)  # tried after base if there is no search box
    category_regex: str = ""  # shop has no search: browse its category pages instead
    prefer_link_words: list = field(default_factory=list)  # which shop to open from the area page
    card_selector: str = ""  # CSS selector of one product card, where the generic reader misses names


ALL_STORES = {
    "carrefour": Store("carrefour", "Carrefour", "grocery", [
        "https://www.carrefouruae.com/mafuae/en/search?keyword={q}",
        "https://www.carrefouruae.com/mafuae/en/v4/search?keyword={q}",
    ], muse_partner=True, home_url="https://www.carrefouruae.com/mafuae/en/", domain="carrefouruae.com"),
    "lulu": Store("lulu", "LuLu", "grocery", [
        "https://gcc.luluhypermarket.com/en-ae/search?q={q}",
        "https://gcc.luluhypermarket.com/en-ae/search/?text={q}",
    ], muse_partner=True, home_url="https://gcc.luluhypermarket.com/en-ae/", domain="luluhypermarket.com"),
    "noon": Store("noon", "noon", "online", [
        "https://www.noon.com/uae-en/search/?q={q}",
    ], muse_partner=True, kind="marketplace", home_url="https://www.noon.com/uae-en/", domain="noon.com"),
    "amazon": Store("amazon", "Amazon.ae", "online", [
        "https://www.amazon.ae/s?k={q}&i=grocery",
        "https://www.amazon.ae/s?k={q}",
    ], kind="marketplace", home_url="https://www.amazon.ae/", domain="amazon.ae",
        card_selector='div[data-component-type="s-search-result"]'),
    "talabat": Store("talabat", "Talabat Mart", "online", mode="searchbox",
                     start_url="https://www.talabat.com/uae/groceries", needs_location=True,
                     kind="quick-commerce", domain="talabat.com",
                     area_pattern=r"/groceries/\d+|/grocery/\d+", store_pattern=r"/grocery/\d+",
                     follow_link='a[href*="/grocery/"]',
                     shop_base=r"^(https?://[^?#]*?/grocery/\d+/[^/?#]+)",
                     search_suffixes=["/search?query={q}", "/search?q={q}"],
                     category_regex=r"/grocery/\d+/[^/?#]+/[^/?#]+/[^/?#]+",
                     prefer_link_words=["talabat-mart", "talabat mart", "tmart"]),
    # InstaShop is app-first: its website is a download page. Kept for anyone who finds a web shop page
    # (then add instashop to STORES and run setup-browser).
    "instashop": Store("instashop", "InstaShop", "online", mode="searchbox",
                       start_url="https://instashop.com/en-ae", needs_location=True,
                       kind="quick-commerce", domain="instashop", area_pattern=r"instashop\.[a-z.]+/.+/.+"),
    "careem": Store("careem", "Careem Quik", "online", mode="muse", muse_partner=True,
                    kind="quick-commerce"),
    # optional extras (add to STORES in .env)
    "spinneys": Store("spinneys", "Spinneys", "grocery", [
        "https://www.spinneys.com/en-ae/search/?q={q}",
        "https://www.spinneys.com/en-ae/catalogsearch/result/?q={q}",
    ]),
    "unioncoop": Store("unioncoop", "Union Coop", "grocery", [
        "https://www.unioncoop.ae/catalogsearch/result/?q={q}",
        "https://www.unioncoop.ae/en/search?q={q}",
    ]),
}


def enabled_stores(keys):
    return [ALL_STORES[k] for k in keys if k in ALL_STORES]


def scrapable(keys):
    return [s for s in enabled_stores(keys) if s.mode != "muse"]


def ready(keys):
    """Stores that can answer now. In the cloud, area-based shops (Talabat Mart) need the delivery
    area saved first (STORE_URLS_JSON); without it they are left out instead of failing."""
    out = scrapable(keys)
    if config.IN_CLOUD:
        out = [s for s in out if not (s.needs_location and not area_ok(s, saved_urls().get(s.key, "")))]
    return out


def muse_only(keys):
    return [s for s in enabled_stores(keys) if s.mode == "muse"]


def store_name(key):
    s = ALL_STORES.get(key)
    return s.name if s else key


def find_store_key(text):
    t = (text or "").strip().lower()
    for k, s in ALL_STORES.items():
        if t in (k, s.name.lower()) or (len(t) > 3 and (t in s.name.lower() or s.name.lower() in t)):
            return k
    return None


# ---- delivery-area pages saved by `python cli.py setup-browser` ----
def _urls_file():
    return config.DATA_DIR / "store_urls.json"


def saved_urls():
    """Store start pages saved with set-area / setup-browser. In the cloud, the same JSON can be
    given as the STORE_URLS_JSON setting (copy data/store_urls.json from the laptop)."""
    out = {}
    env = os.getenv("STORE_URLS_JSON", "").strip()
    if env:
        try:
            out.update(json.loads(env))
        except ValueError:
            pass
    try:
        out.update(json.loads(_urls_file().read_text(encoding="utf-8")))
    except (OSError, ValueError):
        pass
    return out


def save_url(key, url):
    data = saved_urls()
    data[key] = url
    _urls_file().parent.mkdir(parents=True, exist_ok=True)
    _urls_file().write_text(json.dumps(data, indent=1), encoding="utf-8")


def start_url(store):
    return saved_urls().get(store.key) or store.start_url


def area_ok(store, url):
    import re
    return bool(url) and (not store.area_pattern or re.search(store.area_pattern, url) is not None)
