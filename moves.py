"""Find recent 8-K Item 5.02 filings (executive departures/appointments) on SEC EDGAR.

Usage:
  python moves.py fetch   [--days 7] [--state MO] [--refresh]   # print a table
  python moves.py extract [--days 7] [--state MO] [--refresh] [--enrich]   # also save filings/*.txt + *.json
"""
import argparse
import datetime as dt
import json
import re
from pathlib import Path

import edgar
import extract
import proxy
import website

FILINGS_DIR = Path(__file__).parent / "filings"

SEARCH_URL = "https://efts.sec.gov/LATEST/search-index"
PAGE_SIZE = 100  # EDGAR full-text search returns 100 hits per page


def fetch_502(days=7, refresh=False):
    """Return one dict per 8-K (or 8-K/A) filed in the last `days` days that reports Item 5.02."""
    end = dt.date.today()
    start = end - dt.timedelta(days=days)
    params = {"forms": "8-K", "dateRange": "custom", "startdt": start.isoformat(), "enddt": end.isoformat()}

    filings, offset = {}, 0
    while True:
        page = edgar.get_json(SEARCH_URL, {**params, "from": offset}, refresh=refresh)
        hits = page["hits"]["hits"]
        for h in hits:
            s = h["_source"]
            if "5.02" not in (s.get("items") or []):
                continue
            if not s.get("file_type", "").startswith("8-K"):
                continue  # skip exhibits; keep only the main 8-K document
            adsh = s["adsh"]
            cik = s["ciks"][0]
            name_raw = s["display_names"][0]
            m = re.match(r"(.*?)\s*(?:\(([^)]*)\))?\s*\(CIK", name_raw)
            filename = h["_id"].split(":", 1)[1]
            filings[adsh] = {
                "company": m.group(1).strip() if m else name_raw,
                "ticker": (m.group(2) or "").split(",")[0].strip() if m else "",
                "cik": cik,
                "form": s.get("form") or s.get("file_type"),
                "filed": s["file_date"],
                "items": s.get("items", []),
                "state": (s.get("biz_states") or [""])[0] or "",
                "location": (s.get("biz_locations") or [""])[0] or "",
                "accession": adsh,
                "url": edgar.filing_url(cik, adsh, filename),
                "index_url": edgar.index_url(cik, adsh),
            }
        offset += PAGE_SIZE
        if not hits or offset >= page["hits"]["total"]["value"] or offset >= 10000:
            break
    return sorted(filings.values(), key=lambda f: (f["filed"], f["company"]), reverse=True)


def company_info(cik):
    """Name, ticker and business address from data.sec.gov submissions API (cached)."""
    d = edgar.get_json(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
    biz = (d.get("addresses") or {}).get("business") or {}
    return {
        "company": d.get("name", ""),
        "ticker": (d.get("tickers") or [""])[0],
        "state": biz.get("stateOrCountry") or "",
        "city": (biz.get("city") or "").title(),
    }


def filter_state(filings, state):
    """Keep filings whose company business address is in `state`, per the submissions API.

    The search index's state is used only as a pre-filter (blank ones are checked too),
    so we don't call the submissions API for every filing."""
    state = state.upper()
    out = []
    for f in filings:
        if f["state"] and f["state"] != state:
            continue
        info = company_info(f["cik"])
        if info["state"] == state:
            f.update({k: v for k, v in info.items() if v})
            out.append(f)
    return out


def slugify(s):
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:60]


def extract_filing(f, refresh=False, enrich=False):
    """Download one 8-K, save its Item 5.02 section (.txt) and metadata + guesses (.json).

    With enrich, add each officer's row from the latest proxy's Summary Compensation Table."""
    info = company_info(f["cik"])
    raw = edgar.get(f["url"], refresh=refresh).decode("utf-8", "replace")
    text = extract.html_to_text(raw)
    section = extract.item_502_section(text)

    base = f"{slugify(info['company'] or f['company'])}-{f['filed']}"
    if (FILINGS_DIR / f"{base}.json").exists():
        old = json.loads((FILINGS_DIR / f"{base}.json").read_text())
        if old.get("accession") != f["accession"]:
            base += "-" + f["accession"][-6:]  # second filing from the same company on the same day

    people = extract.guess_people(section) if section else []
    officers = [p for p in people if p["role"] != "director"]  # directors aren't in the Summary Compensation Table
    if enrich and officers:
        proxy.enrich(f["cik"], officers)
    meta = {
        "company": info["company"] or f["company"],
        "ticker": info["ticker"] or f["ticker"],
        "cik": f["cik"],
        "state": info["state"] or f["state"],
        "city": info["city"],
        "filing_date": f["filed"],
        "form": f["form"],
        "items": f["items"],
        "filing_url": f["url"],
        "filing_index_url": f["index_url"],
        "accession": f["accession"],
        "section_file": f"{base}.txt",
        "section_found": bool(section),
        "people": people,
        "extraction_note": f"People, roles, directions and dates are {extract.NOTE} against the filing.",
    }
    header = f"{meta['company']} ({meta['ticker']}) - {f['form']} filed {f['filed']}\nSource: {f['url']}\n\n"
    body = section or "[Item 5.02 heading not found; full document text follows]\n\n" + text
    (FILINGS_DIR / f"{base}.txt").write_text(header + body + "\n")
    (FILINGS_DIR / f"{base}.json").write_text(json.dumps(meta, indent=2) + "\n")
    return meta


def run_extract(rows, refresh=False, enrich=False):
    FILINGS_DIR.mkdir(exist_ok=True)
    print(f"Extracting {len(rows)} filing(s) into {FILINGS_DIR}/ ...")
    pay_col = f"  {'PROXY TOTAL PAY':18}" if enrich else ""
    print(f"{'FILED':10}  {'COMPANY':30}  {'PERSON':24}  {'ROLE':32}  {'DIRECTION':22}{pay_col}")
    for f in rows:
        try:
            meta = extract_filing(f, refresh, enrich)
        except Exception as e:  # one bad filing shouldn't stop the run
            print(f"{f['filed']:10}  {f['company'][:30]:30}  ERROR: {e}")
            continue
        people = meta["people"] or [{"name": "(not detected)", "role": "", "direction": ""}]
        for i, p in enumerate(people):
            co = meta["company"][:30] if i == 0 else ""
            pay = ""
            if enrich:
                pp = p.get("proxy_pay") or {}
                unit = " thousand" if pp.get("units") else ""
                pay = f"  ${pp['total']}{unit} (FY{pp['fiscal_year']})" if pp.get("total") else "  -"
            print(f"{meta['filing_date'] if i == 0 else '':10}  {co:30}  {p['name'][:24]:24}  {p['role'][:32]:32}  "
                  f"{p['direction']:22}{pay}")
    print(f"\nSaved to {FILINGS_DIR}/  (all people/roles/directions are {extract.NOTE})")


def print_table(rows):
    cols = [("filed", 10), ("company", 38), ("ticker", 6), ("state", 5), ("form", 6), ("url", 0)]
    print("  ".join(c.upper().ljust(w) for c, w in cols))
    for r in rows:
        print("  ".join(str(r[c])[: w or None].ljust(w) for c, w in cols))
    print(f"\n{len(rows)} filing(s) with Item 5.02")


BRIEFINGS_DIR = Path("briefings")
# EDGAR uses codes, not states, for non-US business addresses.
EDGAR_COUNTRIES = {"L2": "Ireland", "N8": "Malaysia", "K3": "Hong Kong", "D8": "Bermuda", "E9": "Cayman Islands",
                   "A1": "Canada (AB)", "A6": "Canada (ON)", "F4": "China", "L3": "Israel", "X0": "United Kingdom"}
META_RE = re.compile(r"<!-- briefing: (\{.*?\}) -->")

INDEX_TEMPLATE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Move Briefing (beta)</title>
<style>
 body{{font:15px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;margin:2rem auto;max-width:72rem;padding:0 1rem;color:#1d1d1f}}
 h1{{font-size:1.5rem;margin:0 0 .25rem}} .note{{color:#555;margin:.25rem 0 1rem}}
 .bar{{display:flex;gap:.5rem;margin:1rem 0}} input,select{{font:inherit;padding:.35rem .5rem}}
 input{{flex:1}} table{{border-collapse:collapse;width:100%}}
 th,td{{text-align:left;padding:.4rem .5rem;border-bottom:1px solid #e3e3e3;vertical-align:top}}
 th{{cursor:pointer;user-select:none;background:#f6f6f7;position:sticky;top:0}} th:after{{content:" \\2195";color:#aaa}}
 td.small,div.small{{color:#555;font-size:.9em}} a{{color:#0b57d0}} td:first-child{{white-space:nowrap}}
</style></head><body>
<h1>Move Briefing (beta)</h1>
<p class="note">{count} briefings on senior executive moves from SEC 8-K Item 5.02 filings ({first} to {last}).
Public SEC data only. Every fact links to its filing; pay figures not in the filing are marked "not disclosed".
Draft outreach in each briefing is <b>for compliance review</b> and is never sent automatically.</p>
<div class="bar"><input id="q" placeholder="Filter by company, person or role" oninput="f()">
<select id="st" onchange="f()"><option value="">All states</option>{states}</select></div>
<table id="t"><thead><tr><th>Filed</th><th>Company</th><th>Person</th><th>Role</th><th>Move</th><th>State</th><th>Links</th></tr></thead>
<tbody>
{rows}
</tbody></table>
<script>
function f(){{var q=document.getElementById('q').value.toLowerCase(),s=document.getElementById('st').value;
 document.querySelectorAll('#t tbody tr').forEach(function(r){{
  r.style.display=(r.textContent.toLowerCase().indexOf(q)>-1&&(!s||r.dataset.state===s))?'':'none';}});}}
document.querySelectorAll('#t th').forEach(function(th,i){{var asc=true;th.onclick=function(){{
 var b=document.querySelector('#t tbody'),rs=Array.prototype.slice.call(b.rows);
 rs.sort(function(x,y){{var a=x.cells[i].textContent,c=y.cells[i].textContent;return asc?a.localeCompare(c):c.localeCompare(a);}});
 asc=!asc;rs.forEach(function(r){{b.appendChild(r);}});}};}});
</script></body></html>
"""


def build_index(out="index.html"):
    """Build index.html listing every briefing in briefings/ (reads each file's meta comment)."""
    from html import escape
    items = []
    for md in sorted(BRIEFINGS_DIR.glob("*.md")):
        m = META_RE.search(md.read_text(encoding="utf-8"))
        if m:
            items.append((json.loads(m.group(1)), md))
    if not items:
        raise SystemExit(f"no briefings found in {BRIEFINGS_DIR}/")
    items.sort(key=lambda x: (x[0]["filed"], x[0]["company"].lower(), x[0]["person"]), reverse=True)
    rows = []
    for b, md in items:
        b["state"] = EDGAR_COUNTRIES.get(b.get("state") or "", b.get("state") or "")
        company = escape(b["company"]) + (f' ({escape(b["ticker"])})' if b.get("ticker") else "")
        rows.append(
            f'<tr data-state="{escape(b["state"] or "")}"><td>{b["filed"]}</td><td>{company}</td>'
            f'<td><a href="{md.as_posix()}">{escape(b["person"])}</a></td><td>{escape(b["role"])}</td>'
            f'<td>{escape(b["direction"])}<div class="small">{escape(b["headline"])}</div></td>'
            f'<td>{escape(b["state"] or "")}</td>'
            f'<td class="small"><a href="{md.as_posix()}">briefing</a> · <a href="{escape(b["filing_url"])}">8-K</a></td></tr>')
    states = sorted({b["state"] for b, _ in items if b.get("state")})
    dates = sorted(b["filed"] for b, _ in items)
    Path(out).write_text(INDEX_TEMPLATE.format(
        count=len(items), first=dates[0], last=dates[-1], rows="\n".join(rows),
        states="".join(f'<option value="{escape(s)}">{escape(s)}</option>' for s in states)), encoding="utf-8")
    print(f"Wrote {out} with {len(items)} briefings")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("index", help="build index.html from the briefings/ folder")
    sub.add_parser("site", help="build the website site/index.html from the briefings/ folder")
    for cmd, help_ in [("fetch", "list recent 8-K Item 5.02 filings"),
                       ("extract", "save Item 5.02 text + JSON for each filing to filings/")]:
        f = sub.add_parser(cmd, help=help_)
        f.add_argument("--days", type=int, default=7)
        f.add_argument("--state", help="two-letter business-address state, e.g. MO")
        f.add_argument("--company", help="only companies whose name contains this text, e.g. bellring")
        f.add_argument("--refresh", action="store_true", help="ignore cache and re-download")
        if cmd == "extract":
            f.add_argument("--enrich", action="store_true",
                           help="add officers' Summary Compensation Table row from the latest DEF 14A proxy")
    args = ap.parse_args()

    if args.cmd == "index":
        return build_index()
    if args.cmd == "site":
        return website.build_site()
    rows = fetch_502(args.days, args.refresh)
    if args.company:
        rows = [r for r in rows if args.company.lower() in r["company"].lower()]
    if args.state:
        rows = filter_state(rows, args.state)
    if args.cmd == "fetch":
        print_table(rows)
    else:
        run_extract(rows, args.refresh, args.enrich)


if __name__ == "__main__":
    main()
