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

LEAVING = ["resign", "retire", "step down", "stepping down", "steps down", "depart", "terminat",
           "separation", "will no longer serve", "cease to serve", "ceased to serve", "transition from"]
JOINING = ["appoint", "named", "elect", "hire", "join", "promot", "succeed", "will serve as",
           "will become", "to serve as", "assume the role"]

ROLE_RE = re.compile(
    r"(?:(?:Executive |Senior |Group |Corporate )*Vice President(?:,| and| of)? )?"
    r"(?:Chief [A-Z][a-z]+(?: [A-Z][a-z]+)?(?: and [A-Z][a-z]+)? Officer"
    r"|(?<!Vice )President(?: and Chief [A-Z][a-z]+ Officer)?"
    r"|General Counsel|Corporate Secretary|Treasurer|Controller|Principal [A-Z][a-z]+ Officer"
    r"|Chair(?:man|woman|person)?(?: of the Board)?|(?:independent )?director)"
)
ABBREV = {"CEO": "Chief Executive Officer", "CFO": "Chief Financial Officer", "COO": "Chief Operating Officer",
          "CAO": "Chief Accounting Officer", "CTO": "Chief Technology Officer", "CLO": "Chief Legal Officer"}

NAME_RE = re.compile(
    r"\b(?:(?:Mr|Ms|Mrs|Dr)\.\s+)?([A-Z][a-z]+(?:\s+[A-Z]\.)?(?:\s+(?:[A-Z][a-z]+(?:-[A-Z][a-z]+)?|Mc[A-Z][a-z]+|O'[A-Z][a-z]+)){1,2}"
    r"(?:,?\s+(?:Jr|Sr|II|III|IV)\.?)?)"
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
""".split())

DATE_RE = r"(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{1,2},\s+\d{4}"


def _sentences(text):
    return [s.strip() for s in re.split(r"(?<=[.;])\s+(?=[A-Z(])|\n+", text) if s.strip()]


def _direction(sentences):
    blob = " ".join(sentences).lower()
    leave = sum(blob.count(k) for k in LEAVING)
    join = sum(blob.count(k) for k in JOINING)
    if leave and not join:
        return "leaving"
    if join and not leave:
        return "joining"
    if leave and join:
        return "leaving" if leave > join * 2 else "joining" if join > leave * 2 else "leaving and/or joining"
    return "unclear"


def _role(name, last, text):
    """First role title mentioned close to the person's name."""
    for m in re.finditer(re.escape(name) + "|" + r"(?:Mr|Ms|Mrs|Dr)\.\s+" + re.escape(last), text):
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


def guess_people(section, max_people=3):
    """Return up to `max_people` likely executives named in the section, with role and direction."""
    counts = Counter()
    for m in NAME_RE.finditer(section):
        name = re.sub(r"\s+", " ", m.group(1)).strip().rstrip(",")
        words = [w.strip(".,") for w in name.split()]
        if any(w in NOT_NAME for w in words):
            continue
        counts[name] += 1
    people = []
    for name, n in counts.most_common():
        last = [w for w in name.replace(",", "").split() if w.strip(".") not in ("Jr", "Sr", "II", "III", "IV")][-1]
        if any(p["name"].endswith(last) for p in people):
            continue
        sents = [s for s in _sentences(section) if last in s]
        score = n + sum(s.count(last) for s in sents)
        role = _role(name, last, section)
        if not role and score < 3:
            continue  # probably not the subject of the filing
        eff = None
        for s in sents:
            m = re.search(r"effective (?:as of )?(" + DATE_RE + ")", s)
            if m:
                eff = m.group(1)
                break
        people.append({
            "name": name, "role": role or "unknown", "direction": _direction(sents),
            "effective_date": eff, "score": score, "note": NOTE,
        })
    people.sort(key=lambda p: (-("Chief" in p["role"] or "President" in p["role"]), -p["score"]))
    return people[:max_people]
