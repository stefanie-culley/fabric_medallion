# 04 — Ingestion & Orchestration

## Choosing a tool

| Need | Use |
|---|---|
| Copy from a database, file share, SaaS app, or API into Bronze | **Data pipeline** with Copy activity |
| Data already in ADLS Gen2, S3, or another OneLake location | **Shortcut** (no copy), then a notebook to load into Bronze if we need history |
| Operational database that needs near-real-time replication | **Mirroring** (evaluate per source) |
| Any transformation Bronze → Silver → Gold | **Notebook** (PySpark or Spark SQL) |
| Small, analyst-owned source (e.g. a budget spreadsheet) | **Dataflow Gen2**, landing in Bronze |
| Scheduling and dependencies | **Data pipeline** orchestrating notebooks |

Transformations are not done in Copy activities or Dataflows beyond what's needed to land the data.

## Load patterns

| Pattern | When | How |
|---|---|---|
| Full load | Small reference tables (< ~1M rows) or sources without a reliable change column | Bronze: append whole extract with new `_batch_id`. Silver: MERGE on business key, then handle deletes (rows missing from the latest batch). |
| Incremental (watermark) | Source has a reliable `modified_at` or increasing ID | Store the high watermark in `control.logging.watermark`; extract `> last watermark`; update the watermark **only after** the Silver load succeeds. |
| Change data capture | Source provides CDC or change tracking | Land change records in Bronze; apply inserts/updates/deletes in Silver via MERGE. |

## Idempotency rules

- Every run gets a `_batch_id` (use the pipeline run ID).
- Silver and Gold writes use MERGE or overwrite-by-partition, never blind append.
- A notebook re-run with the same parameters must not create duplicates.
- Watermarks move forward only after downstream writes commit.

## Metadata-driven ingestion

All three layers are driven by one config table, not by editing pipelines ([ADR 0016](../adr/0016-metadata-driven-orchestration.md)). Adding a source or table means adding a row (plus a Silver or Gold notebook).

`control.config.run_config`, one row per object per layer:

| Column | Example | Meaning |
|---|---|---|
| `domain` | `marketing` | Which `<domain>_daily_run` runs it |
| `layer` | `silver` | `bronze`, `silver` or `gold` |
| `object_name` | `marketing.ad_spend` | Target table; unique within a layer |
| `notebook_name` | `silver_clean_ad_spend` | Notebook to run; `bronze_load` for every Bronze row |
| `parameters` | `{"source_time_zone": "America/Los_Angeles"}` | JSON passed to the notebook's parameters cell, e.g. `source_system`, `source_entity`, `file_format`, `source_time_zone` (IANA name; blank if the source includes offsets), `load_pattern`, `watermark_column` |
| `depends_on` | `["marketing.campaign"]` | Objects in the same layer that must succeed first |
| `timeout_seconds` | `1800` | Per-cell timeout for the notebook |
| `is_enabled` | `true` | Turn an object off without deleting it |

Copy activities that land files before Bronze (`copy_<source_system>_to_bronze`) can read the same table.

## Orchestration

- One orchestration pipeline per domain: `<domain>_daily_run`, with three Notebook activities on success: `run_bronze` → `run_silver` → `run_gold` ([ADR 0016](../adr/0016-metadata-driven-orchestration.md)). Add a semantic model refresh at the end if it isn't Direct Lake.
- Each `run_<layer>` notebook reads its layer's enabled rows from `run_config` and runs them with `notebookutils.notebook.runMultiple`: in parallel, in one Spark session, respecting `depends_on`. Set `concurrency` explicitly (2 on F2) and a `timeoutPerCellInSeconds` (the default is 90 seconds).
- A `run_<layer>` notebook has its layer's lakehouse as default; runMultiple requires child notebooks to share it.
- Layers run in sequence; a failure in any child fails the stage, so the next layer doesn't start.
- Pipeline parameters: `load_date` (the trigger date; `*` for a backfill) and `batch_id` (empty = `@pipeline().RunId`).
- **Restart:** run the pipeline again with the failed run's `batch_id`. Objects that already succeeded for that batch are skipped.
- Notebooks take parameters (`batch_id`, `load_date`, `full_refresh`) from a parameter cell, never hard-coded values.
- Retries: 2 retries with a 5-minute interval on Copy and Notebook activities, and `retry: 2` on each runMultiple child.
- Failures send an email via an Office 365 Outlook activity on the failure path ([ADR 0008](../adr/0008-email-failure-alerts.md)). Include pipeline name, `batch_id`, failed activity and error message.

## Logging

Every notebook writes one row per run to `control.logging.medallion_pipeline`, by full name. The `run_<layer>` notebook also writes a `failed` row for any child that failed:

`batch_id`, `pipeline_name`, `notebook_name`, `layer`, `target_table`, `started_at`, `ended_at`, `status`, `rows_read`, `rows_inserted`, `rows_updated`, `rows_deleted`, `rows_quarantined`, `error_message`

The templates in [templates/notebooks/](../templates/notebooks/) include this.

## Spark settings

- Use a shared Spark **Environment** (`default_spark_environment`) for library versions; don't `%pip install` in production notebooks.
- Start with the starter pool; move to a custom pool only with evidence (run times, failures).
