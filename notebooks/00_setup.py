# Databricks notebook source
# MAGIC %md
# MAGIC # 00 · Setup
# MAGIC Creates the catalog, schemas and the landing volume. Run once.
# MAGIC
# MAGIC If your workspace does not allow `CREATE CATALOG` (common on Free Edition),
# MAGIC set the `catalog` widget to the existing workspace catalog (usually `workspace`)
# MAGIC and use the same value as the `catalog` variable in `databricks.yml`.

# COMMAND ----------

dbutils.widgets.text("catalog", "energy")
catalog = dbutils.widgets.get("catalog")

# COMMAND ----------

try:
    spark.sql(f"CREATE CATALOG IF NOT EXISTS {catalog}")
except Exception as e:  # no permission: the catalog must already exist
    print(f"Could not create catalog {catalog}: {e}")

for schema in ["raw", "bronze", "silver", "gold"]:
    spark.sql(f"CREATE SCHEMA IF NOT EXISTS {catalog}.{schema}")

spark.sql(f"CREATE VOLUME IF NOT EXISTS {catalog}.raw.landing COMMENT 'Raw PECD CSV and ENTSO-E XML files'")
spark.sql(f"CREATE VOLUME IF NOT EXISTS {catalog}.raw.checkpoints COMMENT 'Auto Loader checkpoints and schemas'")

display(spark.sql(f"SHOW SCHEMAS IN {catalog}"))
