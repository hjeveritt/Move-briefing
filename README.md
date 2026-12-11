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
python moves.py extract --days 30 --company bellring   # save Item 5.02 text + JSON to filings/
python moves.py extract            # last 7 days, all companies
python moves.py extract --enrich   # also add officers' pay from the latest proxy (step 4)
```

## Notes
- Source: EDGAR full-text search (`efts.sec.gov/LATEST/search-index`), filtered to 8-K / 8-K/A main documents whose items include 5.02.
- `--state` uses the company's business address from the `data.sec.gov` submissions API.
  The search index's state is used as a pre-filter, so only likely matches need a lookup.
- Requests are throttled to ~6/s (SEC limit is 10/s) and cached in `cache/`, so reruns don't re-download.
- `extract` writes `filings/<company>-<date>.txt` (the Item 5.02 section) and `.json` (metadata plus guessed
  people, roles, direction and effective date). The guesses are rule-based and marked "auto-detected, verify":
  - only names the filing also calls "Mr./Ms./Dr. Lastname" count as people (drops companies from bios);
  - each leaving/joining word counts for the nearest person in its sentence; "succeeding Mr. X" means X is leaving;
    severance boilerplate and biography sentences are ignored;
  - defined dates ("effective as of the Effective Date") are resolved.
  - Compensation-only 5.02 filings usually show "(not detected)" or direction "unclear".
- `--enrich` (step 4) finds each company's latest DEF 14A proxy and copies the person's most recent
  Summary Compensation Table row into the JSON as `proxy_pay`: salary, bonus, stock and option awards,
  non-equity incentive, pension/deferred comp, all other comp, total, fiscal year and the proxy link.
  - Values are copied exactly as printed; nothing is computed. `adds_up` only checks that the columns sum
    to the printed total (`false` = check the proxy; some proxies' own figures don't add up).
  - `units` appears when the table is in thousands. `columns_note` appears when columns couldn't be
    matched to headers; then only salary and total are kept.
  - Directors are skipped (they're in the Director Compensation table instead). New hires usually show
    "not a named executive officer". Proxies older than 2 years aren't used.
