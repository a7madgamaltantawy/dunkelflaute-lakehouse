# Data sources: exploring ENTSO-E and PECD

A guide for anyone who wants to understand, query or reuse the two open datasets behind this project,
independent of the pipeline code.

| | ENTSO-E Transparency Platform | Pan-European Climate Database (PECD) |
| --- | --- | --- |
| What it describes | The real power system and market: load, prices, generation, capacity | Weather turned into energy terms: hourly wind and solar capacity factors, temperature, hydro |
| Who publishes it | ENTSO-E, the association of European transmission system operators | Copernicus Climate Change Service (C3S) with ENTSO-E |
| Time span used here | 2015 to today | Historical climate years (1950 onward; v1 of this project uses 1980–2024) |
| Resolution | 15 min or hourly, per bidding zone | Hourly, per zone or per 0.25° grid cell |
| Access | Free account + API token | Free account + API key + licence acceptance |
| Format | XML (IEC 62325) | CSV (zone time series) or NetCDF (grid) |
| Used in this repo for | Today's system (reference-year load and capacity) and the market link (prices) | Every past weather year, replayed on today's system |

---

## 1 · ENTSO-E Transparency Platform

### What it is

The Transparency Platform publishes the data that EU Regulation 543/2013 requires transmission system
operators to make public. Every bidding zone in Europe reports load, generation, capacity, prices,
cross-border flows and outages in one place.

### Getting access

1. Register at [transparency.entsoe.eu](https://transparency.entsoe.eu).
2. Email `transparency@entsoe.eu` with subject **"RESTful API access"** and your registered email in the body.
3. When access is granted, go to **My Account → Web API Access → Generate Token**. The token is shown once.

### Anatomy of a request

There is one endpoint. What you get depends only on the query parameters.

```
GET https://web-api.tp.entsoe.eu/api
    ?securityToken=<your token>
    &documentType=A44                  # what: day-ahead prices
    &in_Domain=10YFR-RTE------C        # where: bidding zone (EIC code)
    &out_Domain=10YFR-RTE------C
    &periodStart=202501010000          # when: yyyyMMddHHmm, UTC
    &periodEnd=202501020000
```

| Parameter | Meaning | Example |
| --- | --- | --- |
| `documentType` | Which dataset | `A44` prices, `A65` load, `A68` installed capacity, `A75` actual generation |
| `processType` | Which version of it | `A16` realised (actual), `A01` day-ahead forecast, `A33` year-ahead |
| `in_Domain` / `out_Domain` / `outBiddingZone_Domain` | Bidding zone as an EIC code; which name a dataset expects is listed in the API guide | `10Y1001A1001A82H` = DE-LU |
| `periodStart` / `periodEnd` | Time window, UTC | `202501010000` |
| `psrType` (optional) | Filter by production type | `B16` solar, `B18` wind offshore, `B19` wind onshore |

The four requests this project uses:

| Dataset | Parameters | Resolution |
| --- | --- | --- |
| Actual total load | `documentType=A65&processType=A16&outBiddingZone_Domain=<EIC>` | 15 min or hourly, depending on the zone |
| Day-ahead prices | `documentType=A44&in_Domain=<EIC>&out_Domain=<EIC>` | Hourly until 30 Sep 2025, 15 min since 1 Oct 2025 |
| Installed capacity per type | `documentType=A68&processType=A33&in_Domain=<EIC>` | One value per year |
| Actual generation per type | `documentType=A75&processType=A16&in_Domain=<EIC>` | 15 min or hourly |

Zone codes for the 10 zones in this project are in [`config/zones.yml`](../config/zones.yml).

### Anatomy of a response

```xml
<Publication_MarketDocument>
  <type>A44</type>
  <TimeSeries>
    <curveType>A03</curveType>                 <!-- A03: repeated values may be omitted -->
    <Period>
      <timeInterval>
        <start>2025-01-01T23:00Z</start>       <!-- always UTC -->
        <end>2025-01-02T23:00Z</end>
      </timeInterval>
      <resolution>PT60M</resolution>           <!-- PT15M, PT30M, PT60M or P1Y -->
      <Point><position>1</position><price.amount>80.5</price.amount></Point>
      <Point><position>3</position><price.amount>95.0</price.amount></Point>
      ...
```

Each `Point` is one time slot: timestamp = `start + (position − 1) × resolution`. Values are in
`<quantity>` (MW) or `<price.amount>` (EUR/MWh). With curve type `A03`, a missing position means
"same value as the previous one". The parser in
[`src/dunkelflaute/entsoe_xml.py`](../src/dunkelflaute/entsoe_xml.py) handles all of this and is
tested against the fixtures in [`tests/fixtures/`](../tests/fixtures/).

When there is no data, the API returns an `Acknowledgement_MarketDocument` with a reason text instead
of an error code. The parser raises a clear error for it.

### Limits and gotchas

| Gotcha | What it means for you |
| --- | --- |
| **400 requests per minute** per token | Exceeding it gets HTTP 429 and a temporary ban. Pause between requests. |
| **At most one year per request** for load, prices and generation | Request whole years, not months, to cut the number of calls. |
| **Slow or dropped responses** | Single requests sometimes take minutes. Use long timeouts and retries (see `fetch/entsoe_fetch.py`). |
| **15-minute day-ahead prices since 1 Oct 2025** | Price series switch from hourly to quarter-hourly. This project averages to hourly. |
| **Bidding zones change over time** | The DE-AT-LU zone was split on 1 Oct 2018; the `DE_LU` code returns no prices before that. Check each zone's history. |
| **Values are revised** | Recent data is corrected for weeks. Re-fetch the latest month and upsert, never append blindly. |
| **Timestamps are UTC** | Convert only for display. Local-time days have 23 or 25 hours at clock changes. |
| **Gaps** | Some zones miss hours or whole series for some types. Check coverage before analysis. |

### Explore it yourself

Quick test in a terminal (put your token in the `ENTSOE_TOKEN` variable first):

```bash
curl -s "https://web-api.tp.entsoe.eu/api?securityToken=$ENTSOE_TOKEN&documentType=A44&in_Domain=10YFR-RTE------C&out_Domain=10YFR-RTE------C&periodStart=202501010000&periodEnd=202501020000" | head -40
```

Summarise everything you have downloaded so far (coverage per zone, value ranges, and an optional chart):

```bash
python explore/quicklook.py price          # or: load, gen, capacity
python explore/quicklook.py price --plot   # writes explore/price_overview.png
```

---

## 2 · Pan-European Climate Database (PECD)

### What it is

PECD translates weather into the quantities a power-system model needs: how much of its installed
capacity a wind or solar plant would produce in each hour (the **capacity factor**, 0–1), plus temperature
and hydropower-related variables. ENTSO-E uses it in its European adequacy assessments (ERAA) and
network plans: instead of one "typical" year, the system is tested against many historical and projected
weather years, called **climate years**.

Since version 4, C3S produces PECD with ENTSO-E and publishes it on the
[Copernicus Climate Data Store](https://cds.climate.copernicus.eu/datasets/sis-energy-pecd).
Version 4.1 was released in December 2024 and version 4.2 in mid-2025; an updated release was announced
in January 2026.

### What is in it

| Dimension | Options |
| --- | --- |
| Period | **Historical** (reanalysis-based) and **future projections** under four scenarios: SSP1-2.6, SSP2-4.5, SSP3-7.0, SSP5-8.5 |
| Variables | Capacity factors for onshore wind, offshore wind and solar PV; temperature; hydropower variables (see the dataset page for the full list) |
| Time | Hourly |
| Space, gridded | 0.25° × 0.25° over a pan-European domain |
| Space, aggregated | Country (NUTS 0), sub-country (NUTS 2), and ENTSO-E modelling zones: PEON/PEOF (onshore/offshore zones used in ERAA 2025) and P2ON/P2OF (ERAA 2026) |

This project uses the **historical, zone-aggregated, hourly** time series: the smallest form that still
gives every climate year for every bidding zone.

### Getting access

1. Create an account on the [Climate Data Store](https://cds.climate.copernicus.eu) and copy your API key into `~/.cdsapirc`.
2. Open the PECD dataset page, **Download** tab, and accept the licence (once).
3. Pick one combination in the form and click **Show API request code**. Copy that request into
   [`fetch/pecd_fetch.py`](../fetch/pecd_fetch.py); the script then loops over variables and years.

### What a file looks like

Zone time series arrive as zipped CSV in a **wide** layout: one timestamp column, then one column per zone
code, one row per hour. Check the header of your first file:

```bash
unzip -p data/landing/pecd/wind_onshore/1990.zip | head -3
```

The silver notebook turns this into a long table (`zone, tech, climate_year, hour_of_year, capacity_factor`)
and maps PECD zone codes to the project's zone keys using `config/zones.yml`.

### Gotchas

| Gotcha | What it means for you |
| --- | --- |
| **Capacity factor, not MW** | Multiply by installed capacity (from ENTSO-E `A68`) to get MW. |
| **Climate year ≠ calendar year of the system** | "Climate year 1997" means 1997's weather applied to today's (or a future) power system. |
| **PECD zones ≠ ENTSO-E bidding zones** | Codes and boundaries differ; offshore has its own zones. Keep the mapping in one reviewed file. |
| **Leap years** | 1980, 1984 … have 8,784 hours. This project drops 29 February so every year aligns to 8,760 hours. |
| **Versions differ** | Bias correction and zone definitions change between releases. Record the version you used. |
| **Size grows fast** | Zones × variables × climate years × scenarios × 8,760 hours: hundreds of millions of rows, billions on the grid. |

---

## 3 · How the two sources fit together

| Question | ENTSO-E gives | PECD gives |
| --- | --- | --- |
| How much wind and solar is installed today? | `A68` installed capacity | — |
| How much would it produce under the weather of year Y? | — | Capacity factor × that capacity |
| How much power is needed each hour? | `A65` actual load (reference year) | Temperature, for demand modelling (version 2) |
| Is the PECD weather realistic? | `A75` actual generation | Same-year capacity factors (compared in the DQ checks) |
| Does scarcity show up in prices? | `A44` day-ahead prices | — |

## Sources

- [ENTSO-E Transparency Platform RESTful API user guide](https://transparency.entsoe.eu/content/static_content/Static%20content/web%20api/Guide.html)
- [ENTSO-E API rate limits (Transparency Platform help centre)](https://transparencyplatform.zendesk.com/hc/en-us/articles/12783148966036-API-Rate-Limit-Part-1)
- [SDAC 15-minute market time unit go-live, EU Commission](https://energy.ec.europa.eu/news/eu-electricity-trading-day-ahead-markets-becomes-more-dynamic-2025-10-01_en)
- [PECD on the Copernicus Climate Data Store](https://cds.climate.copernicus.eu/datasets/sis-energy-pecd)
- [PECD update announcement, Copernicus Energy hub (Jan 2026)](https://energy.hub.copernicus.eu/pan-european-climate-database-update-what-it-means-users-energy-sector)
