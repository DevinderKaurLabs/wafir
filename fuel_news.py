"""What trusted UAE media and official sources say about next month's petrol prices.

Rule (set by the owner): only Khaleej Times, Gulf News and UAE government sources count.
Searches those sites for articles about the coming month's fuel prices, keeps only articles that name
that month, reads the expected direction from each headline and summary (plain word rules, no AI
guessing), and pulls a "5 to 15 fils" style estimate when an article gives one.

Every item keeps its source name and link so people can check it themselves.
"""
import base64
import re
from urllib.parse import parse_qs, unquote, urlparse

import requests

import db

# The ONLY sources Wafir trusts for petrol news and official prices.
MEDIA = {
    "khaleejtimes.com": "Khaleej Times",
    "gulfnews.com": "Gulf News",
}
GOVERNMENT = {
    "wam.ae": "WAM (official UAE news agency)",
    "moei.gov.ae": "UAE Ministry of Energy & Infrastructure",
    "u.ae": "UAE Government portal",
    "mediaoffice.ae": "Dubai Media Office",
    "adnocdistribution.ae": "ADNOC Distribution (government-owned)",
    "enoc.com": "ENOC (Government of Dubai)",
}
SOURCES = {**MEDIA, **GOVERNMENT}
OFFICIAL = set(GOVERNMENT)


def trusted_queries(topic):
    """One site-restricted search per trusted source, media first."""
    return [f"site:{d} {topic}" for d in ("khaleejtimes.com", "gulfnews.com", "wam.ae", "mediaoffice.ae",
                                          "u.ae", "adnocdistribution.ae", "enoc.com")]


def trusted_results(topic, search=None):
    """Search results from trusted sources only: [{title, url, snippet, source, official}]."""
    search = search or search_results
    seen, out = set(), []
    for q in trusted_queries(topic):
        for r in search(q):
            d = _domain(r.get("site") or r.get("url", ""))
            if d and r["url"] not in seen:
                seen.add(r["url"])
                out.append({**r, "source": SOURCES[d], "official": d in OFFICIAL})
    return out
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
                    "Chrome/124.0 Safari/537.36"}
MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]

DOWN = r"\b(cheaper|cut|cuts|fall|falls|drop|drops|lower|ease|eases|easing|reduc\w*|decrease\w*|declin\w*|dip|slash\w*)\b"
UP = r"\b(rise|rises|rising|increase\w*|higher|hike\w*|jump\w*|costlier|surge\w*|climb\w*)\b"
SAME = r"\b(unchanged|same|stable|steady|flat|no change)\b"
FILS = re.compile(r"(\d{1,3})\s*(?:to|-|–|and)\s*(\d{1,3})\s*fils", re.I)
ONE_FILS = re.compile(r"(\d{1,3})\s*fils", re.I)


def _domain(url):
    host = urlparse(url).netloc.lower()
    for d in SOURCES:
        if host == d or host.endswith("." + d):
            return d
    return None


def _clean_url(href):
    # DuckDuckGo wraps links as //duckduckgo.com/l/?uddg=<real url>
    if "uddg=" in href:
        q = parse_qs(urlparse(href).query).get("uddg")
        if q:
            return unquote(q[0])
    return href if href.startswith("http") else "https:" + href if href.startswith("//") else href


def _bing_url(href):
    """Bing wraps links as bing.com/ck/a?...&u=a1<base64 of the real url>."""
    if "bing.com/ck/a" in href:
        u = parse_qs(urlparse(href).query).get("u", [""])[0]
        if u.startswith("a1"):
            try:
                b = u[2:]
                return base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)).decode("utf-8", "ignore")
            except Exception:
                pass
    return href


def parse_google_news(xml_text):
    """Google News RSS -> [{title, url, snippet, site, date}]. 'site' is the publisher's own address."""
    import xml.etree.ElementTree as ET
    from bs4 import BeautifulSoup
    try:
        root = ET.fromstring(xml_text.strip().encode("utf-8"))
    except ET.ParseError:
        return []
    out = []
    for it in root.iter("item"):
        src = it.find("source")
        name = (src.text or "").strip() if src is not None else ""
        title = (it.findtext("title") or "").strip()
        if name and title.endswith(" - " + name):
            title = title[: -len(name) - 3]
        desc = it.findtext("description") or ""
        out.append({"title": title, "url": (it.findtext("link") or "").strip(),
                    "snippet": BeautifulSoup(desc, "html.parser").get_text(" ", strip=True),
                    "site": src.get("url", "") if src is not None else "",
                    "date": (it.findtext("pubDate") or "").strip()})
        if len(out) >= 15:
            break
    return out


def search_results(query):
    """[{title, url, snippet, site}] from Google News, then DuckDuckGo, then Bing.
    Google News comes first: it searches news sites directly and names each article's publisher."""
    from bs4 import BeautifulSoup
    out = []
    try:
        r = requests.get("https://news.google.com/rss/search",
                         params={"q": query, "hl": "en-AE", "gl": "AE", "ceid": "AE:en"}, headers=UA, timeout=20)
        if r.ok:
            out = parse_google_news(r.text)
    except Exception:
        pass
    if not out:
        try:
            r = requests.post("https://html.duckduckgo.com/html/", data={"q": query}, headers=UA, timeout=20)
            soup = BeautifulSoup(r.text, "html.parser")
            for res in soup.select(".result")[:10]:
                a = res.select_one("a.result__a")
                if not a:
                    continue
                snip = res.select_one(".result__snippet")
                out.append({"title": a.get_text(" ", strip=True), "url": _clean_url(a.get("href", "")),
                            "snippet": snip.get_text(" ", strip=True) if snip else ""})
        except Exception:
            pass
    if not out:
        try:
            r = requests.get("https://www.bing.com/search", params={"q": query}, headers=UA, timeout=20)
            soup = BeautifulSoup(r.text, "html.parser")
            for res in soup.select("li.b_algo")[:10]:
                a = res.select_one("h2 a")
                if not a:
                    continue
                p = res.select_one("p")
                out.append({"title": a.get_text(" ", strip=True), "url": _bing_url(a.get("href", "")),
                            "snippet": p.get_text(" ", strip=True) if p else ""})
        except Exception:
            pass
    return out


def direction_of(text):
    t = text.lower()
    if re.search(r"\bannounced\b|\bwill cost\b|\bnew rates\b", t) and not re.search(r"\bwill\b.*\?", t):
        kind = "announced"
    else:
        kind = None
    down, up, same = (len(re.findall(p, t)) for p in (DOWN, UP, SAME))
    if down > up and down >= same:
        return kind or "down"
    if up > down and up >= same:
        return kind or "up"
    if same:
        return kind or "same"
    return kind or "unclear"


def fils_range(text):
    m = FILS.search(text)
    if m:
        a, b = sorted((int(m.group(1)), int(m.group(2))))
        if 0 < b <= 200:
            return a, b
    m = ONE_FILS.search(text)
    if m and 0 < int(m.group(1)) <= 200:
        v = int(m.group(1))
        return v, v
    return None


def media_outlook(month, search=None, use_cache=True):
    """month = 'YYYY-MM' being predicted. Returns
    {"month", "label", "articles": [...], "consensus": "down|up|same|mixed|none", "fils_range": (a, b)|None,
     "summary": text}."""
    search = search or search_results
    key = f"fuelnews|{month}"
    if use_cache:
        hit = db.cache_get(key, 6)
        if hit is not None:
            return hit
    y, mm = month.split("-")
    label = f"{MONTHS[int(mm) - 1]} {y}"
    articles = []
    for r in trusted_results(f"UAE petrol fuel prices {label}", search=search):
        text = f"{r.get('title', '')} {r.get('snippet', '')}"
        # must be about the month being predicted (e.g. "January 2027"), not an old article
        if MONTHS[int(mm) - 1].lower() not in text.lower() or y not in text:
            continue
        articles.append({"source": r["source"], "official": r["official"], "title": r.get("title", "").strip(),
                         "url": r["url"], "direction": direction_of(text), "fils_range": fils_range(text)})
    # one article per source keeps the summary balanced
    by_source = {}
    for a in articles:
        by_source.setdefault(a["source"], a)
    articles = list(by_source.values())[:5]

    votes = [a["direction"] for a in articles if a["direction"] in ("down", "up", "same")]
    if not votes:
        consensus = "none"
    else:
        top = max(("down", "up", "same"), key=votes.count)
        consensus = top if votes.count(top) > len(votes) / 2 else "mixed"
    ranges = [a["fils_range"] for a in articles if a["fils_range"]]
    rng = (min(r[0] for r in ranges), max(r[1] for r in ranges)) if ranges else None
    words = {"down": "a cut", "up": "a rise", "same": "no change", "mixed": "mixed views"}
    if consensus == "none":
        summary = f"No trusted news forecasts for {label} yet."
    else:
        n = votes.count(consensus) if consensus != "mixed" else len(votes)
        summary = (f"{n} of {len(articles)} news source{'s' if len(articles) != 1 else ''} expect "
                   f"{words[consensus]} in {label}"
                   + (f", about {rng[0]}–{rng[1]} fils a litre" if rng and consensus in ("down", "up") else "") + ".")
    out = {"month": month, "label": label, "articles": articles, "consensus": consensus,
           "fils_range": list(rng) if rng else None, "summary": summary}
    if articles:
        db.cache_set(key, out)
    return out
