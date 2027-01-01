"""The public home page: a live chat with Wafir (same agent as WhatsApp) plus links to every part."""

HOME = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Wafir: cheapest groceries, petrol forecast and best credit card for Dubai families</title>
<meta name="description" content="Wafir is an AI agent for Dubai households. Send a grocery list by text, voice note or photo and it reads live prices from UAE store websites, builds the cheapest basket, forecasts next month's petrol price and picks the best credit card.">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Playfair+Display:ital,wght@0,600;0,700;1,600&family=DM+Sans:wght@400;500;700&display=swap" rel="stylesheet">
<style>
:root{color-scheme:light dark;--bg:light-dark(#fbfaff,#151026);--tint:light-dark(#f2ebff,#221a3d);--card:light-dark(#ffffff,#1d1633);--ink:light-dark(#1b1340,#f3effc);--soft:light-dark(#4a4466,#c9c2e0);--line:light-dark(#e4dcf5,#352b55);--teal:light-dark(#00838a,#3fd0d6);--purple:light-dark(#7d2ae8,#b48cff);--mag:light-dark(#c2187a,#ff7ac2);--chat:light-dark(#efe7dd,#1a2321);--me:light-dark(#d8f7c9,#1f4a2e);--them:light-dark(#ffffff,#26302d);--amber:light-dark(#9a5b00,#ffc266)}
*{box-sizing:border-box;min-width:0}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 "DM Sans",system-ui,sans-serif;overflow-x:clip}
h1,h2{font-family:"Playfair Display",Georgia,serif;font-weight:600;line-height:1.05;margin:0}
h2{font-size:clamp(28px,4vw,40px)}
a{color:var(--purple)}
.wrap{max-width:1240px;margin:0 auto;padding:0 20px}
button{font:inherit;cursor:pointer}
button:focus-visible,a:focus-visible,input:focus-visible{outline:3px solid var(--purple);outline-offset:2px}
.hero{background:linear-gradient(180deg,var(--tint),var(--bg));padding:36px 0 48px}
.hero .wrap{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,460px);gap:44px;align-items:start}
.hero h1{font-size:clamp(44px,6vw,68px)}
.hero h1 i{background:linear-gradient(90deg,#0097a0,#7d2ae8 55%,#d62f9a);-webkit-background-clip:text;background-clip:text;color:transparent}
.lead{font-size:18px;color:var(--soft);max-width:34em;margin:14px 0 20px}
.jump{display:none;margin:0 0 18px;min-height:48px;padding:12px 20px;border-radius:999px;background:#1fa855;color:#fff;font-weight:700;text-decoration:none;text-align:center}
@media(max-width:900px){.jump{display:block}}
.three{display:grid;gap:10px;margin:0 0 22px;padding:0;list-style:none}
.three li{display:flex;gap:12px;align-items:flex-start;background:var(--card);border:1px solid var(--line);border-radius:16px;padding:12px 14px}
.three b{display:block}.three span{color:var(--soft);font-size:15px}
.ic{flex:none;width:38px;height:38px;border-radius:50%;display:grid;place-items:center;font-size:19px;background:var(--tint)}
.lbl{font-weight:700;margin:18px 0 8px}
.chips{display:flex;flex-wrap:wrap;gap:8px}
.chips button{min-height:44px;padding:8px 16px;border-radius:999px;border:2px solid var(--line);background:var(--card);color:var(--ink);font-weight:600;text-align:left}
.chips button:hover{border-color:var(--purple)}
.chips button:disabled{opacity:.45;cursor:default}
.note{font-size:14px;color:var(--soft);margin-top:16px}
.live-dot{display:inline-block;width:9px;height:9px;border-radius:50%;background:#19b36b;margin-right:6px;box-shadow:0 0 0 3px color-mix(in srgb,#19b36b 25%,transparent)}
.phone{background:var(--chat);border:12px solid #1b1340;border-radius:44px;height:min(760px,86vh);display:flex;flex-direction:column;overflow:hidden;box-shadow:0 30px 70px rgba(27,19,64,.25);position:sticky;top:16px}
.bar{display:flex;align-items:center;gap:12px;padding:14px 18px;background:light-dark(#f6f0e8,#16201d);border-bottom:1px solid var(--line)}
.dot{width:40px;height:40px;border-radius:50%;background:linear-gradient(135deg,#00c4cc,#7d2ae8);display:grid;place-items:center;color:#fff;font-weight:700}
.bar b{display:block}.bar small{color:var(--soft)}
#chat{flex:1;overflow-y:auto;padding:16px 12px;display:flex;flex-direction:column;gap:9px}
.msg{max-width:90%;padding:9px 13px;border-radius:16px;font-size:14.5px;line-height:1.45;white-space:pre-wrap;overflow-wrap:anywhere;animation:pop .2s ease-out}
.me{align-self:flex-end;background:var(--me);border-bottom-right-radius:4px}
.them{align-self:flex-start;background:var(--them);border-bottom-left-radius:4px}
.msg a{word-break:break-all}
.msg img{display:block;max-width:220px;max-height:220px;border-radius:10px}
.work{align-self:flex-start;max-width:92%;background:color-mix(in srgb,var(--them) 70%,transparent);border:1px dashed var(--line);border-radius:14px;padding:8px 12px;font-size:13px;color:var(--soft)}
.work summary{cursor:pointer;font-weight:700;color:var(--ink);list-style:none}
.work summary::-webkit-details-marker{display:none}
.work ol{margin:6px 0 0;padding-left:18px}
.work li{margin:2px 0}
.work .t{color:var(--teal);font-weight:700}
.spin{display:inline-block;width:12px;height:12px;border:2px solid var(--line);border-top-color:var(--purple);border-radius:50%;animation:sp 0.8s linear infinite;margin-right:6px;vertical-align:-1px}
.empty{margin:auto;text-align:center;color:var(--soft);font-size:15px;padding:20px}
.quick{display:flex;gap:6px;overflow-x:auto;padding:8px 10px 0;background:light-dark(#f6f0e8,#16201d)}
.quick button{flex:none;min-height:36px;padding:4px 12px;border-radius:999px;border:1px solid var(--line);background:var(--card);color:var(--ink);font-size:13.5px;font-weight:600}
.quick:empty{display:none}
.comp{display:flex;gap:8px;padding:10px;background:light-dark(#f6f0e8,#16201d);align-items:center}
.comp input[type=text]{flex:1;min-height:46px;border-radius:999px;border:1px solid var(--line);background:var(--card);color:var(--ink);padding:0 16px;font:inherit}
.rb{flex:none;width:46px;height:46px;border-radius:50%;border:none;display:grid;place-items:center;font-size:19px;background:var(--card);color:var(--ink);border:1px solid var(--line)}
.rb.send{background:#1fa855;color:#fff;border:none}
.rb.rec{background:var(--mag);color:#fff;border:none;animation:pulse 1s infinite}
.rb:disabled{opacity:.5;cursor:default}
@keyframes pop{from{opacity:0;transform:translateY(6px)}to{opacity:1;transform:none}}
@keyframes sp{to{transform:rotate(360deg)}}
@keyframes pulse{50%{opacity:.6}}
@media(max-width:900px){.hero .wrap{grid-template-columns:minmax(0,1fr)}.phone{height:680px;position:static}}
.band{padding:52px 0}.band.alt{background:var(--tint)}
.band p.sub{color:var(--soft);max-width:44em;margin:10px 0 26px}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:18px}
.box{background:var(--card);border:1px solid var(--line);border-radius:22px;padding:22px;display:flex;flex-direction:column;gap:10px}
.box h3{margin:0;font-size:19px}.box p{margin:0;color:var(--soft)}
.go{margin-top:auto;display:inline-flex;align-items:center;justify-content:center;min-height:46px;padding:10px 18px;border-radius:999px;background:var(--purple);color:#fff;text-decoration:none;font-weight:700;align-self:flex-start}
.tag{align-self:flex-start;font-size:13px;font-weight:700;padding:4px 12px;border-radius:999px;background:color-mix(in srgb,var(--teal) 16%,transparent);color:var(--teal)}
@media(max-width:1000px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:560px){.grid{grid-template-columns:minmax(0,1fr)}}
table.st{width:100%;border-collapse:collapse;background:var(--card);border-radius:18px;overflow:hidden;border:1px solid var(--line)}
.st th,.st td{padding:12px 14px;text-align:left;border-top:1px solid var(--line);vertical-align:top}
.st th{background:var(--tint);border-top:none;font-size:14px}
.ok{color:var(--teal);font-weight:700}.warn{color:var(--amber);font-weight:700}.mute{color:var(--soft)}
.steps{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:14px;counter-reset:s}
.steps div{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:18px}
.steps b{display:block;font-size:17px;margin-bottom:6px}
.steps b::before{counter-increment:s;content:counter(s);display:inline-grid;place-items:center;width:30px;height:30px;border-radius:50%;background:var(--purple);color:#fff;font-size:14px;margin-right:8px}
.steps p{margin:0;color:var(--soft);font-size:15px}
@media(max-width:960px){.steps{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}}
@media(max-width:520px){.steps{grid-template-columns:minmax(0,1fr)}}
.facts{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}
@media(max-width:760px){.facts{grid-template-columns:minmax(0,1fr)}}
.facts ul{margin:0;padding-left:20px;color:var(--soft)}.facts li{margin:5px 0}
code{background:var(--tint);padding:1px 6px;border-radius:6px;font-size:.92em}
footer{padding:28px 0 40px;color:var(--soft);font-size:14px}
</style>
</head>
<body>

<section class="hero">
 <div class="wrap">
  <div>
   <h1><i>Wafir</i></h1>
   <p class="lead">An AI agent that helps Dubai families spend less. Send a shopping list the way you like: typed, as a voice note, or as a photo of a list on paper. Wafir reads live prices on UAE store websites and answers with the cheapest basket.</p>
   <a class="jump" href="#phone">💬 Chat with Wafir now</a>
   <ul class="three">
    <li><span class="ic">🛒</span><div><b>Cheapest grocery basket</b><span>Every item's price at every store, fairly compared per kg, litre or piece, then the cheapest cart.</span></div></li>
    <li><span class="ic">⛽</span><div><b>Next month's petrol price</b><span>A forecast from the oil price, checked against Khaleej Times, Gulf News and UAE government sources.</span></div></li>
    <li><span class="ic">💳</span><div><b>The best credit card for you</b><span>Which card to use for each kind of spending, for your salary and your spending.</span></div></li>
   </ul>
   <p class="lbl">Try it now, in the chat</p>
   <div class="chips" id="examples">
    <button data-t="milk 2L, eggs 30, basmati rice 5kg">🛒 milk 2L, eggs 30, basmati rice 5kg</button>
    <button data-t="Almarai laban 2 litre, white bread, sugar 2 kg, sunflower oil 1.8 litre">🛒 laban, bread, sugar, oil</button>
    <button data-t="petrol">⛽ Petrol next month</button>
    <button data-t="4">💳 Which card suits me?</button>
   </div>
   <p class="note"><span class="live-dot"></span>This is the real agent, not a recording. It opens the store websites while you wait, so a price check takes about 1 to 3 minutes on this free server. The web demo checks up to __MAX_ITEMS__ items at a time.</p>
  </div>
  <div class="phone" id="phone" aria-label="Chat with Wafir">
   <div class="bar"><div class="dot">W</div><div><b>Wafir</b><small id="sub">online · your money helper</small></div></div>
   <div id="chat" aria-live="polite"><p class="empty">Type a grocery list below, record a voice note 🎙️ or send a photo of a list 📷.<br>Or tap an example on the left.</p></div>
   <div class="quick" id="quick"></div>
   <form class="comp" id="comp" autocomplete="off">
    <button type="button" class="rb" id="cam" title="Photo of a shopping list" aria-label="Send a photo of a shopping list">📷</button>
    <input type="file" id="file" accept="image/*" hidden>
    <input type="text" id="txt" placeholder="e.g. milk 2L, eggs 30, rice 5kg" maxlength="700" aria-label="Your message">
    <button type="button" class="rb" id="mic" title="Record a voice note" aria-label="Record a voice note">🎙️</button>
    <button type="submit" class="rb send" id="send" aria-label="Send">➤</button>
   </form>
  </div>
 </div>
</section>

<section class="band">
 <div class="wrap">
  <h2>Stores, live right now</h2>
  <p class="sub">Carrefour, LuLu and noon refuse cloud servers, so Wafir splits the work: this cloud server reads the stores that open for it (Amazon.ae), and hands the others to Wafir's <b>home browser</b>, a browser on a home internet connection that shares Wafir's memory. If the home browser is offline, Wafir uses the latest saved prices and says how old they are.</p>
  <p id="homeline" class="note" style="font-size:15px;margin:-10px 0 18px"></p>
  <table class="st"><thead><tr><th>Store</th><th>How it is read right now</th><th>Latest saved prices</th></tr></thead><tbody id="stores"><tr><td colspan="3" class="mute">Loading…</td></tr></tbody></table>
  <p class="note">Careem Quik has no website: Meta's Muse, which partners with Careem, adds its prices through Wafir's Muse connector. Watch every agent step live on the <a href="/status">backend page</a>.</p>
 </div>
</section>

<section class="band alt">
 <div class="wrap">
  <h2>Every part, live</h2>
  <p class="sub">Everything below runs in the cloud on Render's free plan, with Supabase as Wafir's memory. A page that has been idle can take up to a minute to wake the first time.</p>
  <div class="grid">
   <div class="box"><span class="tag">Petrol</span><h3>Petrol chart and forecast</h3><p>Official UAE prices, the 6-month average, next month's forecast with its range, and the news articles it was checked against.</p><a class="go" href="/petrol?grade=special95" target="_blank" rel="noopener">Open the petrol chart</a></div>
   <div class="box"><span class="tag">Cards</span><h3>Card optimiser</h3><p>Enter your cards, salary and monthly spending: see which card to tap for each category and what you earn back a year.</p><a class="go" href="__CARD_APP__/" target="_blank" rel="noopener">Open the card app</a></div>
   <div class="box"><span class="tag">Backend</span><h3>Agent steps and memory</h3><p>Database counts, the AI models in use, and every step the agent takes, live. No phone numbers or personal data.</p><a class="go" href="/status" target="_blank" rel="noopener">Open the backend page</a></div>
   <div class="box"><span class="tag">Code</span><h3>Source code</h3><p>The full Python agent: WhatsApp webhook, Muse connector (MCP), store reader, price matcher, petrol model and card engine, with tests.</p><a class="go" href="__GITHUB__" target="_blank" rel="noopener">Open on GitHub</a></div>
  </div>
 </div>
</section>

<section class="band">
 <div class="wrap">
  <h2>Use it on WhatsApp too</h2>
  <p class="sub">Wafir's home is WhatsApp, where families already are. It uses Twilio's WhatsApp test number, so each phone joins once.</p>
  <div class="facts">
   <div class="box"><h3>1. Join the test number</h3><p>Send <b>join needle-family</b> to <b>+1 415 523 8886</b> on WhatsApp. (Twilio asks people to join again after 3 days.)</p></div>
   <div class="box"><h3>2. Send your list</h3><p>Type it, send a voice note in any language, or a photo of a handwritten list. Then reply <b>3</b> for petrol or <b>4</b> for cards. On WhatsApp a family member can also approve the shopping.</p></div>
  </div>
 </div>
</section>

<section class="band alt">
 <div class="wrap">
  <h2>How the agent works</h2>
  <p class="sub">Every message goes through the same steps, with a time limit so an answer always arrives. The chat above shows each step as it happens.</p>
  <div class="steps">
   <div><b>Understand</b><p>An AI model (Groq, with Gemini as backup) turns "2L milk" into milk, 2 litres. Voice notes go through Whisper; photos through a vision model.</p></div>
   <div><b>Search</b><p>A real browser opens each store's search page and reads every product box and price on it.</p></div>
   <div><b>Match</b><p>The AI picks the comparable product at each store. Any price that isn't on the page is rejected.</p></div>
   <div><b>Compare</b><p>Prices become per kg, litre or piece; packs are added if one is too small. Then the cheapest cart and the best single store.</p></div>
   <div><b>Follow up</b><p>It offers next month's petrol forecast and the best card for your salary and spending.</p></div>
  </div>
 </div>
</section>

<section class="band">
 <div class="wrap">
  <h2>What runs where</h2>
  <div class="facts" style="margin-top:20px">
   <div class="box"><h3>This prototype, at $0 a month</h3><ul>
    <li>Cloud brain, home browser: stores that block cloud servers are read by a browser on a home connection, through the shared database.</li>
    <li>One Python service on Render's free plan (512 MB, 0.1 CPU) serves this page, the WhatsApp webhook, the Muse connector and the petrol chart.</li>
    <li>Supabase (PostgreSQL) is the shared memory: users, saved lists, store prices and UAE fuel history.</li>
    <li>Free AI: Groq (gpt-oss, Whisper) with Gemini as automatic backup.</li>
    <li>The small server opens one store at a time, so answers take 1 to 3 minutes. A paid plan ($7 a month) makes it several times faster.</li>
   </ul></div>
   <div class="box"><h3>Privacy</h3><ul>
    <li>Phone numbers are stored only scrambled (HMAC) and encrypted; this web chat uses a random id instead.</li>
    <li>Wafir never asks for card numbers, only card names.</li>
    <li>It never places orders: it checks the deal and gives links; you or Muse do the buying.</li>
    <li>Secrets live in the server's settings, never in the code.</li>
   </ul></div>
  </div>
 </div>
</section>

<footer><div class="wrap">Wafir · Best Societal AI Agent entry, Create AI Agents Championship (Dubai Chamber of Digital Economy) · Built by Devinder Kaur Padam · <a href="__GITHUB__">Source code</a> · <a href="/status">Backend</a></div></footer>

<script>
(() => {
const chat = document.getElementById('chat'), quick = document.getElementById('quick');
const txt = document.getElementById('txt'), form = document.getElementById('comp');
const mic = document.getElementById('mic'), cam = document.getElementById('cam'), file = document.getElementById('file');
const sendBtn = document.getElementById('send'), sub = document.getElementById('sub');
let uid = null;
try { uid = localStorage.getItem('wafir_uid'); } catch (e) {}
if (!uid || !/^\d{10}$/.test(uid)) {
  uid = String(Math.floor(1e9 + Math.random() * 9e9));
  try { localStorage.setItem('wafir_uid', uid); } catch (e) {}
}
let busy = false;
fetch('/api/wake', {method: 'POST'}).catch(() => {});

function esc(s) { return s.replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c])); }
function fmt(s) {
  let h = esc(s);
  h = h.replace(/(https?:\/\/[^\s<]+[^\s<.,;:!?)\]])/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');
  h = h.replace(/(^|[\s(])\*([^*\n]+)\*/g, '$1<b>$2</b>');
  return h;
}
function clearEmpty() { const e = chat.querySelector('.empty'); if (e) e.remove(); }
function bubble(kind, html) {
  clearEmpty();
  const d = document.createElement('div');
  d.className = 'msg ' + kind; d.innerHTML = html;
  chat.appendChild(d); chat.scrollTop = chat.scrollHeight; return d;
}
function setBusy(b) {
  busy = b;
  [sendBtn, mic, cam].forEach(x => x.disabled = b);
  document.querySelectorAll('#examples button, #quick button').forEach(x => x.disabled = b);
  sub.textContent = b ? 'working…' : 'online · your money helper';
}
function setQuick(list) {
  quick.innerHTML = '';
  list.forEach(([label, t]) => {
    const b = document.createElement('button'); b.type = 'button'; b.textContent = label;
    b.onclick = () => { if (!busy) say(t); };
    quick.appendChild(b);
  });
}
function quickAfter(messages) {
  const all = messages.join('\n');
  if (/\/basket\//.test(all)) return setQuick([['1 · One-store details','1'],['2 · Shopping links','2'],['3 · ⛽ Petrol next month','3'],['4 · 💳 Best card for me','4']]);
  if (/salary 25000/.test(all) || /Let's find the card/i.test(all))
    return setQuick([['Use an example: salary 25,000, no card yet','salary 25000, groceries 3000, dining 1500, fuel 800, online 1200, bills 900, cards none'],
                     ['Example with my cards','salary 30000, groceries 3000, dining 1500, fuel 600, online 1200, cards FAB Cashback, Mashreq Cashback']]);
  setQuick([['🛒 Try a grocery list','milk 2L, eggs 30, basmati rice 5kg'],['⛽ Petrol next month','petrol'],['💳 Which card suits me?','4']]);
}
async function say(text) {
  text = (text || '').trim();
  if (!text || busy) return;
  bubble('me', fmt(text));
  txt.value = '';
  setBusy(true);
  let jid;
  try {
    const r = await fetch('/api/chat', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({uid, text})});
    const j = await r.json();
    if (!r.ok) { bubble('them', '⚠️ ' + esc(j.error || 'Please try again.')); setBusy(false); return; }
    jid = j.job;
  } catch (e) { bubble('them', '⚠️ I can\'t reach the server. Please check your connection and try again.'); setBusy(false); return; }
  await follow(jid);
  setBusy(false);
}
async function follow(jid) {
  const work = document.createElement('details');
  work.className = 'work'; work.open = true;
  work.innerHTML = '<summary><span class="spin"></span><span class="s">Wafir is working…</span></summary><ol></ol>';
  clearEmpty(); chat.appendChild(work); chat.scrollTop = chat.scrollHeight;
  const ol = work.querySelector('ol'), sum = work.querySelector('.s');
  let seenS = 0, seenM = 0, misses = 0, last = [], first = null;
  const t0 = Date.now();
  while (true) {
    await new Promise(r => setTimeout(r, 1500));
    let j;
    try {
      const r = await fetch('/api/chat/' + jid);
      j = await r.json();
      if (!r.ok) { bubble('them', '⚠️ ' + esc(j.error || 'Please send it again.')); break; }
      misses = 0;
    } catch (e) { if (++misses > 20) { bubble('them', '⚠️ Lost the connection. Please send it again.'); break; } continue; }
    for (; seenS < j.steps.length; seenS++) {
      const s = j.steps[seenS];
      const li = document.createElement('li');
      li.innerHTML = '<span class="t">' + esc(s.label) + '</span> · ' + esc(s.detail);
      ol.appendChild(li);
    }
    for (; seenM < j.messages.length; seenM++) {
      const d = bubble('them', fmt(j.messages[seenM]));
      if (!first) first = d;
      chat.appendChild(work);  // the live steps stay at the bottom while Wafir works
    }
    last = j.messages;
    const secs = Math.round((Date.now() - t0) / 1000);
    sum.textContent = j.state === 'done' ? ('Agent steps (' + j.steps.length + ') · ' + j.seconds + ' s · tap to see')
                                         : ('Wafir is working… ' + secs + ' s');
    chat.scrollTop = chat.scrollHeight;
    if (j.state === 'done') break;
    if (secs > 600) { bubble('them', '⚠️ This is taking too long. Please try again in a few minutes.'); break; }
  }
  const sp = work.querySelector('.spin'); if (sp) sp.remove();
  if (!ol.children.length) work.remove();
  else { work.open = false; if (first) chat.insertBefore(work, first); }
  quickAfter(last);
  chat.scrollTop = chat.scrollHeight;
}
form.addEventListener('submit', e => { e.preventDefault(); say(txt.value); });
document.getElementById('examples').addEventListener('click', e => { const b = e.target.closest('button'); if (b) { say(b.dataset.t); document.querySelector('.phone').scrollIntoView({behavior: 'smooth', block: 'nearest'}); } });
quickAfter([]);

// photo of a list
cam.onclick = () => { if (!busy) file.click(); };
file.onchange = async () => {
  const f = file.files[0]; file.value = '';
  if (!f) return;
  const url = URL.createObjectURL(f);
  bubble('me', '<img alt="Photo of a shopping list" src="' + url + '">');
  setBusy(true);
  const t = bubble('them', '📷 Reading your list…');
  try {
    const fd = new FormData(); fd.append('file', f);
    const r = await fetch('/api/photo', {method: 'POST', body: fd}); const j = await r.json();
    if (!r.ok) { t.innerHTML = '⚠️ ' + esc(j.error || 'Please try again.'); setBusy(false); return; }
    t.innerHTML = '📷 I read: “' + esc(j.text) + '”';
    setBusy(false); sayQuiet(j.text);
  } catch (e) { t.innerHTML = '⚠️ Upload failed. Please try again.'; setBusy(false); }
};
// voice note
let rec = null, chunks = [], started = 0, stopTimer = null;
mic.onclick = async () => {
  if (rec && rec.state === 'recording') { rec.stop(); return; }
  if (busy) return;
  if (!navigator.mediaDevices || !window.MediaRecorder) { bubble('them', '⚠️ This browser can\'t record voice notes. Try Chrome, Edge or Safari, or type your list.'); return; }
  try {
    const stream = await navigator.mediaDevices.getUserMedia({audio: true});
    const type = ['audio/webm', 'audio/mp4', 'audio/ogg'].find(t => MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(t)) || '';
    rec = type ? new MediaRecorder(stream, {mimeType: type}) : new MediaRecorder(stream);
    chunks = [];
    rec.ondataavailable = e => { if (e.data.size) chunks.push(e.data); };
    rec.onstop = async () => {
      clearTimeout(stopTimer);
      stream.getTracks().forEach(t => t.stop());
      mic.classList.remove('rec'); mic.textContent = '🎙️';
      const secs = Math.max(1, Math.round((Date.now() - started) / 1000));
      const blob = new Blob(chunks, {type: rec.mimeType || 'audio/webm'});
      bubble('me', '▶︎ Voice note · 0:' + String(secs).padStart(2, '0'));
      setBusy(true);
      const t = bubble('them', '🎙️ Listening to your voice note…');
      try {
        const fd = new FormData(); fd.append('file', blob, 'voice' + (blob.type.includes('mp4') ? '.m4a' : blob.type.includes('ogg') ? '.ogg' : '.webm'));
        const r = await fetch('/api/voice', {method: 'POST', body: fd}); const j = await r.json();
        if (!r.ok) { t.innerHTML = '⚠️ ' + esc(j.error || 'Please try again.'); setBusy(false); return; }
        t.innerHTML = '🎙️ I heard: “' + esc(j.text) + '”';
        setBusy(false); sayQuiet(j.text);
      } catch (e) { t.innerHTML = '⚠️ Upload failed. Please try again.'; setBusy(false); }
    };
    rec.start(); started = Date.now();
    mic.classList.add('rec'); mic.textContent = '■';
    sub.textContent = 'recording… tap ■ to send';
    stopTimer = setTimeout(() => { if (rec.state === 'recording') rec.stop(); }, 30000);
  } catch (e) { bubble('them', '⚠️ I need permission to use the microphone. Or just type your list.'); }
};
// send a transcript or photo text without repeating it as the user's bubble
async function sayQuiet(text) {
  if (busy) return;
  setBusy(true);
  try {
    const r = await fetch('/api/chat', {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({uid, text})});
    const j = await r.json();
    if (!r.ok) { bubble('them', '⚠️ ' + esc(j.error || 'Please try again.')); setBusy(false); return; }
    await follow(j.job);
  } catch (e) { bubble('them', '⚠️ I can\'t reach the server. Please try again.'); }
  setBusy(false);
}

// store status table
async function stores() {
  try {
    const j = await (await fetch('/api/stores')).json();
    const rows = j.stores.map(s => {
      let live = '<span class="mute">Not checked since the server started</span>';
      if (s.home) live = '<span class="ok">🏠 Read live by the home browser</span>';
      else
      if (s.live === true) live = '<span class="ok">✓ Opened live</span> <span class="mute">' + s.checked_min_ago + ' min ago</span>';
      if (s.live === false) live = '<span class="warn">Refused this server</span> <span class="mute">' + s.checked_min_ago + ' min ago · uses saved prices</span>';
      const saved = s.saved_hours_ago == null ? '<span class="mute">none yet</span>' : (s.saved_hours_ago < 1 ? 'under an hour ago' : (s.saved_hours_ago < 48 ? Math.round(s.saved_hours_ago) + ' h ago' : Math.round(s.saved_hours_ago / 24) + ' days ago'));
      return '<tr><td><b>' + esc(s.store) + '</b></td><td>' + live + '</td><td>' + saved + '</td></tr>';
    });
    const h = j.home || {};
    document.getElementById('homeline').innerHTML = h.online
      ? '<span class="live-dot"></span><b>Home browser online</b> · Carrefour, LuLu and noon are read live'
      : '<b>Home browser offline</b>' + (h.last_seen_min != null ? ' (last seen ' + h.last_seen_min + ' min ago)' : '') + ' · those stores use the latest saved prices';
    document.getElementById('stores').innerHTML = rows.join('') || '<tr><td colspan="3">No stores set.</td></tr>';
  } catch (e) {}
}
stores(); setInterval(stores, 60000);
})();
</script>
</body>
</html>
"""
