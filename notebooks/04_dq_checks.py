# Databricks notebook source
# MAGIC %md
# MAGIC # 04 · Data quality gate
# MAGIC Each check writes one row to `gold.dq_results`. Any failed check fails the job run,
# MAGIC so a broken refresh never reaches the dashboard silently.

# COMMAND ----------

from datetime import datetime, timezone
from pyspark.sql import functions as F

dbutils.widgets.text("catalog", "energy")
catalog = dbutils.widgets.get("catalog")
s, g = f"{catalog}.silver", f"{catalog}.gold"
run_at = datetime.now(timezone.utc)
results = []


def check(name: str, sql: str, rule: str):
    """sql must return one row with column `bad` = number of violations."""
    bad = spark.sql(sql).first()["bad"] or 0
    results.append((run_at, name, rule, int(bad), bad == 0))

# COMMAND ----------

check("completeness_pecd",
      f"""SELECT count(*) AS bad FROM (
            SELECT zone, tech, climate_year, count(*) AS n FROM {s}.pecd_cf
            GROUP BY ALL HAVING n != 8760)""",
      "8,760 hours per zone x tech x climate year")

check("range_capacity_factor",
      f"SELECT count(*) AS bad FROM {s}.pecd_cf WHERE capacity_factor < 0 OR capacity_factor > 1",
      "0 <= capacity factor <= 1")

check("range_load",
      f"SELECT count(*) AS bad FROM {s}.entsoe_load WHERE load_mw <= 0",
      "load > 0")

check("unique_load",
      f"SELECT count(*) AS bad FROM (SELECT zone, ts_utc FROM {s}.entsoe_load GROUP BY ALL HAVING count(*) > 1)",
      "no duplicate (zone, ts_utc)")

check("freshness_entsoe",
      f"""SELECT count(*) AS bad FROM (
            SELECT zone, max(ts_utc) AS last_ts FROM {s}.entsoe_load GROUP BY zone)
          WHERE last_ts < current_timestamp() - INTERVAL 48 HOURS""",
      "latest ENTSO-E hour < 48 h old")

# PECD-based renewable output vs actual ENTSO-E generation, for years where both exist
check("plausibility_pecd_vs_actual",
      f"""WITH est AS (
            SELECT c.zone, c.climate_year AS year, c.hour_of_year,
                   sum(c.capacity_factor * k.capacity_mw) AS est_mw
            FROM {s}.pecd_cf c
            JOIN {s}.entsoe_capacity k
              ON k.zone = c.zone AND k.year = c.climate_year AND k.prod_type = c.tech
            GROUP BY ALL),
          act AS (
            SELECT zone, year(ts_utc) AS year,
                   (dayofyear(ts_utc) - 1 - CASE WHEN month(ts_utc) > 2 AND year(ts_utc) % 4 = 0 THEN 1 ELSE 0 END) * 24
                     + hour(ts_utc) AS hour_of_year,
                   sum(gen_mw) AS act_mw
            FROM {s}.entsoe_gen
            WHERE prod_type IN ('wind_onshore', 'wind_offshore', 'solar')
              AND NOT (month(ts_utc) = 2 AND day(ts_utc) = 29)
            GROUP BY ALL)
          SELECT count(*) AS bad FROM (
            SELECT e.zone, corr(e.est_mw, a.act_mw) AS r
            FROM est e JOIN act a USING (zone, year, hour_of_year)
            GROUP BY e.zone)
          WHERE r < 0.8""",
      "correlation PECD estimate vs actual generation >= 0.8 per zone")

# COMMAND ----------

df = spark.createDataFrame(results, "run_at timestamp, check string, rule string, violations long, passed boolean")
df.write.format("delta").mode("append").saveAsTable(f"{g}.dq_results")
display(df)

failed = [r[1] for r in results if not r[4]]
if failed:
    raise Exception(f"Data quality checks failed: {failed}")
