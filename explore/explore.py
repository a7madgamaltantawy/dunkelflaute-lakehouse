"""Explore downloaded ENTSO-E data with one command per analysis. Each command prints a short
summary and saves a chart to explore/figures/.

Runs locally on the raw XML in data/landing/entsoe/, no Databricks needed. The first run parses
the XML and caches it in data/cache/ (a few minutes for the full download); later runs are fast.

Usage:
    python explore/explore.py coverage                 # which zones and months have data, per dataset
    python explore/explore.py profile  --zone DE_LU    # when is demand high: hour of day x month
    python explore/explore.py prices   --zone DE_LU    # price levels, spread and negative-price hours
    python explore/explore.py duration                 # price duration curves, all zones
    python explore/explore.py mix      --zone DE_LU    # monthly generation mix by technology
    python explore/explore.py residual --zone DE_LU    # price vs load minus wind and solar
    python explore/explore.py lulls    --zone DE_LU    # longest low wind-and-solar periods (a preview of the method)
    python explore/explore.py all      --zone DE_LU    # everything above

Options: --zone (default DE_LU), --year to limit to one year, --refresh to rebuild the cache.
"""

from __future__ import annotations

import argparse
import pickle
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from dunkelflaute.entsoe_xml import parse_document  # noqa: E402

LANDING = ROOT / "data" / "landing" / "entsoe"
CACHE = ROOT / "data" / "cache"
FIG = ROOT / "explore" / "figures"

# ENTSO-E production type codes (psrType)
PSR = {
    "B01": "Biomass", "B02": "Lignite", "B03": "Coal-derived gas", "B04": "Fossil gas",
    "B05": "Hard coal", "B06": "Oil", "B07": "Oil shale", "B08": "Peat", "B09": "Geothermal",
    "B10": "Hydro pumped storage", "B11": "Hydro run-of-river", "B12": "Hydro reservoir",
    "B13": "Marine", "B14": "Nuclear", "B15": "Other renewable", "B16": "Solar", "B17": "Waste",
    "B18": "Wind offshore", "B19": "Wind onshore", "B20": "Other",
}
VRE = ["B16", "B18", "B19"]  # variable renewables: solar, wind offshore, wind onshore


# ----------------------------------------------------------------------------- loading

def load(dataset: str, refresh: bool = False) -> pd.DataFrame:
    """Hourly values for one dataset: columns zone, psr_type, ts_utc, value (cached)."""
    folder = LANDING / dataset
    files = sorted(folder.glob("*.xml"))
    stamp = [(f.name, f.stat().st_mtime) for f in files]
    cache = CACHE / f"{dataset}.pkl"
    if cache.exists() and not refresh:
        with cache.open("rb") as fh:
            saved = pickle.load(fh)
        if saved["stamp"] == stamp:
            return saved["df"]

    print(f"parsing {len(files)} {dataset} file(s) ...", flush=True)
    rows = []
    for f in files:
        zone = f.stem.rsplit("_", 1)[0]
        try:
            for p in parse_document(f.read_text(encoding="utf-8")):
                rows.append((zone, p["psr_type"], p["ts_utc"], p["value"]))
        except ValueError:
            pass  # "no data" answer for that period
    df = pd.DataFrame(rows, columns=["zone", "psr_type", "ts_utc", "value"])
    if not df.empty:
        df["ts_utc"] = pd.to_datetime(df["ts_utc"], utc=True)
        df["psr_type"] = df["psr_type"].fillna("-")
        # monthly and yearly files can overlap: keep one value per timestamp, then average to hourly
        df = df.drop_duplicates(["zone", "psr_type", "ts_utc"], keep="last")
        df["ts_utc"] = df["ts_utc"].dt.floor("h")
        df = df.groupby(["zone", "psr_type", "ts_utc"], as_index=False)["value"].mean()
    CACHE.mkdir(parents=True, exist_ok=True)
    with cache.open("wb") as fh:
        pickle.dump({"stamp": stamp, "df": df}, fh)
    return df


def series(dataset: str, zone: str, year: int | None, refresh: bool) -> pd.DataFrame:
    df = load(dataset, refresh)
    df = df[df["zone"] == zone]
    if year:
        df = df[df["ts_utc"].dt.year == year]
    if df.empty:
        sys.exit(f"No {dataset} data for {zone}{' in ' + str(year) if year else ''} yet.")
    return df


def plt_setup():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({"figure.dpi": 120, "axes.spines.top": False, "axes.spines.right": False,
                         "axes.grid": True, "grid.alpha": 0.25, "font.size": 10})
    return plt


def date_axis(ax) -> None:
    """Readable date labels on a time axis."""
    import matplotlib.dates as mdates
    loc = mdates.AutoDateLocator(minticks=4, maxticks=10)
    ax.xaxis.set_major_locator(loc)
    ax.xaxis.set_major_formatter(mdates.ConciseDateFormatter(loc))


def save(fig, name: str) -> None:
    FIG.mkdir(parents=True, exist_ok=True)
    out = FIG / f"{name}.png"
    fig.tight_layout()
    fig.savefig(out, bbox_inches="tight")
    print(f"chart saved: {out.relative_to(ROOT)}")


# ----------------------------------------------------------------------------- commands

def cmd_coverage(a) -> None:
    """Share of hours with data, per zone and month, for each dataset."""
    plt = plt_setup()
    sets = [d for d in ["load", "price", "gen"] if any((LANDING / d).glob("*.xml"))]
    if not sets:
        sys.exit("No ENTSO-E files found in data/landing/entsoe/ yet.")
    fig, axes = plt.subplots(len(sets), 1, figsize=(13, 3.2 * len(sets)), squeeze=False)
    for ax, ds in zip(axes[:, 0], sets):
        df = load(ds, a.refresh)
        hours = df.groupby(["zone", "ts_utc"]).size().reset_index()  # any series present that hour
        hours["month"] = hours["ts_utc"].dt.tz_localize(None).dt.to_period("M")
        cnt = hours.groupby(["zone", "month"]).size().unstack("month")
        expected = np.array([p.days_in_month * 24 for p in cnt.columns])
        share = (cnt / expected * 100).clip(upper=100)
        im = ax.imshow(share.fillna(0).values, aspect="auto", cmap="viridis", vmin=0, vmax=100,
                       interpolation="nearest")
        ax.set_yticks(range(len(share.index)), share.index)
        step = max(1, len(share.columns) // 12)
        ax.set_xticks(range(0, len(share.columns), step), [str(c) for c in share.columns[::step]],
                      rotation=45, ha="right")
        ax.set_title(f"{ds}: share of hours with data (%)")
        ax.grid(False)
        fig.colorbar(im, ax=ax, fraction=0.02, pad=0.01)
        print(f"{ds:6s} zones={len(share.index):2d}  months={len(share.columns):3d}  "
              f"mean coverage={share.stack().mean():5.1f}%")
    save(fig, "coverage")


def cmd_profile(a) -> None:
    """Average load by hour of day (local time) and month."""
    plt = plt_setup()
    df = series("load", a.zone, a.year, a.refresh)
    local = df["ts_utc"].dt.tz_convert("Europe/Brussels")
    tab = df.assign(hour=local.dt.hour, month=local.dt.month).pivot_table(
        index="hour", columns="month", values="value", aggfunc="mean") / 1000
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 4.5), gridspec_kw={"width_ratios": [1.3, 1]})
    im = ax1.imshow(tab.values, aspect="auto", origin="lower", cmap="magma")
    ax1.set_xticks(range(12), ["J", "F", "M", "A", "M", "J", "J", "A", "S", "O", "N", "D"])
    ax1.set_ylabel("hour of day (Brussels time)")
    ax1.set_title(f"{a.zone}: average load (GW)")
    ax1.grid(False)
    fig.colorbar(im, ax=ax1, fraction=0.04)
    daily = df.set_index("ts_utc")["value"].resample("D").mean() / 1000
    ax2.plot(daily.index, daily.values, lw=0.6, color="#4c72b0")
    ax2.plot(daily.rolling(30, center=True).mean(), lw=1.6, color="#c44e52", label="30-day mean")
    ax2.set_title("daily mean load (GW)")
    ax2.legend(frameon=False)
    date_axis(ax2)
    peak = tab.stack().idxmax()
    print(f"{a.zone}: mean load {df['value'].mean()/1000:.1f} GW, peak hour {peak[0]}:00 in month {peak[1]}, "
          f"max hourly {df['value'].max()/1000:.1f} GW")
    save(fig, f"profile_{a.zone}")


def cmd_prices(a) -> None:
    """Monthly price spread and negative-price hours per year."""
    plt = plt_setup()
    df = series("price", a.zone, a.year, a.refresh).set_index("ts_utc")["value"]
    m = df.resample("MS")
    stats = pd.DataFrame({"p10": m.quantile(0.1), "median": m.median(), "p90": m.quantile(0.9)})
    neg = (df < 0).groupby(df.index.year).sum()
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(13, 4.5), gridspec_kw={"width_ratios": [2, 1]})
    ax1.fill_between(stats.index, stats["p10"], stats["p90"], alpha=0.25, label="10th to 90th percentile")
    ax1.plot(stats.index, stats["median"], lw=1.5, label="median")
    ax1.axhline(0, color="black", lw=0.6)
    ax1.set_title(f"{a.zone}: day-ahead price per month (EUR/MWh)")
    ax1.legend(frameon=False)
    date_axis(ax1)
    ax2.bar(neg.index.astype(str), neg.values, color="#55a868")
    ax2.set_title("hours with negative prices")
    ax2.tick_params(axis="x", rotation=45)
    print(f"{a.zone}: mean {df.mean():.1f} EUR/MWh, median {df.median():.1f}, "
          f"min {df.min():.1f}, max {df.max():.1f}, negative hours total {int(neg.sum())}")
    save(fig, f"prices_{a.zone}")


def cmd_duration(a) -> None:
    """Price duration curve: hours of the year sorted from highest to lowest price."""
    plt = plt_setup()
    df = load("price", a.refresh)
    if a.year:
        df = df[df["ts_utc"].dt.year == a.year]
    if df.empty:
        sys.exit("No price data yet.")
    fig, ax = plt.subplots(figsize=(10, 5))
    for zone, g in df.groupby("zone"):
        v = np.sort(g["value"].values)[::-1]
        ax.plot(np.linspace(0, 100, len(v)), v, lw=1.2, label=zone)
    ax.axhline(0, color="black", lw=0.6)
    ax.set_xlabel("share of hours (%)")
    ax.set_ylabel("EUR/MWh")
    ax.set_title(f"Price duration curves{' ' + str(a.year) if a.year else ''}")
    ax.legend(ncol=5, frameon=False, fontsize=8)
    ax.set_ylim(max(df["value"].quantile(0.001), -200), df["value"].quantile(0.999) * 1.05)
    save(fig, f"duration{'_' + str(a.year) if a.year else ''}")


def cmd_mix(a) -> None:
    """Monthly generation by technology (TWh)."""
    plt = plt_setup()
    df = series("gen", a.zone, a.year, a.refresh)
    df = df[df["psr_type"] != "-"]
    monthly = (df.set_index("ts_utc").groupby("psr_type")["value"].resample("MS").sum()
                 .unstack("psr_type").fillna(0) / 1e6)  # MWh -> TWh (hourly MW = MWh)
    order = monthly.sum().sort_values(ascending=False).index
    monthly = monthly[order]
    fig, ax = plt.subplots(figsize=(13, 5))
    ax.stackplot(monthly.index, monthly.T.values, labels=[PSR.get(c, c) for c in order], alpha=0.9)
    ax.set_title(f"{a.zone}: monthly generation by technology (TWh)")
    date_axis(ax)
    ax.legend(loc="upper left", bbox_to_anchor=(1.01, 1), frameon=False, fontsize=8)
    total = monthly.sum().sum()
    vre = monthly[[c for c in VRE if c in monthly]].sum().sum()
    print(f"{a.zone}: {total:.1f} TWh in total, wind + solar {100 * vre / total:.1f}%")
    for c in order[:6]:
        print(f"  {PSR.get(c, c):22s} {monthly[c].sum():7.1f} TWh")
    save(fig, f"mix_{a.zone}")


def residual_frame(a) -> pd.DataFrame:
    load_s = series("load", a.zone, a.year, a.refresh).set_index("ts_utc")["value"]
    price = series("price", a.zone, a.year, a.refresh).set_index("ts_utc")["value"]
    gen = series("gen", a.zone, a.year, a.refresh)
    vre = gen[gen["psr_type"].isin(VRE)].groupby("ts_utc")["value"].sum()
    df = pd.DataFrame({"load": load_s, "vre": vre, "price": price}).dropna()
    df["residual"] = df["load"] - df["vre"]
    df["vre_share"] = df["vre"] / df["load"]
    return df


def cmd_residual(a) -> None:
    """Price against residual load (load minus wind and solar)."""
    plt = plt_setup()
    df = residual_frame(a)
    sample = df.sample(min(len(df), 30000), random_state=1)
    fig, ax = plt.subplots(figsize=(9, 6))
    sc = ax.scatter(sample["residual"] / 1000, sample["price"], c=sample["vre_share"].clip(0, 1),
                    s=3, alpha=0.4, cmap="viridis")
    fig.colorbar(sc, ax=ax, label="wind + solar share of load")
    ax.set_xlabel("residual load (GW) = load − wind − solar")
    ax.set_ylabel("day-ahead price (EUR/MWh)")
    ax.set_title(f"{a.zone}: day-ahead price vs residual load, one dot per hour")
    ax.set_ylim(df["price"].quantile(0.002), df["price"].quantile(0.998))
    r = df["residual"].corr(df["price"])
    print(f"{a.zone}: {len(df):,} hours, correlation residual load vs price r = {r:.2f}")
    save(fig, f"residual_{a.zone}")


def cmd_lulls(a) -> None:
    """Longest periods with low wind and solar output in actual data (the project's event rule)."""
    plt = plt_setup()
    gen = series("gen", a.zone, a.year, a.refresh)
    vre = gen[gen["psr_type"].isin(VRE)].groupby("ts_utc")["value"].sum().asfreq("h")
    roll = vre.rolling(24, min_periods=12).mean()
    thr = 0.5 * vre.mean()
    low = roll < thr
    run_id = (low != low.shift()).cumsum()
    runs = (pd.DataFrame({"low": low, "run": run_id}).reset_index()
              .groupby("run").agg(start=("ts_utc", "first"), hours=("low", "size"), low=("low", "first")))
    events = runs[runs["low"] & (runs["hours"] >= 48)].sort_values("hours", ascending=False)
    print(f"{a.zone}: {len(events)} periods of 48 h or more with 24 h mean wind + solar below 50% of normal")
    for _, e in events.head(8).iterrows():
        print(f"  {e['start']:%Y-%m-%d %H:%M} UTC  {e['hours']:4d} h  ({e['hours'] / 24:.1f} days)")
    fig, ax = plt.subplots(figsize=(13, 4.5))
    ax.plot(vre.index, vre.values / 1000, lw=0.3, color="#999999", label="hourly wind + solar")
    ax.plot(roll.index, roll.values / 1000, lw=0.9, color="#4c72b0", label="24 h mean")
    ax.axhline(thr / 1000, color="#c44e52", lw=1, ls="--", label="50% of normal")
    for _, e in events.iterrows():
        ax.axvspan(e["start"], e["start"] + pd.Timedelta(hours=int(e["hours"])), color="#dd8452", alpha=0.35)
    ax.set_title(f"{a.zone}: wind + solar output (GW), low periods ≥ 48 h shaded")
    ax.legend(frameon=False, ncol=3, loc="upper left")
    date_axis(ax)
    save(fig, f"lulls_{a.zone}")


COMMANDS = {"coverage": cmd_coverage, "profile": cmd_profile, "prices": cmd_prices,
            "duration": cmd_duration, "mix": cmd_mix, "residual": cmd_residual, "lulls": cmd_lulls}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=[*COMMANDS, "all"])
    ap.add_argument("--zone", default="DE_LU")
    ap.add_argument("--year", type=int)
    ap.add_argument("--refresh", action="store_true", help="rebuild the parsed-data cache")
    a = ap.parse_args()
    for name in (COMMANDS if a.command == "all" else [a.command]):
        print(f"\n== {name} ==")
        try:
            COMMANDS[name](a)
        except SystemExit as e:  # missing data for one command must not stop "all"
            if a.command != "all":
                raise
            print(e)


if __name__ == "__main__":
    main()
