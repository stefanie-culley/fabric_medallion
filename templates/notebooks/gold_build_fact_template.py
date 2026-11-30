# Template: Gold fact notebook  (gold_build_<event>_<grain>)
# Copy into a Fabric notebook, or import the .ipynb version. Each "# %%" block is one cell.
# Default lakehouse: gold (schemas enabled). Reads silver by its full name in the same workspace.
# Contract: documented grain, dimension surrogate keys (unknown member -1 when no match), grain check.
# Example: ad_spend_daily. Run after its dimensions. See standards/02-layer-contracts.md

# %% [parameters]
batch_id = "manual"                 # pipeline run ID, passed by marketing_daily_run

# %%
from datetime import datetime, timezone
from pyspark.sql import functions as F

started_at = datetime.now(timezone.utc)

# %% Fact: ad_spend_daily
ad_spend = spark.read.table("silver.marketing.ad_spend")
campaign_keys = spark.read.table("marketing.campaign").select("campaign_id", "campaign_key")

ad_spend_daily = (
    ad_spend.join(campaign_keys, "campaign_id", "left")
    .select(
        F.coalesce("campaign_key", F.lit(-1).cast("long")).alias("campaign_key"),   # unknown member if no match
        F.date_format("spend_date", "yyyyMMdd").cast("int").alias("spend_date_key"),
        "impression_count",
        "click_count",
        "spend_amount",
    )
    .withColumn("_updated_at", F.current_timestamp())
    .withColumn("_batch_id", F.lit(batch_id))
)

# %% Blocking check: grain must be unique
dupes = ad_spend_daily.groupBy("campaign_key", "spend_date_key").count().filter("count > 1").count()
if dupes:
    raise ValueError(f"ad_spend_daily grain violated: {dupes} duplicate campaign-days")

ad_spend_daily.write.format("delta").mode("overwrite").option("overwriteSchema", "true").saveAsTable("marketing.ad_spend_daily")
# For large facts, switch to MERGE or replaceWhere on a date range instead of a full overwrite.

# %% Run log
rows = ad_spend_daily.count()
log = spark.createDataFrame([(
    batch_id, None, "gold_build_ad_spend_daily", "gold", "marketing.ad_spend_daily",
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
