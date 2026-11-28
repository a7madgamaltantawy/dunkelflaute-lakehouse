# Pipeline, step by step

Each step lists what it does, where the code is, what it writes, and how to check it worked.

## Step 0 · Fetch raw data (outside Databricks)

| | |
| --- | --- |
| Code | `fetch/entsoe_fetch.py`, `fetch/pecd_fetch.py`, `fetch/upload_to_volume.py` |
| Input | ENTSO-E REST API (token in `.env`), Copernicus CDS API (key in `~/.cdsapirc`) |
| Output | `data/landing/entsoe/<dataset>/<ZONE>_<YYYY>.xml`, `data/landing/pecd/<tech>/<year>.zip`, then the volume `/Volumes/energy/raw/landing/` |

- ENTSO-E is requested per zone × dataset × **year** (`A65` load, `A44` prices, `A68` capacity, `A75` generation),
  the largest window the API allows: about 480 requests for 10 zones since 2015 instead of about 5,700 monthly ones.
  Finished years are skipped (also when they exist as 12 monthly files from an earlier run); the current year
  is re-fetched to pick up revisions.
- Slow or dropped responses are retried up to 6 times with growing waits; a year that still fails is listed
  at the end and fetched on the next run.
- PECD requests are copied from the CDS download form ("Show API request code") into `BASE_REQUEST`.
- The upload script expands PECD zips into CSV and uploads only new or changed files.

**Check:** `grep -L "price.amount" data/landing/entsoe/price/*.xml` prints nothing.

## Step 1 · Bronze (`notebooks/01_bronze.py`)

Auto Loader with `trigger(availableNow=True)` reads files it has not seen before.

| Table | Content |
| --- | --- |
| `bronze.pecd_wind_onshore`, `_wind_offshore`, `_solar`, `_t2m` | PECD CSV rows, all columns as string, `_source_file`, `_ingested_at` |
| `bronze.entsoe_raw` | one row per XML file: `xml`, `dataset`, `zone`, `period` (year or month), `_ingested_at` |

**Check:** the last cell shows file counts per dataset.

## Step 2 · Silver (`notebooks/02_silver.py`)

- PECD: unpivot zone columns, map codes to `zone`, drop 29 Feb, add `climate_year` and `hour_of_year`.
- ENTSO-E: keep the newest copy of each file, parse XML with `dunkelflaute.entsoe_xml`, keep the newest value
  per timestamp (yearly and older monthly files may overlap), average to hourly,
  map production types (`B16` solar, `B18` offshore, `B19` onshore).
- Only bronze rows newer than the last processed `_ingested_at` are read; writes use `MERGE`.

| Table | Grain | Main columns |
| --- | --- | --- |
| `silver.pecd_cf` | zone × tech × climate year × hour | `capacity_factor` |
| `silver.pecd_temp` | zone × climate year × hour | `t2m_c` |
| `silver.entsoe_load` | zone × hour | `load_mw` |
| `silver.entsoe_price` | zone × hour | `price_eur_mwh` |
| `silver.entsoe_capacity` | zone × production type × year | `capacity_mw` |
| `silver.entsoe_gen` | zone × production type × hour | `gen_mw` |

**Check:** the last cell shows row counts; `pecd_cf` should have 8,760 rows per zone × tech × year.

## Step 3 · Gold (`notebooks/03_gold.py`)

1. **Reference system:** hourly load and installed capacity of `reference_year`.
2. **Residual load:** for every zone × climate year × hour,
   `res_mw = Σ CF × capacity`, `res_index = res_mw / Σ capacity`, `residual_load_mw = load − res_mw`.
3. **Events:** `dunkelflaute.events.detect_events_spark` (window functions, gaps-and-islands).
4. **Risk:** per zone × climate year: longest event, total deficit, P95 residual load,
   empirical return period `(n + 1) / rank`.
5. **Market link:** the same event rule on actual ENTSO-E generation; each hour flagged and joined with its price.

| Table | Content |
| --- | --- |
| `gold.residual_load_cy` | hourly residual load per zone × climate year (partitioned by zone) |
| `gold.dunkelflaute_events` | one row per event: start, hours, days, mean index, deficit (GWh) |
| `gold.zone_cy_risk` | one row per zone × climate year with return period |
| `gold.price_vs_residual` | historical hours: load, renewable generation, residual load, price, event flag |

**Check:** the last cell lists the worst event per zone.

## Step 4 · Data-quality gate (`notebooks/04_dq_checks.py`)

| Check | Rule |
| --- | --- |
| completeness_pecd | 8,760 hours per zone × tech × climate year |
| range_capacity_factor | 0 ≤ CF ≤ 1 |
| range_load | load > 0 |
| unique_load | no duplicate `(zone, ts_utc)` |
| freshness_entsoe | latest hour < 48 h old |
| plausibility_pecd_vs_actual | correlation of PECD estimate and actual generation ≥ 0.8 per zone |

Results are appended to `gold.dq_results`; any failure fails the job.

## Step 5 · Dashboard

See [dashboard.md](dashboard.md).

## Step 6 · Schedule and deploy

```bash
databricks bundle validate
databricks bundle deploy
databricks bundle run dunkelflaute_pipeline
```

The job runs daily at 06:15 Europe/Berlin, after the GitHub Actions fetch at 03:30 UTC.
