# Template: Gold dimension notebook  (gold_build_<dimension>)
# Copy into a Fabric notebook, or import the .ipynb version. Each "# %%" block is one cell.
# Default lakehouse: gold (schemas enabled). Reads silver by its full name in the same workspace.
# Contract: one row per business key, hash surrogate key, unknown member (-1).
# Example: campaign. Run dimensions before facts. See standards/02-layer-contracts.md

# %% [parameters]
batch_id = "manual"                 # pipeline run ID, passed by marketing_daily_run

# %%
from datetime import datetime, timezone
from pyspark.sql import functions as F

started_at = datetime.now(timezone.utc)

# %% Dimension: campaign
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

# %% Blocking check: one row per key
dupes = campaign_dimension.groupBy("campaign_key").count().filter("count > 1").count()
if dupes:
    raise ValueError(f"campaign grain violated: {dupes} duplicate campaign keys")

campaign_dimension.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable("marketing.campaign")

# %% Run log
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
