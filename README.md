# Wafir — the UAE shopping agent that works for the shopper, not the store

Send a grocery list on WhatsApp (text or **voice note**, any language). Wafir checks live prices at
**Carrefour, LuLu, noon, Amazon.ae, Talabat Mart, InstaShop and Careem Quik**, replies with **one clear answer**
(cheapest store, how much you save, which of *your* cards to pay with) and can ask a **family
member to approve** before anything is bought. It also sends **monthly petrol alerts** with a
next-month forecast.

Cost: **AED 0**. It uses a Twilio trial with the WhatsApp sandbox, free AI from Groq (with NVIDIA and Gemini
as automatic backups), free voice transcription, and a free Cloudflare tunnel.

## Try it now

**Live prototype: https://wafir-c738.onrender.com**

- **In the browser:** the home page has a live chat with the same agent that runs on WhatsApp.
  Type a grocery list, record a voice note or send a photo of a handwritten list, and watch each
  agent step (understand → search each store → match → compare → answer). Then tap 3 for next
  month's petrol price or 4 for the best credit card. A price check takes 1–3 minutes on the free server.
- **On WhatsApp:** send `join needle-family` to **+1 415 523 8886** once, then send your list.
- **Petrol chart:** https://wafir-c738.onrender.com/petrol · **Backend and live agent steps:** https://wafir-c738.onrender.com/status
- **Card optimiser:** https://uae-credit-card-intelligence.onrender.com

How the cloud prototype stays honest and free:
- Render's free plan sleeps when idle. `keep_awake.py` keeps it awake 07:00–01:00 Dubai time (within the
  750 free hours a month shared by all free services), and `.github/workflows/wake.yml` wakes it each morning.
- Carrefour and noon refuse many cloud servers. The cloud reads them over HTTP/1.1 first; if they still
  refuse, it uses the latest prices saved to the shared Supabase memory (by the laptop's daily
  `refresh_prices.bat`, scheduled with `schedule_refresh.bat`) and says in the answer how old they are.

---

## What's inside

| File | What it does |
|---|---|
| `server.py` | **Start here.** One server: WhatsApp webhook at `/whatsapp` + tools for Meta Muse / AI agents at `/mcp` |
| `wafir_api.py` | Wafir's engine as clean JSON for other agents (compare, card, fuel) |
| `whatsapp_app.py` | WhatsApp webhook (Twilio) + daily petrol-alert scheduler |
| `agent.py` | The conversation brain: lists, family approval, cards, petrol, "again" |
| `scraper.py` | Opens each store's search page in a real browser and reads every product box (no fragile selectors) |
| `matcher.py` | LLM picks the comparable product per store; **any price not found on the page is rejected** |
| `compare.py` | Cheapest single store, fair savings (same items only), 2-store split if it saves ≥ AED 10 and ≥ 8% |
| `cards.py` + `data/cards.json` | Card optimizer: cashback by category, merchant bonuses (e.g. 7% at LuLu), monthly caps |
| `fuel.py` + `data/fuel_history.json` | Official 2025–26 UAE fuel prices, Brent-based forecast, alerts, auto-updates each month |
| `llm.py` | AI layer with automatic failover: Groq → NVIDIA → Gemini |
| `ai_check.py` | Tests each AI key and shows which ones work |
| `voice.py` | Voice notes → text: Groq Whisper first, local faster-whisper as backup |
| `cli.py` | Test everything in the terminal without WhatsApp |
| `web_demo.py` + `web_pages.py` | The public home page: a live browser chat with the same agent, voice notes and photos |
| `price_refresh.py` | Daily price refresh (laptop) and store health checks (cloud) |
| `keep_awake.py` | Keeps the free cloud server awake in daytime hours, within the free allowance |
| `tests/` | 67 offline tests (run `python -m pytest -q`) |

---

## Setup on your Windows laptop (≈ 20 minutes)

### 1. Unzip and install
Unzip into `C:\better than busy\wafir-agent` and double-click **`start.bat`**.
First run installs everything, then opens `.env` in Notepad for your keys.

### 2. Fill in `.env`
- **AI keys** (add at least one; more = safer demo):
  - `GROQ_API_KEY`: console.groq.com → API Keys → Create (starts `gsk_`). Main AI + voice notes.
  - `GEMINI_API_KEY`: aistudio.google.com/apikey → Create API key. Backup.
  - `NVIDIA_API_KEY`: optional (build.nvidia.com).
  Then run `python ai_check.py`. It shows which ones work and the order Wafir will use them in.
- **TWILIO_ACCOUNT_SID / TWILIO_AUTH_TOKEN**: Twilio Console home page.
- **TWILIO_WHATSAPP_FROM**: Console → Messaging → Try it out → *Send a WhatsApp message*.
  Keep the format `whatsapp:+14155238886`.

Save, close Notepad, and run `start.bat` again. You should see
`Wafir is running on http://localhost:5000`.

### 3. Test in the terminal first (no WhatsApp yet)
Open a second terminal in the folder:
```
.venv\Scripts\activate
python ai_check.py
python cli.py doctor
python cli.py compare "Almarai milk 2 litre, 30 eggs, India Gate basmati rice 5 kg"
python cli.py fuel
python cli.py card --store lulu --amount 250 --cards "FAB cashback, lulu 247"
python cli.py chat
```
`doctor` shows which stores return live prices **on your network**. If one says FAIL:
set `HEADLESS=false` (you'll see the browser) and/or `BROWSER_CHANNEL=chrome` in `.env`, then
retry. If it still fails, remove it from `STORES`.

### 4. Connect WhatsApp
1. Install the tunnel once: `winget install --id Cloudflare.cloudflared`
2. Double-click **`tunnel.bat`** and copy the `https://xxxx.trycloudflare.com` address.
3. Put the same address in `.env` as `PUBLIC_BASE_URL=https://xxxx.trycloudflare.com` (no slash at
   the end) and restart `start.bat`. With `TWILIO_VALIDATE=1`, Wafir only accepts messages that are
   genuinely signed by Twilio. Twilio signs the exact address, so this must match.
4. Twilio Console → Messaging → Try it out → WhatsApp → **Sandbox settings** →
   *When a message comes in*: `https://xxxx.trycloudflare.com/whatsapp` (method POST) → Save.
5. On your phone, send the sandbox **join code** (e.g. `join happy-tiger`) to the sandbox number.
6. Send **hi**.

> The tunnel address changes each time you restart `tunnel.bat`. Update it in **both** Twilio and
> `PUBLIC_BASE_URL`. If messages get no reply, the log line "Rejected a webhook call" means the
> two don't match. Open http://localhost:5000 to see the webhook address Wafir expects.
> Anyone who should receive messages (e.g. the family approver) must also send the join code first.

---

## Things to say on WhatsApp

| You send | Wafir does |
|---|---|
| `milk 2 litre, 30 eggs, basmati rice 5kg` or a voice note | Compares all stores, replies with the cheapest |
| `1` | Item-by-item details + prices elsewhere |
| `2` | Sends the list to your family approver (or sends you the product links) |
| `family 0501234567 Amna` | Amna approves each order with **YES / NO** |
| `cards FAB cashback, ADCB 365, lulu 247` | Saves your cards; every answer says which to use |
| `again` | Re-checks your last list at today's prices |
| `petrol` | This month's prices, 6-month average, forecast, best card for fuel |
| `grade 98` · `tank 70` | Your petrol type and tank size |
| `alerts off` / `alerts on` | Monthly petrol alerts |

---

## Test plan for today

1. `python cli.py doctor`: note which stores work.
2. Compare a real 5–10 item list. Open 2–3 product links and confirm the prices match the site.
3. WhatsApp: text list → `1` → `family …` (use a second phone) → `2` → reply `YES` from the second phone.
4. Send the same list as an **Arabic voice note**.
5. `petrol` and `cards …`.
6. **Head-to-head with Meta Muse:** send the same 10-item list to Muse on WhatsApp and
   screenshot both answers. Compare whether Muse checked Amazon.ae, Spinneys and Union Coop,
   and whether it showed the saving.

---

## Stores and how each one is read

| Store | Type | How Wafir gets the price | Muse partner (Muse can order there) |
|---|---|---|---|
| Carrefour | Supermarket | Store search page | ✅ |
| LuLu | Hypermarket | Store search page | ✅ |
| noon | Marketplace | Store search page | ✅ |
| Amazon.ae | Marketplace | Store search page | ❌ (send links) |
| Talabat Mart | Quick commerce | Your area's Talabat Mart page + its search box | ❌ (send links) |
| InstaShop | Quick commerce | Your area's InstaShop page + its search box | ❌ (send links) |
| Careem Quik | Quick commerce | App-only, no website. **Muse looks it up** and sends prices back to Wafir | ✅ |

**Set your delivery area once** (quick-commerce prices and stock depend on it):
`python cli.py setup-browser` opens Chrome with one tab per store. Set your area in each tab. For
Talabat, open *talabat mart*; for InstaShop, open the supermarket you want compared. Press Enter
in the terminal and Wafir saves those pages. Your choices, cookies and any logins are remembered
in `data/browser_profile`. Run `python cli.py doctor` afterwards.

## Wafir + Meta Muse: the savings layer for 3 segments

Wafir doesn't compete with Muse. **Muse does the errand; Wafir makes sure it's the best deal.**
Wafir never places orders. It's the neutral calculator Muse calls first.

| Segment | Wafir does | Muse does |
|---|---|---|
| 🛒 Groceries | Compares 6 websites, including stores that aren't Muse partners (Amazon.ae, Talabat Mart, InstaShop); finds the cheapest store or split; checks every price against the real page | Looks up Careem Quik (app-only) and any member prices, sends them with `add_store_prices`, then orders at the winner |
| 💳 Cards | Picks the best card for any purchase and counts what's already spent toward monthly cashback caps | Asks at checkout, then pays with the right card |
| ⛽ Petrol | Official prices, 6-month average, next-month forecast | Schedules the `reminder_for_muse` ("fill up before the 1st") |

Wafir exposes 5 tools at `https://<your tunnel>/mcp` (MCP, streamable HTTP), protected by
`WAFIR_API_KEY` (created in `.env` on first run):
- `compare_grocery_prices`: cheapest store, saving, product links, split, best card, `stores_for_muse_to_check`
- `add_store_prices`: Muse adds prices only it can see (Careem Quik, member prices); Wafir recomputes
- `get_comparison_result`: for comparisons that take longer than ~50 s
- `best_card_for_purchase`: ranks the user's cards, respects monthly caps, shows the best card in the market
- `uae_fuel_outlook`: prices, forecast, fill-up advice and a ready-made reminder

**Option A: Custom connector (today, for testing)**
1. Run `start.bat` and `tunnel.bat`. Check http://localhost:5000 shows Wafir.
2. In Muse, type: *"Create a custom connector to my MCP server at https://xxxx.trycloudflare.com/mcp.
   It uses a Bearer token."* When Muse shows its **secure key prompt**, paste `WAFIR_API_KEY` from
   `.env`. Never type it into the chat itself.
3. Then: *"Before you order groceries, pay, or fill up petrol, always check with Wafir first."*
4. Demo prompt: *"Find where milk 2L, 30 eggs and basmati rice 5kg are cheapest, including Careem
   Quik, tell me which card to use, and order from the cheapest store."*

Notes: Meta doesn't review custom connectors. Muse runs in Meta's cloud, so it can only reach Wafir
through the tunnel, and only while your laptop is on. If Muse in the UAE won't create custom
connectors yet, try muse.ai on the web, or use Option B.

**Option B: Official listing (to make it big)**
Submit at muse.ai/platform. Meta reviews connectors for functional, security and legal
requirements, and approved ones appear in every user's Settings → Connectors. You'll need a
permanent address (not a changing tunnel) and a privacy policy.

The same `/mcp` address also works with Claude, ChatGPT and other agents that support MCP.

## Settings you may want to change (`.env`)
| Setting | What it does |
|---|---|
| `PRICE_MAX_AGE_DAYS=3` | Re-use scraped prices for 3 days. Lower it (e.g. `1`) for fresher prices on demo day |
| `COLLECT_LIVE=0` | No browser at all: answer only from saved prices (useful as a demo fallback) |
| `BROWSER_HEADLESS=0` + `BROWSER_CHANNEL=chrome` | Uses your real Chrome, visibly: blocked least often |
| `SPLIT_MIN_EXTRA_SAVING_AED=10` | Only suggest 2 stores if it saves at least this much |
| `DATABASE_URL` | Empty = local SQLite file. A Supabase Postgres URL (Project → Connect → URI, add `?sslmode=require`) stores everything in the cloud |
| `PHONE_HASH_SALT` | Phone numbers are stored only scrambled + encrypted. Empty = created for you on first run. Keep it safe |

## How the petrol forecast works
The UAE sets next month's price from this month's global oil prices. Wafir learns the
relationship between each month's average **Brent** price (Yahoo Finance, Stooq backup) and the
next month's official UAE price, then applies it to Brent so far this month. Confidence goes from
low (before the 10th), to medium, to high (after the 20th). Around the **26th** it alerts
subscribers: "fill up before the 1st" or "wait if you can". When the official prices come out
(last days of the month), it reads them from news snippets and broadcasts them. Each number
must appear in the source text, or it's discarded.
Fill missing past months: `python cli.py fuel --backfill`.

## Honest limits (fix before the final demo)
- **Store websites change and some block bots.** That's why there's no hard-coded layout. Run
  `doctor` before every demo.
- **Quick-commerce prices depend on your area**: re-run `setup-browser` if you move area. Careem
  Quik is only included when Muse sends its prices (it has no website).
- **WhatsApp 24-hour rule:** Wafir can only message people who wrote to it in the last 24 hours,
  unless you use an approved message template (needs a paid WhatsApp sender). In testing,
  message the bot first and petrol alerts will arrive.
- **Card rates** come from bank pages and comparison sites (sources in `data/cards.json`,
  checked 17 Dec 2026). Banks change terms, so confirm each figure on the bank's Key Facts
  Statement. Whether noon or Amazon purchases count as "grocery" depends on the card;
  Wafir treats them as "online".
- **Delivery fees and minimum baskets** aren't added to totals yet.
- Wafir never pays on anyone's behalf. Family members check out using the links.

## Permanent address (ngrok) — set Twilio and Muse once

1. Sign up free at ngrok.com, copy your authtoken from the dashboard.
2. PowerShell: `winget install ngrok.ngrok` then `ngrok config add-authtoken <token>`
3. Run `ngrok http 5000` once and note the address (e.g. `https://xyz.ngrok-free.dev`). It never changes.
4. `.env`: `PUBLIC_BASE_URL=https://xyz.ngrok-free.dev`
5. Twilio sandbox webhook: `https://xyz.ngrok-free.dev/whatsapp` · Muse connector: `https://xyz.ngrok-free.dev/mcp`
6. Every day after: double-click `start_wafir.bat`.
