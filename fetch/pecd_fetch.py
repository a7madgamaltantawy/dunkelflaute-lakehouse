"""Download PECD v4.2 timeseries (CSV, area-averaged) from the Copernicus Climate Data Store.

Before the first run:
  1. Create a CDS account, put your key in ~/.cdsapirc (url + key), see
     https://cds.climate.copernicus.eu/how-to-api
  2. Open https://cds.climate.copernicus.eu/datasets/sis-energy-pecd, Download tab,
     accept the licence once, pick ONE combination (e.g. historical, onshore wind
     capacity factor, PEON, one year), and click "Show API request code".
  3. Copy the keys and values of that request into BASE_REQUEST below.
     The form defines the exact key names; the ones below are placeholders to adjust.

The script then loops over variables and years and saves one zip per request to
data/landing/pecd/<variable>/<year>.zip. Existing files are skipped.
"""

from __future__ import annotations

from pathlib import Path

import cdsapi
import yaml

DATASET = "sis-energy-pecd"
ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "data" / "landing" / "pecd"

# --- paste from "Show API request code", then keep 'variable' and 'year' as the loop keys ---
BASE_REQUEST = {
    "pecd_version": "pecd4_2",
    "temporal_period": ["historical"],
    "origin": ["era5_reanalysis"],
    "spatial_resolution": ["peon"],      # PEON onshore zones; PEOF for offshore
    # "variable": filled per loop
    # "year": filled per loop
}

# PECD variable name -> our tech key. Use the exact variable values from the form.
VARIABLES = {
    "wind_power_onshore_capacity_factor": "wind_onshore",
    "wind_power_offshore_capacity_factor": "wind_offshore",
    "solar_photovoltaic_generation_capacity_factor": "solar",
    "2m_temperature": "t2m",
}


def main() -> None:
    cfg = yaml.safe_load((ROOT / "config" / "zones.yml").read_text())
    y0, y1 = cfg["climate_years"]
    client = cdsapi.Client()
    for var, tech in VARIABLES.items():
        folder = OUT / tech
        folder.mkdir(parents=True, exist_ok=True)
        for year in range(y0, y1 + 1):
            target = folder / f"{year}.zip"
            if target.exists():
                continue
            request = dict(BASE_REQUEST)
            if tech == "wind_offshore":
                request["spatial_resolution"] = ["peof"]
            request.update({"variable": [var], "year": [str(year)]})
            client.retrieve(DATASET, request, str(target))
            print(f"saved {target.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
