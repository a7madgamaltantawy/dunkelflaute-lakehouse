# Architecture

The pipeline is a batch medallion lakehouse. Raw files are downloaded outside Databricks, land in a
Unity Catalog volume, and move through bronze, silver and gold in one scheduled job. The dashboard reads
only from gold.

## Data flow

```mermaid
flowchart LR
    subgraph SRC["Open data sources"]
        PECD["PECD v4.2<br/>Copernicus CDS API<br/>hourly CF per zone,<br/>climate years 1950+"]
        ENTSOE["ENTSO-E Transparency<br/>REST API, XML<br/>load, prices,<br/>capacity, generation"]
    end

    subgraph EXT["Outside Databricks"]
        FETCH["fetch/*.py<br/>local or GitHub Actions<br/>(daily 03:30 UTC)"]
    end

    subgraph DBX["Databricks workspace · Unity Catalog: energy"]
        LAND[("raw.landing<br/>volume<br/>CSV + XML files")]
        BRONZE["bronze<br/>Auto Loader<br/>raw + metadata"]
        SILVER["silver<br/>typed · UTC · hourly<br/>one zone key · MERGE"]
        GOLD["gold<br/>residual load · events<br/>risk · market link"]
        DQ{"DQ checks<br/>fail = stop"}
        DASH["AI/BI dashboard<br/>3 pages"]
    end

    PECD --> FETCH
    ENTSOE --> FETCH
    FETCH -->|upload new / changed files| LAND
    LAND -->|availableNow| BRONZE --> SILVER --> GOLD --> DQ --> DASH
```

## Orchestration

```mermaid
flowchart LR
    GH["GitHub Actions<br/>fetch-entsoe<br/>03:30 UTC"] -.->|files| V[("landing volume")]
    subgraph JOB["Lakeflow Job: dunkelflaute_pipeline · daily 06:15 Europe/Berlin"]
        B[bronze_ingest] --> S[silver_transform] --> G[gold_build] --> Q[dq_checks]
    end
    V -.-> B
```

The job is defined in `databricks.yml` (Databricks Asset Bundle) and deployed from Git with
`databricks bundle deploy`, so the job definition is versioned like code.

## Table model

```mermaid
erDiagram
    SILVER_PECD_CF {
        string zone PK
        string tech PK
        int climate_year PK
        int hour_of_year PK
        double capacity_factor
    }
    SILVER_ENTSOE_LOAD {
        string zone PK
        timestamp ts_utc PK
        double load_mw
    }
    SILVER_ENTSOE_CAPACITY {
        string zone PK
        string prod_type PK
        int year PK
        double capacity_mw
    }
    GOLD_RESIDUAL_LOAD_CY {
        string zone
        int climate_year
        int hour_of_year
        double res_index
        double residual_load_mw
    }
    GOLD_DUNKELFLAUTE_EVENTS {
        string zone
        int climate_year
        int start_hour
        int hours
        double deficit_gwh
    }
    GOLD_ZONE_CY_RISK {
        string zone
        int climate_year
        int max_event_hours
        double return_period_years
    }
    SILVER_PECD_CF ||--o{ GOLD_RESIDUAL_LOAD_CY : "weather"
    SILVER_ENTSOE_LOAD ||--o{ GOLD_RESIDUAL_LOAD_CY : "reference-year load"
    SILVER_ENTSOE_CAPACITY ||--o{ GOLD_RESIDUAL_LOAD_CY : "reference-year capacity"
    GOLD_RESIDUAL_LOAD_CY ||--o{ GOLD_DUNKELFLAUTE_EVENTS : "event detection"
    GOLD_DUNKELFLAUTE_EVENTS ||--o{ GOLD_ZONE_CY_RISK : "ranking"
```

Full list of tables and columns: [pipeline.md](pipeline.md).

## Unity Catalog layout

| Schema | Holds | Written by |
| --- | --- | --- |
| `energy.raw` | `landing` volume (raw files), `checkpoints` volume | fetch scripts, Auto Loader |
| `energy.bronze` | `pecd_<tech>`, `entsoe_raw` | `01_bronze` |
| `energy.silver` | `pecd_cf`, `pecd_temp`, `entsoe_load`, `entsoe_price`, `entsoe_capacity`, `entsoe_gen` | `02_silver` |
| `energy.gold` | `residual_load_cy`, `dunkelflaute_events`, `zone_cy_risk`, `price_vs_residual`, `dq_results` | `03_gold`, `04_dq_checks` |

Why each piece exists: [design-decisions.md](design-decisions.md).
