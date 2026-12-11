"""Step 4 (enrich): pull a person's Summary Compensation Table row from the company's latest DEF 14A.

Values are copied exactly as printed in the proxy (e.g. "525,000", "—"); nothing is computed or filled in.
"""
import datetime as dt
import re
from html.parser import HTMLParser

import edgar

NOTE = "from latest proxy Summary Compensation Table, verify"

# header keyword -> output key (checked in order; first match wins)
COLUMNS = [
    ("salary", "salary"), ("bonus", "bonus"), ("stock", "stock_awards"), ("option", "option_awards"),
    ("non-equity", "non_equity_incentive"), ("non- equity", "non_equity_incentive"),
    ("pension", "pension_and_deferred_comp"), ("deferred", "pension_and_deferred_comp"),
    ("all other", "all_other_compensation"), ("total", "total"),
]
YEAR = re.compile(r"^(?:FY\s*)?((?:19|20)\d\d)\b")
SKIP_CELL = re.compile(r"^(?:[$()%\s]*|\([a-z0-9]{1,2}\))$")  # "$", ")", blanks, footnote marks "(4)" "(b)"
# Column order of the Summary Compensation Table set by SEC Regulation S-K Item 402(c); companies may drop
# all-zero columns, so this is used only when a row has all eight values and the header can't be read.
STANDARD = ["salary", "bonus", "stock_awards", "option_awards", "non_equity_incentive",
            "pension_and_deferred_comp", "all_other_compensation", "total"]
MAX_PROXY_AGE_DAYS = 730


class _Tables(HTMLParser):
    """Collect every <table> as a list of rows, each a list of cell texts.

    self.spans mirrors self.tables with each cell's colspan, so cells can be placed on the column grid."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tables, self.spans, self._stack, self._spans, self._cell, self._span = [], [], [], [], None, 1

    def handle_starttag(self, tag, attrs):
        if tag == "table":
            self._stack.append([])
            self._spans.append([])
        elif tag == "tr" and self._stack:
            self._stack[-1].append([])
            self._spans[-1].append([])
        elif tag in ("td", "th") and self._stack and self._stack[-1]:
            self._cell = []
            span = (dict(attrs).get("colspan") or "1").strip()
            self._span = int(span) if span.isdigit() and int(span) > 0 else 1
        elif tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self._cell is not None and self._stack and self._stack[-1]:
            text = "".join(self._cell).replace("\xa0", " ").replace("​", "")
            self._stack[-1][-1].append(re.sub(r"\s+", " ", text).strip())
            self._spans[-1][-1].append(self._span)
            self._cell = None
        elif tag == "table" and self._stack:
            self.tables.append(self._stack.pop())
            self.spans.append(self._spans.pop())

    def handle_data(self, data):
        if self._cell is not None:
            self._cell.append(data)


def latest_def14a(cik):
    """(filing_date, url) of the company's most recent DEF 14A, or None."""
    d = edgar.get_json(f"https://data.sec.gov/submissions/CIK{int(cik):010d}.json")
    r = d.get("filings", {}).get("recent", {})
    for i, form in enumerate(r.get("form", [])):
        if form == "DEF 14A":
            return r["filingDate"][i], edgar.filing_url(cik, r["accessionNumber"][i], r["primaryDocument"][i])
    return None


def _cells(row):
    return [c for c in row if not SKIP_CELL.match(c)]


def _grid(texts, spans):
    """[(first column, colspan, text)] for one row, placing each cell by the colspans before it."""
    out, col = [], 0
    for text, span in zip(texts, spans):
        out.append((col, span, text))
        col += span
    return out


def _sct_tables(parsed):
    """Yield one dict per table that looks like a Summary Compensation Table."""
    for t, spans in zip(parsed.tables, parsed.spans):
        header, start = [], None
        for i, row in enumerate(t):
            cells = _cells(row)
            if any(YEAR.match(c) for c in cells):
                start = i
                break
            header.extend(cells)
        if start is None:
            continue
        labels = [h.lower() for h in header]
        if not (any("salary" in h for h in labels) and any("total" in h for h in labels)
                and any(re.search(r"\byear\b", h) for h in labels)):
            continue
        if any("actually paid" in h for h in labels):
            continue  # pay-versus-performance table
        # header text per grid column, stacking multi-row headers ("Stock" over "Awards")
        columns = {}
        for texts, sp in zip(t[:start], spans[:start]):
            for col, span, text in _grid(texts, sp):
                if text:
                    for c in range(col, col + span):
                        columns[c] = (columns.get(c, "") + " " + text).strip()
        keys = []  # fallback: keys in reading order of the header cells
        for h in header:
            for k in _column_keys(h):
                if not keys or keys[-1] != k:
                    keys.append(k)
        yield {"keys": keys, "columns": columns, "rows": t[start:], "spans": spans[start:],
               "thousands": any("000" in h or "thousand" in h for h in labels)}


def _column_keys(label):
    """Output keys named in a header cell, in order (one cell can hold several labels)."""
    label = label.lower()
    found = sorted((label.find(kw), key) for kw, key in COLUMNS if kw in label)
    out = []
    for _, key in found:
        if key not in out:
            out.append(key)
    return out


def _column_key(label):
    keys = _column_keys(label)
    return keys[0] if keys else None


def _name_matches(cell, name, last):
    if not re.search(rf"\b{re.escape(last)}\b", cell, re.I):
        return False
    first = name.split()[0]
    # same first name, or same first initial (proxies sometimes use a nickname or initials)
    return bool(re.search(rf"\b{re.escape(first)}\b", cell, re.I) or re.search(rf"\b{re.escape(first[0])}", cell))


def find_row(parsed, name, last):
    """The person's most recent Summary Compensation Table row, or None.

    Layout: a name line (often with the first year's figures on it), a title line, then one row per year."""
    for table in _sct_tables(parsed):
        person = None
        for row, spans in zip(table["rows"], table["spans"]):
            cells = _cells(row)
            yi = next((i for i, c in enumerate(cells) if YEAR.match(c)), None)
            text = " ".join(cells[:yi] if yi is not None else cells)
            if text:
                if person and (not person["years"] or (len(person["years"]) <= 2 and _looks_like_title(text))):
                    person["title"].append(text)
                else:
                    person = {"name_cell": text, "title": [], "years": []}
            if yi is None or person is None:
                continue
            person["years"].append((YEAR.match(cells[yi]).group(1), cells[yi + 1:], _grid(row, spans)))
            if len(person["years"]) == 1 and _name_matches(person["name_cell"], name, last):
                return _row(person, table)
    return None


def _by_columns(grid, columns):
    """Map each value to the header over its grid column. None if any value has no recognisable header."""
    yc = next(col for col, span, text in grid if YEAR.match(text))
    out = {}
    for col, span, text in grid:
        if col <= yc or SKIP_CELL.match(text):
            continue
        near = [c for c in range(col - 2, col + span + 2) if columns.get(c)]
        if not near:
            return None
        c = min(near, key=lambda c: (0 if col <= c < col + span else abs(c - col), c))
        key = _column_key(columns[c])
        if not key:
            return None
        out.setdefault(key, text.lstrip("$ "))  # keep the first "total" if there are two (e.g. SEC and adjusted)
    return out if "salary" in out and "total" in out else None


def _row(person, table):
    year, vals, grid = person["years"][0]
    vals = [v.lstrip("$ ") for v in vals]
    keys = table["keys"]
    out = {"fiscal_year": year, "name_in_proxy": person["name_cell"]}
    if table["thousands"]:
        out["units"] = "thousands of dollars (per the table header)"
    mapped = _by_columns(grid, table["columns"])
    if mapped:
        out.update(mapped)
    elif len(vals) == len(keys):
        out.update(zip(keys, vals))
    elif len(vals) == len(STANDARD):
        out.update(zip(STANDARD, vals))
        out["columns_note"] = "header unreadable; mapped by the standard SEC column order"
    else:  # columns didn't line up: keep only what is unambiguous
        out["salary"], out["total"] = vals[0], vals[-1]
        out["columns_note"] = "column count didn't match the header; only salary (first) and total (last) kept"
    for k in [k for k in out if k in STANDARD]:
        out[k] = re.sub(r"\s*\((?:\d{1,2}|[a-z])\)$", "", out[k])  # footnote mark glued on: "74,753(7)"
    out["adds_up"] = _adds_up(out)
    out["_person"] = person
    return out


def _number(v):
    """'1,234' -> 1234, '(20,309)' -> -20309, dashes -> 0; None if it isn't a plain figure."""
    v = v.strip()
    if re.fullmatch(r"[—–-]+|0", v):
        return 0
    m = re.fullmatch(r"(\()?([\d,]+(?:\.\d+)?)\)?", v)
    if not m:
        return None
    n = float(m.group(2).replace(",", ""))
    return -n if m.group(1) else n


def _adds_up(row):
    """Check only: do the component columns sum to the printed total (within $1 per column of rounding)?
    None when it can't be checked (a column is missing or not a plain figure)."""
    parts = [row[k] for k in STANDARD[:-1] if k in row]
    if "total" not in row or row.get("columns_note") or not parts:
        return None
    nums = [_number(v) for v in parts]
    total = _number(row["total"])
    if total is None or any(n is None for n in nums):
        return None
    return abs(sum(nums) - total) <= len(nums)


def _looks_like_title(text):
    """Job-title line under a name, not a new person's name."""
    return bool(re.search(r"Officer|President|Chair|Counsel|Secretary|Treasurer|Controller|Director|Former|"
                          r"Executive|Vice|Head|Chief|Senior|EVP|SVP|CEO|CFO|COO|General Manager", text))


def enrich(cik, people):
    """Add a 'proxy_pay' entry to each person dict. Returns (proxy_date, proxy_url) or None."""
    found = latest_def14a(cik)
    if not found:
        for p in people:
            p["proxy_pay"] = {"status": "no DEF 14A proxy found for this company"}
        return None
    filed, url = found
    if (dt.date.today() - dt.date.fromisoformat(filed)).days > MAX_PROXY_AGE_DAYS:
        for p in people:
            p["proxy_pay"] = {"status": f"latest DEF 14A is from {filed}, too old to use", "proxy_url": url}
        return None
    parsed = _Tables()
    parsed.feed(edgar.get(url).decode("utf-8", "replace"))
    have_sct = any(True for _ in _sct_tables(parsed))
    for p in people:
        last = [w for w in p["name"].replace(",", "").split() if w.strip(".") not in ("Jr", "Sr", "II", "III", "IV")][-1]
        row = find_row(parsed, p["name"], last) if have_sct else None
        if row:
            row.pop("_person")
            p["proxy_pay"] = {"status": "named executive officer", **row,
                              "proxy_filed": filed, "proxy_url": url, "note": NOTE}
        else:
            status = ("not in the Summary Compensation Table (not a named executive officer in that proxy)"
                      if have_sct else "Summary Compensation Table not found in proxy")
            p["proxy_pay"] = {"status": status, "proxy_filed": filed, "proxy_url": url}
    return found
