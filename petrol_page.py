"""The petrol dashboard page (served at /petrol). Self-contained: no external scripts, works offline."""

PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Wafir · UAE petrol prices</title>
<style>
:root{--surface:#ffffff;--page:#f4eee3;--ink:#13284a;--ink2:#5a6b84;--grid:#ece5d8;--axis:#c9bfae;
--navy:#13284a;--beige:#efe6d6;--sky:#dceaf7;--skyline:#a9c8ea;--fcol:#eaf2fb;
--s1:#2a62a8;--s2:#b5732e;--band:rgba(181,115,46,.16);--mean:#8c8577;--good:#1f7a4d;--bad:#b32d2e}
@media (prefers-color-scheme: dark){:root{--surface:#12233f;--page:#0b1830;--ink:#f1ece2;--ink2:#a8b4c8;
--grid:#22375a;--axis:#3a5078;--navy:#081226;--beige:#d9ccb4;--sky:#1d3a63;--skyline:#2f5689;--fcol:#173057;
--s1:#5b9be0;--s2:#d08a3c;--band:rgba(208,138,60,.32);--mean:#9aa6b8;--good:#4fc77f;--bad:#ef7b6f}}
*{box-sizing:border-box}body{margin:0;background:var(--page);color:var(--ink);
font:15px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
.hero{background:var(--navy);color:#fff;padding:22px 16px 72px}
.hero .in{max-width:980px;margin:0 auto}.brand{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--skyline);margin-bottom:6px}
.wrap{max-width:980px;margin:-60px auto 0;padding:0 16px 40px}
h1{font-size:24px;margin:0 0 4px;color:#fff}.sub{color:var(--beige);margin:0}
.filters{display:flex;gap:6px;flex-wrap:wrap;margin:0 0 14px}
.filters button{border:1px solid var(--skyline);background:var(--surface);color:var(--ink);border-radius:999px;
padding:7px 15px;font:inherit;cursor:pointer;box-shadow:0 1px 2px rgba(19,40,74,.08)}
.filters button:hover{background:var(--sky)}
.filters button[aria-pressed=true]{background:var(--sky);color:var(--ink);border-color:var(--s1);font-weight:600}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin-bottom:14px}
.tile{background:var(--surface);border-radius:14px;padding:13px 15px;border-top:3px solid var(--skyline);
box-shadow:0 1px 3px rgba(19,40,74,.07)}
.tile .k{color:var(--ink2);font-size:13px}.tile .v{font-size:24px;font-weight:650;margin-top:2px}
.tile .n{color:var(--ink2);font-size:13px;margin-top:2px}
.card{background:var(--surface);border-radius:14px;padding:14px 8px 6px;box-shadow:0 1px 3px rgba(19,40,74,.07)}
.legend{display:flex;gap:16px;flex-wrap:wrap;padding:0 8px 6px;color:var(--ink2);font-size:13px}
.legend i{display:inline-block;vertical-align:middle;margin-right:6px}
svg{display:block;width:100%;height:auto}
.tip{position:fixed;pointer-events:none;background:var(--ink);color:var(--surface);padding:6px 9px;border-radius:8px;
font-size:13px;opacity:0;transition:opacity .08s;white-space:nowrap;z-index:5}
.advice.up{color:var(--bad)}.advice.down{color:var(--good)}
details{margin-top:14px;background:var(--surface);border-radius:14px;padding:10px 14px;box-shadow:0 1px 3px rgba(19,40,74,.07)}
summary{cursor:pointer;color:var(--ink2)}table{border-collapse:collapse;width:100%;margin-top:8px;font-size:14px}
td,th{text-align:left;padding:5px 8px;border-bottom:1px solid var(--grid)}td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.foot{color:var(--ink2);font-size:12.5px;margin-top:12px}
.news{margin-top:14px;background:var(--surface);border-radius:14px;padding:12px 14px;box-shadow:0 1px 3px rgba(19,40,74,.07)}
.news h2{font-size:15px;margin:0 0 4px}.news .sum{margin:0 0 8px;color:var(--ink)}
.news ul{list-style:none;margin:0;padding:0}.news li{border-top:1px solid var(--grid);padding:8px 0}
.news a{color:var(--s1);text-decoration:none}.news .src{font-size:12px;color:var(--ink2)}
.news .dir{display:inline-block;font-size:11px;border-radius:999px;padding:1px 8px;margin-left:6px;background:var(--sky);color:var(--ink)}
</style></head><body>
<header class="hero"><div class="in"><div class="brand">Wafir · fuel</div>
<h1>UAE petrol prices</h1>
<p class="sub">Monthly price per litre, its average, and next month's forecast with a ±1 standard-deviation range.</p>
</div></header><div class="wrap">
<div class="filters" id="filters" role="group" aria-label="Fuel type"></div>
<div class="tiles" id="tiles"></div>
<div class="card">
  <div class="legend" id="legend"></div>
  <svg id="chart" role="img" aria-labelledby="chartTitle"><title id="chartTitle">Petrol price chart</title></svg>
</div>
<section class="news" id="news" hidden></section>
<details><summary>Show the numbers as a table</summary><table id="table"></table></details>
<p class="foot" id="foot"></p>
</div><div class="tip" id="tip"></div>
<script>
let D = __DATA__;
const $ = (id) => document.getElementById(id);
const aed = (v) => v == null ? "—" : "AED " + v.toFixed(2);
const NS = "http://www.w3.org/2000/svg";
function el(tag, attrs, parent, text){const e=document.createElementNS(NS,tag);for(const k in attrs)e.setAttribute(k,attrs[k]);
  if(text!=null)e.textContent=text;if(parent)parent.appendChild(e);return e;}

function filters(){const f=$("filters");f.innerHTML="";
  for(const [k,name] of D.grades){const b=document.createElement("button");b.textContent=name;
    b.setAttribute("aria-pressed", k===D.grade);b.onclick=()=>load(k);f.appendChild(b);}}

function tiles(){const n=D.next;const t=$("tiles");
  let adv="Not enough data for a forecast yet", cls="";
  if(n){const m=n.label.split(" ")[0];
    // only sound sure when the whole ±1 SD range is on one side of today's price
    if(n.direction==="up"){cls="up"; adv=n.low>n.now?"Fill up before 1 "+m:"Leaning up: fill up before 1 "+m+" if it's easy";}
    else if(n.direction==="down"){cls="down"; adv=n.high<n.now?"Wait for 1 "+m+" if you can":"Leaning down: wait for 1 "+m+" if you can";}
    else adv="About the same: fill up any time";}
  t.innerHTML=`
   <div class="tile"><div class="k">This month (${D.points.length?D.points[D.points.length-1].label:"—"})</div><div class="v">${aed(D.current_price)}</div><div class="n">${D.grade_name}, per litre</div></div>
   <div class="tile"><div class="k">${D.window}-month moving average</div><div class="v">${aed(D.mean)}</div><div class="n">± ${D.sd_prices==null?"—":D.sd_prices.toFixed(2)} standard deviation${D.months_with_data<D.window?" · "+D.months_with_data+" of "+D.window+" months have prices":""}</div></div>
   <div class="tile"><div class="k">Forecast for ${n?n.label:"next month"}</div><div class="v">${n?aed(n.predicted):"—"}</div><div class="n">${n?`± ${n.sd.toFixed(2)} → ${aed(n.low)} to ${aed(n.high)}`:""}</div></div>
   <div class="tile"><div class="k">What to do</div><div class="v advice ${cls}" style="font-size:18px">${adv}</div><div class="n">${n?`${n.change_pct>0?"+":""}${n.change_pct}% vs now · confidence ${n.confidence}`:""}</div></div>`;}

function legend(){$("legend").innerHTML=`
  <span><i style="width:18px;height:2px;background:var(--s1)"></i>Actual price</span>
  <span><i style="width:10px;height:10px;border-radius:50%;background:var(--s2)"></i>Forecast</span>
  <span><i style="width:16px;height:10px;background:var(--band)"></i>±1 SD range</span>
  <span><i style="width:18px;border-top:2px dashed var(--mean)"></i>Average</span>`;}

function chart(){const svg=$("chart");[...svg.querySelectorAll(":not(title)")].forEach(e=>e.remove());
  // drawn at the real on-screen size, so text stays readable on phones
  const W=Math.max(320,svg.parentElement.clientWidth-16), small=W<600;
  const H=small?320:380,L=small?58:74,R=small?78:150,T=20,B=40,pw=W-L-R,ph=H-T-B;
  svg.setAttribute("viewBox",`0 0 ${W} ${H}`);svg.setAttribute("width",W);svg.setAttribute("height",H);
  const cats=D.points.map(p=>p.label); if(D.next) cats.push(D.next.label);
  const vals=D.points.map(p=>p.price).filter(v=>v!=null);
  if(D.next){vals.push(D.next.low,D.next.high);} if(D.mean!=null) vals.push(D.mean);
  if(!vals.length){el("text",{x:W/2,y:H/2,"text-anchor":"middle",fill:"var(--ink2)"},svg,"No price data yet");return;}
  let lo=Math.min(...vals),hi=Math.max(...vals);const pad=Math.max(.1,(hi-lo)*.12);lo-=pad;hi+=pad;
  const step=[.1,.2,.25,.5,1].find(s=>(hi-lo)/s<=6)||1; lo=Math.floor(lo/step)*step; hi=Math.ceil(hi/step)*step;
  const x=i=>L+(cats.length===1?pw/2:i*pw/(cats.length-1)); const y=v=>T+ph-(v-lo)/(hi-lo)*ph;
  const g=el("g",{},svg);
  for(let v=lo;v<=hi+1e-9;v+=step){el("line",{x1:L,x2:L+pw,y1:y(v),y2:y(v),stroke:"var(--grid)","stroke-width":1},g);
    el("text",{x:L-8,y:y(v)+4,"text-anchor":"end","font-size":12,fill:"var(--ink2)"},g,(small?"":"AED ")+v.toFixed(2));}
  cats.forEach((c,i)=>{if(small&&i%2&&i!==cats.length-1)return;
    el("text",{x:x(i),y:H-B+22,"text-anchor":"middle","font-size":12,fill:"var(--ink2)"},g,small?c.split(" ")[0]:c);});
  if(D.next){const sx=x(cats.length-1)-pw/(cats.length-1)/2;
    el("rect",{x:sx,y:T,width:L+pw-sx+6,height:ph,fill:"var(--fcol)"},g);
    el("text",{x:x(cats.length-1),y:T+12,"text-anchor":"middle","font-size":11,fill:"var(--ink2)"},g,"forecast");}
  // mean (reference line, direct-labelled)
  if(D.mean!=null){const n=D.points.length-1;
    el("line",{x1:x(0),x2:x(n),y1:y(D.mean),y2:y(D.mean),stroke:"var(--mean)","stroke-width":1.5,"stroke-dasharray":"5 5"},g);
    el("text",{x:x(0)+4,y:y(D.mean)-7,"font-size":12,fill:"var(--ink2)"},g,D.window+"-month avg "+aed(D.mean));}
  // forecast band: from this month's actual price (no spread) to next month's ±1 SD
  const last=D.points.length-1, lastP=D.points[last].price;
  if(D.next&&lastP!=null){const xi=x(last),xn=x(cats.length-1);
    el("path",{d:`M${xi},${y(lastP)} L${xn},${y(D.next.high)} L${xn},${y(D.next.low)} Z`,fill:"var(--band)"},g);
    el("line",{x1:xi,x2:xn,y1:y(lastP),y2:y(D.next.predicted),stroke:"var(--s2)","stroke-width":2,"stroke-dasharray":"2 4"},g);}
  if(D.next){const xn=x(cats.length-1);
    el("line",{x1:xn,x2:xn,y1:y(D.next.high),y2:y(D.next.low),stroke:"var(--s2)","stroke-width":2},g);
    [D.next.high,D.next.low].forEach(v=>el("line",{x1:xn-6,x2:xn+6,y1:y(v),y2:y(v),stroke:"var(--s2)","stroke-width":2},g));
    el("circle",{cx:xn,cy:y(D.next.predicted),r:6,fill:"var(--s2)",stroke:"var(--surface)","stroke-width":2},g);
    el("text",{x:xn+12,y:y(D.next.predicted)-2,"font-size":12.5,"font-weight":600,fill:"var(--ink)"},g,aed(D.next.predicted));
    el("text",{x:xn+12,y:y(D.next.predicted)+14,"font-size":12,fill:"var(--ink2)"},g,"± "+D.next.sd.toFixed(2));}
  // actual line with gaps where a month is missing
  let d="",pen=false; D.points.forEach((p,i)=>{if(p.price==null){pen=false;return;} d+=(pen?"L":"M")+x(i)+","+y(p.price)+" ";pen=true;});
  el("path",{d,fill:"none",stroke:"var(--s1)","stroke-width":2,"stroke-linejoin":"round"},g);
  D.points.forEach((p,i)=>{if(p.price!=null) el("circle",{cx:x(i),cy:y(p.price),r:4,fill:"var(--s1)",stroke:"var(--surface)","stroke-width":2},g);});
  if(lastP!=null) el("text",{x:x(last),y:y(lastP)-12,"text-anchor":"middle","font-size":12.5,"font-weight":600,fill:"var(--ink)"},g,aed(lastP));
  // hover: crosshair + tooltip, hit area per month column
  const cross=el("line",{y1:T,y2:T+ph,stroke:"var(--axis)","stroke-width":1,opacity:0},g); const tip=$("tip");
  cats.forEach((c,i)=>{const w=pw/Math.max(1,cats.length-1);
    const hit=el("rect",{x:x(i)-w/2,y:T,width:w,height:ph,fill:"transparent"},g);
    hit.addEventListener("pointermove",ev=>{cross.setAttribute("x1",x(i));cross.setAttribute("x2",x(i));cross.setAttribute("opacity",1);
      const isF=D.next&&i===cats.length-1;
      tip.innerHTML=isF?`<b>${c} forecast</b><br>${aed(D.next.predicted)} (± ${D.next.sd.toFixed(2)})<br>range ${aed(D.next.low)} – ${aed(D.next.high)}`
        :`<b>${c}</b><br>${D.points[i].price==null?"no data yet":aed(D.points[i].price)}`;
      tip.style.left=(ev.clientX+14)+"px";tip.style.top=(ev.clientY-10)+"px";tip.style.opacity=1;});
    hit.addEventListener("pointerleave",()=>{cross.setAttribute("opacity",0);tip.style.opacity=0;});});}

function table(){let r=`<tr><th>Month</th><th class="num">${D.grade_name} (AED/L)</th></tr>`;
  D.points.forEach(p=>r+=`<tr><td>${p.label}</td><td class="num">${p.price==null?"no data":p.price.toFixed(2)}</td></tr>`);
  if(D.next) r+=`<tr><td>${D.next.label} (forecast)</td><td class="num">${D.next.predicted.toFixed(2)} ± ${D.next.sd.toFixed(2)}</td></tr>`;
  r+=`<tr><td>${D.window}-month moving average ± SD</td><td class="num">${D.mean==null?"—":D.mean.toFixed(2)} ± ${D.sd_prices==null?"—":D.sd_prices.toFixed(2)}</td></tr>`;
  $("table").innerHTML=r;}

function foot(){const n=D.next;$("foot").textContent=
  `The ${D.window}-month moving average weights recent months more (this month ×${D.window} … oldest ×1); ± SD is the spread of those months' prices. `+
  (n?`Forecast method: ${n.method}; `+(n.months_used>0?`±1 SD = how far this method's estimates were from the real prices in the ${n.months_used} past months it learned from. `
     :(D.news&&D.news.fils_range?`the range is the news estimate (${D.news.fils_range[0]}–${D.news.fils_range[1]} fils a litre). `:`± = how much prices usually move in a month. `)):"")
  +"Gaps mean that month's official price isn't in Wafir yet. "+D.source+" Estimates, not guarantees. Updated "+D.generated+".";}

function news(){const el=$("news"),N=D.news;
  if(!N||!N.articles||!N.articles.length){el.hidden=true;return;}
  const word={down:"expects a cut",up:"expects a rise",same:"expects no change",announced:"price announced",unclear:"no clear call"};
  const esc=t=>String(t).replace(/[&<>"]/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
  el.innerHTML=`<h2>📰 What the news says about ${esc(N.label)}</h2><p class="sum">${esc(N.summary)}</p><ul>`+
    N.articles.map(a=>`<li><div class="src">${esc(a.source)}${a.official?" · official":""}<span class="dir">${esc(word[a.direction]||a.direction)}</span></div>`+
      `<a href="${esc(a.url)}" target="_blank" rel="noopener">${esc(a.title)}</a></li>`).join("")+"</ul>";
  el.hidden=false;}

function render(){filters();tiles();legend();chart();news();table();foot();}
async function load(grade){const r=await fetch("api/fuel?grade="+grade);D=await r.json();
  history.replaceState(null,"","?grade="+grade);render();}
render();
let rz;window.addEventListener("resize",()=>{clearTimeout(rz);rz=setTimeout(chart,120);});
</script></body></html>"""
