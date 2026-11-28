# Exploring the data

How to look at the ENTSO-E data yourself, before and alongside the pipeline: what to run, what each
chart shows, and how to read it. Background on the sources themselves: [data-sources.md](data-sources.md).

## Setup

```bash
pip install -r requirements.txt                    # includes pandas and matplotlib
python fetch/entsoe_fetch.py --start 2015-01-01    # or a shorter range to start with, e.g. 2023-01-01
```

All commands below run on your laptop, on the raw files in `data/landing/entsoe/`. No Databricks needed.
The first run parses the XML and caches it in `data/cache/`; later runs take seconds.
Charts are saved to `explore/figures/`.

## The commands

| Command | Question it answers | Chart |
| --- | --- | --- |
| `python explore/explore.py coverage` | Which zones and months do I actually have? | Heatmap zone × month, per dataset |
| `python explore/explore.py profile --zone FR` | When is electricity demand high? | Load by hour of day × month, plus daily load over time |
| `python explore/explore.py prices --zone DE_LU` | How do prices move, and how often are they negative? | Monthly median with 10–90 % band; negative-price hours per year |
| `python explore/explore.py duration` | How do zones compare across the whole year? | Price duration curves, all zones |
| `python explore/explore.py mix --zone ES` | What produces the electricity? | Monthly generation by technology |
| `python explore/explore.py residual --zone DE_LU` | Does less wind and solar mean higher prices? | Price vs residual load, coloured by wind + solar share |
| `python explore/explore.py lulls --zone DE_LU` | When were the real low wind-and-solar periods? | Wind + solar output with periods of ≥ 48 h shaded |
| `python explore/explore.py all --zone DE_LU` | Everything above for one zone | All charts |

Options: `--zone` (any key from `config/zones.yml`), `--year 2024` to focus on one year,
`--refresh` to re-parse after new downloads. For a quick text summary of one dataset:
`python explore/quicklook.py price`.

## How to read each chart

**coverage** · Start here. Yellow is complete, dark is missing. Expect gaps: `DE_LU` prices only start in
October 2018 (the German-Austrian zone was split), and some zones report generation by type only from
certain years. Every other chart is only as good as this one.

**profile** · The heatmap shows the shape of demand: a winter evening peak in most northern zones, and a
flatter or summer-heavy pattern in the south (air conditioning). The right panel shows the seasonal
cycle and drops at holidays. Residual load builds on this.

**prices** · The band shows how wide prices spread within a month. The 2021–2023 energy crisis should stand
out clearly. Negative prices happen when must-run and renewable output exceeds demand; their growth over the
years is a direct signal of rising solar and wind.

**duration** · Each line sorts one zone's hours from most to least expensive. A flat curve means stable
prices; a steep left end means scarcity hours; a long tail below zero means frequent oversupply.
Comparing zones shows where flexibility (storage, interconnection) is worth the most.

**mix** · The technology mix per month. Look for the summer solar bulge, winter wind, and how gas or coal
fill the gaps. The printed share of wind + solar is the zone's exposure to weather.

**residual** · Residual load = load − wind − solar: what the rest of the system must cover. If the dots
form a rising band, prices are driven by that remainder: the core link between weather and market in
this project. Bright dots (high wind + solar share) sit low; dark dots sit high. The printed correlation
`r` measures how tight the link is.

**lulls** · The same event rule as the pipeline, applied to actual generation: a 24 h rolling mean of
wind + solar below 50 % of normal for at least 48 h. The longest periods are listed with dates. This is
the observed history; the pipeline asks the same question for 45 weather years using PECD.

## Exploration questions worth answering

1. Which zone has the most negative-price hours, and has that grown every year?
2. In the `residual` chart, at what residual load do prices jump? That is roughly where gas plants set the price.
3. Do the longest lulls in `lulls` fall in winter? Check them against the price chart for the same weeks.
4. How different are two neighbouring zones (`DE_LU` vs `FR`, `ES` vs `PT`) on the duration curve?

## Exploring PECD

Once PECD files are downloaded (`python fetch/pecd_fetch.py`), look at one file with pandas:

```python
import pandas as pd, zipfile
z = zipfile.ZipFile("data/landing/pecd/wind_onshore/1990.zip")
df = pd.read_csv(z.open(z.namelist()[0]), comment="#")
print(df.head())                 # one timestamp column, one column per zone code
print(df.describe().T.head(10))  # capacity factors between 0 and 1
```

Good first questions: which zone has the highest average wind capacity factor, and how much does the
yearly average vary between climate years?

## Exploring in Databricks

After the pipeline has run, the same questions can be asked in SQL across all data:

```sql
-- negative-price hours per zone and year
SELECT zone, year(ts_utc) AS year, count_if(price_eur_mwh < 0) AS negative_hours
FROM energy.silver.entsoe_price GROUP BY ALL ORDER BY zone, year;

-- the ten longest Dunkelflaute events across all climate years
SELECT zone, climate_year, start_date, days, round(deficit_gwh) AS deficit_gwh
FROM energy.gold.dunkelflaute_events ORDER BY days DESC LIMIT 10;
```
