# Dunkelflaute Risk Lakehouse: PECD × ENTSO-E on Databricks

**Question:** for each European bidding zone, how long and how deep can a low-wind, low-sun period
(*Dunkelflaute*) get across decades of weather years, and what did real day-ahead prices do when one happened?

**Approach:** a Databricks lakehouse that replays today's power system (load and installed wind/solar capacity
of a reference year) under 45 historical weather years from the Pan-European Climate Database (PECD v4.2),
detects Dunkelflaute events, and links them to ENTSO-E market data in an AI/BI dashboard.

![Architecture explainer](docs/media/architecture-explainer.gif)

▶ [Full explainer video (MP4, 54 s)](docs/media/architecture-explainer.mp4) ·
Dashboard demo: _add after the first run, see [docs/dashboard.md](docs/dashboard.md#record-the-demo)_

## Stack

PySpark · Delta Lake · Auto Loader · Unity Catalog · Lakeflow Jobs · Databricks Asset Bundles ·
Databricks SQL / AI/BI dashboards · GitHub Actions · pytest. Batch only, no Kafka.

## Architecture

```mermaid
flowchart LR
    PECD["PECD v4.2<br/>Copernicus CDS"] --> FETCH
    ENTSOE["ENTSO-E<br/>Transparency API"] --> FETCH
    FETCH["fetch scripts<br/>GitHub Actions"] --> LAND
    subgraph DBX["Databricks · Unity Catalog"]
        LAND[("landing<br/>volume")] --> BRONZE["bronze<br/>Auto Loader"] --> SILVER["silver<br/>typed · UTC · MERGE"] --> GOLD["gold<br/>residual load · events"] --> DQ{"DQ gate"} --> DASH["AI/BI<br/>dashboard"]
    end
```

Details, orchestration and the table model: [docs/architecture.md](docs/architecture.md).

## Explore the data

The project uses two open datasets. **ENTSO-E** describes the real power system: hourly load, generation
by technology, installed capacity and day-ahead prices for every European bidding zone. **PECD** (Copernicus)
describes the weather in energy terms: how much of its capacity a wind or solar plant would produce in
every hour of 45 past weather years. How to access and query both: [docs/data-sources.md](docs/data-sources.md).

You can explore the ENTSO-E data on a laptop before running any pipeline. Each command answers one
question and saves a chart to `explore/figures/`:

```bash
python explore/explore.py coverage                # which zones and months are available
python explore/explore.py profile  --zone FR      # when demand is high: hour of day x month
python explore/explore.py prices   --zone DE_LU   # price spread and negative-price hours per year
python explore/explore.py duration                # price duration curves, all zones
python explore/explore.py mix      --zone ES      # monthly generation by technology
python explore/explore.py residual --zone DE_LU   # price vs load minus wind and solar
python explore/explore.py lulls    --zone DE_LU   # the longest real low wind-and-solar periods
```

What each chart shows and how to read it: [docs/exploration.md](docs/exploration.md).

## Documentation

| Doc | What it covers |
| --- | --- |
| [Data sources](docs/data-sources.md) | ENTSO-E API and Copernicus PECD explained: requests, formats, limits, gotchas |
| [Exploring the data](docs/exploration.md) | Commands and charts to analyse the data, and how to read them |
| [Getting started](docs/getting-started.md) | Accounts, keys, local setup, first run |
| [Architecture](docs/architecture.md) | Data flow, orchestration, table model, Unity Catalog layout |
| [Pipeline, step by step](docs/pipeline.md) | Every layer: code, tables, logic, how to check it worked |
| [Design decisions](docs/design-decisions.md) | Why Databricks, why batch, why MERGE, and their trade-offs |
| [Dashboard](docs/dashboard.md) | Pages, widgets, queries, how to build and record it |

## Why Databricks

PECD multiplies hourly data by weather years, zones, technologies and scenarios. Version 1
(10 zones, 3 technologies, 45 weather years) is about 12 million hourly rows; all pan-European zones over
1950–2024 are about 240 million, and climate projections multiply that again. The gold layer joins every
weather year with the reference system and runs rolling windows over it. Delta time travel keeps PECD
releases and ENTSO-E revisions auditable, and Unity Catalog lineage traces every dashboard tile to its raw file.

## Repo layout

| Path | Purpose |
| --- | --- |
| `config/zones.yml` | Zones, EIC and PECD codes, reference year, weather years, event rule |
| `fetch/` | Download ENTSO-E and PECD, upload to the Databricks volume |
| `src/dunkelflaute/` | Tested logic: XML parser, event detection (Python + PySpark), calendar mapping |
| `notebooks/` | `00_setup` · `01_bronze` · `02_silver` · `03_gold` · `04_dq_checks` |
| `dashboards/queries.sql` | Dataset queries for every dashboard widget |
| `databricks.yml` | Asset Bundle: the scheduled job |
| `explore/` | `explore.py`: one command per analysis with charts; `quicklook.py`: text summary per dataset |
| `tests/` | pytest with XML fixtures and synthetic event series |
| `docs/` | Documentation, explainer video and its source script |

## Quick start

```bash
pip install -r requirements.txt && cp .env.example .env   # add ENTSOE_TOKEN
pytest -q
python fetch/entsoe_fetch.py --start 2015-01-01
python fetch/pecd_fetch.py
python fetch/upload_to_volume.py
databricks bundle deploy && databricks bundle run dunkelflaute_pipeline
```

Full walkthrough: [docs/getting-started.md](docs/getting-started.md).

## Method in brief

- Residual load = reference-year load − Σ (PECD capacity factor × reference-year capacity) per zone, weather year, hour.
- Event = ≥ 48 consecutive hours where the 24 h rolling mean of the capacity-weighted renewable index stays below
  50 % of the zone's all-year mean (configurable).
- Empirical return period per zone = (n + 1) / rank of the weather year by its longest event.
- Market link: the same rule applied to actual ENTSO-E generation; prices compared inside vs outside event hours.

## Limitations

Fixed reference-year load (no temperature-driven demand), zones treated as islands (no interconnection),
no storage, hydro or thermal fleet, and an event definition chosen for this project.

## Data credits

Contains modified Copernicus Climate Change Service information (PECD, C3S/ECMWF with ENTSO-E).
Market data from the ENTSO-E Transparency Platform.

## Author

Ahmed Tantawy, data engineer.
