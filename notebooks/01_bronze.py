# Databricks notebook source
# MAGIC %md
# MAGIC # 01 · Bronze: raw files into Delta, unchanged
# MAGIC Auto Loader with `availableNow`: behaves like a batch job but only reads files it has not seen.
# MAGIC * PECD: one stream per technology folder, CSV read as strings (typing happens in silver).
# MAGIC * ENTSO-E: one row per XML file (`wholetext`), overwritten months are re-read (`allowOverwrites`).

# COMMAND ----------

dbutils.widgets.text("catalog", "energy")
catalog = dbutils.widgets.get("catalog")
landing = f"/Volumes/{catalog}/raw/landing"
ckpt = f"/Volumes/{catalog}/raw/checkpoints"

from pyspark.sql import functions as F

# COMMAND ----------

# MAGIC %md
# MAGIC ### Inspect one PECD file first
# MAGIC Check the timestamp column name and the zone column headers, then adjust `config/zones.yml`
# MAGIC and the `pecd_time_col` widget in `02_silver` if needed.

# COMMAND ----------

try:
    files = dbutils.fs.ls(f"{landing}/pecd/wind_onshore")
except Exception:
    files = []
if files:
    display(spark.read.option("header", True).option("comment", "#").csv(files[0].path).limit(5))

# COMMAND ----------

def ingest_pecd(tech: str):
    src = f"{landing}/pecd/{tech}"
    q = (spark.readStream.format("cloudFiles")
         .option("cloudFiles.format", "csv")
         .option("cloudFiles.schemaLocation", f"{ckpt}/schemas/pecd_{tech}")
         .option("cloudFiles.inferColumnTypes", "false")      # keep everything as string
         .option("cloudFiles.schemaEvolutionMode", "rescue")  # unexpected columns -> _rescued_data
         .option("header", "true")
         .option("comment", "#")
         .load(src)
         .withColumn("_source_file", F.col("_metadata.file_path"))
         .withColumn("_ingested_at", F.current_timestamp())
         .writeStream
         .option("checkpointLocation", f"{ckpt}/bronze_pecd_{tech}")
         .trigger(availableNow=True)
         .toTable(f"{catalog}.bronze.pecd_{tech}"))
    q.awaitTermination()


for tech in ["wind_onshore", "wind_offshore", "solar", "t2m"]:
    try:
        dbutils.fs.ls(f"{landing}/pecd/{tech}")
    except Exception:
        print(f"no PECD folder for {tech}, skipped")
        continue
    ingest_pecd(tech)

# COMMAND ----------

q = (spark.readStream.format("cloudFiles")
     .option("cloudFiles.format", "text")
     .option("wholetext", "true")
     .option("cloudFiles.allowOverwrites", "true")
     .option("cloudFiles.schemaLocation", f"{ckpt}/schemas/entsoe")
     .load(f"{landing}/entsoe/*/")
     .select(
         F.col("value").alias("xml"),
         F.col("_metadata.file_path").alias("_source_file"),
         F.col("_metadata.file_modification_time").alias("_file_modified"),
     )
     # path: .../entsoe/<dataset>/<ZONE>_<YYYY>.xml (yearly) or <ZONE>_<YYYYMM>.xml (monthly, older files)
     .withColumn("dataset", F.element_at(F.split("_source_file", "/"), -2))
     .withColumn("zone", F.regexp_extract("_source_file", r"/([A-Z0-9_]+?)_\d{4}(?:\d{2})?\.xml$", 1))
     .withColumn("period", F.regexp_extract("_source_file", r"_(\d{4}(?:\d{2})?)\.xml$", 1))
     .withColumn("_ingested_at", F.current_timestamp())
     .writeStream
     .option("checkpointLocation", f"{ckpt}/bronze_entsoe")
     .trigger(availableNow=True)
     .toTable(f"{catalog}.bronze.entsoe_raw"))
q.awaitTermination()

# COMMAND ----------

display(spark.sql(f"""
  SELECT dataset, count(*) AS files, max(_ingested_at) AS last_ingest
  FROM {catalog}.bronze.entsoe_raw GROUP BY dataset
"""))
