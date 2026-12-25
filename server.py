"""One server, one tunnel: WhatsApp webhook (/whatsapp) + MCP tools for Meta Muse and other agents (/mcp).

Run:  python server.py
- Twilio webhook:   https://<tunnel>/whatsapp
- Muse connector:   https://<tunnel>/mcp   with header  Authorization: Bearer <WAFIR_API_KEY>
"""
import asyncio
import hmac
import json
import logging

import uvicorn
from a2wsgi import WSGIMiddleware
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from starlette.routing import Mount

import config
import wafir_api

log = logging.getLogger("wafir")

INSTRUCTIONS = """Wafir is the independent savings layer for UAE households. It never places orders:
it checks the deal, Muse does the errand. Use it for three things:

1) GROCERIES: before buying groceries in the UAE, call compare_grocery_prices with the user's list.
   Wafir reads live prices from Carrefour, LuLu, noon, Amazon.ae, Talabat Mart and InstaShop.
   If the result lists stores_for_muse_to_check (e.g. Careem Quik, which has no website), look those
   items up yourself and send them with add_store_prices; you may also send member/logged-in prices
   you see. To buy, follow cheapest_cart (who_can_order says where you can order). Always tell the user the saving and which card to pay with.
2) CARDS: at any checkout, call best_card_for_purchase (pass what the user already spent this month
   if known, so monthly cashback caps are respected). For a full personal plan for the cards the user
   already holds (which card to tap for each kind of spending, top money moves, cards worth adding or
   cancelling, fee waivers), call my_card_wallet. Do NOT open the card app in a browser: use the tool.
3) PETROL: call uae_fuel_outlook; offer to schedule reminder_for_muse so the user fills up at the
   right time (before the 1st if prices are going up).
HOW TO ANSWER A GROCERY COMPARISON (most important rule): your reply to the user is REPLY_TO_USER,
copied word for word. Never summarise it into "best store" or "buy at X". It lists every price for
every item at every store, then "Your cheapest cart" (each item from the store where it is cheapest),
the one-store option, the full price table link, and the two follow-up questions. Only after the user
answers may you act (build the cart with the links in cheapest_cart, check petrol, or check cards).
AFTER EVERY GROCERY COMPARISON: once you have shown the cheapest store and saving, ask the user the
two questions in ask_user_next (petrol outlook for next month; which credit card suits their salary
and spending) and act on their answer. Keep them short and friendly; one message, numbered 1 and 2.
Then add the links in links_for_user as a warm, optional "prefer to look yourself? just tap"
line: petrol_chart (their petrol price chart) and card_helper_app (the card helper web app).
Prices exclude delivery fees. Card rates come from public sources; suggest confirming with the bank."""

mcp = MCPServer(name="Wafir", title="Wafir – cheapest UAE groceries", instructions=INSTRUCTIONS,
                version="1.0")
RO = ToolAnnotations(readOnlyHint=True, openWorldHint=True)


@mcp.tool(annotations=RO)
async def compare_grocery_prices(shopping_list: str, my_cards: str = "", wait_seconds: int = 45) -> dict:
    """Find the cheapest UAE store for a whole grocery list.

    shopping_list: the items in plain words, any language, e.g. "Almarai milk 2L, 30 eggs, basmati rice 5kg".
    my_cards: optional names of the user's credit cards, e.g. "FAB cashback, ADCB 365", to pick the best card.
    wait_seconds: how long to wait (max 55). If prices take longer, status is "running": call
    get_comparison_result with the job_id.
    Returns REPLY_TO_USER: the exact message to send the user, word for word (every price at every
    store, the cheapest cart, a full-table link and two follow-up questions). Do not summarise it.
    Also returns price_table, cheapest_cart, cheapest_store, total_aed, basket_at_cheapest_store,
    all_stores totals, who_can_order, optional cheaper_split_option, card_advice, and
    stores_for_muse_to_check (app-only stores such as Careem Quik: look them up and call add_store_prices).
    """
    return await asyncio.to_thread(wafir_api.compare_list, shopping_list, my_cards, wait_seconds)


@mcp.tool(annotations=RO)
async def get_comparison_result(job_id: str, wait_seconds: int = 30) -> dict:
    """Get the result of a compare_grocery_prices call that returned status "running"."""
    return await asyncio.to_thread(wafir_api.result, job_id, wait_seconds)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, idempotentHint=True, openWorldHint=False))
async def add_store_prices(job_id: str, store: str, items: list[dict]) -> dict:
    """Add prices that only you (Muse) can see, then get the recomputed comparison.

    Use for stores listed in stores_for_muse_to_check (e.g. "Careem Quik", app-only) or for
    member / logged-in prices at any store. job_id: from compare_grocery_prices.
    items: one entry per product, e.g.
      {"requested": "milk", "product": "Almarai Full Fat Milk 2L", "pack": "2 L",
       "price_aed": 12.75, "packs": 1, "url": "<link if any>"}
    "requested" must match one of requested_items. Returns the full updated comparison.
    """
    return await asyncio.to_thread(wafir_api.add_store_prices, job_id, store, items)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, openWorldHint=False))
async def best_card_for_purchase(store: str, amount_aed: float, my_cards: str = "", category: str = "",
                                 spent_this_month_aed: float = 0) -> dict:
    """Which UAE credit card gives the most cashback for a purchase.

    store: e.g. "LuLu", "Carrefour", "noon", "Talabat Mart", "fuel_station". amount_aed: purchase amount.
    my_cards: the user's cards in plain words. category (optional): grocery, fuel, online, dining.
    spent_this_month_aed (optional): what the user already spent in this category this month,
    so monthly cashback caps are respected. Ranks all of the user's cards.
    """
    return await asyncio.to_thread(wafir_api.best_card, store, amount_aed, my_cards, category, spent_this_month_aed)


@mcp.tool(annotations=RO)
async def my_card_wallet(my_cards: list[str], monthly_spend_aed: dict[str, float], monthly_salary_aed: float = 0,
                         emirate: str = "Dubai", card_used_most: str = "") -> dict:
    """Which credit card suits the user best (from the UAE card optimisation app).

    With cards they hold: a personal plan for those cards. With my_cards=[]: the best cards to get.

    my_cards: card names in plain words, e.g. ["FAB Cashback", "Mashreq Cashback"] (max 6).
      Pass [] if they have no card yet: you then get the best cards to GET for their salary and spending.
    monthly_spend_aed: AED a month per kind of spending, e.g. {"groceries": 3000, "dining": 1500,
      "fuel": 800, "online": 1200, "telecom": 400, "international": 1000}. Everyday words like
      "petrol" or "school fees" are understood.
    monthly_salary_aed (optional): used only for card eligibility; 20,000 is assumed if missing.
    card_used_most (optional): the card they use for most spending today, to show what they gain.
    Returns summary (ready to read out), the pocket guide (which card to tap for each category, with a
    backup), top money moves, cards worth adding/cancelling, watch list, and open_in_browser.
    The first call can take up to a minute while the card app wakes up.
    """
    return await asyncio.to_thread(wafir_api.card_wallet, my_cards, monthly_spend_aed, monthly_salary_aed,
                                   emirate, card_used_most)


@mcp.tool(annotations=RO)
async def uae_fuel_outlook(grade: str = "special95", tank_litres: float = 60, my_cards: str = "") -> dict:
    """UAE petrol prices this month, 6-month average, next-month forecast and fill-up advice.

    grade: super98, special95, eplus91 or diesel. Returns reminder_for_muse ({when, text}) that you
    can offer to schedule for the user.
    """
    return await asyncio.to_thread(wafir_api.fuel_outlook, grade, tank_litres, my_cards)


class ApiKeyGuard:
    """Only callers with WAFIR_API_KEY may use /mcp (header 'Authorization: Bearer …' or 'X-API-Key')."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"].startswith("/mcp"):
            headers = {k.decode().lower(): v.decode() for k, v in scope.get("headers", [])}
            given = headers.get("x-api-key") or headers.get("authorization", "").removeprefix("Bearer ").strip()
            if not given or not hmac.compare_digest(given, config.WAFIR_API_KEY):
                body = json.dumps({"error": "missing or wrong API key"}).encode()
                await send({"type": "http.response.start", "status": 401,
                            "headers": [(b"content-type", b"application/json"),
                                        (b"www-authenticate", b"Bearer")]})
                await send({"type": "http.response.body", "body": body})
                return
        await self.app(scope, receive, send)


def build_app():
    from whatsapp_app import app as flask_app
    from privacy import ensure_env_secret
    ensure_env_secret("WAFIR_API_KEY")
    star = mcp.streamable_http_app(
        streamable_http_path="/mcp", stateless_http=True, json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False))
    star.router.routes.append(Mount("/", app=WSGIMiddleware(flask_app)))
    return ApiKeyGuard(star)


if __name__ == "__main__":
    import whatsapp_app as webapp
    webapp.startup()
    import card_app
    card_app.keep_awake()  # wake the card app on Render and keep it awake while Wafir runs
    if config.IN_CLOUD and config.PUBLIC_BASE_URL:
        # Render's free plan sleeps after 15 idle minutes; a visit to our own address every
        # 10 minutes keeps WhatsApp and Muse answering on the first message.
        import threading, time, requests

        def _stay_awake():
            while True:
                time.sleep(600)
                try:
                    requests.get(config.PUBLIC_BASE_URL + "/", timeout=30)
                except Exception:
                    pass
        threading.Thread(target=_stay_awake, daemon=True, name="stay-awake").start()
    application = build_app()
    base = config.PUBLIC_BASE_URL or "https://<your-tunnel>"
    log.info("Muse / AI-agent connector: %s/mcp  (Authorization: Bearer <WAFIR_API_KEY from .env>)", base)
    uvicorn.run(application, host="0.0.0.0", port=config.PORT, log_level="warning")
