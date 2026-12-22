#!/usr/bin/env python3
"""Compact, robots.txt-compliant scraper for public Indian VC / angel data (no LinkedIn)."""
import csv, json, logging, re, sys, time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import pandas as pd
import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).resolve().parent
COLS = ["firm_name", "investor_name", "focus_sector", "investment_stage", "portfolio_companies", "website_url"]
UA = "IndianVCResearchBot/1.0 (academic assignment; respects robots.txt; contact: your-email@example.com)"
DELAY, TIMEOUT, NA = 1.5, 15, "Not available"
SECTORS = ["fintech", "saas", "consumer", "healthtech", "deeptech", "ai", "climate", "agritech",
           "edtech", "e-commerce", "logistics", "gaming", "biotech", "cybersecurity"]
STAGES = {"Pre-Seed": r"pre[- ]?seed", "Seed": r"\bseed\b", "Angel": r"\bangel", "Series A": r"series[- ]a\b",
          "Series B": r"series[- ]b\b", "Growth": r"growth[- ](stage|equity|capital)"}
BAD = set("team portfolio capital ventures venture partners about contact our the and read more learn view all "
          "meet invest investors fund network angels india founders companies terms privacy login apply "
          "advisors board leadership people news blog careers management".split())

log = logging.getLogger("scraper")
session = requests.Session()
session.headers["User-Agent"] = UA
robots, skipped = {}, []


def norm_url(u):
    """Add https, lowercase host, drop query/fragment and trailing slash."""
    u = str(u or "").strip()
    if not u or u.lower() in ("nan", "none"):
        return ""
    p = urlparse(u if "://" in u else "https://" + u)
    return f"{p.scheme.lower()}://{p.netloc.lower()}{p.path.rstrip('/')}" if p.netloc else ""


def skip(firm, url, reason):
    tos = ("Not fetched (robots.txt disallows); manual ToS review required" if "robots" in reason
           else "Not assessed (page not retrieved); manual ToS review recommended")
    skipped.append({"timestamp_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                    "firm_name": firm, "url": url, "reason": reason, "tos_status": tos})
    log.warning("SKIPPED %s - %s", url, reason)


def allowed(url):
    """robots.txt check via RobotFileParser.can_fetch('*', url); unreadable robots => not allowed."""
    p = urlparse(url)
    root = f"{p.scheme}://{p.netloc}"
    if root not in robots:
        rp = RobotFileParser(root + "/robots.txt")
        try:
            time.sleep(DELAY)
            r = session.get(root + "/robots.txt", timeout=TIMEOUT)
            if r.status_code in (401, 403) or r.status_code >= 500:
                rp.disallow_all = True
            elif r.status_code >= 400:
                rp.allow_all = True
            else:
                rp.parse(r.text.splitlines())
                rp.modified()
        except Exception:
            rp = None
        robots[root] = rp
    return bool(robots[root]) and robots[root].can_fetch("*", url)


def fetch(url, firm):
    """Polite GET; returns (html, final_url) or (None, url) after logging the skip."""
    try:
        if not allowed(url):
            skip(firm, url, "robots_disallowed_or_unreadable")
            return None, url
        time.sleep(DELAY)
        r = session.get(url, timeout=TIMEOUT)
        if r.status_code >= 400 or "html" not in r.headers.get("Content-Type", "").lower():
            skip(firm, url, f"http_{r.status_code}_or_non_html")
            return None, url
        if r.url != url and not allowed(r.url):  # redirect landed somewhere disallowed
            skip(firm, r.url, "robots_disallowed_after_redirect")
            return None, url
        return r.text, r.url
    except Exception as e:
        skip(firm, url, f"error_{type(e).__name__}")
        return None, url


def txt(s):
    return re.sub(r"\s+", " ", str(s or "").replace("\xa0", " ")).strip()


def is_name(s):
    s = txt(s).title() if txt(s).isupper() else txt(s)
    return bool(re.fullmatch(r"[A-Z][A-Za-z.'-]+(?: [A-Z][A-Za-z.'-]*){1,3}", s)) and not (
        {w.lower() for w in s.split()} & BAD)


def investors(soup):
    out = []
    for el in soup.find_all(["h2", "h3", "h4", "h5"]):
        s = re.split(r"\s*[,|–—]\s*|\s+-\s+", txt(el.get_text(" ")))[0]
        if is_name(s):
            out.append(s.title() if s.isupper() else s)
    return list(dict.fromkeys(out))[:60]


def companies(soup):
    raw = [i["alt"] for i in soup.find_all("img", alt=True)] + [h.get_text(" ") for h in soup.find_all(["h3", "h4"])]
    out = [txt(re.sub(r"\blogo\b", "", a, flags=re.I)) for a in raw]
    out = [c for c in out if 2 <= len(c) <= 40 and len(c.split()) <= 4 and c.lower() not in BAD
           and c.lower() not in ("read more", "view all", "portfolio")]
    return list(dict.fromkeys(out))[:40]


def links(soup, base, keys):
    host = urlparse(base).netloc.removeprefix("www.")
    found = []
    for a in soup.find_all("a", href=True):
        u = norm_url(urljoin(base, a["href"]))
        if u and urlparse(u).netloc.removeprefix("www.") == host and any(k in u.lower() for k in keys):
            found.append(u)
    return list(dict.fromkeys(found))[:2]


def scrape(firm, url):
    html, base = fetch(url, firm)
    if not html:
        return []
    home = BeautifulSoup(html, "html.parser")
    text = txt(home.get_text(" "))[:8000].lower()
    names, comps = [], []
    for link in links(home, base, ("team", "people", "partners", "investors", "members")):
        page, _ = fetch(link, firm)
        names += investors(BeautifulSoup(page, "html.parser")) if page else []
    for link in links(home, base, ("portfolio", "companies", "startups")):
        page, _ = fetch(link, firm)
        comps += companies(BeautifulSoup(page, "html.parser")) if page else []
    names = names or investors(home)
    sectors = [s for s in SECTORS if re.search(rf"\b{re.escape(s)}\b", text)]
    stages = [k for k, p in STAGES.items() if re.search(p, text)]
    row = {"firm_name": firm, "focus_sector": "; ".join(sectors), "investment_stage": "; ".join(stages),
           "portfolio_companies": "; ".join(dict.fromkeys(comps)), "website_url": url}
    return [{**row, "investor_name": n} for n in dict.fromkeys(names)] or [{**row, "investor_name": ""}]


def clean(rows):
    """Strip whitespace, normalise URLs, fill missing values, de-duplicate firm+investor."""
    df = pd.DataFrame(rows, columns=COLS).astype("string")
    df = df.apply(lambda c: c.str.replace(r"\s+", " ", regex=True).str.strip())
    df["website_url"] = df["website_url"].map(norm_url)
    df = df.replace("", pd.NA).dropna(subset=["firm_name"]).fillna(NA)
    df["_n"] = (df[COLS] != NA).sum(axis=1)  # keep the most complete duplicate
    df = df.sort_values("_n", ascending=False, kind="stable")
    key = df["firm_name"].str.casefold() + "|" + df["investor_name"].str.casefold()
    return df[~key.duplicated()].drop(columns="_n").sort_values(COLS[:2]).reset_index(drop=True)


def main(limit=None):
    (ROOT / "logs").mkdir(exist_ok=True)
    (ROOT / "output").mkdir(exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(sys.stdout), logging.FileHandler(ROOT / "logs/scraper.log")])
    seeds = pd.read_csv(ROOT / "data/seed_urls.csv", dtype=str).fillna("").head(limit)
    rows = []
    try:
        for i, s in enumerate(seeds.itertuples(), 1):
            log.info("[%d/%d] %s", i, len(seeds), s.firm_name)
            try:
                rows += scrape(s.firm_name, norm_url(s.website_url))
            except Exception as e:  # one bad site must never stop the run
                skip(s.firm_name, s.website_url, f"unhandled_{type(e).__name__}")
    except KeyboardInterrupt:
        log.warning("Interrupted - saving partial results")
    finally:
        df = clean(rows)
        df.to_csv(ROOT / "output/investors_clean.csv", index=False)
        (ROOT / "output/investors_clean.json").write_text(
            json.dumps(df.to_dict("records"), indent=2, ensure_ascii=False), encoding="utf-8")
        with open(ROOT / "logs/skipped_sites.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, ["timestamp_utc", "firm_name", "url", "reason", "tos_status"])
            w.writeheader()
            w.writerows(skipped)
        log.info("Done: %d rows, %d skipped", len(df), len(skipped))


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else None)
