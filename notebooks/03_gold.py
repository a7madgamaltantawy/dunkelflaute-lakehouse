# Databricks notebook source
# MAGIC %md
# MAGIC # 03 · Gold: residual load, Dunkelflaute events, risk per climate year, market link
# MAGIC Today's system (reference-year load and installed capacity) is replayed under the weather
# MAGIC of every PECD climate year. See the project doc, "Analytics method".

# COMMAND ----------

# MAGIC %pip install -q pyyaml

# COMMAND ----------

import os, sys
from pathlib import Path
sys.path.append(os.path.abspath("../src"))

from pyspark.sql import Window, functions as F

from dunkelflaute import config as cfgmod
from dunkelflaute.calendar_map import spark_hour_of_year
from dunkelflaute.events import detect_events_spark

dbutils.widgets.text("catalog", "energy")
catalog = dbutils.widgets.get("catalog")
spark.conf.set("spark.sql.session.timeZone", "UTC")

cfg = cfgmod.load(Path(os.getcwd()))
ref_year = cfg["reference_year"]
rule = cfg["event_rule"]
TECHS = ["wind_onshore", "wind_offshore", "solar"]
s, g = f"{catalog}.silver", f"{catalog}.gold"

# COMMAND ----------

# MAGIC %md
# MAGIC ## 1 · Reference system: hourly load and installed capacity of the reference year

# COMMAND ----------

ref_load = (spark.table(f"{s}.entsoe_load")
            .filter(F.year("ts_utc") == ref_year)
            .filter(~((F.month("ts_utc") == 2) & (F.dayofmonth("ts_utc") == 29)))
            .withColumn("hour_of_year", F.expr(spark_hour_of_year("ts_utc")))
            .select("zone", "hour_of_year", "load_mw"))

ref_cap = (spark.table(f"{s}.entsoe_capacity")
           .filter(F.col("year") == ref_year)
           .groupBy("zone").pivot("prod_type", TECHS).agg(F.first("capacity_mw"))
           .na.fill(0.0, TECHS))
for t in TECHS:
    ref_cap = ref_cap.withColumnRenamed(t, f"cap_{t}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 2 · Residual load for every zone x climate year x hour

# COMMAND ----------

cf = (spark.table(f"{s}.pecd_cf")
      .groupBy("zone", "climate_year", "hour_of_year")
      .pivot("tech", TECHS).agg(F.first("capacity_factor"))
      .na.fill(0.0, TECHS))

res_mw = sum(F.col(t) * F.col(f"cap_{t}") for t in TECHS)
res_cap = sum(F.col(f"cap_{t}") for t in TECHS)

residual = (cf.join(ref_cap, "zone").join(ref_load, ["zone", "hour_of_year"])
              .withColumn("res_mw", res_mw)
              .withColumn("res_cap_mw", res_cap)
              .withColumn("res_index", F.col("res_mw") / F.col("res_cap_mw"))
              .withColumn("residual_load_mw", F.col("load_mw") - F.col("res_mw"))
              .select("zone", "climate_year", "hour_of_year", "load_mw", *TECHS,
                      "res_mw", "res_cap_mw", "res_index", "residual_load_mw"))

(residual.write.format("delta").mode("overwrite").option("overwriteSchema", "true")
         .partitionBy("zone").saveAsTable(f"{g}.residual_load_cy"))

# COMMAND ----------

# MAGIC %md
# MAGIC ## 3 · Dunkelflaute events

# COMMAND ----------

events = (detect_events_spark(spark.table(f"{g}.residual_load_cy"), rule["window_hours"],
                              rule["threshold_share"], rule["min_hours"])
          # approximate calendar position on a non-leap year, for display only
          .withColumn("start_date", F.expr("date_add(make_date(2001, 1, 1), CAST(start_hour / 24 AS INT))"))
          .withColumn("start_month", F.month("start_date"))
          .withColumn("days", F.round(F.col("hours") / 24, 1)))

events.write.format("delta").mode("overwrite").option("overwriteSchema", "true") \
      .saveAsTable(f"{g}.dunkelflaute_events")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 4 · Risk per zone x climate year, with empirical return periods

# COMMAND ----------

years = spark.table(f"{g}.residual_load_cy").groupBy("zone", "climate_year").agg(
    F.expr("percentile_approx(residual_load_mw, 0.95)").alias("p95_residual_mw"))

ev = spark.table(f"{g}.dunkelflaute_events").groupBy("zone", "climate_year").agg(
    F.max("hours").alias("max_event_hours"),
    F.sum("deficit_gwh").alias("total_deficit_gwh"),
    F.count("*").alias("n_events"))

w_rank = Window.partitionBy("zone").orderBy(F.desc("max_event_hours"))
w_n = Window.partitionBy("zone")

risk = (years.join(ev, ["zone", "climate_year"], "left")
             .na.fill({"max_event_hours": 0, "total_deficit_gwh": 0.0, "n_events": 0})
             .withColumn("rank", F.rank().over(w_rank))
             .withColumn("n_years", F.count("*").over(w_n))
             .withColumn("return_period_years", (F.col("n_years") + 1) / F.col("rank")))

risk.write.format("delta").mode("overwrite").option("overwriteSchema", "true") \
    .saveAsTable(f"{g}.zone_cy_risk")

# COMMAND ----------

# MAGIC %md
# MAGIC ## 5 · Market link: actual residual load, prices and actual event hours

# COMMAND ----------

gen = (spark.table(f"{s}.entsoe_gen").filter(F.col("prod_type").isin(TECHS))
       .groupBy("zone", "ts_utc").agg(F.sum("gen_mw").alias("res_gen_mw")))
cap_y = (spark.table(f"{s}.entsoe_capacity").filter(F.col("prod_type").isin(TECHS))
         .groupBy("zone", "year").agg(F.sum("capacity_mw").alias("res_cap_mw")))

actual = (spark.table(f"{s}.entsoe_load")
          .join(gen, ["zone", "ts_utc"])
          .join(spark.table(f"{s}.entsoe_price").select("zone", "ts_utc", "price_eur_mwh"), ["zone", "ts_utc"])
          .withColumn("year", F.year("ts_utc"))
          .join(cap_y, ["zone", "year"])
          .filter(~((F.month("ts_utc") == 2) & (F.dayofmonth("ts_utc") == 29)))
          .withColumn("climate_year", F.col("year"))
          .withColumn("hour_of_year", F.expr(spark_hour_of_year("ts_utc")))
          .withColumn("res_index", F.col("res_gen_mw") / F.col("res_cap_mw"))
          .withColumn("actual_residual_mw", F.col("load_mw") - F.col("res_gen_mw")))

actual_events = detect_events_spark(actual, rule["window_hours"], rule["threshold_share"], rule["min_hours"])

flagged = (actual.alias("a")
           .join(actual_events.alias("e"),
                 (F.col("a.zone") == F.col("e.zone")) & (F.col("a.climate_year") == F.col("e.climate_year"))
                 & F.col("a.hour_of_year").between(F.col("e.start_hour"), F.col("e.end_hour")), "left")
           .select("a.zone", "a.ts_utc", "a.load_mw", "a.res_gen_mw", "a.actual_residual_mw",
                   "a.price_eur_mwh", "a.res_index", F.col("e.start_hour").isNotNull().alias("is_event_hour")))

flagged.write.format("delta").mode("overwrite").option("overwriteSchema", "true") \
       .saveAsTable(f"{g}.price_vs_residual")

# COMMAND ----------

display(spark.sql(f"""
  SELECT zone, max(max_event_hours) / 24 AS worst_event_days, round(sum(total_deficit_gwh), 0) AS deficit_gwh_all_years
  FROM {g}.zone_cy_risk GROUP BY zone ORDER BY worst_event_days DESC
"""))
