# Databricks notebook source
# MAGIC %md
# MAGIC # 02 · Silver: typed, UTC, hourly, one zone key
# MAGIC * PECD wide CSV (one column per zone) is unpivoted to long format and mapped to the `zone` key.
# MAGIC * ENTSO-E XML is parsed with the tested `entsoe_xml` module, 15-minute values are averaged to hourly.
# MAGIC * Only bronze rows newer than the last processed `_ingested_at` are read (incremental).
# MAGIC * Writes use `MERGE` on the natural key, so revised ENTSO-E values replace old ones.

# COMMAND ----------

# MAGIC %pip install -q pyyaml

# COMMAND ----------

import os, sys
sys.path.append(os.path.abspath("../src"))

from delta.tables import DeltaTable
from pyspark.sql import Window, functions as F, types as T

from dunkelflaute import config as cfgmod
from dunkelflaute.calendar_map import spark_hour_of_year
from dunkelflaute.entsoe_xml import parse_document

dbutils.widgets.text("catalog", "energy")
dbutils.widgets.text("pecd_time_col", "Date")
catalog = dbutils.widgets.get("catalog")
time_col = dbutils.widgets.get("pecd_time_col")
spark.conf.set("spark.sql.session.timeZone", "UTC")

from pathlib import Path
cfg = cfgmod.load(Path(os.getcwd()))

# COMMAND ----------

def merge_into(df, table: str, keys: list[str]):
    """Upsert df into a Delta table on its natural key (creates the table on first run)."""
    if not spark.catalog.tableExists(table):
        df.write.format("delta").saveAsTable(table)
        return
    cond = " AND ".join(f"t.{k} = s.{k}" for k in keys)
    (DeltaTable.forName(spark, table).alias("t")
     .merge(df.alias("s"), cond)
     .whenMatchedUpdateAll()
     .whenNotMatchedInsertAll()
     .execute())


def new_rows(bronze: str, silver: str):
    """Bronze rows ingested after the newest row already in silver."""
    df = spark.table(bronze)
    if spark.catalog.tableExists(silver):
        last = spark.table(silver).agg(F.max("_ingested_at")).first()[0]
        if last is not None:
            df = df.filter(F.col("_ingested_at") > F.lit(last))
    return df

# COMMAND ----------

# MAGIC %md
# MAGIC ## PECD capacity factors and temperature

# COMMAND ----------

def pecd_long(tech: str):
    table = f"{catalog}.bronze.pecd_{tech}"
    if not spark.catalog.tableExists(table):
        return None
    target = f"{catalog}.silver.pecd_temp" if tech == "t2m" else f"{catalog}.silver.pecd_cf"
    df = new_rows(table, target)
    codes = [c for c in df.columns if c in cfg["pecd_to_zone"]]
    if not codes:
        print(f"{tech}: no configured zone columns found; check config/zones.yml")
        return None
    stack = "stack({n}, {pairs}) AS (pecd_code, value)".format(
        n=len(codes), pairs=", ".join(f"'{c}', `{c}`" for c in codes))
    zone_map = F.create_map(*[x for c in codes for x in (F.lit(c), F.lit(cfg["pecd_to_zone"][c]))])
    out = (df.select(F.to_timestamp(F.col(time_col)).alias("ts_utc"), "_ingested_at", F.expr(stack))
             .filter(~((F.month("ts_utc") == 2) & (F.dayofmonth("ts_utc") == 29)))  # drop leap days
             .withColumn("zone", zone_map[F.col("pecd_code")])
             .withColumn("climate_year", F.year("ts_utc"))
             .withColumn("hour_of_year", F.expr(spark_hour_of_year("ts_utc")))
             .withColumn("value", F.col("value").cast("double"))
             .filter(F.col("value").isNotNull()))
    # several files can carry the same hour: keep the latest ingestion
    w = Window.partitionBy("zone", "climate_year", "hour_of_year").orderBy(F.desc("_ingested_at"))
    out = out.withColumn("_rn", F.row_number().over(w)).filter("_rn = 1").drop("_rn", "pecd_code")
    if tech == "t2m":
        return out.withColumnRenamed("value", "t2m_c"), target, ["zone", "climate_year", "hour_of_year"]
    return (out.withColumn("tech", F.lit(tech)).withColumnRenamed("value", "capacity_factor"),
            target, ["zone", "tech", "climate_year", "hour_of_year"])


for tech in ["wind_onshore", "wind_offshore", "solar", "t2m"]:
    res = pecd_long(tech)
    if res:
        df, target, keys = res
        merge_into(df, target, keys)
        print(f"{tech}: merged into {target}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## ENTSO-E load, prices, capacity, generation

# COMMAND ----------

parsed_schema = T.StructType([
    T.StructField("dataset", T.StringType()),
    T.StructField("zone", T.StringType()),
    T.StructField("ts_utc", T.TimestampType()),
    T.StructField("resolution", T.StringType()),
    T.StructField("psr_type", T.StringType()),
    T.StructField("value", T.DoubleType()),
    T.StructField("_ingested_at", T.TimestampType()),
])


def parse_batches(batches):
    import pandas as pd
    for pdf in batches:
        rows = []
        for r in pdf.itertuples(index=False):
            try:
                for p in parse_document(r.xml):
                    rows.append({"dataset": r.dataset, "zone": r.zone, "ts_utc": p["ts_utc"].replace(tzinfo=None),
                                 "resolution": p["resolution"], "psr_type": p["psr_type"],
                                 "value": p["value"], "_ingested_at": r._ingested_at})
            except ValueError:
                pass  # acknowledgement document = no data for that month
        yield pd.DataFrame(rows, columns=[f.name for f in parsed_schema.fields])


raw = spark.table(f"{catalog}.bronze.entsoe_raw")
if spark.catalog.tableExists(f"{catalog}.silver.entsoe_load"):
    last = spark.sql(f"""SELECT least(
        (SELECT max(_ingested_at) FROM {catalog}.silver.entsoe_load),
        (SELECT max(_ingested_at) FROM {catalog}.silver.entsoe_price)) AS t""").first()["t"]
    if last is not None:
        raw = raw.filter(F.col("_ingested_at") > F.lit(last))

# a re-fetched file exists twice in bronze: parse only the newest copy of each file
w_file = Window.partitionBy("dataset", "zone", "period").orderBy(F.desc("_ingested_at"))
raw = raw.withColumn("_rn", F.row_number().over(w_file)).filter("_rn = 1")

points = (raw.select("xml", "dataset", "zone", "_ingested_at")
             .mapInPandas(parse_batches, parsed_schema)
             .cache())

# the same timestamp can come from a monthly and a yearly file: keep the newest value per point
w_point = Window.partitionBy("dataset", "zone", "ts_utc", "psr_type").orderBy(F.desc("_ingested_at"))
points = points.withColumn("_rn", F.row_number().over(w_point)).filter("_rn = 1").drop("_rn")

psr = F.create_map(*[x for k, v in cfg["psr_types"].items() for x in (F.lit(k), F.lit(v))])
hourly = (points.withColumn("ts_utc", F.date_trunc("hour", "ts_utc"))
                .withColumn("prod_type", psr[F.col("psr_type")])
                .groupBy("dataset", "zone", "ts_utc", "prod_type")
                .agg(F.avg("value").alias("value"), F.max("_ingested_at").alias("_ingested_at")))

merge_into(hourly.filter("dataset = 'load'").select("zone", "ts_utc", F.col("value").alias("load_mw"), "_ingested_at"),
           f"{catalog}.silver.entsoe_load", ["zone", "ts_utc"])
merge_into(hourly.filter("dataset = 'price'").select("zone", "ts_utc", F.col("value").alias("price_eur_mwh"), "_ingested_at"),
           f"{catalog}.silver.entsoe_price", ["zone", "ts_utc"])
merge_into(hourly.filter("dataset = 'gen' AND prod_type IS NOT NULL")
                 .select("zone", "prod_type", "ts_utc", F.col("value").alias("gen_mw"), "_ingested_at"),
           f"{catalog}.silver.entsoe_gen", ["zone", "prod_type", "ts_utc"])
merge_into(points.filter("dataset = 'capacity'")
                 .withColumn("prod_type", psr[F.col("psr_type")]).filter("prod_type IS NOT NULL")
                 .groupBy("zone", "prod_type", F.year("ts_utc").alias("year"))
                 .agg(F.max("value").alias("capacity_mw"), F.max("_ingested_at").alias("_ingested_at")),
           f"{catalog}.silver.entsoe_capacity", ["zone", "prod_type", "year"])
points.unpersist()

# COMMAND ----------

display(spark.sql(f"""
  SELECT 'pecd_cf' AS t, count(*) AS n_rows FROM {catalog}.silver.pecd_cf UNION ALL
  SELECT 'entsoe_load', count(*) FROM {catalog}.silver.entsoe_load UNION ALL
  SELECT 'entsoe_price', count(*) FROM {catalog}.silver.entsoe_price UNION ALL
  SELECT 'entsoe_gen', count(*) FROM {catalog}.silver.entsoe_gen UNION ALL
  SELECT 'entsoe_capacity', count(*) FROM {catalog}.silver.entsoe_capacity
"""))
