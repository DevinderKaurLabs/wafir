"""Wafir's brain: turns one incoming WhatsApp message into replies.

Kept free of Flask/Twilio so it can be tested from the command line (cli.py) and in tests.
"""
import logging
import re
import traceback

import cards as cardmod
import compare
import config
import db
import fuel
import llm
import matcher
import messages
import scraper
from stores import ALL_STORES, ready, store_name

log = logging.getLogger("wafir")

YES = {"yes", "y", "ok", "okay", "approve", "approved", "sure", "نعم", "ايوه", "أيوه", "موافق", "تمام",
       "haan", "ha", "han", "ji", "👍", "✅"}
NO = {"no", "n", "not now", "decline", "لا", "nahi", "na", "👎", "❌"}
HELP_WORDS = {"help", "hi", "hello", "hey", "start", "menu", "salam", "salaam", "مرحبا", "السلام عليكم",
              "مساعدة", "join"}
FUEL_WORDS = {"petrol", "fuel", "diesel", "بترول", "بنزين", "وقود", "petrol price", "fuel price"}
AGAIN_WORDS = {"again", "same", "same as last week", "repeat", "reorder", "same list", "نفس", "نفس القائمة"}
GRADE_MAP = {"98": "super98", "super": "super98", "95": "special95", "special": "special95",
             "91": "eplus91", "e-plus": "eplus91", "eplus": "eplus91", "diesel": "diesel"}


def normalize_phone(raw):
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return None
    if digits.startswith("00"):
        digits = digits[2:]
    elif digits.startswith("05") and len(digits) == 10:
        digits = "971" + digits[1:]
    elif digits.startswith("5") and len(digits) == 9:
        digits = "971" + digits
    return "+" + digits if len(digits) >= 10 else None


def attach_card(plan, card_ids):
    """Add the best card for the cheapest store to the plan."""
    plan["card"] = None
    best = plan.get("best")
    if not best:
        return plan
    amount = plan["per_store"][best]["total"]
    category = ALL_STORES[best].card_category if best in ALL_STORES else "grocery"
    mine = cardmod.best_card(card_ids, best, category, amount)
    if mine:
        plan["card"] = dict(mine, mine=True)
    else:
        market = cardmod.best_in_market(best, category, amount)
        plan["card"] = dict(market, mine=False) if market else None
    return plan


NON_LATIN_LANGS = {"ar", "ur", "hi", "ml", "ta", "te", "bn", "fa", "ru", "zh", "ja", "ko", "th", "ne", "si", "gu",
                   "mr", "kn", "pa", "ps", "he", "el", "uk"}


def reply_language(text, guessed):
    """The language to answer in. A list typed in English letters is answered in English, even
    when it names Arabic foods ("laban", "labneh", "khubz") the model may take for Arabic."""
    if config.FORCE_LANGUAGE:
        return config.FORCE_LANGUAGE
    g = (guessed or "").lower()[:2]
    if g in NON_LATIN_LANGS and not re.search(r"[^\x00-\u024F\s\d\W]", text or ""):
        return "en"
    return g or None


class Agent:
    def __init__(self, send, search_fn=None, match_fn=None, parse_fn=None, transcribe_fn=None):
        self.send = send
        self.search_fn = search_fn or scraper.search_all
        self.match_fn = match_fn or matcher.match_item
        self.parse_fn = parse_fn or llm.parse_list
        self.transcribe_fn = transcribe_fn
        self.photo_fn = None

    # ---------- helpers ----------
    def reply(self, user, text):
        self.send(user["phone"], messages.localize(text, user.get("lang")))

    # ---------- entry point ----------
    def handle(self, phone, text="", media_url=None, media_type=None, profile_name=None):
        user = db.get_user(phone)
        if profile_name and not user.get("name"):
            db.update_user(phone, name=profile_name)
            user["name"] = profile_name
        try:
            from_voice = False
            if media_url and (media_type or "").startswith("audio"):
                text = self._voice(user, media_url)
                if not text:
                    return
                from_voice = True
            elif media_url and (media_type or "").startswith("image"):
                caption = (text or "").strip()
                text = self._photo(user, media_url, media_type)
                if not text:
                    return
                if caption:
                    text = f"{text}, {caption}"
            self._route(user, (text or "").strip(), from_voice)
        except llm.LLMNotConfigured as e:
            self.send(phone, f"⚠️ Setup needed: {e}")
        except llm.AllProvidersFailed as e:
            log.error(str(e))
            self.send(phone, "⏳ My AI helpers are busy right now. Please send your message again in a minute.")
        except Exception:
            log.error(traceback.format_exc())
            self.reply(user, "😕 Sorry, something went wrong on my side. Please send it again.")

    def _voice(self, user, media_url):
        if not self.transcribe_fn:
            import voice
            self.transcribe_fn = voice.transcribe_url
        self.reply(user, "🎙️ Listening to your voice note…")
        text, lang = self.transcribe_fn(media_url)
        if not text:
            self.reply(user, "I couldn't hear that clearly. Please try again or type your list.")
            return None
        if lang:
            db.update_user(user["phone"], lang=lang)
            user["lang"] = lang
        self.send(user["phone"], f"🎙️ I heard: “{text}”")
        return text

    def _photo(self, user, media_url, media_type):
        """A photo of a list (even handwritten on paper) becomes a typed list."""
        if not self.photo_fn:
            import photo
            self.photo_fn = lambda url: photo.read_list_from_url(url, media_type or "image/jpeg")
        self.reply(user, "📷 Reading your list…")
        text = self.photo_fn(media_url)
        if not text:
            self.reply(user, "I couldn't read a shopping list in that photo. Please try a clearer photo, "
                             "type the list, or send a voice note.")
            return None
        self.send(user["phone"], f"📷 I read: “{text}”")
        return text

    def _petrol(self, user):
        import agent_trace
        clock = agent_trace.Timer()
        fc = fuel.forecast_or_fallback()
        msg = fuel.fuel_message(user, fc=fc)
        news = (fc or {}).get("news") or {}
        agent_trace.step("petrol", f"forecast for {(fc or {}).get('for_month', '?')}: {(fc or {}).get('method', 'no data')}; "
                                   f"{len(news.get('articles') or [])} trusted article(s); {clock.s()} s")
        return msg

    def _card_check(self, user, text):
        import card_app
        import wafir_api
        salary, spend, cards = card_app.parse_chat_profile(text)
        if not spend:
            return self.reply(user, messages.CARD_ASK)
        self.reply(user, "⏳ Checking all UAE cards for you (up to a minute)…")
        import agent_trace
        clock = agent_trace.Timer()
        out = wafir_api.card_wallet(cards, spend, salary or 0)
        agent_trace.step("cards", f"card engine: {len(cards)} card(s), {len(spend)} spend categories → "
                                  + ("answer" if out.get("ok") else "no answer") + f" in {clock.s()} s")
        if not out.get("ok"):
            msg = out.get("what_to_do") or out.get("error", "Something went wrong.")
            if out.get("unknown_cards"):
                msg = f"I didn't recognise: {', '.join(out['unknown_cards'])}. Cards I know: {out.get('cards_the_app_knows', '')}"
            return self.reply(user, "😕 " + msg)
        return self.reply(user, out["summary"] + f"\n\n👉 Open your card helper to see it all and try other numbers: {out['open_in_browser']}")

    def _route(self, user, text, from_voice=False):
        phone = user["phone"]
        low = text.lower().strip(" .!?")

        # Family member answering an approval request
        pend = db.waiting_for_family(phone)
        if pend and (low in YES or low in NO):
            return self._family_answer(user, pend, approved=low in YES)

        if not low or low in HELP_WORDS:
            return self.reply(user, messages.HELP + "\n" + messages.links_line())
        if low in FUEL_WORDS:
            return self.reply(user, self._petrol(user))
        if low in ("alerts off", "stop alerts", "petrol alerts off", "fuel alerts off"):
            db.update_user(phone, fuel_alerts=0)
            return self.reply(user, "🔕 Petrol alerts are off. Send *alerts on* to turn them back on.")
        if low in ("alerts on", "petrol alerts on", "fuel alerts on"):
            db.update_user(phone, fuel_alerts=1)
            return self.reply(user, "🔔 Petrol alerts are on. I'll message you before prices change each month.")
        m = re.match(r"^(grade|petrol type|fuel type)\s+(.+)$", low)
        if m:
            g = GRADE_MAP.get(m.group(2).strip())
            if not g:
                return self.reply(user, "Please send: grade 98, grade 95, grade 91 or grade diesel.")
            db.update_user(phone, fuel_grade=g)
            return self.reply(user, f"✅ Saved: {fuel.GRADES[g]}.")
        m = re.match(r"^tank\s+(\d{2,3})", low)
        if m:
            db.update_user(phone, tank_litres=float(m.group(1)))
            return self.reply(user, f"✅ Saved: {m.group(1)} litre tank.")
        if re.match(r"^(family|عائلة|العائلة)\b", low):
            return self._set_family(user, text)
        if re.match(r"^(cards?|my cards?|بطاقات|بطاقة)\b", low):
            return self._set_cards(user, text)
        if low in ("1", "details", "detail", "تفاصيل"):
            return self.reply(user, messages.details(user.get("last_result") or {"best": None}))
        if low in ("2", "send", "links", "approve", "ارسل"):
            return self._send_for_approval(user)
        if low in ("3", "petrol next month"):
            return self.reply(user, self._petrol(user))
        if low in ("4", "best card", "which card", "card check"):
            return self.reply(user, messages.CARD_ASK)
        if re.match(r"^(salary|income|راتب)\b", low):
            return self._card_check(user, text)
        if low in AGAIN_WORDS:
            last = db.last_list(phone)
            if not last:
                return self.reply(user, "I don't have an earlier list for you yet. Send me your list first.")
            return self._run_list(user, last["items"], last["raw"])

        # Otherwise: a shopping list
        clock = __import__("agent_trace").Timer()
        parsed = self.parse_fn(text)
        if parsed.get("is_list"):
            __import__("agent_trace").step("understand", f"{len(parsed.get('items') or [])} items via "
                                     f"{llm.last_used() or 'AI'} in {clock.s()} s: "
                                     + ", ".join(it.get("search", "") for it in parsed.get("items") or []))
        lang = reply_language(text, parsed.get("language"))
        if lang and not from_voice:  # Whisper's language guess wins for voice
            db.update_user(phone, lang=lang)
            user["lang"] = lang
        if not parsed.get("is_list"):
            return self.reply(user, messages.HELP)
        return self._run_list(user, parsed["items"], text)

    # ---------- grocery comparison ----------
    def compare_items(self, user, items):
        queries = [it["search"] for it in items]
        results = self.search_fn(queries)
        offers = [self.match_fn(it, results.get(it["search"], {})) for it in items]
        import agent_trace
        for it, off in zip(items, offers):
            res = results.get(it["search"], {})
            parts = []
            for s, r in res.items():
                c = r.get("candidates") or []
                if s in off:
                    parts.append(f"{s} ✓ {off[s]['product'][:40]} AED {off[s]['line_total']:.2f}")
                elif c:
                    parts.append(f"{s} ✗ none of {len(c)} boxes fits (first: '{c[0]['text'][:70]}')")
            if parts:
                agent_trace.step("match", f"{it['name']}: " + " | ".join(parts))
        plan = compare.build_plan(items, offers)
        plan["scrape_errors"] = {s: r.get("error") for q in results.values() for s, r in q.items()
                                 if r.get("error")}
        plan["stores_searched"] = sorted({s for q in results.values() for s in q})
        saved = {}
        for q in results.values():
            for s, r in q.items():
                if r.get("saved_hours") is not None:
                    saved[s] = max(saved.get(s, 0), r["saved_hours"])
        plan["saved_prices"] = saved
        plan["home_checked"] = sorted({s for q in results.values() for s, r in q.items() if r.get("home_live")})
        attach_card(plan, user.get("cards") or [])
        import basket_page
        plan["basket_id"] = basket_page.save(plan)
        return plan

    def _run_list(self, user, items, raw):
        n = len(items)
        names = [s.name for s in scraper.check_stores(config.STORES)]
        self.reply(user, f"⏳ Checking {n} item{'s' if n > 1 else ''} in {len(names)} stores "
                         f"({', '.join(names)}). This takes 1–2 minutes…")
        import agent_trace as trace
        clock = trace.Timer()
        plan = self.compare_items(user, items)
        cart, total = messages.cheapest_cart(plan)
        trace.step("decide", f"cheapest cart AED {total:.2f} across {len(cart)} store(s), "
                             f"{len(plan.get('stores_searched') or [])} stores compared, {clock.s()} s in all")
        db.save_list(user["phone"], items, raw)
        db.update_user(user["phone"], last_result=plan)
        trace.step("memory", f"saved list and result for user {__import__('privacy').hid(user['phone'])[:6]}… "
                             f"({'Supabase Postgres' if db.is_postgres() else 'local database'})")
        user["last_result"] = plan
        self.reply(user, messages.summary(plan, user.get("family_name")))
        return plan

    # ---------- family approval ----------
    def _set_family(self, user, text):
        parts = re.split(r"\s+", text.strip(), maxsplit=1)
        rest = parts[1] if len(parts) > 1 else ""
        m = re.search(r"\+?[\d\s\-]{9,16}", rest)
        number = normalize_phone(m.group(0)) if m else None
        if not number:
            return self.reply(user, "Please send it like this: *family 0501234567 Amna*")
        name = (rest[:m.start()] + rest[m.end():]).strip() or "your family member"
        db.update_user(user["phone"], family_phone=number, family_name=name)
        self.reply(user, f"✅ {name} ({number}) will now approve your shopping before anything is bought.")
        elder = user.get("name") or user["phone"]
        self.send(number, f"👋 Hi {name}! {elder} added you on *Wafir*. When they send a shopping list, "
                          "I'll find the cheapest store and ask you to approve it here.")

    def _send_for_approval(self, user):
        plan = user.get("last_result")
        if not plan or not plan.get("best"):
            return self.reply(user, "Send me your shopping list first, then reply 2.")
        if user.get("family_phone"):
            elder = user.get("name") or user["phone"]
            db.create_pending(user["phone"], user["family_phone"], plan["best"])
            self.send(user["family_phone"], messages.family_request(plan, elder))
            return self.reply(user, f"📨 Sent to {user.get('family_name')}. I'll tell you when they reply.")
        return self.reply(user, messages.shopping_links(
            plan, "🛍️ Build your cheapest cart. Tap each link to add it:"))

    def _family_answer(self, family_user, pend, approved):
        db.set_pending(pend["id"], "approved" if approved else "declined")
        elder = db.get_user(pend["elder_phone"])
        fam_name = elder.get("family_name") or "Your family"
        if approved:
            self.send(family_user["phone"], "✅ Approved. Tap the links above to add each item to the cart "
                                            "and check out.")
            self.reply(elder, f"✅ {fam_name} approved your order from {store_name(pend['summary'])}. "
                              "They will order it for you.")
        else:
            self.send(family_user["phone"], "Okay, declined. I've let them know.")
            self.reply(elder, f"ℹ️ {fam_name} said not now for this order.")

    # ---------- cards ----------
    def _set_cards(self, user, text):
        found = cardmod.find_cards(text)
        if found:
            db.update_user(user["phone"], cards=found)
            names = ", ".join(cardmod.card_names(found))
            return self.reply(user, f"💳 Saved your cards: {names}.\nI'll tell you which one to use each time.")
        known = ", ".join(c["name"] for c in cardmod.catalog().values())
        current = ", ".join(cardmod.card_names(user.get("cards") or [])) or "none yet"
        return self.reply(user, f"💳 Your cards: {current}.\nSend e.g. *cards FAB cashback, ADCB 365*.\n"
                                f"Cards I know: {known}")
