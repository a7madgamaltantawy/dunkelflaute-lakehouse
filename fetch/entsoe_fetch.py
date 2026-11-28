"""Download ENTSO-E Transparency data as raw XML files, one file per zone x dataset x year.

Usage:
    python fetch/entsoe_fetch.py --start 2015-01-01
    python fetch/entsoe_fetch.py --days 7          # incremental refresh (daily job)

Needs ENTSOE_TOKEN in the environment (.env). Files land in data/landing/entsoe/<dataset>/
as <ZONE>_<YYYY>.xml. ENTSO-E allows up to one year per request for these datasets, so one
request per year keeps the number of calls about 12x lower than monthly requests.

Re-runs are cheap: finished years are skipped, including years already complete as 12 monthly
files (<ZONE>_<YYYYMM>.xml) from an earlier version of this script. The current year is always
re-fetched because ENTSO-E revises recent values.
"""

from __future__ import annotations

import argparse
import os
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests
import yaml
from dotenv import load_dotenv

API = "https://web-api.tp.entsoe.eu/api"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "landing" / "entsoe"

# dataset -> request parameters (zone EIC code is inserted per call)
DATASETS = {
    "load":     lambda eic: {"documentType": "A65", "processType": "A16", "outBiddingZone_Domain": eic},
    "price":    lambda eic: {"documentType": "A44", "in_Domain": eic, "out_Domain": eic},
    "capacity": lambda eic: {"documentType": "A68", "processType": "A33", "in_Domain": eic},
    "gen":      lambda eic: {"documentType": "A75", "processType": "A16", "in_Domain": eic},
}


def year_windows(start: date, end: date):
    """(year, window start, window end) for each calendar year touched by [start, end).

    Windows always start on 1 January, so a file always holds the whole year so far
    (a short --days refresh must not replace a full-year file with a few days of data).
    """
    for y in range(start.year, end.year + 1):
        y0 = date(y, 1, 1)
        y1 = min(date(y + 1, 1, 1), end)
        if y0 < y1:
            yield y, y0, y1


def already_have(folder: Path, zone: str, year: int) -> bool:
    """A finished year exists as one yearly file, or as 12 monthly files from the old script."""
    if (folder / f"{zone}_{year}.xml").exists():
        return True
    return all((folder / f"{zone}_{year}{m:02d}.xml").exists() for m in range(1, 13))


def fetch(session: requests.Session, token: str, params: dict, start: date, end: date) -> str:
    q = {
        "securityToken": token,
        "periodStart": start.strftime("%Y%m%d0000"),
        "periodEnd": end.strftime("%Y%m%d0000"),
        **params,
    }
    last_error = None
    for attempt in range(6):
        try:
            r = session.get(API, params=q, timeout=(15, 180))
        except (requests.Timeout, requests.ConnectionError) as e:
            # ENTSO-E is sometimes slow or drops connections: wait and retry
            last_error = e
            wait = min(2 ** attempt * 10, 300)
            print(f"  timeout/connection error, retrying in {wait}s ({attempt + 1}/6)")
            time.sleep(wait)
            continue
        if r.status_code == 429 or r.status_code >= 500:
            last_error = requests.HTTPError(f"HTTP {r.status_code}")
            time.sleep(min(2 ** attempt * 10, 300))
            continue
        r.raise_for_status()
        return r.text
    raise RuntimeError(f"ENTSO-E request failed after 6 attempts: {last_error}")


def main() -> None:
    load_dotenv(ROOT / ".env")
    token = os.environ["ENTSOE_TOKEN"]
    cfg = yaml.safe_load((ROOT / "config" / "zones.yml").read_text())

    ap = argparse.ArgumentParser()
    ap.add_argument("--start", type=date.fromisoformat)
    ap.add_argument("--end", type=date.fromisoformat, default=datetime.now(timezone.utc).date())
    ap.add_argument("--days", type=int, help="fetch only the last N days")
    ap.add_argument("--datasets", nargs="+", default=list(DATASETS))
    args = ap.parse_args()
    start = args.end - timedelta(days=args.days) if args.days else args.start
    if start is None:
        ap.error("give --start or --days")

    session = requests.Session()
    this_year = args.end.year
    failed = []
    for z in cfg["zones"]:
        for ds in args.datasets:
            folder = OUT / ds
            folder.mkdir(parents=True, exist_ok=True)
            for year, y0, y1 in year_windows(start, args.end):
                target = folder / f"{z['zone']}_{year}.xml"
                # skip finished years; a --days refresh re-fetches every year its window touches
                # (so the last days of December are completed after New Year)
                refresh = bool(args.days) and year >= start.year
                if year < this_year and not refresh and already_have(folder, z["zone"], year):
                    continue
                print(f"requesting {ds} {z['zone']} {y0} to {y1} ...", flush=True)
                try:
                    xml = fetch(session, token, DATASETS[ds](z["eic"]), y0, y1)
                except Exception as e:  # one bad year must not stop the whole run
                    failed.append(target.name)
                    print(f"FAILED {ds}/{target.name}: {e}")
                    continue
                target.write_text(xml, encoding="utf-8")
                print(f"saved {target.relative_to(ROOT)}")
                time.sleep(0.5)  # stay well under the API rate limit
    if failed:
        print(f"\n{len(failed)} file(s) failed; run the same command again to retry only those:")
        print("  " + ", ".join(failed[:20]) + (" ..." if len(failed) > 20 else ""))
    else:
        print("\nAll requested files are saved.")


if __name__ == "__main__":
    main()
