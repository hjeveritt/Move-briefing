"""Pull the Item 5.02 section out of an 8-K and guess who is moving, with simple rules.

Everything guessed here is marked "auto-detected, verify". No paid APIs.
"""
import html
import re
from collections import Counter
from html.parser import HTMLParser

NOTE = "auto-detected, verify"

# ---------------------------------------------------------------- HTML -> text

BLOCK_TAGS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "h5", "h6", "table", "td"}


class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.hidden_depth, self.stack = [], 0, []

    def handle_starttag(self, tag, attrs):
        style = (dict(attrs).get("style") or "").replace(" ", "").lower()
        hidden = tag in ("script", "style", "ix:header") or "display:none" in style
        if tag not in ("br", "img", "meta", "hr", "input", "link"):
            self.stack.append(hidden)
            if hidden:
                self.hidden_depth += 1
        if tag in BLOCK_TAGS:
            self.parts.append(" " if tag == "td" else "\n")

    def handle_endtag(self, tag):
        if tag in ("br", "img", "meta", "hr", "input", "link"):
            return
        if self.stack and self.stack.pop():
            self.hidden_depth -= 1
        if tag in BLOCK_TAGS:
            self.parts.append(" " if tag == "td" else "\n")

    def handle_data(self, data):
        if self.hidden_depth == 0:
            self.parts.append(data)


def html_to_text(raw):
    p = _TextParser()
    p.feed(raw)
    text = html.unescape("".join(p.parts)).replace("\xa0", " ").replace("​", "")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    return re.sub(r"\n{3,}", "\n\n", text).strip()


# ---------------------------------------------------------- Item 5.02 section

ITEM_502 = re.compile(r"item\s*5\.02", re.I)
SECTION_END = re.compile(r"\n\s*(item\s*(?!5\.02)\d\.\d\d|signatures?\b)", re.I)


def item_502_section(text):
    """Return the longest stretch starting at 'Item 5.02' and ending at the next item or signatures."""
    best = ""
    for m in ITEM_502.finditer(text):
        end = SECTION_END.search(text, m.end())
        chunk = text[m.start(): end.start() if end else len(text)].strip()
        if len(chunk) > len(best):
            best = chunk
    return best


# ---------------------------------------------------------------- heuristics

# Event words, matched at word starts. Each hit is credited to the nearest person named in the sentence.
LEAVING = re.compile(r"\b(?:resign|retire|step(?:s|ping)? down|depart|terminat|separat|will no longer serve"
                     r"|ceas(?:e|ed|es) to serve|transition(?:s|ing)? from"
                     r"|not (?:to )?(?:stand|seek|be nominated) for re-?election|not to be re-?nominated)", re.I)
JOINING = re.compile(r"\b(?:appoint|named(?! executive officer)|elect(?:ed|ion|s)?\b|hired?\b|join(?:s|ed|ing)?\b"
                     r"|promot|will serve as|will become|to serve as|assume[sd]? the role)", re.I)

# Compensation / severance boilerplate and biography: full of "termination", "resign", "joined" but not the event.
BOILERPLATE = re.compile(r"in the event of|without [“\"]?cause|good reason|severance|COBRA|change in control"
                         r"|release of claims|non-solicit|entitled to receive|termination of employment", re.I)
BIO = re.compile(r"most recently|previously served|prior to (?:joining|that|his|her|[A-Z])|earlier in (?:his|her)"
                 r"|began (?:his|her) career|served as .{0,80} (?:of|at) [A-Z]")

HONORIFIC = r"(?:Mr|Ms|Mrs|Dr)\.\s+"

ROLE_RE = re.compile(
    r"(?:(?:Executive |Senior |Group |Corporate )*Vice President(?:,| and| of)? )?"
    r"(?:Chief [A-Z][a-z]+(?: [A-Z][a-z]+)?(?: and [A-Z][a-z]+)? Officer"
    r"|(?<!Vice )President(?: and Chief [A-Z][a-z]+ Officer)?"
    r"|General Counsel|Corporate Secretary|Treasurer|Controller|Principal [A-Z][a-z]+ Officer"
    r"|Chair(?:man|woman|person)?(?: of the Board)?|(?:independent )?director)"
)
ABBREV = {"CEO": "Chief Executive Officer", "CFO": "Chief Financial Officer", "COO": "Chief Operating Officer",
          "CAO": "Chief Accounting Officer", "CTO": "Chief Technology Officer", "CLO": "Chief Legal Officer"}

_WORD = r"(?:Mc|Mac|O'|D')?[A-Z][a-z]+(?:-[A-Z][a-z]+)?"  # McMurray, O'Neil, Davis-Handy
NAME_RE = re.compile(
    r"\b(?:(?:Mr|Ms|Mrs|Dr)\.[ \t]+)?(" + _WORD + r"(?:[ \t]+[A-Z]\.){0,2}(?:[ \t]+" + _WORD + r"){1,2}\b"  # one line only; Jen-Hsun Huang, Pamela D. A. Reeve
    r"(?:,?[ \t]+(?:Jr|Sr|II|III|IV)\b\.?)?)"
)
NOT_NAME = set("""
Chief Officer Board Company Corporation Inc Item Section Directors Director Executive Financial Agreement
January February March April May June July August September October November December Form Plan Committee
President Vice Senior The This Such Annual Securities Exchange Act Compensation Officers Report Current Holdings
Brands Group Bank Trust Employment Letter Offer Award Awards Stock Equity Incentive Restricted Units Performance
Shares Common Accounting Operating Legal General Counsel Human Resources Global North America United States
Effective Date Separation Release Severance Change Control Retirement Exhibit Departure Appointment Certain
Election Arrangements Principal Interim Treasurer Controller Secretary Commission Nasdaq York Stock Corporate
Technology Information Marketing Strategy Commercial Revenue Administrative People Transformation Investor
Relations Audit Nominating Governance Chair Chairman Chairwoman Chairperson Independent Lead Former Our We
Pursuant Under Following In On As Upon Prior Mr Ms Mrs Dr Registrant Partners Capital Energy Systems Services
Proxy Statement Definitive Amended Restated Second First Third Clawback Agreements Merger Sub Acquisition Target
Number Charter Amendment Authorized Share Increase Other Benefits International Transaction Bonus Gross Up
Long Term Short Policy Good Reason Cause Management Transition Bankruptcy Filing Workforce Platform Applications Program Meeting Shareholders Stockholders Schedule Code Internal Revenue
""".split())

DATE_RE = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}"


def _sentences(text):
    # Don't break after a middle initial ("Travis E. Leonard"), an honorific or a company suffix.
    no_break = r"(?<![\s.][A-Z]\.)(?<!\bMr\.)(?<!\bMs\.)(?<!\bDr\.)(?<!\bMrs\.)(?<!\bInc\.)(?<!\bCo\.)(?<!\bNo\.)(?<!\bSt\.)"
    return [s.strip() for s in re.split(r"(?<=[.;])" + no_break + r"\s+(?=[A-Z(])|\n+", text) if s.strip()]


def _defined_dates(text):
    """Map defined terms to dates, e.g. 'December 1, 2026 (the "Effective Date")' -> {'Effective Date': ...}."""
    out = {}
    for m in re.finditer(r"(" + DATE_RE + r")\s*\(\s*the\s+[“\"]?([A-Z][\w ]*?(?:Date|Time))[”\"]?\s*\)", text):
        out[m.group(2)] = m.group(1)
    return out


def _effective_date(sents, defined):
    for s in sents:
        m = re.search(r"effective (?:as of )?(?:(" + DATE_RE + r")|the ([A-Z][\w ]*?(?:Date|Time))\b)", s)
        if m and (m.group(1) or defined.get(m.group(2))):
            return m.group(1) or defined[m.group(2)]
    return None


def _directions(people, sentences):
    """Score leaving/joining per person: each event word counts for the nearest person named in its sentence.

    'succeeding Mr. X' / 'successor to X' mean X is leaving; 'succeeded by X' means X is joining.
    The first sentence that names a person (usually the announcement) counts triple."""
    lasts = {p["last"]: p for p in people}
    alts = "|".join(map(re.escape, lasts))
    pat = re.compile(rf"\b({alts})\b")
    seen = set()
    for s in sentences:
        mentions = [(m.start(), m.group(1)) for m in pat.finditer(s)]
        if not mentions:
            continue
        weight = 3 if any(last not in seen for _, last in mentions) else 1
        seen.update(last for _, last in mentions)
        if BOILERPLATE.search(s) or BIO.search(s):
            continue
        for rx, key in ((r"succeeded by\s+(?:" + HONORIFIC + r")?(?:[A-Z][\w.]*\s+){0,3}?(" + alts + r")\b", "join"),
                        (r"(?:succeed(?:s|ing|ed)?|successor to|replac(?:es|ing|ed)?)\s+(?:" + HONORIFIC
                         + r")?(?:[A-Z][\w.]*\s+){0,3}?(" + alts + r")\b", "leave")):
            for m in list(re.finditer(rx, s)):
                lasts[m.group(1)][key] += weight
                s = s[:m.start()] + " " * (m.end() - m.start()) + s[m.end():]  # don't count it again below
        for rx, key in ((LEAVING, "leave"), (JOINING, "join")):
            for m in rx.finditer(s):
                pos, last = min(mentions, key=lambda x: abs(x[0] - m.start()))
                lasts[last][key] += weight


def _direction(leave, join):
    if leave and not join:
        return "leaving"
    if join and not leave:
        return "joining"
    if leave and join:
        return "leaving" if leave > join * 2 else "joining" if join > leave * 2 else "leaving and/or joining"
    return "unclear"


def _role(name, last, text):
    """First role title mentioned close to the person's name."""
    for m in re.finditer(re.escape(name) + "|" + HONORIFIC + re.escape(last), text):
        window = text[max(0, m.start() - 120): m.end() + 200]
        roles = [r.group(0) for r in ROLE_RE.finditer(window)]
        for ab, full in ABBREV.items():
            if re.search(rf"\b{ab}\b", window):
                roles.append(full)
        if roles:
            # prefer the most senior-sounding title in the window
            roles.sort(key=lambda r: ("Chief" not in r, "President" not in r, len(r)))
            return roles[0]
    return ""


def _last_name(name):
    return [w for w in name.replace(",", "").split() if w.strip(".") not in ("Jr", "Sr", "II", "III", "IV")][-1]


def guess_people(section, max_people=3):
    """Return up to `max_people` likely executives named in the section, with role and direction."""
    # Many filings hard-wrap lines mid-sentence ("appointed Louis\nV. Pinkham"); blank lines separate
    # paragraphs and headings. Join wrapped lines so names and sentences stay whole.
    section = re.sub(r"(?<!\n)\n(?!\n)", " ", section)
    counts = Counter()
    for m in NAME_RE.finditer(section):
        name = re.sub(r"\s+", " ", m.group(1)).strip().rstrip(",")
        words = [w.strip(".,") for w in name.split()]
        if any(w in NOT_NAME for w in words):
            continue
        if re.match(r",?\s*(?:Inc|LLC|L\.P|LP|Ltd|Corp|Co\b|Company|Corporation|Holdings|plc)", section[m.end():]):
            continue  # "Cardinal Health, Inc."
        counts[name] += 1

    # Filings refer to their subjects as "Mr./Ms. Lastname". When the section uses honorifics at all,
    # keep only names whose last name gets one: drops companies and schools picked up from bios.
    honored = set(re.findall(HONORIFIC + r"([A-Z][\w'-]+)", section))

    sentences = _sentences(section)
    defined = _defined_dates(section)
    people = []
    for name, n in counts.most_common():
        last = _last_name(name)
        if any(p["last"] == last for p in people):
            continue
        if honored and last not in honored:
            continue
        sents = [s for s in sentences if re.search(rf"\b{re.escape(last)}\b", s)]
        score = n + sum(s.count(last) for s in sents)
        role = _role(name, last, section)
        if not role and score < 3:
            continue  # probably not the subject of the filing
        people.append({"name": name, "last": last, "role": role or "unknown", "leave": 0, "join": 0,
                       "effective_date": _effective_date(sents, defined), "score": score})
    if people:
        _directions(people, sentences)
    out = [{"name": p["name"], "role": p["role"], "direction": _direction(p["leave"], p["join"]),
            "effective_date": p["effective_date"], "score": p["score"], "note": NOTE} for p in people]
    out.sort(key=lambda p: (-("Chief" in p["role"] or "President" in p["role"]), -p["score"]))
    return out[:max_people]
