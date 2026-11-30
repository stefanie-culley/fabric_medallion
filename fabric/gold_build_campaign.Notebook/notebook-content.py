# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "924faa29-9881-4382-a5f7-c4f6a453d720",
# META       "default_lakehouse_name": "gold",
# META       "default_lakehouse_workspace_id": "1f08d74b-706f-411a-addc-3aff5193ed8a",
# META       "known_lakehouses": [
# META         {
# META           "id": "924faa29-9881-4382-a5f7-c4f6a453d720"
# META         },
# META         {
# META           "id": "1f69982a-5763-4a78-9382-ca4e2c953b06"
# META         },
# META         {
# META           "id": "d99d7bb6-a329-40fb-af9a-191b85048de3"
# META         }
# META       ]
# META     }
# META   }
# META }

# MARKDOWN ********************

# gold_build_campaign  
# Silver `marketing.campaign` -> Gold dimension `marketing.campaign`. Grain: one row per campaign_id (SCD1).  
# Built from templates/notebooks/gold_build_template.py. Default lakehouse: gold. Run before the facts.

# PARAMETERS CELL ********************

batch_id = "manual"                 # pipeline run ID, passed by marketing_daily_run

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

from datetime import datetime, timezone
from pyspark.sql import functions as F

started_at = datetime.now(timezone.utc)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Dimension: campaign
# Surrogate key: stable hash of the business key, so keys don't change between rebuilds.
campaign = spark.read.table("silver.marketing.campaign")

campaign_dimension = campaign.select(
    F.xxhash64("campaign_id").alias("campaign_key"),
    "campaign_id",
    "campaign_name",
    "channel",
)

# Unknown member: facts with no matching campaign point here, so foreign keys are never null.
unknown = spark.createDataFrame(
    [(-1, "UNKNOWN", "Unknown", "unknown")],
    "campaign_key long, campaign_id string, campaign_name string, channel string",
)

campaign_dimension = (
    campaign_dimension.unionByName(unknown)
    .withColumn("_updated_at", F.current_timestamp())
    .withColumn("_batch_id", F.lit(batch_id))
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Blocking check: one row per key
dupes = campaign_dimension.groupBy("campaign_key").count().filter("count > 1").count()
if dupes:
    raise ValueError(f"campaign grain violated: {dupes} duplicate campaign keys")

campaign_dimension.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable("marketing.campaign")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Run log
rows = campaign_dimension.count()
log = spark.createDataFrame([(
    batch_id, None, "gold_build_campaign", "gold", "marketing.campaign",
    started_at, datetime.now(timezone.utc), "succeeded",
    rows, rows, 0, 0, 0, None,
)], "batch_id string, pipeline_name string, notebook_name string, layer string, target_table string, "
   "started_at timestamp, ended_at timestamp, status string, rows_read long, rows_inserted long, "
   "rows_updated long, rows_deleted long, rows_quarantined long, error_message string")
import time
for attempt in range(3):   # many notebooks append at once; Delta occasionally rejects a commit, so retry
    try:
        log.write.format("delta").mode("append").saveAsTable("control.logging.medallion_pipeline")
        break
    except Exception:
        if attempt == 2:
            raise
        time.sleep(5)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
