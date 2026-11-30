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

# Notebook: run_bronze  (built from templates/notebooks/run_layer_template.py), ADR 0016  
# Runs every enabled object of one layer from control.config.run_config, in parallel, in one Spark session,  
# with notebookutils.notebook.runMultiple. Called by <domain>_daily_run: run_bronze -> run_silver -> run_gold.  
# Default lakehouse: bronze (runMultiple requires children to share it). Also attach control.  
# The three notebooks are identical except for the `layer` default and the default lakehouse.  
# Restart: run again with the same batch_id; objects that already succeeded for it are skipped.  

# PARAMETERS CELL ********************

batch_id = "manual"                 # pipeline run ID, passed by <domain>_daily_run
load_date = "*"                     # ingest date (YYYY-MM-DD); "*" loads every ingest_date folder (backfill)
domain = "marketing"
layer = "bronze"                      # bronze | silver | gold
concurrency = 2                     # notebooks at once; keep low on small capacities (F2)

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

import json
import time
from datetime import datetime, timezone
from pyspark.sql import functions as F

started_at = datetime.now(timezone.utc)
LOG_TABLE = "control.logging.medallion_pipeline"

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Plan: pure function, so it can be tested without Fabric
def build_dag(config_rows, already_succeeded, batch_id, load_date, concurrency):
    """config_rows: dicts from run_config for this layer (enabled only).
    already_succeeded: object names that succeeded for this batch_id (restart).
    Returns (dag, skipped). Dependencies on skipped objects are dropped; unknown dependencies are an error."""
    names = {r["object_name"] for r in config_rows}
    to_run = [r for r in config_rows if r["object_name"] not in already_succeeded]
    skipped = sorted(names & set(already_succeeded))
    run_names = {r["object_name"] for r in to_run}
    activities = []
    for r in to_run:
        unknown = [d for d in r["depends_on"] if d not in names]
        if unknown:
            raise ValueError(f"{r['object_name']} depends on {unknown}, which are not enabled in this layer")
        args = json.loads(r["parameters"] or "{}")
        args.update({"batch_id": batch_id, "load_date": load_date})
        activities.append({
            "name": r["object_name"],
            "path": r["notebook_name"],
            "timeoutPerCellInSeconds": r["timeout_seconds"] or 1800,   # runMultiple's default is only 90 seconds
            "args": args,
            "retry": 2,
            "retryIntervalInSeconds": 30,
            "dependencies": [d for d in r["depends_on"] if d in run_names],
        })
    return {"activities": activities, "concurrency": concurrency}, skipped

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Read config and what already succeeded for this batch
config_rows = [row.asDict() for row in (
    spark.table("control.config.run_config")
    .filter((F.col("domain") == domain) & (F.col("layer") == layer) & F.col("is_enabled"))
    .collect())]

already_succeeded = set()
if spark.catalog.tableExists(LOG_TABLE):
    already_succeeded = {row["target_table"] for row in (
        spark.table(LOG_TABLE)
        .filter((F.col("batch_id") == batch_id) & (F.col("layer") == layer) & (F.col("status") == "succeeded"))
        .select("target_table").distinct().collect())}

dag, skipped = build_dag(config_rows, already_succeeded, batch_id, load_date, concurrency)
print(f"{layer}: {len(dag['activities'])} to run, {len(skipped)} already succeeded for batch {batch_id}: {skipped}")

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Run
results, run_error = {}, None
if dag["activities"]:
    notebookutils.notebook.validateDAG(dag)
    try:
        results = notebookutils.notebook.runMultiple(dag)
    except Exception as error:          # RunMultipleFailedException: one or more children failed
        run_error = error
        results = getattr(error, "result", None) or {}

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Log failures (children log their own successes), then stop the pipeline if anything failed
failed = []
for activity in dag["activities"]:
    name = activity["name"]
    outcome = results.get(name) or {}
    exception = outcome.get("exception") if isinstance(outcome, dict) else None
    if run_error is not None and (exception is not None or name not in results):
        failed.append((name, activity["path"], str(exception or "not run: a dependency failed or the run stopped")[:4000]))

if failed:
    rows = [(batch_id, None, path, layer, name, started_at, datetime.now(timezone.utc), "failed",
             None, None, None, None, None, message) for name, path, message in failed]
    log = spark.createDataFrame(rows,
        "batch_id string, pipeline_name string, notebook_name string, layer string, target_table string, "
        "started_at timestamp, ended_at timestamp, status string, rows_read long, rows_inserted long, "
        "rows_updated long, rows_deleted long, rows_quarantined long, error_message string")
    for attempt in range(3):   # many notebooks append at once; Delta occasionally rejects a commit, so retry
        try:
            log.write.format("delta").mode("append").saveAsTable(LOG_TABLE)
            break
        except Exception:
            if attempt == 2:
                raise
            time.sleep(5)

if run_error is not None:
    raise RuntimeError(f"{layer}: {len(failed)} object(s) failed: {[f[0] for f in failed]}") from run_error

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

# Done (exit must not be inside try/except)
notebookutils.notebook.exit(json.dumps({"layer": layer, "ran": len(dag["activities"]), "skipped": len(skipped)}))

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }
