# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "8a1fb78b-ea8d-4f04-9ca9-3749a973ba0a",
# META       "default_lakehouse_name": "logging",
# META       "default_lakehouse_workspace_id": "1f08d74b-706f-411a-addc-3aff5193ed8a",
# META       "known_lakehouses": [
# META         {
# META           "id": "8a1fb78b-ea8d-4f04-9ca9-3749a973ba0a"
# META         }
# META       ]
# META     }
# META   }
# META }

# MARKDOWN ********************

# setup_run_config
# Creates `logging.dbo.run_config` and MERGEs the rows below into it (ADR 0016, standard 04).
# The rows in this notebook are the source of truth: change them here, commit, and re-run. Rows removed here are not deleted from the table; set `is_enabled` to False instead.
# Default lakehouse: logging.

# CELL ********************

# One row per object per layer. parameters go to the notebook's parameters cell (plus batch_id and load_date).
# depends_on: objects in the same layer that must succeed first.
rows = [
    # domain,     layer,    object_name,                notebook_name,               parameters,                                                                  depends_on,             timeout_seconds, is_enabled
    ("marketing", "bronze", "ads.campaign",             "bronze_load",               {"source_system": "ads", "source_entity": "campaign", "file_format": "csv"}, [],                     1800, True),
    ("marketing", "bronze", "ads.ad_spend",             "bronze_load",               {"source_system": "ads", "source_entity": "ad_spend", "file_format": "csv"}, [],                     1800, True),
    ("marketing", "silver", "marketing.campaign",       "silver_clean_campaign",     {"source_time_zone": "America/Los_Angeles"},                                 [],                     1800, True),
    ("marketing", "silver", "marketing.ad_spend",       "silver_clean_ad_spend",     {},                                                                          ["marketing.campaign"], 1800, True),
    ("marketing", "gold",   "marketing.campaign",       "gold_build_campaign",       {},                                                                          [],                     1800, True),
    ("marketing", "gold",   "marketing.ad_spend_daily", "gold_build_ad_spend_daily", {},                                                                          ["marketing.campaign"], 1800, True),
]

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

spark.sql("""
CREATE TABLE IF NOT EXISTS logging.dbo.run_config (
    domain          STRING  NOT NULL,
    layer           STRING  NOT NULL,
    object_name     STRING  NOT NULL,
    notebook_name   STRING  NOT NULL,
    parameters      STRING,
    depends_on      ARRAY<STRING>,
    timeout_seconds INT,
    is_enabled      BOOLEAN,
    _updated_at     TIMESTAMP
) USING DELTA
""")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import json
from pyspark.sql import functions as F

config = spark.createDataFrame(
    [(d, l, o, n, json.dumps(p), dep, t, e) for d, l, o, n, p, dep, t, e in rows],
    "domain string, layer string, object_name string, notebook_name string, parameters string, "
    "depends_on array<string>, timeout_seconds int, is_enabled boolean",
).withColumn("_updated_at", F.current_timestamp())

# Basic checks before writing
duplicates = config.groupBy("domain", "layer", "object_name").count().filter("count > 1").count()
assert duplicates == 0, "duplicate (domain, layer, object_name) rows"
assert config.filter(~F.col("layer").isin("bronze", "silver", "gold")).count() == 0, "layer must be bronze, silver or gold"

config.createOrReplaceTempView("new_config")
spark.sql("""
    MERGE INTO logging.dbo.run_config AS target
    USING new_config AS source
    ON  target.domain = source.domain AND target.layer = source.layer AND target.object_name = source.object_name
    WHEN MATCHED THEN UPDATE SET *
    WHEN NOT MATCHED THEN INSERT *
""")
display(spark.table("logging.dbo.run_config").orderBy("domain", "layer", "object_name"))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
