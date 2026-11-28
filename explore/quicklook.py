"""Quick look at downloaded ENTSO-E files: coverage per zone, value ranges, gaps.

Runs locally on the raw XML in data/landing/entsoe/<dataset>/, no Databricks needed.

Usage:
    python explore/quicklook.py price            # load | price | gen | capacity
    python explore/quicklook.py price --plot     # also writes explore/<dataset>_overview.png
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from dunkelflaute.entsoe_xml import parse_document  # noqa: E402

UNITS = {"load": "MW", "price": "EUR/MWh", "gen": "MW", "capacity": "MW"}


def load_dataset(dataset: str) -> tuple[pd.DataFrame, list[str]]:
    folder = ROOT / "data" / "landing" / "entsoe" / dataset
    rows, empty = [], []
    for f in sorted(folder.glob("*.xml")):
        zone = f.stem.rsplit("_", 1)[0]
        try:
            for p in parse_document(f.read_text(encoding="utf-8")):
                rows.append({"zone": zone, **p})
        except ValueError:
            empty.append(f.name)  # ENTSO-E answered "no data" for that month
    df = pd.DataFrame(rows)
    if not df.empty:
        df["ts_utc"] = pd.to_datetime(df["ts_utc"], utc=True)
    return df, empty


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("dataset", choices=list(UNITS))
    ap.add_argument("--plot", action="store_true")
    args = ap.parse_args()

    df, empty = load_dataset(args.dataset)
    if df.empty:
        print(f"No {args.dataset} data parsed yet. Files are expected in data/landing/entsoe/{args.dataset}/")
        return

    unit = UNITS[args.dataset]
    hourly = df.set_index("ts_utc").groupby(["zone", "psr_type"], dropna=False)["value"].resample("1h").mean()
    hourly = hourly.dropna().reset_index()

    summary = hourly.groupby("zone").agg(
        first=("ts_utc", "min"),
        last=("ts_utc", "max"),
        hours=("value", "size"),
        mean=("value", "mean"),
        min=("value", "min"),
        max=("value", "max"),
    )
    span_h = (summary["last"] - summary["first"]).dt.total_seconds() / 3600 + 1
    series_per_zone = hourly.groupby("zone")["psr_type"].nunique(dropna=False)
    summary["coverage_%"] = (100 * summary["hours"] / (span_h * series_per_zone)).round(1)

    pd.set_option("display.width", 140)
    print(f"\n{args.dataset}: {len(df):,} raw points, {len(hourly):,} hourly values, unit {unit}\n")
    num = ["mean", "min", "max"]
    summary[num] = summary[num].round(1)
    print(summary.to_string())
    print("\nResolutions seen:", ", ".join(sorted(df["resolution"].unique())))
    if args.dataset in ("gen", "capacity"):
        print("Production types:", ", ".join(sorted(df["psr_type"].dropna().unique())))
    if empty:
        print(f"\n{len(empty)} file(s) with no data, e.g. {', '.join(empty[:5])}")

    if args.plot:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        daily = (hourly.groupby(["zone", pd.Grouper(key="ts_utc", freq="D")])["value"].mean()
                       .unstack("zone"))
        ax = daily.plot(figsize=(12, 5), linewidth=0.8)
        ax.set_title(f"ENTSO-E {args.dataset}: daily mean per zone")
        ax.set_ylabel(unit)
        ax.set_xlabel("")
        ax.legend(ncol=5, fontsize=8, frameon=False)
        out = ROOT / "explore" / f"{args.dataset}_overview.png"
        plt.tight_layout()
        plt.savefig(out, dpi=130)
        print(f"\nChart saved to {out.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
