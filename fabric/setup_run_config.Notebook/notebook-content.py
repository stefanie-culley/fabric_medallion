# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "d99d7bb6-a329-40fb-af9a-191b85048de3",
# META       "default_lakehouse_name": "control",
# META       "default_lakehouse_workspace_id": "1f08d74b-706f-411a-addc-3aff5193ed8a",
# META       "known_lakehouses": [
# META         {
# META           "id": "d99d7bb6-a329-40fb-af9a-191b85048de3"
# META         }
# META       ]
# META     }
# META   }
# META }

# MARKDOWN ********************

# setup_run_config
# Creates the `config` and `logging` schemas in the `control` lakehouse, then MERGEs the rows below into `control.config.bronze_metadata` and `control.config.run_config` (ADR 0016, standard 04).
# The rows in this notebook are the source of truth: change them here, commit, and re-run in each environment. Rows removed here are not deleted from the tables; set `is_enabled` to False instead.
# Default lakehouse: control.

# CELL ********************

# Bronze sources: one row per source entity. bronze_load looks up its row here.
bronze_sources = [
    # source_system, source_entity, file_format, source_time_zone (IANA; "" if the source includes offsets), description
    ("ads", "campaign", "csv", "America/Los_Angeles", "Ad platform campaigns; daily snapshot"),
    ("ads", "ad_spend", "csv", "America/Los_Angeles", "Daily impressions, clicks and spend per campaign"),
]

# What to run: one row per object per layer. parameters go to the notebook's parameters cell (plus batch_id and load_date).
# depends_on: objects in the same layer that must succeed first.
run_rows = [
    # domain,     layer,    object_name,                notebook_name,               parameters,                                       depends_on,             timeout_seconds, is_enabled
    ("marketing", "bronze", "ads.campaign",             "bronze_load",               {"source_system": "ads", "source_entity": "campaign"}, [],                1800, True),
    ("marketing", "bronze", "ads.ad_spend",             "bronze_load",               {"source_system": "ads", "source_entity": "ad_spend"}, [],                1800, True),
    ("marketing", "silver", "marketing.campaign",       "silver_clean_campaign",     {"source_time_zone": "America/Los_Angeles"},           [],                1800, True),
    ("marketing", "silver", "marketing.ad_spend",       "silver_clean_ad_spend",     {},                                                    ["marketing.campaign"], 1800, True),
    ("marketing", "gold",   "marketing.campaign",       "gold_build_campaign",       {},                                                    [],                1800, True),
    ("marketing", "gold",   "marketing.ad_spend_daily", "gold_build_ad_spend_daily", {},                                                    ["marketing.campaign"], 1800, True),
]

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

spark.sql("CREATE SCHEMA IF NOT EXISTS control.config")
spark.sql("CREATE SCHEMA IF NOT EXISTS control.logging")

spark.sql("""
CREATE TABLE IF NOT EXISTS control.config.bronze_metadata (
    source_system    STRING  NOT NULL,
    source_entity    STRING  NOT NULL,
    file_format      STRING  NOT NULL,
    source_time_zone STRING,
    description      STRING,
    _updated_at      TIMESTAMP
) USING DELTA
""")

spark.sql("""
CREATE TABLE IF NOT EXISTS control.config.run_config (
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

sources = spark.createDataFrame(
    bronze_sources,
    "source_system string, source_entity string, file_format string, source_time_zone string, description string",
).withColumn("_updated_at", F.current_timestamp())

config = spark.createDataFrame(
    [(d, l, o, n, json.dumps(p), dep, t, e) for d, l, o, n, p, dep, t, e in run_rows],
    "domain string, layer string, object_name string, notebook_name string, parameters string, "
    "depends_on array<string>, timeout_seconds int, is_enabled boolean",
).withColumn("_updated_at", F.current_timestamp())

# Basic checks before writing
assert sources.groupBy("source_system", "source_entity").count().filter("count > 1").count() == 0, "duplicate bronze sources"
assert config.groupBy("domain", "layer", "object_name").count().filter("count > 1").count() == 0, "duplicate (domain, layer, object_name) rows"
assert config.filter(~F.col("layer").isin("bronze", "silver", "gold")).count() == 0, "layer must be bronze, silver or gold"

sources.createOrReplaceTempView("new_sources")
spark.sql("""
    MERGE INTO control.config.bronze_metadata AS target
    USING new_sources AS source
    ON target.source_system = source.source_system AND target.source_entity = source.source_entity
    WHEN MATCHED THEN UPDATE SET *
    WHEN NOT MATCHED THEN INSERT *
""")

config.createOrReplaceTempView("new_config")
spark.sql("""
    MERGE INTO control.config.run_config AS target
    USING new_config AS source
    ON  target.domain = source.domain AND target.layer = source.layer AND target.object_name = source.object_name
    WHEN MATCHED THEN UPDATE SET *
    WHEN NOT MATCHED THEN INSERT *
""")

display(spark.table("control.config.bronze_metadata").orderBy("source_system", "source_entity"))
display(spark.table("control.config.run_config").orderBy("domain", "layer", "object_name"))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
