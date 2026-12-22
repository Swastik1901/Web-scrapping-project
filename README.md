# Indian VC & Angel Investor Data Pipeline

A compliance-first Python scraper that builds a structured dataset of **50 Indian VC firms and angel networks**
from their **official websites only**. No LinkedIn, no logins, no paywalls.

Built as a technical assignment with a focus on three things: **ethical scraping**, **resilience**, and **clean, reproducible output**.

## Output schema

| Column | Description |
|---|---|
| `firm_name` | VC firm or angel network |
| `investor_name` | Partner / investor listed on the firm's site |
| `focus_sector` | Sectors detected from the firm's own site copy |
| `investment_stage` | Stages detected (Pre-Seed, Seed, Series A, ...) |
| `portfolio_companies` | Portfolio companies listed on the site (`;`-separated) |
| `website_url` | Normalised official URL |

Results are written to `output/investors_clean.csv` and `output/investors_clean.json`.

## Compliance & ethics

| Concern | How it is handled |
|---|---|
| **robots.txt** | Checked with `urllib.robotparser` (`can_fetch("*", url)`) before every request, including redirect targets. Cached per host. |
| **Unreadable robots.txt** | `401/403/5xx` or a network error is treated as *do not crawl*. A `404` means no restrictions. |
| **Skipped URLs** | Logged to `logs/skipped_sites.csv` with timestamp, firm, URL, reason and a **Terms of Service status note**. |
| **Terms of Service** | Flagged for manual review in the skip log. ToS text is deliberately not auto-interpreted. |
| **Rate limiting** | `time.sleep(1.5)` before every request, sequential only, no retries. |
| **Identification** | Descriptive `User-Agent` with a contact address. |
| **Data sources** | Official firm websites only. **No LinkedIn or other social platforms.** |

## Engineering highlights

- **Never crashes mid-run.** Each firm and request is wrapped in `try/except` with timeouts. A failing site is logged and skipped, and partial results are saved even on `Ctrl+C`.
- **Graceful degradation.** If a site's HTML can't be parsed fully, the firm still appears with `Not available` in the missing fields rather than being dropped or filled with guesses.
- **Pandas cleaning.** Whitespace stripped, URLs normalised (scheme, host case, query/fragment, trailing slash), missing values handled, and duplicates removed on `firm_name` + `investor_name`, keeping the most complete record.
- **Small and readable.** The whole pipeline is a single ~190-line script with separated steps: robots check, fetch, extract, clean, export.

## Quick start (macOS / Apple Silicon)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt

# Edit the UA string at the top of scraper.py to include your email
python scraper.py 3     # smoke test on the first 3 firms
python scraper.py       # full run over data/seed_urls.csv
```

## Project structure

```
.
├── data/seed_urls.csv        # 50 firm / network websites (input)
├── scraper.py                # full pipeline
├── requirements.txt          # requests, beautifulsoup4, pandas
├── logs/
│   ├── skipped_sites.csv     # disallowed / failed URLs + ToS status (generated)
│   └── scraper.log           # run log (generated)
└── output/
    ├── investors_clean.csv   # final dataset (generated)
    └── investors_clean.json  # same data as JSON (generated)
```

## Sample output (illustrative format)

```csv
firm_name,investor_name,focus_sector,investment_stage,portfolio_companies,website_url
Example Ventures,Jane Doe,fintech; saas,Seed; Series A,Company A; Company B,https://www.exampleventures.in
Sample Angels,Not available,consumer,Angel,Not available,https://www.sampleangels.com
```

```csv
timestamp_utc,firm_name,url,reason,tos_status
2026-12-22T10:15:02+00:00,Example Ventures,https://example.com/team,robots_disallowed_or_unreadable,Not fetched (robots.txt disallows); manual ToS review required
```

## Limitations & next steps

- Extraction uses lightweight HTML heuristics. Site layouts vary, so coverage differs by firm and results should be spot-checked.
- JavaScript-rendered sites that return an empty HTML shell yield fewer fields. A headless browser was intentionally left out to keep the tool light and polite.
- Sector and stage are firm-level keyword detections, not per-investor facts.
- Possible extensions: per-site parsing rules for the top firms, automated ToS keyword flagging, and scheduled refreshes.