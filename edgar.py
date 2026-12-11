"""Minimal SEC EDGAR client: polite User-Agent, <10 req/s, local disk cache."""
import hashlib
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

CACHE_DIR = Path(__file__).parent / "cache"
MIN_INTERVAL = 0.15  # seconds between live requests (~6-7 req/s, under SEC's 10/s)
_last_request = 0.0


UA_FILE = Path(__file__).parent / ".sec_user_agent"


def user_agent():
    """SEC wants 'Name email'. Read from $SEC_USER_AGENT, else from the .sec_user_agent file."""
    ua = os.environ.get("SEC_USER_AGENT", "").strip()
    if not ua and UA_FILE.exists():
        ua = UA_FILE.read_text().strip()
    if not ua:
        sys.exit('Set your SEC contact first:  echo "Your Name you@example.com" > .sec_user_agent\n'
                 '(or export SEC_USER_AGENT="Your Name you@example.com")')
    return ua


def get(url, params=None, refresh=False):
    """GET a URL (with optional query params), returning bytes. Cached on disk by full URL."""
    global _last_request
    if params:
        url = url + "?" + urllib.parse.urlencode(params)
    CACHE_DIR.mkdir(exist_ok=True)
    path = CACHE_DIR / hashlib.sha256(url.encode()).hexdigest()
    if path.exists() and not refresh:
        return path.read_bytes()

    wait = MIN_INTERVAL - (time.time() - _last_request)
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers={"User-Agent": user_agent(), "Accept-Encoding": "identity"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = r.read()
            break
        except Exception as e:  # retry transient errors with backoff
            if attempt == 3:
                raise RuntimeError(f"GET failed: {url}: {e}") from e
            time.sleep(2 ** attempt)
    _last_request = time.time()
    path.write_bytes(data)
    return data


def get_json(url, params=None, refresh=False):
    return json.loads(get(url, params, refresh))


def filing_url(cik, accession, filename):
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{filename}"


def index_url(cik, accession):
    return f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession.replace('-', '')}/{accession}-index.htm"
