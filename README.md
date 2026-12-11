# Move Briefing (beta)

Finds recent senior-executive departures and appointments at U.S. public companies from
SEC 8-K filings (Item 5.02). Public SEC EDGAR data only.

## Setup
Python 3.9+, standard library only. SEC requires a contact User-Agent:

```bash
export SEC_USER_AGENT="Your Name you@example.com"
```

## Run
```bash
python moves.py fetch              # last 7 days of 8-K Item 5.02 filings
python moves.py fetch --days 30    # wider window
python moves.py fetch --state MO   # only companies with a Missouri business address
python moves.py fetch --days 30 --state MO
python moves.py fetch --refresh    # ignore the cache and re-download
```

## Notes
- Source: EDGAR full-text search (`efts.sec.gov/LATEST/search-index`), filtered to 8-K / 8-K/A main documents whose items include 5.02.
- `--state` uses the company's business address from the `data.sec.gov` submissions API.
  The search index's state is used as a pre-filter, so only likely matches need a lookup.
- Requests are throttled to ~6/s (SEC limit is 10/s) and cached in `cache/`, so reruns don't re-download.
