"""/status: a live view of the backend (database, AI models, recent agent steps). No personal data."""
import html
import os
import time

import agent_trace
import config
import db
import llm


def data():
    chain = []
    for p in llm.providers():
        resting = p.resting_until > time.time()
        chain.append({"model": p.label, "state": "resting" if resting else "ready"})
    up = int(time.time() - agent_trace.STARTED)
    return {
        "host": "Render cloud" if config.IN_CLOUD else "local server",
        "commit": (os.getenv("RENDER_GIT_COMMIT") or "")[:7],
        "uptime": f"{up // 3600} h {up % 3600 // 60} min",
        "database": "Supabase Postgres" if db.is_postgres() else "local SQLite file",
        "database_note": db.FALLBACK_REASON,
        "memory": db.stats(),
        "ai_models": chain, "last_model": llm.last_used(),
        "stores": config.STORES, "price_memory_hours": config.CACHE_HOURS,
        "store_status": __import__("price_refresh").store_status(),
        "steps": [{"time": time.strftime("%H:%M:%S", time.localtime(e["t"])), "step": e["step"],
                   "detail": e["detail"]} for e in agent_trace.recent()],
    }


def render():
    d = data()
    e = html.escape
    m = d["memory"]
    tiles = "".join(f"<div class=t><b>{e(str(v if v is not None else '–'))}</b><span>{e(k.replace('_', ' '))}</span></div>"
                    for k, v in m.items())
    models = "".join(f"<li><b>{e(x['model'])}</b> <i class={e(x['state'])}>{e(x['state'])}</i></li>" for x in d["ai_models"])
    rows = "".join(f"<tr><td>{e(s['time'])}</td><td class=s>{e(s['step'])}</td><td>{e(s['detail'])}</td></tr>"
                   for s in d["steps"]) or "<tr><td colspan=3>No agent steps yet. Send Wafir a list on WhatsApp.</td></tr>"
    return f"""<!DOCTYPE html><html lang=en><head><meta charset=utf-8><meta name=viewport content="width=device-width,initial-scale=1">
<meta http-equiv=refresh content=5><title>Wafir backend status</title><style>
body{{margin:0;font:15px/1.5 system-ui,sans-serif;background:#f5f0ff;color:#1b1340}}
header{{background:#1b1340;color:#fbfaff;padding:22px 24px}}h1{{margin:0;font:600 28px Georgia,serif}}
header p{{margin:6px 0 0;color:#d9cff5}}main{{max-width:1100px;margin:0 auto;padding:20px}}
.g{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin-bottom:18px}}
.t{{background:#fff;border-radius:16px;padding:14px 16px}}.t b{{display:block;font-size:26px;color:#7d2ae8}}
.t span{{color:#4a4466}}.c{{background:#fff;border-radius:16px;padding:16px 18px;margin-bottom:18px}}
h2{{margin:0 0 10px;font-size:18px}}ul{{margin:0;padding-left:18px}}i.ready{{color:#00838a}}i.resting{{color:#c2187a}}
table{{width:100%;border-collapse:collapse}}td{{padding:8px 6px;border-top:1px solid #e4dcf5;vertical-align:top}}
td.s{{font-weight:700;color:#7d2ae8;white-space:nowrap}}td:first-child{{color:#6b6585;white-space:nowrap}}</style></head><body>
<header><h1>Wafir backend</h1><p>Running on {e(d['host'])}{(' · version ' + e(d['commit'])) if d['commit'] else ''} · up {e(d['uptime'])} · refreshes every 5 s</p></header>
<main><div class=g><div class=t><b>{e(d['database'])}</b><span>agent memory</span></div>{tiles}</div>
{('<div class=c style="border:2px solid #c2187a"><b>' + e(d['database_note']) + '</b></div>') if d['database_note'] else ''}
<div class=c><h2>AI models, in order of use</h2><ul>{models}</ul><p>Last answer from: <b>{e(d['last_model'] or '–')}</b></p></div>
<div class=c><h2>Stores: last live check from this server</h2><ul>{"".join(
    f"<li><b>{e(x['store'])}</b>: " + ("not checked since start" if x['live'] is None else
    ("opened live" if x['live'] else "refused this server, uses saved prices") + f" ({x['checked_min_ago']} min ago)")
    + (f" · saved prices {x['saved_hours_ago']:g} h old" if x['saved_hours_ago'] is not None else "") + "</li>"
    for x in d['store_status'])}</ul></div>
<div class=c><h2>Live agent steps</h2><table>{rows}</table></div>
<p style="color:#6b6585">Stores: {e(', '.join(d['stores']))}. Prices are remembered for {d['price_memory_hours']:g} hours and shared by every user. No phone numbers or personal data are shown here.</p>
</main></body></html>"""
