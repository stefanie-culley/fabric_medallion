# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "51833135-d74f-4bcc-8342-4780f21f5a85",
# META       "default_lakehouse_name": "bronze",
# META       "default_lakehouse_workspace_id": "1f08d74b-706f-411a-addc-3aff5193ed8a",
# META       "known_lakehouses": [
# META         {
# META           "id": "51833135-d74f-4bcc-8342-4780f21f5a85"
# META         },
# META         {
# META           "id": "d99d7bb6-a329-40fb-af9a-191b85048de3"
# META         }
# META       ]
# META     }
# META   }
# META }

# MARKDOWN ********************

# Notebook: bronze_load  (one generic notebook for every source entity, ADR 0016)  
# Import the .ipynb version into Fabric, or copy in; each "# %%" block is one cell.  
# Default lakehouse: bronze. Run by run_bronze with parameters from control.config.run_config;  
# source details (file format) come from control.config.bronze_metadata.  
# Contract: append-only, data as received, required metadata columns.  
# See standards/02-layer-contracts.md and standards/04-ingestion-and-orchestration.md  

# PARAMETERS CELL ********************

batch_id = "manual"                 # pipeline run ID, passed by run_bronze
load_date = "*"                     # ingest date (YYYY-MM-DD); "*" loads every ingest_date folder (backfill)
source_system = ""                  # e.g. "ads"; from run_config
source_entity = ""                  # e.g. "campaign"; from run_config

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

from datetime import datetime, timezone
from pyspark.sql import functions as F

if not source_system or not source_entity:
    raise ValueError("source_system and source_entity are required (set them in control.config.run_config)")

source = (spark.table("control.config.bronze_metadata")
          .filter((F.col("source_system") == source_system) & (F.col("source_entity") == source_entity))
          .collect())
if not source:
    raise ValueError(f"No row for {source_system}.{source_entity} in control.config.bronze_metadata")
file_format = source[0]["file_format"]   # csv | json | parquet

started_at = datetime.now(timezone.utc)
target_table = f"{source_system}.{source_entity}"   # <schema>.<table> in bronze; also the run_config object_name
raw_path = f"Files/{source_system}/{source_entity}/ingest_date={load_date}/"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Read raw files exactly as received
reader = spark.read.format(file_format)
if file_format == "csv":
    reader = reader.option("header", "true").option("inferSchema", "false")  # keep as strings

df = reader.load(raw_path)

# Make column names legal for Delta without otherwise renaming them
for c in df.columns:
    safe = "".join("_" if ch in " ,;{}()\n\t=" else ch for ch in c)
    if safe != c:
        df = df.withColumnRenamed(c, safe)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Add required metadata columns
df = (
    df.withColumn("_ingested_at", F.current_timestamp())
      .withColumn("_source_system", F.lit(source_system))
      .withColumn("_source_file", F.input_file_name())
      .withColumn("_batch_id", F.lit(batch_id))
)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Idempotency: remove rows from a previous attempt of the same batch, then append.
# (Bronze is append-only across batches; this only cleans up a failed re-run of THIS batch.)
if spark.catalog.tableExists(target_table):
    spark.sql(f"DELETE FROM {target_table} WHERE _batch_id = '{batch_id}'")

rows_read = df.count()
if rows_read == 0:
    raise ValueError(f"No rows found in {raw_path}")  # remove if this source may be empty

(df.write.format("delta")
   .mode("append")
   .option("mergeSchema", "true")   # new source columns are allowed in Bronze; DQ flags them
   .saveAsTable(target_table))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Run log  (central log in the control lakehouse, by full name; append-only, retried)
log = spark.createDataFrame([(
    batch_id, None, "bronze_load", "bronze", target_table,
    started_at, datetime.now(timezone.utc), "succeeded",
    rows_read, rows_read, 0, 0, 0, None,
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

notebookutils.notebook.exit(str(rows_read))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
