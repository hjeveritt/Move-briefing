"""Build site/index.html: a single self-contained page showing every briefing in briefings/.

The page embeds the briefings (Markdown converted to HTML here) as JSON, so it opens straight
from disk or from any static host. Run: python3 moves.py site  (this module is website.py)
"""
import html
import json
import re
from pathlib import Path

META_RE = re.compile(r"<!-- briefing: (\{.*?\}) -->")
COUNTRIES = {"L2": "Ireland", "N8": "Malaysia", "K3": "Hong Kong", "D8": "Bermuda", "E9": "Cayman Islands",
             "A1": "Canada (AB)", "A6": "Canada (ON)", "F4": "China", "L3": "Israel", "X0": "United Kingdom"}


def _inline(text):
    """Escape text, then apply **bold**, *italic* and [links](url)."""
    t = html.escape(text, quote=False)
    t = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
               lambda m: f'<a href="{html.escape(m.group(2))}" target="_blank" rel="noopener">{m.group(1)}</a>', t)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", t)
    return t


def md_to_html(md):
    """Minimal Markdown for the briefing template: headings, paragraphs, lists, tables, quotes."""
    out, lines, i = [], md.splitlines(), 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.startswith("## "):
            out.append(f"<h3>{_inline(line[3:])}</h3>"); i += 1
        elif line.startswith("# "):
            i += 1  # the page shows its own title
        elif line.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                cells = [c.strip() for c in lines[i].strip().strip("|").split("|")]
                if not all(re.fullmatch(r":?-+:?", c) for c in cells):
                    rows.append(cells)
                i += 1
            head, body = rows[0], rows[1:]
            out.append('<div class="scroll"><table><thead><tr>' + "".join(f"<th>{_inline(c)}</th>" for c in head)
                       + "</tr></thead><tbody>" + "".join(
                           "<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in body)
                       + "</tbody></table></div>")
        elif re.match(r"(- |\d+\. )", line):
            tag = "ol" if line[0].isdigit() else "ul"
            items = []
            while i < len(lines) and re.match(r"(- |\d+\. )", lines[i]):
                items.append(re.sub(r"^(- |\d+\. )", "", lines[i])); i += 1
            out.append(f"<{tag}>" + "".join(f"<li>{_inline(x)}</li>" for x in items) + f"</{tag}>")
        elif line.startswith(">"):
            quote = []
            while i < len(lines) and lines[i].startswith(">"):
                quote.append(lines[i].lstrip("> ")); i += 1
            out.append(f"<blockquote>{_inline(' '.join(quote))}</blockquote>")
        else:
            para = []
            while i < len(lines) and lines[i].strip() and not re.match(r"(#|\||- |\d+\. |>)", lines[i]):
                para.append(lines[i]); i += 1
            out.append(f"<p>{_inline(' '.join(para))}</p>")
    return "\n".join(out)


def _kind(direction):
    d = direction.lower()
    if d.startswith("leaving") or d.startswith("left"):
        return "leaving"
    if d.startswith("joining"):
        return "joining"
    return "change"


def load_briefings(folder=Path("briefings")):
    items = []
    for md in sorted(folder.glob("*.md")):
        text = md.read_text(encoding="utf-8")
        m = META_RE.search(text)
        if not m:
            continue
        b = json.loads(m.group(1))
        body = text[m.end():]
        # Drop the header line (move, filed, location) and disclaimer: the page shows them itself.
        body = re.sub(r"\A\s*# .*\n+\*\*.*\n+\*Auto-drafted.*\*\n", "", body)
        b.update(id=md.stem, kind=_kind(b["direction"]),
                 place=", ".join(x for x in [b.get("city"), COUNTRIES.get(b.get("state") or "", b.get("state"))] if x),
                 region=COUNTRIES.get(b.get("state") or "", b.get("state") or ""),
                 sensitive="Handle with care" in body, html=md_to_html(body))
        items.append(b)
    items.sort(key=lambda b: (b["filed"], b["company"].lower(), b["person"]), reverse=True)
    return items


def build_site(out=Path("site/index.html")):
    items = load_briefings()
    if not items:
        raise SystemExit("no briefings found in briefings/")
    data = json.dumps(items, ensure_ascii=False).replace("</", "<\\/")
    page = TEMPLATE.replace("__DATA__", data)
    out.parent.mkdir(exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print(f"Wrote {out} with {len(items)} briefings ({out.stat().st_size // 1024} KB)")


TEMPLATE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Move briefing</title>
<meta name="claude:search" content="A dark, portfolio-style website listing senior executive departures and appointments drawn from SEC 8-K Item 5.02 filings. Visitors filter the moves by direction, state or name and open each one as a one-page advisor briefing with dates, disclosed pay, what is in motion, planning questions and a draft outreach note for compliance review. Looks like a design studio's work index.">
<link rel="preconnect" href="https://fonts.googleapis.com"><link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Figtree:wght@400;500;700&family=Instrument+Serif:ital@0;1&display=swap" rel="stylesheet">
<style>
:root{color-scheme:dark;--bg:#000;--ink:#f5f5f2;--mute:#afb1b6;--line:rgba(245,245,242,.12);--panel:#0c1620;--blue:#1ea7e8;--blue2:#1b63c9;
 --sans:Figtree,system-ui,-apple-system,"Segoe UI",sans-serif;--serif:"Instrument Serif",Georgia,"Times New Roman",serif}
*{box-sizing:border-box;min-width:0}
html{scroll-behavior:smooth;scroll-padding-top:96px}
body{margin:0;background:#000 linear-gradient(180deg,#0b3150 0,#06182a 520px,#02070d 1100px,#000 1600px) no-repeat;color:var(--ink);font:16px/1.55 var(--sans);overflow-x:clip;min-height:100vh}
body::before{content:"";position:fixed;inset:0;pointer-events:none;z-index:0;
 background:repeating-linear-gradient(90deg,rgba(245,245,242,.045) 0 1px,transparent 1px calc(100% / 12));
 margin:0 max(5vw,16px)}
a{color:inherit}
button,input,select{font:inherit;color:inherit}
:focus-visible{outline:2px solid var(--blue);outline-offset:2px}
.wrap{position:relative;z-index:1;max-width:1240px;margin:0 auto;padding:0 max(5vw,16px)}
header{position:sticky;top:0;z-index:5;backdrop-filter:blur(10px);background:linear-gradient(180deg,rgba(3,12,20,.85),rgba(3,12,20,0))}
.top{display:flex;align-items:center;justify-content:space-between;gap:16px;padding-block:22px}
.mark{display:flex;align-items:center;gap:10px;text-decoration:none;font-weight:700;letter-spacing:-.02em;font-size:18px}
.mark svg{width:34px;height:34px}
.menu{display:flex;border:1px solid var(--line);background:rgba(255,255,255,.02)}
.menu a{padding:12px 18px;text-decoration:none;font-weight:500;font-size:15px;text-transform:uppercase}
.menu a:hover,.menu a.on{color:var(--blue)}
.cta{background:linear-gradient(90deg,var(--blue),var(--blue2));padding:12px 22px;text-decoration:none;font-weight:500;white-space:nowrap}
.cta:hover{filter:brightness(1.1)}
.eyebrow{font-size:13px;text-transform:uppercase;color:var(--mute);letter-spacing:.01em;margin:0}
h1{font-size:clamp(44px,7vw,88px);line-height:1;letter-spacing:-.035em;font-weight:700;margin:18px 0 0}
h1 em,h2 em,.big em{font-family:var(--serif);font-style:italic;font-weight:400;letter-spacing:-.01em;display:block}
.hero{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:48px;align-items:end;padding:clamp(56px,9vw,120px) 0 clamp(40px,6vw,72px)}
.hero p.lede{font-size:19px;line-height:1.5;max-width:34em;margin:0 0 28px}
.stats{display:flex;gap:40px;flex-wrap:wrap}
.stats b{display:block;font-size:40px;font-weight:500;letter-spacing:-.03em;line-height:1}
.stats span{font-size:13px;color:var(--mute);text-transform:uppercase}
.bar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding-bottom:20px;border-bottom:1px solid var(--line)}
.chip{border:1px solid var(--line);background:rgba(255,255,255,.03);padding:10px 14px;min-height:44px;font-size:13px;text-transform:uppercase;cursor:pointer}
.chip:hover{border-color:rgba(245,245,242,.4)}
.chip[aria-pressed=true]{background:var(--ink);color:#000;border-color:var(--ink)}
.bar input,.bar select{border:1px solid var(--line);background:rgba(255,255,255,.03);min-height:44px;padding:8px 12px;font-size:16px}
.bar input{flex:1 1 220px}
.bar select option{background:#06182a}
.shown{margin-left:auto;font-size:13px;color:var(--mute);text-transform:uppercase;white-space:nowrap}
.grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);column-gap:clamp(24px,8vw,112px);row-gap:clamp(40px,6vw,88px);padding:clamp(40px,6vw,80px) 0}
.card{text-decoration:none;display:block}
.card:nth-child(5n+1){grid-column:1/-1;width:min(100%,78%);justify-self:center}
.card:nth-child(5n+3),.card:nth-child(5n+5){margin-top:clamp(0px,9vw,140px)}
.art{position:relative;aspect-ratio:16/10;overflow:hidden;background:var(--panel);border:1px solid rgba(245,245,242,.06)}
.card:nth-child(5n+1) .art{aspect-ratio:21/9}
.art::before{content:"";position:absolute;inset:0;background:radial-gradient(120% 90% at var(--x,30%) var(--y,20%),var(--glow) 0,transparent 60%),linear-gradient(160deg,#0f2333,#05090e 75%);transition:transform .6s ease}
.card:hover .art::before{transform:scale(1.06)}
.art .tk{position:absolute;right:6%;bottom:-.12em;font-family:var(--serif);font-style:italic;font-size:clamp(64px,11vw,150px);line-height:1;color:rgba(245,245,242,.92);letter-spacing:-.02em;white-space:nowrap}
.art .co{position:absolute;left:5%;top:calc(7% + 40px);max-width:70%;font-size:14px;color:var(--mute);text-transform:uppercase;line-height:1.3}
.tags{position:absolute;left:5%;top:7%;display:flex;gap:6px;flex-wrap:wrap}
.tag{font-size:11px;font-weight:500;text-transform:uppercase;padding:5px 8px;background:var(--ink);color:#000}
.tag.dim{background:rgba(0,0,0,.55);color:var(--ink);border:1px solid var(--line)}
.tag.warn{background:#f5f5f2;color:#8a1c12}
.cap{display:flex;justify-content:space-between;gap:16px;align-items:baseline;margin-top:16px}
.cap h2{font-size:clamp(20px,2vw,24px);font-weight:500;margin:0;line-height:1.2}
.cap h2 svg{width:.8em;height:.8em;margin-left:8px;vertical-align:-.02em;transition:transform .25s}
.card:hover .cap h2 svg{transform:translate(3px,-3px)}
.cap time{color:var(--mute);font-size:15px;white-space:nowrap}
.role{color:var(--mute);font-size:15px;margin:4px 0 0}
.empty{grid-column:1/-1;color:var(--mute);padding:40px 0}
footer{border-top:1px solid var(--line);margin-top:40px;padding:clamp(56px,8vw,110px) 0 40px}
.big{font-size:clamp(40px,6vw,76px);line-height:1;letter-spacing:-.035em;font-weight:700;margin:0 0 24px}
.foot{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:48px}
.foot p{color:var(--mute);margin:0 0 12px;max-width:36em}
.legal{display:flex;justify-content:space-between;flex-wrap:wrap;gap:12px;margin-top:64px;padding-top:20px;border-top:1px solid var(--line);font-size:13px;color:var(--mute);text-transform:uppercase}
/* briefing view */
#view{display:none}
body.reading #list{display:none}
body.reading #view{display:block}
.back{display:inline-flex;align-items:center;gap:8px;min-height:44px;margin-top:40px;text-decoration:none;font-size:13px;text-transform:uppercase;color:var(--mute)}
.back:hover{color:var(--ink)}
.vhead{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(0,1fr);gap:48px;align-items:end;padding:32px 0 40px;border-bottom:1px solid var(--line)}
.vhead h1{font-size:clamp(40px,6vw,76px)}
.vhead .lede{font-size:19px;margin:0 0 20px}
.facts{display:grid;grid-template-columns:auto minmax(0,1fr);gap:8px 20px;margin:0;font-size:15px}
.facts dt{color:var(--mute);text-transform:uppercase;font-size:13px;padding-top:2px}
.facts dd{margin:0}
.body{display:grid;grid-template-columns:minmax(0,220px) minmax(0,1fr);gap:56px;padding:48px 0}
.toc{position:sticky;top:110px;align-self:start;display:flex;flex-direction:column;gap:4px;font-size:13px;text-transform:uppercase}
.toc a{color:var(--mute);text-decoration:none;padding:6px 0}
.toc a:hover{color:var(--ink)}
.doc{max-width:760px}
.doc h3{font-size:28px;font-weight:500;letter-spacing:-.02em;margin:48px 0 16px;padding-top:20px;border-top:1px solid var(--line)}
.doc h3:first-child{margin-top:0}
.doc p,.doc li{font-size:17px;color:#e3e4e1}
.doc ul,.doc ol{padding-left:1.2em}
.doc li{margin-bottom:10px}
.doc a{color:var(--blue);text-decoration-color:rgba(30,167,232,.4);text-underline-offset:3px}
.doc strong{color:var(--ink)}
.doc blockquote:not(.care){margin:0;padding:24px 28px;background:rgba(255,255,255,.04);border:1px solid var(--line);font-family:var(--serif);font-size:24px;line-height:1.35}
.doc blockquote+p{font-size:14px;color:var(--mute)}
.doc table{border-collapse:collapse;width:100%;font-size:15px}
.doc th,.doc td{text-align:left;padding:10px 12px;border-bottom:1px solid var(--line)}
.doc th{font-size:13px;text-transform:uppercase;color:var(--mute);font-weight:500}
.scroll{overflow-x:auto}
.doc .care{margin:0 0 8px;padding:18px 22px;background:#f5f5f2;color:#111;font:16px/1.5 var(--sans)}
.doc .care strong{color:#8a1c12}
.doc .care a{color:#0b57d0}
.pager{display:flex;justify-content:space-between;gap:16px;border-top:1px solid var(--line);padding:28px 0 0}
.pager a{text-decoration:none;max-width:48%}
.pager span{display:block;font-size:13px;color:var(--mute);text-transform:uppercase}
.pager b{font-weight:500;font-size:20px}
@media(max-width:900px){.menu{display:none}.hero,.vhead,.foot{grid-template-columns:minmax(0,1fr);gap:28px}.body{grid-template-columns:minmax(0,1fr);gap:24px}.toc{position:static;flex-direction:row;flex-wrap:wrap;gap:4px 16px}}
@media(max-width:700px){.grid{grid-template-columns:minmax(0,1fr)}.card:nth-child(5n+1){width:100%}.card:nth-child(n){margin-top:0}.shown{margin-left:0}.cta{padding:10px 14px;font-size:14px}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}.art::before,.cap h2 svg{transition:none}}
</style></head>
<body>
<header><div class="wrap top">
 <a class="mark" href="#moves" aria-label="Move briefing home"><svg viewBox="0 0 40 40" aria-hidden="true"><path d="M4 34 20 6l4 7-9 15h21v6z" fill="#f5f5f2"/><path d="M24 13 36 34h-8l-8-14z" fill="#1ea7e8"/></svg>Move briefing</a>
 <nav class="menu" aria-label="Sections"><a href="#moves" class="on">Moves</a><a href="#leaving">Leaving</a><a href="#joining">Joining</a><a href="#about">About</a></nav>
 <a class="cta" href="#about">How it works</a>
</div></header>

<main id="list" class="wrap">
 <section class="hero">
  <div><p class="eyebrow">SEC 8-K · Item 5.02</p><h1>Executive moves<em>this week.</em></h1></div>
  <div><p class="lede">One-page briefings on senior officers leaving, joining or changing roles at public companies, written from the filings for an advisor's next meeting.</p>
   <div class="stats" id="stats"></div></div>
 </section>
 <div class="bar" role="group" aria-label="Filter moves">
  <button class="chip" id="f-all" data-k="all" aria-pressed="true">All</button>
  <button class="chip" id="f-leaving" data-k="leaving" aria-pressed="false">Leaving</button>
  <button class="chip" id="f-joining" data-k="joining" aria-pressed="false">Joining</button>
  <button class="chip" id="f-change" data-k="change" aria-pressed="false">Role change</button>
  <select id="state" aria-label="State"><option value="">All states</option></select>
  <input id="q" type="search" placeholder="Search company, person or role" aria-label="Search">
  <span class="shown" id="shown"></span>
 </div>
 <section class="grid" id="grid" aria-live="polite"></section>
</main>

<main id="view" class="wrap"></main>

<footer id="about"><div class="wrap">
 <p class="big">Have a move<em>to look into?</em></p>
 <div class="foot">
  <div><p>Every briefing is drawn from public SEC EDGAR filings only. Each fact links to its 8-K; pay figures that aren't in the filing say "not disclosed", and last-reported pay from a proxy is labelled as such.</p>
   <p>Draft outreach notes are for compliance review and are never sent automatically. Verify every fact against the linked filing before use.</p></div>
  <div><p>Built by the Move Briefing command-line tool: fetch Item 5.02 filings, extract the section, enrich officers with their latest proxy pay, then write one page per person.</p>
   <p id="range"></p></div>
 </div>
 <div class="legal"><span>Move briefing (beta)</span><span>Source: SEC EDGAR</span><span>No client data · nothing sent</span></div>
</div></footer>

<script>
{
const B = __DATA__;
const $ = s => document.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const fmt = d => { const [y,m,dd] = d.split("-").map(Number); return new Date(y, m-1, dd).toLocaleDateString("en-US",{month:"short",day:"numeric",year:"numeric"}); };
const arrow = '<svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2 10 10 2M4 2h6v6" fill="none" stroke="currentColor" stroke-width="1.4"/></svg>';
const label = {leaving:"Leaving", joining:"Joining", change:"Role change"};
const glow = {leaving:"rgba(27,99,201,.55)", joining:"rgba(30,167,232,.6)", change:"rgba(120,150,190,.45)"};
let kind = "all";

const count = k => B.filter(b => k === "all" || b.kind === k).length;
$("#stats").innerHTML = [["Briefings", B.length], ["Leaving", count("leaving")], ["Joining", count("joining")], ["Companies", new Set(B.map(b => b.company)).size]]
  .map(([l, n]) => `<div><b>${n}</b><span>${l}</span></div>`).join("");
const dates = B.map(b => b.filed).sort();
$("#range").textContent = `Filings from ${fmt(dates[0])} to ${fmt(dates[dates.length-1])}.`;
[...new Set(B.map(b => b.region).filter(Boolean))].sort().forEach(s => { const o = document.createElement("option"); o.value = o.textContent = s; $("#state").append(o); });

function hash(s){ let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h; }

function card(b){
  const h = hash(b.id), x = 15 + h % 70, y = 10 + (h >> 8) % 60;
  return `<a class="card" href="#${esc(b.id)}">
   <div class="art" style="--glow:${glow[b.kind]};--x:${x}%;--y:${y}%">
    <div class="tags"><span class="tag">${label[b.kind]}</span><span class="tag dim">${esc(b.region || "—")}</span>${b.sensitive ? '<span class="tag warn">Handle with care</span>' : ""}</div>
    <div class="co">${esc(b.company)}</div><div class="tk">${esc(b.ticker || b.company.split(" ")[0])}</div>
   </div>
   <div class="cap"><h2>${esc(b.person)}${arrow}</h2><time datetime="${esc(b.filed)}">${fmt(b.filed)}</time></div>
   <p class="role">${esc(b.role)} · ${esc(b.headline)}</p></a>`;
}

function render(){
  const q = $("#q").value.trim().toLowerCase(), st = $("#state").value;
  const list = B.filter(b => (kind === "all" || b.kind === kind) && (!st || b.region === st) &&
    (!q || [b.company, b.ticker, b.person, b.role, b.headline].join(" ").toLowerCase().includes(q)));
  $("#grid").innerHTML = list.length ? list.map(card).join("") : '<p class="empty">No moves match these filters.</p>';
  $("#shown").textContent = `${list.length} shown`;
  document.querySelectorAll(".chip").forEach(c => c.setAttribute("aria-pressed", c.dataset.k === kind));
  document.querySelectorAll(".menu a").forEach(a => a.classList.toggle("on", a.getAttribute("href") === "#" + (kind === "all" ? "moves" : kind)));
}

function view(b){
  const i = B.indexOf(b), prev = B[i-1], next = B[i+1];
  $("#view").innerHTML = `<a class="back" href="#moves">← All moves</a>
   <section class="vhead"><div><p class="eyebrow">${label[b.kind]} · ${esc(b.company)}${b.ticker ? " (" + esc(b.ticker) + ")" : ""}</p>
    <h1>${esc(b.person)}<em>${esc(b.role)}</em></h1></div>
    <div><p class="lede">${esc(b.headline)}</p>
     <dl class="facts"><dt>Move</dt><dd>${esc(b.direction)}</dd><dt>Filed</dt><dd>${fmt(b.filed)}</dd><dt>Company</dt><dd>${esc(b.place)}</dd>
     <dt>Source</dt><dd><a href="${esc(b.filing_url)}" target="_blank" rel="noopener" style="color:var(--blue)">8-K filing ↗</a></dd></dl></div></section>
   <div class="body"><div class="toc" role="navigation" aria-label="Briefing sections" id="toc"></div><article class="doc" id="doc">${b.html}</article></div>
   <div class="pager">${prev ? `<a href="#${esc(prev.id)}"><span>← Previous</span><b>${esc(prev.person)}</b></a>` : "<span></span>"}
    ${next ? `<a href="#${esc(next.id)}" style="text-align:right"><span>Next →</span><b>${esc(next.person)}</b></a>` : ""}</div>`;
  const care2 = [...document.querySelectorAll("#doc blockquote")].find(q => q.textContent.startsWith("Handle with care"));
  if (care2) care2.className = "care";
  $("#toc").innerHTML = [...document.querySelectorAll("#doc h3")].map((h, n) => { h.id = "s" + n; return `<a href="#${esc(b.id)}" data-s="s${n}">${esc(h.textContent.split(" —")[0].replace(" for the advisor",""))}</a>`; }).join("");
  $("#toc").onclick = e => { const a = e.target.closest("a"); if (a) { e.preventDefault(); document.getElementById(a.dataset.s).scrollIntoView(); } };
  document.title = `${b.person} · Move briefing`;
}

function route(){
  const id = decodeURIComponent(location.hash.slice(1));
  const b = B.find(x => x.id === id);
  if (b) { document.body.classList.add("reading"); view(b); window.scrollTo(0, 0); return; }
  document.body.classList.remove("reading"); document.title = "Move briefing";
  if (["leaving","joining"].includes(id)) { kind = id; render(); $(".bar").scrollIntoView(); }
  else if (id === "moves") { kind = "all"; render(); }
  else render();
}

document.querySelectorAll(".chip").forEach(c => c.onclick = () => { kind = c.dataset.k; render(); });
$("#q").oninput = render; $("#state").onchange = render;
window.addEventListener("hashchange", route);
route();
}
</script>
</body></html>
"""
