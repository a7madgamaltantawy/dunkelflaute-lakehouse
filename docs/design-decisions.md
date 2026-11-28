# Design decisions

Each decision is written as: the context, what was chosen, and what it costs.

## DD-01 · Databricks rather than a single-machine stack

**Context.** PECD multiplies hourly data by climate years, zones, technologies and scenarios. Version 1
(10 zones × 3 technologies × 45 climate years × 8,760 h) is about 12 million rows; all pan-European zones
over 1950–2024 are about 240 million; projections under four SSP scenarios multiply that again. The gold
layer joins every climate year with the reference system and runs rolling windows across it.

**Decision.** PySpark on Databricks serverless, Delta tables, Unity Catalog.

**Trade-off.** Version 1 alone would run in DuckDB or Polars on a laptop. Databricks is chosen so the same
code scales to the full PECD, and for Delta versioning, lineage and scheduling in one platform.

## DD-02 · Batch, no Kafka

**Context.** ENTSO-E publishes with a lag of hours; PECD is released a few times per year.

**Decision.** Batch ingestion with Auto Loader in `availableNow` mode: it reads only new files, then stops.

**Trade-off.** No sub-hour freshness, which no consumer of this data needs. Streaming would add a broker,
always-on compute and operational load for no gain.

## DD-03 · Download outside Databricks

**Context.** Databricks Free Edition restricts outbound internet access to a limited set of domains.

**Decision.** Small Python scripts (`fetch/`) download raw files locally or in GitHub Actions and upload
them to a Unity Catalog volume.

**Trade-off.** One extra moving part. On a paid workspace the fetch becomes the first task of the job and
nothing downstream changes, because everything after the volume reads files, not APIs.

## DD-04 · Keep raw files and an untouched bronze layer

**Decision.** Files are stored exactly as received; bronze adds only metadata (`_source_file`,
`_ingested_at`), all PECD columns are read as strings.

**Why.** Parsing bugs are fixed by reprocessing, not by downloading again. Bronze is the audit trail.

## DD-05 · One zone key and one calendar in silver

**Context.** ENTSO-E uses EIC codes (`10YFR-RTE------C`), PECD uses its own zone codes, timestamps come in
15-minute and hourly resolution, and leap years have 8,784 hours.

**Decision.** `config/zones.yml` maps every source code to one `zone` key. All timestamps are UTC and
averaged to hourly. Every climate year is mapped to a fixed 8,760-hour calendar (`hour_of_year`, leap day dropped).

**Why.** Gold joins are simple equality joins, and the mapping lives in one reviewed file, not in code.

## DD-06 · `MERGE` on natural keys

**Context.** ENTSO-E revises recent values; the fetch re-downloads the current month every day.

**Decision.** Silver writes use Delta `MERGE` on the natural key (for example `zone, ts_utc`), after keeping
only the newest copy of each re-fetched file.

**Why.** Re-runs are idempotent: running the job twice gives the same result, and revised values replace
old ones without duplicates.

## DD-07 · Reference-year replay (adequacy-study method)

**Decision.** Load and installed capacity are fixed to one reference year (2025) and replayed under every
PECD climate year. This is the logic ENTSO-E adequacy assessments use with PECD.

**Trade-off.** Ignores how temperature changes demand and treats each zone as an island; listed as
limitations and version-2 work.

## DD-08 · Event rule in config, with sensitivity

**Context.** There is no single official definition of a Dunkelflaute.

**Decision.** ≥ 48 consecutive hours with the 24 h rolling mean of the capacity-weighted renewable index
below 50 % of the zone's all-year mean. Parameters live in `config/zones.yml`; re-running gold with
24/48/96 h and 30/50 % variants shows how sensitive the ranking is (a dashboard toggle is version-2 work).

**Why.** The result depends on the definition, so the definition is visible and testable, not hidden in code.

## DD-09 · Logic in a tested package, notebooks as thin orchestration

**Decision.** XML parsing, event detection and calendar mapping live in `src/dunkelflaute/` with pytest
tests. Notebooks call these functions and handle Spark I/O.

**Why.** The parts most likely to be wrong are unit-tested in CI in seconds, without a cluster.

## DD-10 · Data-quality gate before the dashboard

**Decision.** `04_dq_checks` runs after gold and raises an error on any failed check (completeness, ranges,
uniqueness, freshness, PECD-vs-actual plausibility). Results are kept in `gold.dq_results`.

**Why.** A failed run is visible in the job history; a silently wrong dashboard is not.

## DD-11 · Infrastructure as code

**Decision.** The job is declared in `databricks.yml` and deployed with Databricks Asset Bundles.

**Why.** Job changes are reviewed in pull requests and can be redeployed into a fresh workspace in one command.
