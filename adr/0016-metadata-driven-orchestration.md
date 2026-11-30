# ADR 0016 — Metadata-driven orchestration: one stage per layer

- **Status:** Accepted, except where marked **DECIDE**
- **Date:** 2026-11-29
- **Deciders:** Data team

## Context
`marketing_daily_run` has one Notebook activity per notebook, chained one after another. Every new source means editing the pipeline. Every activity starts its own Spark session, which is slow and, on F2, allows only one notebook at a time ([ADR 0015](0015-f2-capacity-from-azure-credit.md)). We want the pattern used in medallion and Data Vault frameworks: run plans generated from metadata, with **all Bronze, then all Silver, then all Gold**.

Research: [runMultiple](../docs/research/fabric-runmultiple.md).

## Options considered
1. **Pipeline ForEach per layer** (Lookup → ForEach → Notebook activity). Visual, but one Spark session per notebook: slow, and parallel runs collide on F2.
2. **One orchestrator notebook** running everything with `notebookutils.notebook.runMultiple`. Fast, one session, but loses pipeline scheduling, alerts and monitoring, and runMultiple requires all children to share one default lakehouse.
3. **Hybrid:** a pipeline with three stages, each an orchestrator notebook that runs its layer with `runMultiple`.

## Decision
Option 3.

### Pipeline
`<domain>_daily_run` has three Notebook activities, chained on success: `run_bronze` → `run_silver` → `run_gold`. It owns the schedule, the failure email ([ADR 0008](0008-email-failure-alerts.md)) and two parameters:
- `load_date` (default: the trigger date; `*` for a backfill)
- `batch_id` (default empty = use `@pipeline().RunId`; pass an old value to restart that run)

### Orchestrator notebooks
`run_bronze`, `run_silver`, `run_gold`. Each one:
1. Has its layer's lakehouse as default lakehouse (runMultiple requires children to share it).
2. Reads the enabled config rows for its layer.
3. Skips objects that already succeeded for this `batch_id` in `run_log` (restart).
4. Builds a runMultiple DAG: one activity per row, with `dependencies` from the config, `timeoutPerCellInSeconds` from the config (the default of 90 seconds is too short), `retry` 2, and an explicit `concurrency` (start at 2 on F2).
5. Checks it with `validateDAG`, runs it, writes one `run_log` row per child (including failures from the exception), and **re-raises** any failure so the next stage doesn't start.

### Config table: `config.config.run_config`
One row per object per layer. Replaces `logging.ingest_config` in [standard 04](../standards/04-ingestion-and-orchestration.md).

| Column | Example | Meaning |
|---|---|---|
| `domain` | `marketing` | Which `<domain>_daily_run` runs it |
| `layer` | `silver` | `bronze`, `silver` or `gold` |
| `object_name` | `marketing.ad_spend` | Target table; unique within a layer |
| `notebook_name` | `silver_clean_ad_spend` | Notebook to run |
| `parameters` | `{"source_time_zone": "America/Los_Angeles"}` | JSON; passed to the notebook's parameters cell, plus `batch_id` and `load_date` |
| `depends_on` | `["marketing.campaign"]` | Objects in the same layer that must succeed first |
| `timeout_seconds` | `1800` | Per-cell timeout |
| `is_enabled` | `true` | Turn an object off without deleting it |

### Bronze is one generic notebook
`bronze_load` loads any source; each source entity is a config row (`{"source_system": "ads", "source_entity": "campaign", "file_format": "csv"}`). This replaces `bronze_load_<source>_<entity>` in [standard 03](../standards/03-naming.md). Silver and Gold keep one notebook per entity or table, because their logic differs.

### A `config` lakehouse: a `config` schema and a `logging` schema

> **DECIDE:** where config and logs live is still open; research in progress ([fabric-config-and-log-storage](../docs/research/fabric-config-and-log-storage.md)). Wanted names: `config.run_config`, `config.bronze_metadata`, `logging.medallion_pipeline`. Options: two lakehouses `config` and `logging` with schemas off; two lakehouses with schemas on; one lakehouse with `config` and `logging` schemas; or a SQL database. The table below is the current draft.
A fourth lakehouse, `config`, holds everything *about* the runs, so Bronze stays "as received". Config (input, decided by people, kept in Git) and logs (output, written by runs) are separate schemas:

| Schema | Table | Holds |
|---|---|---|
| `config` | `config.config.run_config` | What to run (the config table above); other configuration later |
| `logging` | `config.logging.run_log` | One row per notebook run, including failures |
| `logging` | `config.logging.data_quality_result` | One row per check |
| `logging` | `config.logging.watermark` | Incremental load watermarks |

Every notebook reads and writes these by full name. This replaces the `logging` schema inside each layer's lakehouse ([ADR 0007](0007-lakehouse-schemas.md)).

Revised the same day: the first version used a `logging` lakehouse holding config and logs together; then a `metadata` lakehouse; finally a `config` lakehouse with a `config` schema and a `logging` schema.

### Restart
Notebooks are idempotent (Bronze deletes its own batch before reloading; Silver merges; Gold overwrites). To restart, run the pipeline with the failed run's `batch_id`: succeeded objects are skipped, failed ones and anything after them run again.

## Consequences
- Adding a source or table is a config row plus (for Silver/Gold) a notebook. The pipeline doesn't change.
- One Spark session per layer instead of per notebook: much faster, and works on F2.
- All children in a layer share one driver; too much parallelism destabilizes it, so `concurrency` stays explicit.
- Errors inside children show in the orchestrator's output and in `run_log`, not as separate pipeline activities. The pipeline shows only which layer failed.
- To test before relying on it: `%run data_quality_checks` inside a child when a pipeline starts the orchestrator; whether dependents of a failed child are skipped; how many children one DAG handles.
- Standards 03 and 04 and the templates change once this is accepted.
