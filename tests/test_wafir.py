"""Offline tests: no internet, no API keys. Stores and the LLM are simulated."""
import datetime as dt
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cards as cardmod  # noqa: E402
import compare  # noqa: E402
import config  # noqa: E402
import db  # noqa: E402
import fuel  # noqa: E402
import llm  # noqa: E402
import matcher  # noqa: E402
import scraper  # noqa: E402
from agent import Agent, normalize_phone  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    import privacy
    privacy.reset_for_tests("test-salt-0123456789")
    db.reset_for_tests(tmp_path / "t.db")
    monkeypatch.setattr(config, "STORES", ["carrefour", "lulu", "noon"])
    monkeypatch.setattr(llm, "translate", lambda text, lang: text)
    yield


# ---------------- scraper text cleanup ----------------
def test_normalize_joins_split_carrefour_prices():
    raw = "Almarai Fresh Milk 2L\nSold by Carrefour\n14\n.79\nAED\nAED 16.99"
    t = scraper.normalize(raw)
    assert "14.79" in t and "16.99" in t


def test_clean_cards_drops_boxes_without_price():
    out = scraper.clean_cards([{"text": "Shop all dairy", "href": "x"},
                               {"text": "Al Rawabi Milk 2 Litres 12.10 13.10 8% OFF", "href": "u"}])
    assert len(out) == 1 and out[0]["url"] == "u"


# ---------------- simulated stores ----------------
STORE_DATA = {
    "milk 2 litre": {
        "carrefour": ["Almarai Full Fat Fresh Milk 2 L 13.50 AED", "Almarai Milk 1 L 7.50 AED"],
        "lulu": ["Almarai Full Fat Fresh Milk 2 Litres 12.50 13.60 8% OFF", "Camel Milk 22.25"],
        "noon": ["Almarai Fresh Milk Full Fat 2L AED 13.25"],
    },
    "eggs 30": {
        "carrefour": ["Al Jazira Eggs Large 30 pcs 24.99 AED"],
        "lulu": ["Al Jazira White Eggs 30 pieces 21.95"],
        "noon": ["Farm Eggs 30 pcs AED 26.00"],
    },
    "basmati rice 5 kg": {
        "carrefour": ["India Gate Basmati Rice 5 kg 54.99 AED"],
        "lulu": ["India Gate Basmati Rice 5kg 59.95"],
        "noon": [],
    },
}


def fake_search(queries):
    out = {}
    for q in queries:
        out[q] = {}
        for s, texts in STORE_DATA.get(q, {}).items():
            out[q][s] = {"candidates": [{"text": t, "url": f"https://{s}.example/{i}"} for i, t in enumerate(texts)],
                         "error": None if texts else "no products found"}
    return out


def fake_chat_json(system, user, max_tokens=1500):
    """Pretend LLM: pick box 0 at every store and read its first price; also returns one bad price."""
    import re
    matches = []
    store = None
    for line in user.splitlines():
        if line.startswith("## store: "):
            store = line.split(": ")[1].strip()
        elif line.startswith("[0]") and store:
            price = float(re.findall(r"\d+\.\d{2}", line)[0])
            matches.append({"store": store, "id": 0, "product": line[4:40], "pack": "", "price": price,
                            "packs": 1})
    matches.append({"store": "noon", "id": 0, "price": 1.11, "packs": 1})  # hallucinated -> must be rejected
    return {"matches": matches}


def fake_parse(text):
    items = [
        {"name": "milk", "qty": 1, "size": "2 L", "search": "milk 2 litre"},
        {"name": "eggs", "qty": 1, "size": "30 pcs", "search": "eggs 30"},
        {"name": "basmati rice", "qty": 1, "size": "5 kg", "search": "basmati rice 5 kg"},
    ]
    return {"language": "en", "is_list": "milk" in text.lower(), "items": items}


# ---------------- matcher ----------------
def test_matcher_rejects_price_not_on_page(monkeypatch):
    monkeypatch.setattr(llm, "chat_json", fake_chat_json)
    res = fake_search(["milk 2 litre"])["milk 2 litre"]
    offers = matcher.match_item({"name": "milk", "qty": 1, "size": "2 L"}, res)
    assert offers["lulu"]["price"] == 12.50
    assert offers["noon"]["price"] == 13.25  # the fake 1.11 was dropped


# ---------------- compare ----------------
def _plan(monkeypatch):
    monkeypatch.setattr(llm, "chat_json", fake_chat_json)
    items = fake_parse("milk")["items"]
    res = fake_search([i["search"] for i in items])
    offers = [matcher.match_item(i, res[i["search"]]) for i in items]
    return compare.build_plan(items, offers)


def test_best_store_and_saving(monkeypatch):
    plan = _plan(monkeypatch)
    # carrefour 13.50+24.99+54.99=93.48 ; lulu 12.50+21.95+59.95=94.40 ; noon misses rice
    assert plan["best"] == "carrefour"
    assert plan["per_store"]["carrefour"]["total"] == 93.48
    assert plan["saving"] == round(94.40 - 93.48, 2)
    assert plan["compared_with"] == "lulu"


def test_split_only_when_worth_it(monkeypatch):
    monkeypatch.setattr(config, "SPLIT_MIN_SAVING_AED", 1)
    plan = _plan(monkeypatch)
    # lulu milk+eggs (34.45) + carrefour rice (54.99) = 89.44 -> saves 4.04 but < 8% of 93.48 (7.48)
    assert plan["split"] is None


# ---------------- cards ----------------
def test_find_cards_from_free_text():
    ids = cardmod.find_cards("I have FAB cashback and the lulu card, also adcb 365")
    assert set(ids) == {"fab_cashback", "enbd_lulu_247", "adcb_365"}


def test_best_card_uses_merchant_bonus_and_caps():
    best = cardmod.best_card(["fab_cashback", "enbd_lulu_247"], "lulu", "grocery", 200)
    assert best["id"] == "enbd_lulu_247" and best["rate"] == 0.07
    big = cardmod.best_card(["fab_cashback"], "carrefour", "grocery", 10000)
    assert big["capped"] and big["cashback"] == 150


def test_fuel_card_choice():
    best = cardmod.best_card(["adcb_365", "ei_switch"], "fuel_station", "fuel", 200)
    assert best["id"] == "ei_switch" and best["cashback"] == 16.0


# ---------------- fuel ----------------
def _brent(today):
    """Synthetic Brent closes (test only): Nov avg 60, Dec avg 66 -> UAE price should rise."""
    days = []
    for m, price in [((2026, 7), 85), ((2026, 8), 90), ((2026, 9), 100), ((2026, 10), 95),
                     ((2026, 11), 60), ((2026, 12), 66)]:
        for d in range(1, 29):
            day = dt.date(m[0], m[1], d)
            if day <= today:
                days.append((day, float(price)))
    return days


def test_forecast_direction_up():
    today = dt.date(2026, 12, 17)
    fc = fuel.forecast(today, daily=_brent(today))
    g = fc["grades"]["special95"]
    assert fc["for_month"] == "2027-01"
    assert g["direction"] == "up" and g["predicted"] > g["now"]
    assert fc["confidence"] == "medium"


def test_fuel_message_and_alert_sent_once():
    today = dt.date(2026, 12, 27)
    phone = "+971500000009"
    db.update_user(phone, cards=["ei_switch"])
    sent = []
    actions = fuel.run_daily(lambda p, t: sent.append((p, t)), today=today, daily=_brent(today))
    assert "forecast-2027-01" in actions
    assert sent and "fill up before 1 jan" in sent[0][1].lower() and "Emirates Islamic Switch" in sent[0][1]
    again = fuel.run_daily(lambda p, t: sent.append((p, t)), today=today, daily=_brent(today))
    assert "forecast-2027-01" not in again


def test_weighted_average():
    fuel.seed_history()
    # Jul missing; uses Aug..Dec: 3.49,3.69,4.28,4.04,3.16 with weights 1..5
    exp = round((3.49 * 1 + 3.69 * 2 + 4.28 * 3 + 4.04 * 4 + 3.16 * 5) / 15, 2)
    assert fuel.weighted_average("special95", "2026-12") == exp


# ---------------- agent conversation ----------------
def make_agent(monkeypatch, outbox):
    monkeypatch.setattr(llm, "chat_json", fake_chat_json)
    return Agent(send=lambda p, t: outbox.append((p, t)), search_fn=fake_search, parse_fn=fake_parse)


def test_full_whatsapp_flow_with_family(monkeypatch):
    out = []
    a = make_agent(monkeypatch, out)
    elder, daughter = "+971501111111", "+971502222222"
    a.handle(elder, "cards lulu 247, FAB cashback", profile_name="Mama Fatima")
    a.handle(elder, "family 0502222222 Amna")
    assert any(p == daughter and "Mama Fatima" in t for p, t in out)
    out.clear()
    a.handle(elder, "milk 2 litre, 30 eggs, rice 5kg")
    final = out[-1][1]
    assert "One store only: *Carrefour* AED 93.48" in final and "Your cheapest cart" in final
    assert "FAB Cashback" in final  # lulu card has no bonus at Carrefour -> FAB 5%
    assert "send to Amna for approval" in final
    a.handle(elder, "1")
    assert "Details at Carrefour" in out[-1][1]
    a.handle(elder, "2")
    req = [t for p, t in out if p == daughter][-1]
    assert "Reply *YES*" in req and "https://carrefour.example/0" in req
    a.handle(daughter, "yes")
    assert out[-1][0] == elder and "approved" in out[-1][1]


def test_again_and_petrol_and_help(monkeypatch):
    out = []
    a = make_agent(monkeypatch, out)
    u = "+971503333333"
    a.handle(u, "again")
    assert "don't have an earlier list" in out[-1][1]
    a.handle(u, "milk and eggs")
    a.handle(u, "again")
    assert "Your cheapest cart" in out[-1][1]
    monkeypatch.setattr(fuel, "brent_daily", lambda: _brent(dt.date(2026, 12, 17)))
    a.handle(u, "petrol")
    assert "Petrol prices for" in out[-1][1] and "Special 95: AED 3.16" in out[-1][1]
    a.handle(u, "how are you")  # not a list
    assert "I'm *Wafir*" in out[-1][1]


def test_voice_note(monkeypatch):
    out = []
    a = make_agent(monkeypatch, out)
    a.transcribe_fn = lambda url: ("حليب وبيض milk", "ar")
    a.handle("+971504444444", "", media_url="https://api.twilio.com/x", media_type="audio/ogg")
    assert any("I heard" in t for _, t in out)
    assert db.get_user("+971504444444")["lang"] == "ar"
    assert "Your cheapest cart" in out[-1][1]


def test_phone_normalisation():
    assert normalize_phone("050 123 4567") == "+971501234567"
    assert normalize_phone("+971 50 123 4567") == "+971501234567"
    assert normalize_phone("00971501234567") == "+971501234567"
    assert normalize_phone("123") is None


# ---------------- webhook ----------------
def test_webhook_returns_twiml(monkeypatch):
    import whatsapp_app as webapp
    calls = []
    monkeypatch.setattr(webapp.executor, "submit", lambda fn, *a: calls.append(a))
    r = webapp.app.test_client().post("/whatsapp", data={"From": "whatsapp:+971505555555", "Body": "hi",
                                                         "NumMedia": "0"})
    assert r.status_code == 200 and b"<Response>" in r.data
    assert calls[0][0] == "+971505555555"


def test_llm_json_extraction():
    assert llm.extract_json('Sure! ```json\n{"a": [1, {"b": "x}"}]}\n``` done') == {"a": [1, {"b": "x}"}]}


def _fake_client(reply=None, error=None, models=()):
    from types import SimpleNamespace as NS
    sent = {}

    def create(**kw):
        sent.update(kw)
        if error:
            raise error
        return NS(choices=[NS(message=NS(content=reply))])

    return NS(models=NS(list=lambda: [NS(id=m) for m in models]),
              chat=NS(completions=NS(create=create)), sent=sent)


def test_failover_groq_to_gemini_with_model_autopick(monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "g")
    monkeypatch.setattr(config, "GROQ_MODELS", ["openai/gpt-oss-120b", "openai/gpt-oss-20b"])
    monkeypatch.setattr(config, "NVIDIA_API_KEY", "")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "k")
    monkeypatch.setattr(config, "GEMINI_MODEL", "gemini-unknown")
    monkeypatch.setattr(config, "AI_ORDER", ["groq", "nvidia", "gemini"])
    llm.reset_providers()
    chain = llm.providers()
    assert [p.name for p in chain] == ["Groq", "Groq", "Gemini"]

    class RateLimited(Exception):
        status_code = 429
    chain[0].client = _fake_client(error=RateLimited("rate limit"))
    chain[1].client = _fake_client(reply="")          # empty reply -> also skipped
    gem = _fake_client(reply=' {"ok": true} ', models=["models/gemini-9-flash", "models/gemini-9-flash-lite",
                                                        "models/gemini-9-pro", "models/gemini-9-flash-image"])
    chain[2].client = gem
    assert llm.chat_json("s", "u") == {"ok": True}
    assert llm.last_used() == "Gemini:gemini-9-flash"
    assert gem.sent["reasoning_effort"] == "low"
    assert chain[0].resting_until > chain[1].resting_until  # rate-limited one rests longer
    assert chain[0].extra == {"reasoning_effort": "low"}


def test_no_keys_message(monkeypatch):
    for k in ("GROQ_API_KEY", "NVIDIA_API_KEY", "GEMINI_API_KEY", "LLM_API_KEY"):
        monkeypatch.setattr(config, k, "")
    llm.reset_providers()
    with pytest.raises(llm.LLMNotConfigured):
        llm.chat("s", "u")
    llm.reset_providers()


def test_voice_language_names():
    import voice
    assert voice._lang_code("Arabic") == "ar" and voice._lang_code("hi") == "hi" and voice._lang_code(None) is None


def test_phone_numbers_never_stored_in_plain_text(monkeypatch, tmp_path):
    out = []
    a = make_agent(monkeypatch, out)
    elder, daughter = "+971501111111", "+971502222222"
    a.handle(elder, "family 0502222222 Amna")
    a.handle(elder, "milk and eggs")
    a.handle(elder, "2")
    raw = config.DB_PATH.read_bytes()
    for p in (elder, daughter, "501111111", "502222222"):
        assert p.encode() not in raw
    # ...but Wafir can still reach people
    assert [u["phone"] for u in db.users_with_fuel_alerts()] == [elder]
    assert db.get_user(elder)["family_phone"] == daughter
    a.handle(daughter, "yes")
    assert out[-1][0] == elder and "approved" in out[-1][1]
    raw = config.DB_PATH.read_bytes()
    assert daughter.encode() not in raw and elder.encode() not in raw


def test_salt_created_and_saved_when_missing(monkeypatch, tmp_path):
    import privacy
    (tmp_path / ".env").write_text("GROQ_API_KEY=x\nPHONE_HASH_SALT=\n", encoding="utf-8")
    monkeypatch.setattr(config, "BASE_DIR", tmp_path)
    privacy.reset_for_tests("")
    salt = privacy.ensure_salt()
    env = (tmp_path / ".env").read_text()
    assert len(salt) == 64 and f"PHONE_HASH_SALT={salt}" in env and "GROQ_API_KEY=x" in env
    assert env.count("PHONE_HASH_SALT=") == 1
    assert privacy.hid("+971 50 123 4567") == privacy.hid("+971501234567")
    assert privacy.dec(privacy.enc("+971501234567")) == "+971501234567"
    assert privacy.mask("+971501234567") == "+9715••••4567"


def test_old_plain_text_database_is_replaced(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE users (phone TEXT PRIMARY KEY, name TEXT)")
    c.execute("INSERT INTO users VALUES ('+971509999999', 'x')")
    c.commit(); c.close()
    db.reset_for_tests(path)
    db.get_user("+971500000000")
    cols = [r[1] for r in db.conn().execute("PRAGMA table_info(users)").fetchall()]
    assert "uid" in cols and "phone" not in cols


def test_reads_the_original_env_file_names(tmp_path):
    """The exact variable names from the earlier .env must work."""
    import subprocess
    env_text = """GROQ_API_KEY=gsk_test
GROQ_MODELS=openai/gpt-oss-120b,openai/gpt-oss-20b
GEMINI_API_KEY=AQ.test
GEMINI_MODEL=gemini-3.6-flash
TWILIO_WHATSAPP_FROM=whatsapp:+14155238886
PUBLIC_BASE_URL=https://abc.trycloudflare.com/
TWILIO_VALIDATE=1
PRICE_MAX_AGE_DAYS=3
SPLIT_MIN_EXTRA_SAVING_AED=12
COLLECT_LIVE=0
BROWSER_HEADLESS=0
BROWSER_CHANNEL=chrome
WHISPER_MODEL=small
"""
    code = ("import os,sys; sys.path.insert(0, r'%s'); import dotenv; "
            "dotenv.load_dotenv(r'%s', override=True); import config as c; "
            "print(c.CACHE_HOURS, c.SPLIT_MIN_SAVING_AED, c.COLLECT_LIVE, c.HEADLESS, c.BROWSER_CHANNEL, "
            "c.TWILIO_VALIDATE, c.PUBLIC_BASE_URL, c.GROQ_MODELS[1], c.GEMINI_MODEL)")
    (tmp_path / ".env").write_text(env_text)
    clean = {k: v for k, v in __import__("os").environ.items()
             if k not in ("HEADLESS", "CACHE_HOURS", "SPLIT_MIN_SAVING_AED")}
    out = subprocess.run([sys.executable, "-c", code % (Path(__file__).resolve().parents[1], tmp_path / ".env")],
                         capture_output=True, text=True, env=clean, cwd=tmp_path).stdout.split()
    assert out == ["72.0", "12.0", "False", "False", "chrome", "True", "https://abc.trycloudflare.com",
                   "openai/gpt-oss-20b", "gemini-3.6-flash"]


def test_twilio_signature_validation(monkeypatch):
    import whatsapp_app as webapp
    from twilio.request_validator import RequestValidator
    monkeypatch.setattr(config, "TWILIO_VALIDATE", True)
    monkeypatch.setattr(config, "TWILIO_AUTH_TOKEN", "secret-token")
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://abc.trycloudflare.com")
    calls = []
    monkeypatch.setattr(webapp.executor, "submit", lambda fn, *a: calls.append(a))
    form = {"From": "whatsapp:+971505555555", "Body": "hi", "NumMedia": "0"}
    good = RequestValidator("secret-token").compute_signature("https://abc.trycloudflare.com/whatsapp", form)
    client = webapp.app.test_client()
    assert client.post("/whatsapp", data=form, headers={"X-Twilio-Signature": "bad"}).status_code == 403
    assert not calls
    assert client.post("/whatsapp", data=form, headers={"X-Twilio-Signature": good}).status_code == 200
    assert calls


def test_collect_live_off_uses_saved_prices_only(monkeypatch):
    monkeypatch.setattr(config, "COLLECT_LIVE", False)
    db.cache_set("lulu|milk", {"store": "lulu", "query": "milk", "url": "u",
                               "candidates": [{"text": "Milk 2L 12.10", "url": "x"}], "error": None})
    db._exec("UPDATE price_cache SET ts=0")  # very old, still used when not collecting live
    r = scraper.search_all(["milk"], ["lulu", "carrefour"])
    assert r["milk"]["lulu"]["candidates"] and "COLLECT_LIVE=0" in r["milk"]["carrefour"]["error"]


def test_postgres_sql_translation(monkeypatch):
    monkeypatch.setattr(config, "DATABASE_URL", "postgresql://x")
    sch = db._pg_schema()
    assert "SERIAL PRIMARY KEY" in sch and "AUTOINCREMENT" not in sch and "DOUBLE PRECISION" in sch
    assert db._sql("SELECT * FROM users WHERE uid=?") == "SELECT * FROM users WHERE uid=%s"
    seen = []
    monkeypatch.setattr(db, "_exec", lambda sql, args=(): seen.append(sql))
    db._upsert("alerts_sent", ["key", "ts"], "key", ("k", 1))
    assert "ON CONFLICT (key) DO UPDATE SET ts=EXCLUDED.ts" in seen[0]


def test_agent_api_json_and_key_guard(monkeypatch):
    import asyncio
    import wafir_api
    monkeypatch.setattr(llm, "parse_list", fake_parse)
    monkeypatch.setattr(llm, "chat_json", fake_chat_json)
    monkeypatch.setattr(scraper, "search_all", lambda q, store_keys=None: fake_search(q))
    r = wafir_api.compare("milk eggs rice", "FAB cashback", wait_seconds=20)
    assert r["status"] == "done" and r["cheapest_store"] == "Carrefour" and r["total_aed"] == 93.48
    assert r["basket_at_cheapest_store"][0]["url"].startswith("https://carrefour")
    assert r["card_advice"]["card"] == "FAB Cashback" and r["card_advice"]["is_users_own_card"]
    assert wafir_api.result("nope")["status"] == "error"
    c = wafir_api.best_card("LuLu", 300, "FAB cashback, lulu 247")
    assert c["best_of_your_cards"]["card"].startswith("Emirates NBD LuLu")

    import server
    monkeypatch.setattr(config, "WAFIR_API_KEY", "k" * 64)
    sent = []

    async def inner(scope, receive, send):
        sent.append("inner")

    async def run(headers, path="/mcp"):
        out = []
        async def send(msg):
            out.append(msg)
        await server.ApiKeyGuard(inner)({"type": "http", "path": path, "headers": headers}, None, send)
        return out[0]["status"] if out else "passed"
    assert asyncio.run(run([])) == 401
    assert asyncio.run(run([(b"authorization", b"Bearer wrong")])) == 401
    assert asyncio.run(run([(b"authorization", b"Bearer " + b"k" * 64)])) == "passed"
    assert asyncio.run(run([(b"x-api-key", b"k" * 64)])) == "passed"
    assert asyncio.run(run([], path="/whatsapp")) == "passed"   # WhatsApp has its own Twilio check


def test_muse_reports_careem_prices_and_wafir_recomputes(monkeypatch):
    import wafir_api
    monkeypatch.setattr(config, "STORES", ["carrefour", "lulu", "noon", "careem"])
    monkeypatch.setattr(llm, "parse_list", fake_parse)
    monkeypatch.setattr(llm, "chat_json", fake_chat_json)
    monkeypatch.setattr(scraper, "search_all", lambda q, store_keys=None: fake_search(q))
    r = wafir_api.compare_list("milk eggs rice", "FAB cashback", wait_seconds=20)
    assert r["cheapest_store"] == "Carrefour"
    assert r["stores_for_muse_to_check"][0]["store"] == "Careem Quik"
    assert r["who_can_order"].startswith("Muse can place this order at Carrefour")
    upd = wafir_api.add_store_prices(r["job_id"], "Careem Quik", [
        {"requested": "milk", "product": "Almarai Milk 2L", "price_aed": 11.75},
        {"requested": "eggs", "product": "Eggs 30", "price_aed": 20.50},
        {"requested": "basmati rice", "product": "India Gate 5kg", "price_aed": 52.00},
        {"requested": "bananas", "price_aed": 5},          # not on the list -> rejected
        {"requested": "milk", "price_aed": "free"},        # not a number -> rejected
    ])
    assert upd["cheapest_store"] == "Careem Quik" and upd["total_aed"] == 84.25
    assert upd["saving_aed"] == round(94.40 - 84.25, 2)
    assert upd["added"]["items_accepted"] == ["milk", "eggs", "basmati rice"] and len(upd["added"]["rejected"]) == 2
    assert "stores_for_muse_to_check" not in upd and upd["prices_reported_by_muse_for"] == ["Careem Quik"]
    assert any(s["store"] == "Careem Quik" and s["source"] == "muse" for s in upd["all_stores"])
    assert upd["card_advice"]["card"] == "FAB Cashback"   # Careem counts as 'online': FAB 5%
    again = wafir_api.result(r["job_id"], 1)
    assert again["cheapest_store"] == "Careem Quik"     # the update is kept on the job


def test_card_caps_count_spend_so_far():
    fab = cardmod.catalog()["fab_cashback"]  # 5%, cap 150/month
    assert cardmod.cashback(fab, "carrefour", "grocery", 200)[1] == 10.0
    assert cardmod.cashback(fab, "carrefour", "grocery", 200, spent_before=2900)[1] == 5.0
    assert cardmod.cashback(fab, "carrefour", "grocery", 200, spent_before=3500)[1] == 0.0
    import wafir_api
    out = wafir_api.best_card("Carrefour", 200, "FAB cashback, ADCB 365", spent_this_month_aed=3500)
    assert out["best_of_your_cards"]["card"] == "ADCB 365 Cashback"   # FAB cap used up -> ADCB 3%
    assert [c["card"] for c in out["all_your_cards"]][0] == "ADCB 365 Cashback"
    assert wafir_api.best_card("fuel station", 250, "ADCB 365")["category"] == "fuel"


def test_fuel_reminder_for_muse():
    import wafir_api
    today = dt.date(2026, 12, 17)
    fc = fuel.forecast(today, daily=_brent(today))
    rem = wafir_api._reminder(fc, "special95", 60, today)
    assert rem["advice"] == "fill_up_before_the_1st" and rem["when"].startswith("2026-12-30 18:00")
    down = {"for_month": "2027-01", "grades": {"special95": {"now": 3.2, "predicted": 3.0, "change_pct": -6.2,
                                                             "direction": "down"}}}
    assert wafir_api._reminder(down, "special95", 60, today)["when"].startswith("2027-01-01 09:00")


def test_store_modes_and_saved_areas(monkeypatch, tmp_path):
    import stores
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    keys = ["carrefour", "talabat", "instashop", "careem", "amazon"]
    assert [s.key for s in stores.scrapable(keys)] == ["carrefour", "talabat", "instashop", "amazon"]
    assert [s.key for s in stores.muse_only(keys)] == ["careem"]
    assert stores.find_store_key("Careem Quik") == "careem" and stores.find_store_key("talabat") == "talabat"
    stores.save_url("talabat", "https://www.talabat.com/uae/grocery/650917/al-talaa")
    assert stores.start_url(stores.ALL_STORES["talabat"]).endswith("al-talaa")


def test_blocked_partner_store_goes_to_muse_and_is_flagged(monkeypatch):
    import messages
    import wafir_api
    monkeypatch.setattr(config, "STORES", ["carrefour", "lulu", "noon", "careem"])
    monkeypatch.setattr(llm, "parse_list", fake_parse)
    monkeypatch.setattr(llm, "chat_json", fake_chat_json)

    def blocked_carrefour(queries, store_keys=None):
        out = fake_search(queries)
        for q in out:
            out[q]["carrefour"] = {"candidates": [], "error": "blocked by the store's bot protection (Access Denied)"}
        return out
    monkeypatch.setattr(scraper, "search_all", blocked_carrefour)
    r = wafir_api.compare_list("milk eggs rice", "", wait_seconds=20)
    names = [x["store"] for x in r["stores_for_muse_to_check"]]
    assert names == ["Careem Quik", "Carrefour"] and r["cheapest_store"] == "LuLu"
    plan = Agent(send=lambda p, t: None, search_fn=blocked_carrefour, parse_fn=fake_parse).compare_items(
        {"cards": []}, fake_parse("milk")["items"])
    assert "Couldn't check right now: Carrefour" in messages.summary(plan)


# ---------------- per-unit prices ----------------
import messages  # noqa: E402
import units  # noqa: E402


def test_pack_sizes_are_read_from_store_text():
    p = units.parse_amount
    assert p("Almarai Full Fat Milk 2L") == (2.0, "L")
    assert p("Al Ain Water 24x500ml") == (12.0, "L")
    assert p("Cola 330 ml x 6") == (1.98, "L")
    assert p("Nutella 750g") == (0.75, "kg")
    assert p("Eggs 30's") == (30.0, "pc")
    assert p("Tissue pack of 10") == (10.0, "pc")
    assert p("Eggs Large 15 pieces 1kg", "pc") == (15.0, "pc")
    assert p("Bananas") is None


def _offer(product, pack, price):
    return {"product": product, "pack": pack, "price": price, "packs": 1, "line_total": price,
            "url": "", "confidence": "high"}


def test_bulk_pack_no_longer_looks_expensive():
    # the noon case: 90 eggs for 58.25 is cheaper per egg than 30 for 22
    items = [{"name": "eggs", "qty": 1, "size": "30 pcs"}]
    offers = [{"lulu": _offer("Eggs Large", "30 pcs", 22.0), "noon": _offer("Eggs Value Tray", "90 pcs", 58.25)}]
    plan = compare.build_plan(items, offers)
    assert plan["best"] == "noon"
    noon = offers[0]["noon"]
    assert noon["compare_cost"] == round(58.25 / 90 * 30, 2)
    assert noon["size_note"].startswith("bigger pack") and noon["pay_total"] == 58.25
    assert "AED 0.65 each" == units.per_unit_text(noon)
    assert plan["per_store"]["noon"]["pay_total"] == 58.25


def test_small_packs_are_bought_in_multiples():
    items = [{"name": "milk", "qty": 1, "size": "2 L"}]
    offers = [{"lulu": _offer("Almarai Milk", "1 L", 6.0), "noon": _offer("Almarai Milk", "2 L", 11.0)}]
    plan = compare.build_plan(items, offers)
    lulu = offers[0]["lulu"]
    assert lulu["packs"] == 2 and lulu["line_total"] == 12.0 and lulu["compare_cost"] == 12.0
    assert plan["best"] == "noon"


def test_no_size_asked_uses_the_usual_pack_and_says_so():
    items = [{"name": "basmati rice", "qty": 1, "size": ""}]
    offers = [{"lulu": _offer("India Gate Basmati", "5 kg", 45.0),
               "noon": _offer("Basmati Rice", "2 kg", 20.0),
               "amazon": _offer("Basmati Rice", "5 kg", 49.0)}]
    plan = compare.build_plan(items, offers)
    assert plan["bases"][0] == {"amount": 5.0, "unit": "kg", "label": "5 kg", "basis": "usual"}
    assert plan["best"] == "lulu"  # 9.00/kg beats 10.00/kg
    text = messages.details(plan)
    assert "the usual size" in text and "per kg" in text


def test_unreadable_sizes_fall_back_to_pack_price():
    items = [{"name": "bananas", "qty": 1, "size": ""}]
    offers = [{"lulu": _offer("Bananas Philippines", "", 7.5), "noon": _offer("Banana", "", 6.0)}]
    plan = compare.build_plan(items, offers)
    assert plan["best"] == "noon" and offers[0]["noon"]["unit_price"] is None


# ---------------- card app bridge (my_card_wallet) ----------------
import card_app  # noqa: E402
import wafir_api  # noqa: E402

_FAKE_CARDS = [
    {"card_id": "fab-cashback", "card_name": "FAB Cashback Credit Card", "issuer": "First Abu Dhabi Bank"},
    {"card_id": "mashreq-cashback", "card_name": "Mashreq Cashback Credit Card", "issuer": "Mashreq"},
    {"card_id": "adcb-365-cashback", "card_name": "ADCB 365 Cashback Credit Card", "issuer": "ADCB"},
]


def test_card_names_and_spending_words_are_understood(monkeypatch):
    monkeypatch.setattr(card_app, "all_cards", lambda: _FAKE_CARDS)
    ids, unknown = card_app.match_cards("FAB cashback, adcb 365, my gold card")
    assert ids == ["fab-cashback", "adcb-365-cashback"] and unknown == ["my gold card"]
    spend, intl = card_app.normalise_spend({"Groceries": 3000, "petrol": "800", "abroad": 500, "pets": 100})
    assert spend == {"groceries": 3000.0, "fuel": 800.0, "other": 100.0} and intl == 500.0


def test_wallet_forwards_to_the_card_app_and_summarises(monkeypatch):
    monkeypatch.setattr(card_app, "all_cards", lambda: _FAKE_CARDS)
    sent = {}

    class R:
        status_code = 200

        def json(self):
            return {"wallet_net_value": 3150, "left_on_table": 1680,
                    "baseline": {"label": "using only your current card", "card_name": "Mashreq Cashback Credit Card"},
                    "actions": [{"title": "Put everything on FAB Cashback Credit Card", "annual_value": 1680}],
                    "routing": [{"category": "groceries", "card_name": "FAB Cashback Credit Card",
                                 "backup_card_name": "Mashreq Cashback Credit Card"}],
                    "watch_list": [], "fee_watch": []}

    def fake_post(url, json, timeout):
        sent.update(url=url, body=json)
        return R()

    monkeypatch.setattr(card_app.requests, "post", fake_post)
    out = card_app.wallet(["FAB Cashback", "Mashreq"], {"groceries": 3000}, card_used_most="mashreq")
    assert sent["url"].endswith("/api/v1/wallet")
    assert sent["body"]["owned_card_ids"] == ["fab-cashback", "mashreq-cashback"]
    assert sent["body"]["profile"]["current_card_id"] == "mashreq-cashback"
    assert out["ok"] and out["salary_assumed"]
    assert "AED 1,680 more" in out["summary"] and "backup: Mashreq" in out["summary"]


def test_wallet_explains_when_the_card_app_is_asleep(monkeypatch):
    def boom():
        raise card_app.CardAppError("card app not reachable")
    monkeypatch.setattr(card_app, "all_cards", boom)
    out = wafir_api.card_wallet(["FAB"], {"groceries": 1000})
    assert out["ok"] is False and "waking up" in out["what_to_do"]


def test_grocery_result_asks_about_petrol_and_cards(monkeypatch):
    sent = []
    a = make_agent(monkeypatch, sent)
    PHONE = "+971505555555"
    a.handle(PHONE, "milk 2 litre, 30 eggs, rice 5kg")
    final = sent[-1][1]
    assert "*3* ⛽" in final and "*4* 💳" in final
    a.handle(PHONE, "3")
    assert "Petrol prices" in sent[-1][1] or "petrol" in sent[-1][1].lower()
    a.handle(PHONE, "4")
    assert "salary 25000" in sent[-1][1]


def test_salary_message_gets_card_advice(monkeypatch):
    calls = {}

    def fake_wallet(cards, spend, salary=0, emirate="Dubai", used=""):
        calls.update(cards=cards, spend=spend, salary=salary)
        return {"ok": True, "summary": "💳 Best cards…", "open_in_browser": "https://card.app/"}

    monkeypatch.setattr(wafir_api, "card_wallet", fake_wallet)
    sent = []
    a = make_agent(monkeypatch, sent)
    PHONE = "+971506666666"
    a.handle(PHONE, "salary 18000, groceries 2000, petrol 600, cards none")
    assert calls == {"cards": [], "spend": {"groceries": 2000.0, "petrol": 600.0}, "salary": 18000.0}
    assert "Best cards" in sent[-1][1] and "https://card.app/" in sent[-1][1]


def test_muse_gets_the_two_follow_up_questions():
    qs = wafir_api.NEXT_QUESTIONS
    assert "petrol" in qs[0]["question"] and "uae_fuel_outlook" in qs[0]["if_yes"]
    assert "credit card" in qs[1]["question"] and "my_card_wallet" in qs[1]["if_yes"]


# ---------------- petrol: what trusted news says ----------------
import fuel_news  # noqa: E402


@pytest.fixture(autouse=True)
def _no_live_news(monkeypatch):
    """Tests never search the web for news."""
    monkeypatch.setattr(fuel_news, "search_results", lambda q: [])

# real headlines and summaries found on 29 Dec 2026 (Khaleej Times, Gulf News) plus an old article
REAL = {
    "khaleejtimes": [{"title": "UAE petrol prices: Will fuel become cheaper in January 2027?",
                      "url": "https://khaleejtimes.com/business/uae-petrol-prices-will-fuel-become-cheaper-in-january-2027",
                      "snippet": "Brent crude prices fell in December, potentially paving the way for lower petrol prices "
                                 "in the country. Fuel prices are expected to ease in January 2027."}],
    "gulfnews": [{"title": "UAE fuel prices for January 2027: Will petrol fall below Dh3?",
                  "url": "https://gulfnews.com/business/markets/uae-fuel-prices-for-january-2027-will-petrol-fall-below-dh3-1.500795716",
                  "snippet": "Lower crude prices strengthen prospects of a third monthly cut. A petrol price reduction "
                             "of around 5 to 15 fils per litre is a possible January scenario."},
                 {"title": "UAE petrol, diesel prices for January 2026 announced",
                  "url": "https://gulfnews.com/business/energy/uae-petrol-diesel-prices-for-january-2026-announced-1.500393811",
                  "snippet": "Prices for January 2026."}],
    "other": [{"title": "Cheaper petrol in January 2027?", "url": "https://randomblog.example/petrol",
               "snippet": "January 2027 fuel prices may drop."}],
}


def _fake_search(q):
    if "khaleejtimes" in q:
        return REAL["khaleejtimes"] + REAL["other"]
    if "gulfnews" in q:
        return REAL["gulfnews"]
    return []


def test_news_reads_trusted_sources_and_the_fils_estimate():
    out = fuel_news.media_outlook("2027-01", search=_fake_search, use_cache=False)
    assert [a["source"] for a in out["articles"]] == ["Khaleej Times", "Gulf News"]  # blog + old article dropped
    assert all(a["direction"] == "down" for a in out["articles"])
    assert out["consensus"] == "down" and out["fils_range"] == [5, 15]
    assert "2 of 2 news sources expect a cut in January 2027, about 5–15 fils" in out["summary"]


def test_news_estimate_drives_the_backup_forecast_and_message():
    news = fuel_news.media_outlook("2027-01", search=_fake_search, use_cache=False)
    today = dt.date(2026, 12, 29)
    import unittest.mock as um
    with um.patch.object(fuel, "forecast", return_value=None):
        fc = fuel.forecast_or_fallback(today, news=news)
    g = fc["grades"]["special95"]
    assert g["now"] == 3.16 and g["predicted"] == 3.06 and (g["low"], g["high"]) == (3.01, 3.11)
    assert g["direction"] == "down" and fc["method"].startswith("Trusted news estimate (Khaleej Times, Gulf News")
    msg = fuel.fuel_message({"fuel_grade": "special95"}, today=today, fc=fc)
    assert "📉 Forecast for Jan" in msg and "What the news says" in msg and "gulfnews.com" in msg


def test_no_oil_and_no_news_means_no_change_not_a_wild_guess():
    today = dt.date(2026, 12, 29)
    import unittest.mock as um
    with um.patch.object(fuel, "forecast", return_value=None):
        fc = fuel.forecast_or_fallback(today, news={"consensus": "none", "articles": []})
    g = fc["grades"]["special95"]
    assert g["predicted"] == g["now"] and g["direction"] == "same" and fc["confidence"] == "low"


def test_only_khaleej_times_gulf_news_and_government_sources_count():
    def search(q):
        return [{"title": "Petrol prices to drop in January 2027", "url": "https://www.thenationalnews.com/x",
                 "snippet": "January 2027 cut"},
                {"title": "UAE fuel prices for January 2027 announced", "url": "https://www.wam.ae/en/article/abc",
                 "snippet": "Fuel Price Committee announces January 2027 prices"},
                {"title": "Petrol to fall in January 2027", "url": "https://someblog.ae/p", "snippet": "January 2027"}]
    out = fuel_news.media_outlook("2027-01", search=search, use_cache=False)
    assert [(a["source"], a["official"]) for a in out["articles"]] == [("WAM (official UAE news agency)", True)]


def test_official_prices_are_read_only_from_trusted_sources(monkeypatch):
    import llm
    blog = {"title": "January 2027 petrol prices: Super 98 Dh2.99, Special 95 Dh2.88", "url": "https://blog.example/p",
            "snippet": "January 2027 Special 95 2.88 Super 98 2.99 E-Plus 2.80 diesel 3.90"}
    monkeypatch.setattr(fuel_news, "search_results", lambda q: [blog])
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"found": True, "super98": 2.99, "special95": 2.88,
                                                           "eplus91": 2.80, "diesel": 3.90})
    assert fuel.fetch_announced("2027-01") is None  # a blog is never trusted, even with numbers
    gn = {**blog, "url": "https://gulfnews.com/business/energy/january-2027-fuel-prices"}
    monkeypatch.setattr(fuel_news, "search_results", lambda q: [gn])
    assert fuel.fetch_announced("2027-01")["special95"] == 2.88


def _daily(months):
    """Fake Brent closes: {'2026-11': 95.0, ...} -> [(date, close), ...] (3 days a month)."""
    out = []
    for m, v in months.items():
        y, mm = map(int, m.split("-"))
        out += [(dt.date(y, mm, d), v) for d in (3, 10, 17)]
    return out


def test_oil_model_follows_the_change_in_oil_not_old_price_levels():
    # oil fell from November to December, so January petrol should fall (her 29 Dec case)
    daily = _daily({"2026-08": 80.0, "2026-09": 112.0, "2026-10": 107.0, "2026-11": 94.8, "2026-12": 90.0})
    fc = fuel.forecast(dt.date(2026, 12, 29), daily=daily)
    g = fc["grades"]["special95"]
    assert g["predicted"] < g["now"] == 3.16
    # even with history that doesn't fit, falling oil still means falling petrol
    messy = _daily({"2026-08": 70.0, "2026-09": 75.0, "2026-10": 82.0, "2026-11": 94.8, "2026-12": 90.0})
    g2 = fuel.forecast(dt.date(2026, 12, 29), daily=messy)["grades"]["special95"]
    assert g2["predicted"] < 3.16


def test_trusted_news_has_the_final_say_when_the_oil_model_disagrees():
    news = fuel_news.media_outlook("2027-01", search=_fake_search, use_cache=False)
    up = {"for_month": "2027-01", "based_on": "2026-12", "confidence": "high", "method": "Oil price change",
          "grades": {"special95": {"now": 3.16, "predicted": 3.43, "direction": "up", "change_pct": 8.5,
                                   "sd": 0.3, "low": 3.13, "high": 3.73, "months_used": 5}}}
    import unittest.mock as um
    with um.patch.object(fuel, "forecast", return_value=up):
        fc = fuel.forecast_or_fallback(dt.date(2026, 12, 29), news=news)
    g = fc["grades"]["special95"]
    assert g["direction"] == "down" and g["predicted"] == 3.06
    assert "oil-price model said up, news preferred" in fc["method"]


GN_RSS = """<?xml version="1.0"?><rss><channel>
<item><title>UAE petrol prices: Will fuel become cheaper in January 2027? - Khaleej Times</title>
<link>https://news.google.com/rss/articles/CBMiKT1</link><pubDate>Mon, 28 Dec 2026 08:00:00 GMT</pubDate>
<description>&lt;a href="x"&gt;Prices could drop 5 to 15 fils&lt;/a&gt;</description>
<source url="https://www.khaleejtimes.com">Khaleej Times</source></item>
<item><title>Petrol price prediction January 2027 - Some Blog</title>
<link>https://news.google.com/rss/articles/CBMiKT2</link>
<source url="https://someblog.com">Some Blog</source></item>
</channel></rss>"""


def test_google_news_results_keep_only_trusted_publishers():
    items = fuel_news.parse_google_news(GN_RSS)
    assert items[0]["title"] == "UAE petrol prices: Will fuel become cheaper in January 2027?"
    assert items[0]["url"].startswith("https://news.google.com/") and "drop 5 to 15 fils" in items[0]["snippet"]
    found = fuel_news.trusted_results("UAE petrol January 2027", search=lambda q: items)
    assert [r["source"] for r in found] == ["Khaleej Times"]


def test_bing_wrapped_links_are_unwrapped():
    import base64
    real = "https://gulfnews.com/business/uae-fuel-prices-january-2027"
    href = "https://www.bing.com/ck/a?!&&p=abc&u=a1" + base64.urlsafe_b64encode(real.encode()).decode().rstrip("=")
    assert fuel_news._bing_url(href) == real


def test_photo_of_handwritten_list(monkeypatch):
    out = []
    a = make_agent(monkeypatch, out)
    a.photo_fn = lambda url: "milk 2L, eggs 30"
    a.handle("+971505555555", "", media_url="https://api.twilio.com/img", media_type="image/jpeg")
    assert any("I read" in t for _, t in out)
    assert "Your cheapest cart" in out[-1][1]


def test_photo_without_a_list(monkeypatch):
    out = []
    a = make_agent(monkeypatch, out)
    a.photo_fn = lambda url: ""
    a.handle("+971505555556", "", media_url="https://api.twilio.com/img", media_type="image/png")
    assert "couldn't read a shopping list" in out[-1][1]


def test_photo_reader_ignores_none_and_keeps_first_line(monkeypatch):
    import photo
    monkeypatch.setattr(config, "GEMINI_API_KEY", "k"); monkeypatch.setattr(config, "GROQ_API_KEY", "")
    monkeypatch.setattr(photo, "_gemini_model", lambda: "gemini-test")
    monkeypatch.setattr(photo, "_ask", lambda *a, **k: "NONE")
    assert photo.read_list_from_bytes(b"x") == ""
    monkeypatch.setattr(photo, "_ask", lambda *a, **k: "milk 2L, eggs 30\n(read from photo)")
    assert photo.read_list_from_bytes(b"x") == "milk 2L, eggs 30"


def test_status_page_shows_backend_steps_without_phone_numbers(monkeypatch):
    import agent_trace, status_page
    out = []
    a = make_agent(monkeypatch, out)
    a.handle("+971507777777", "milk 2L, eggs 30")
    steps = [e["step"] for e in agent_trace.recent()]
    assert "decide" in steps and "memory" in steps
    page = status_page.render()
    assert "Wafir backend" in page and "Live agent steps" in page
    assert "971507777777" not in page and "7777777" not in page


def test_bad_supabase_url_falls_back_without_logging_the_password(monkeypatch, caplog, tmp_path):
    import importlib
    db.reset_for_tests(tmp_path / "f.db")
    monkeypatch.setattr(config, "DATABASE_URL", "postgresql://postgres.x:secret@212191@nohost.invalid:5432/postgres")
    monkeypatch.setattr(db, "FALLBACK_REASON", "")
    monkeypatch.setattr(db, "_conn", None)
    with caplog.at_level("ERROR"):
        db.conn()
    assert not db.is_postgres() and "Supabase connection failed" in db.FALLBACK_REASON
    assert "secret" not in caplog.text and "212191" not in caplog.text


def test_saved_price_under_other_spelling_is_returned_for_this_query():
    import asyncio, scraper, stores
    st = [s for s in stores.scrapable(["carrefour"])][0]
    db.cache_set("carrefour|milk", {"store": "carrefour", "query": "milk", "url": "u",
                                    "candidates": [{"title": "Milk 1L", "price": 6.5}], "error": None})
    r = asyncio.run(scraper._search_one(None, st, "Milk", asyncio.Semaphore(1)))
    assert r["query"] == "Milk" and r["candidates"]


def test_photo_is_shrunk_before_sending():
    import io, photo
    from PIL import Image
    buf = io.BytesIO(); Image.new("RGB", (4000, 3000), "white").save(buf, "PNG")
    small, mime = photo.shrink(buf.getvalue(), "image/png")
    assert mime == "image/jpeg" and max(Image.open(io.BytesIO(small)).size) == 1280


def test_groq_vision_model_is_picked_from_its_list(monkeypatch):
    import photo, types, openai
    monkeypatch.setattr(photo, "_groq_vision", None); monkeypatch.setattr(photo, "GROQ_VISION_MODEL", "")
    class FakeClient:
        def __init__(self, **k):
            self.models = types.SimpleNamespace(list=lambda: [types.SimpleNamespace(id=i) for i in
                ("openai/gpt-oss-120b", "meta-llama/llama-5-scout-instruct", "whisper-large-v3")])
    monkeypatch.setattr(openai, "OpenAI", FakeClient)
    assert photo._groq_vision_model() == "meta-llama/llama-5-scout-instruct"


# ---------------- web demo, saved-price fallback, keep-awake ----------------
def test_saved_fallback_uses_closest_saved_search(monkeypatch):
    import asyncio
    import stores
    st = stores.ALL_STORES["carrefour"]
    db.cache_set("carrefour|almarai fresh milk 2 litre",
                 {"store": "carrefour", "query": "almarai fresh milk 2 litre", "url": "u",
                  "candidates": [{"text": "Almarai Milk 2L AED 12.75", "href": "https://c/1"}], "error": None})
    db.cache_set("carrefour|eggs 30 pcs", {"candidates": [{"text": "Eggs 30 AED 24.99", "href": "h"}]})

    async def refused(context, store, query, sem, cache_key):
        return {"store": store.key, "query": query, "url": None, "candidates": [],
                "error": "the store's bot protection refused this server (connection reset)"}
    monkeypatch.setattr(scraper, "_search_live", refused)
    r = asyncio.run(scraper._search_one(None, st, "milk 2 L", asyncio.Semaphore(1)))
    assert r["candidates"][0]["text"].startswith("Almarai") and r["error"] is None
    assert r["saved_query"] == "almarai fresh milk 2 litre" and r["saved_hours"] < 1
    assert scraper.HEALTH["carrefour"]["ok"] is False
    # nothing saved for this product: an honest "couldn't check"
    r = asyncio.run(scraper._search_one(None, st, "olive oil", asyncio.Semaphore(1)))
    assert r["candidates"] == [] and "refused" in r["error"]


def test_answer_says_which_prices_were_saved(monkeypatch):
    monkeypatch.setattr(llm, "chat_json", fake_chat_json)

    def search(queries, store_keys=None):
        out = fake_search(queries)
        for q in out:
            out[q]["carrefour"]["saved_hours"] = 5.2
        return out
    sent = []
    a = Agent(send=lambda p, t: sent.append(t), search_fn=search, parse_fn=fake_parse)
    a.handle("+971500000009", "milk eggs rice")
    assert any("Saved prices used for Carrefour (checked 5 h ago)" in m for m in sent)


def test_cloud_leaves_out_stores_without_a_delivery_area(monkeypatch):
    import stores
    monkeypatch.setattr(config, "IN_CLOUD", True)
    monkeypatch.setattr(stores, "saved_urls", lambda: {})
    assert [s.key for s in stores.ready(["carrefour", "talabat", "amazon", "careem"])] == ["carrefour", "amazon"]
    monkeypatch.setattr(config, "IN_CLOUD", False)
    assert [s.key for s in stores.ready(["carrefour", "talabat"])] == ["carrefour", "talabat"]


def test_keep_awake_hours_and_end_date(monkeypatch):
    import datetime as _dt
    from zoneinfo import ZoneInfo
    import keep_awake
    z = ZoneInfo("Asia/Dubai")
    monkeypatch.setattr(config, "AWAKE_FROM", 7)
    monkeypatch.setattr(config, "AWAKE_TO", 1)
    monkeypatch.setattr(config, "AWAKE_UNTIL", "2027-01-30")
    on = [h for h in range(24) if keep_awake.awake_now(_dt.datetime(2027, 1, 10, h, tzinfo=z))]
    assert on == [0] + list(range(7, 24))
    assert not keep_awake.awake_now(_dt.datetime(2027, 1, 31, 12, tzinfo=z))


def test_web_chat_runs_the_same_agent(monkeypatch):
    import time as _t
    import web_demo
    import whatsapp_app
    monkeypatch.setattr(llm, "parse_list", fake_parse)
    monkeypatch.setattr(llm, "chat_json", fake_chat_json)
    monkeypatch.setattr(web_demo._agent, "search_fn", lambda q, store_keys=None: fake_search(q))
    monkeypatch.setattr(config, "PUBLIC_BASE_URL", "https://wafir.example")
    twilio = []
    monkeypatch.setattr(whatsapp_app, "_client", lambda: twilio.append(1))
    c = whatsapp_app.app.test_client()
    page = c.get("/").get_data(as_text=True)
    assert "Wafir" in page and "__BASE__" not in page and "__GITHUB__" not in page
    assert c.get("/health").get_json()["agent"] == "Wafir"
    assert c.post("/api/chat", json={"uid": "12", "text": "hi"}).status_code == 400  # bad id
    jid = c.post("/api/chat", json={"uid": "1234567890", "text": "milk eggs rice"}).get_json()["job"]
    for _ in range(100):
        j = c.get(f"/api/chat/{jid}").get_json()
        if j["state"] == "done":
            break
        _t.sleep(0.05)
    assert j["state"] == "done"
    text = "\n".join(j["messages"])
    assert "Checking 3 items" in text and "cheapest cart" in text and "/basket/" in text
    assert any(s["step"] == "decide" for s in j["steps"])
    # follow-up on the same browser id uses the saved result
    jid = c.post("/api/chat", json={"uid": "1234567890", "text": "1"}).get_json()["job"]
    for _ in range(100):
        j = c.get(f"/api/chat/{jid}").get_json()
        if j["state"] == "done":
            break
        _t.sleep(0.05)
    assert j["messages"] and "Carrefour" in j["messages"][0]
    # family approval is WhatsApp-only, and nothing is ever sent by Twilio from the web demo
    jid = c.post("/api/chat", json={"uid": "1234567890", "text": "family 0501234567 Amna"}).get_json()["job"]
    assert "WhatsApp only" in c.get(f"/api/chat/{jid}").get_json()["messages"][0]
    assert twilio == []
    assert db.get_user("+9991234567890")["fuel_alerts"] == 0
    assert c.get("/api/stores").get_json()["stores"]


def test_web_demo_caps_long_lists(monkeypatch):
    import web_demo
    monkeypatch.setattr(config, "WEB_MAX_ITEMS", 2)
    monkeypatch.setattr(llm, "parse_list", fake_parse)
    job = {"messages": []}
    web_demo._tl.job = job
    try:
        p = web_demo._web_parse("milk eggs rice")
    finally:
        web_demo._tl.job = None
    assert len(p["items"]) == 2 and "up to 2 items" in job["messages"][0]


def test_blocked_pages_are_never_products_or_saved():
    assert scraper.is_block_text("Cloudflare Ray ID: a72 • Your IP: Click to reveal")
    assert scraper.clean_cards([{"text": "Cloudflare Ray ID: 1 Performance & security AED 1.00", "href": "h"}]) == []
    db.cache_set("lulu|eggs", {"candidates": [{"text": "Cloudflare Ray ID: a7 • Your IP 12.50", "href": "h"}]})
    assert db.cache_get("lulu|eggs", 72) is None and db.cache_near("lulu", ["eggs"], 72) is None
    db.purge_block_pages()
    assert db._one("SELECT COUNT(*) AS n FROM price_cache")["n"] == 0


def test_cloud_hands_blocked_stores_to_the_home_browser(monkeypatch):
    import threading
    import time as _t
    import home_browser
    monkeypatch.setattr(config, "IN_CLOUD", True)
    monkeypatch.setattr(config, "SEARCH_DEADLINE", 20)
    monkeypatch.setattr(home_browser, "online", lambda: True)
    monkeypatch.setattr(db, "is_postgres", lambda: False)
    monkeypatch.setattr(home_browser, "home_stores", lambda keys: [k for k in keys if k in ("carrefour", "lulu")])

    async def cloud_own(queries, store_keys, fresh=False):  # the cloud reads Amazon itself
        return {q: {"amazon": {"candidates": [{"text": f"Amazon {q} AED 9.00", "url": "a"}], "error": None}}
                for q in queries}
    monkeypatch.setattr(scraper, "_search_all", cloud_own)

    def laptop():  # the home browser takes the job and saves what it read
        for _ in range(100):
            job = db.job_claim()
            if job:
                for q in __import__("json").loads(job["queries"]):
                    db.cache_set(f"carrefour|{q.lower()}", {"candidates": [{"text": f"Carrefour {q} AED 8.00", "url": "c"}]})
                db.job_finish(job["id"])
                return
            _t.sleep(0.05)
    t = threading.Thread(target=laptop)
    t.start()
    r = scraper.search_all(["milk 2 L"], ["carrefour", "lulu", "amazon"])
    t.join()
    assert r["milk 2 L"]["amazon"]["candidates"]
    assert r["milk 2 L"]["carrefour"]["home_live"] is True
    assert r["milk 2 L"]["lulu"]["candidates"] == [] and r["milk 2 L"]["lulu"]["error"] == "no products found"


def test_reply_language_and_bulk_packs(monkeypatch):
    import agent as agent_mod
    import matcher
    monkeypatch.setattr(config, "FORCE_LANGUAGE", "")
    assert agent_mod.reply_language("Almarai laban 2 litre, white bread", "ar") == "en"
    assert agent_mod.reply_language("حليب ٢ لتر", "ar") == "ar"
    monkeypatch.setattr(config, "FORCE_LANGUAGE", "en")
    assert agent_mod.reply_language("حليب ٢ لتر", "ar") == "en"
    monkeypatch.setattr(llm, "chat_json", lambda *a, **k: {"matches": [
        {"store": "amazon", "id": 0, "product": "Altar Bread", "price": 131.0, "packs": 1}]})
    res = {"amazon": {"candidates": [{"text": 'Altar Bread - 1 1/8" White - 1000/Container AED 131.00', "url": "u"}]}}
    assert matcher.match_item({"name": "white bread", "qty": 1, "size": ""}, res) == {}
