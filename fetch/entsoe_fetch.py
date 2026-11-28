"""Download ENTSO-E Transparency data as raw XML files, one file per zone x dataset x month.

Usage:
    python fetch/entsoe_fetch.py --start 2015-01-01 --end 2026-01-01
    python fetch/entsoe_fetch.py --days 7          # incremental refresh (weekly job)

Needs ENTSOE_TOKEN in the environment (.env). Files land in data/landing/entsoe/<dataset>/.
Existing files are skipped, so re-runs are cheap; the last month is always re-fetched
because ENTSO-E revises recent values.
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


def month_starts(start: date, end: date):
    d = start.replace(day=1)
    while d < end:
        nxt = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
        yield d, min(nxt, end)
        d = nxt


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
    last_month = args.end.replace(day=1)
    failed = []
    for z in cfg["zones"]:
        for ds in args.datasets:
            folder = OUT / ds
            folder.mkdir(parents=True, exist_ok=True)
            for m0, m1 in month_starts(start, args.end):
                target = folder / f"{z['zone']}_{m0:%Y%m}.xml"
                if target.exists() and m0 < last_month:
                    continue
                try:
                    xml = fetch(session, token, DATASETS[ds](z["eic"]), m0, m1)
                except Exception as e:  # one bad month must not stop the whole run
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
