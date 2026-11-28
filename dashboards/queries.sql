-- Dataset queries for the AI/BI dashboard "Dunkelflaute risk".
-- Create one dataset per query in the dashboard editor. `:zones` is a multi-select
-- parameter bound to the global Zone filter; replace `energy` if you use another catalog.

-- =========================== Page 1 · Risk overview ===========================

-- 1a. Heatmap: worst event duration (days) by zone x climate year
SELECT zone,
       climate_year,
       max_event_hours / 24.0 AS worst_event_days,
       total_deficit_gwh
FROM energy.gold.zone_cy_risk
WHERE array_contains(:zones, zone)
ORDER BY zone, climate_year;

-- 1b. Bar: 1-in-10 and 1-in-20 year event duration per zone
--     (the longest event among years whose return period reaches the target)
SELECT zone,
       min(CASE WHEN return_period_years >= 10 THEN max_event_hours END) / 24.0 AS one_in_10_days,
       min(CASE WHEN return_period_years >= 20 THEN max_event_hours END) / 24.0 AS one_in_20_days
FROM energy.gold.zone_cy_risk
WHERE array_contains(:zones, zone)
GROUP BY zone
ORDER BY one_in_20_days DESC;

-- 1c. KPI counters
SELECT max(days)                                   AS longest_event_days,
       round(max(deficit_gwh), 0)                  AS largest_deficit_gwh,
       max_by(zone, days)                          AS zone_with_longest_event,
       max_by(climate_year, days)                  AS year_of_longest_event,
       count(*)                                    AS events_total
FROM energy.gold.dunkelflaute_events
WHERE array_contains(:zones, zone);

-- =========================== Page 2 · Event drill-down ========================

-- 2a. Bar: number of events by start month (seasonality)
SELECT start_month, zone, count(*) AS events
FROM energy.gold.dunkelflaute_events
WHERE array_contains(:zones, zone)
GROUP BY start_month, zone
ORDER BY start_month;

-- 2b. Line: the single worst event per zone, hourly, with 3 days either side
WITH worst AS (
  SELECT zone, max_by(climate_year, hours) AS climate_year, max_by(start_hour, hours) AS start_hour,
         max_by(end_hour, hours) AS end_hour
  FROM energy.gold.dunkelflaute_events
  GROUP BY zone)
SELECT r.zone, r.climate_year, r.hour_of_year - w.start_hour AS hours_from_start,
       r.res_index, r.residual_load_mw, r.load_mw,
       r.hour_of_year BETWEEN w.start_hour AND w.end_hour AS in_event
FROM energy.gold.residual_load_cy r
JOIN worst w USING (zone, climate_year)
WHERE r.hour_of_year BETWEEN w.start_hour - 72 AND w.end_hour + 72
  AND array_contains(:zones, r.zone)
ORDER BY r.zone, hours_from_start;

-- 2c. Table: all events
SELECT zone, climate_year, start_date, days, round(mean_index, 3) AS mean_res_index,
       round(deficit_gwh, 0) AS deficit_gwh
FROM energy.gold.dunkelflaute_events
WHERE array_contains(:zones, zone)
ORDER BY days DESC;

-- =========================== Page 3 · Market link =============================

-- 3a. Scatter: price vs actual residual load (sampled for speed), event hours highlighted
SELECT zone, ts_utc, actual_residual_mw / 1000 AS residual_load_gw, price_eur_mwh, is_event_hour
FROM energy.gold.price_vs_residual TABLESAMPLE (10 PERCENT)
WHERE array_contains(:zones, zone);

-- 3b. Box plot input: price distribution, event hours vs other hours
SELECT zone,
       CASE WHEN is_event_hour THEN 'Dunkelflaute hours' ELSE 'Other hours' END AS hour_type,
       price_eur_mwh
FROM energy.gold.price_vs_residual
WHERE array_contains(:zones, zone);

-- 3c. Summary table: median price uplift during actual events
SELECT zone,
       percentile_approx(CASE WHEN is_event_hour THEN price_eur_mwh END, 0.5)     AS median_price_event,
       percentile_approx(CASE WHEN NOT is_event_hour THEN price_eur_mwh END, 0.5) AS median_price_other,
       count_if(is_event_hour)                                                     AS event_hours
FROM energy.gold.price_vs_residual
WHERE array_contains(:zones, zone)
GROUP BY zone
ORDER BY zone;

-- =========================== Data quality page ================================

SELECT run_at, check, rule, violations, passed
FROM energy.gold.dq_results
QUALIFY run_at = max(run_at) OVER ()
ORDER BY passed, check;
