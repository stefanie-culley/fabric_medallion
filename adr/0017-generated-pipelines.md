# ADR 0017 — Generate Data Factory pipelines from metadata

- **Status:** Accepted
- **Date:** 2026-11-30
- **Deciders:** Data team
- **Supersedes:** the orchestration part of [ADR 0016](0016-metadata-driven-orchestration.md) (`run_<layer>` notebooks with `runMultiple`). ADR 0016's `control` lakehouse, config and logging tables, and restart rules still apply.

## Context
The main goal of this framework is to **generate Data Factory pipelines through code from metadata**, as in earlier medallion and Data Vault frameworks, instead of building them by hand. ADR 0016 ran each layer with `runMultiple` inside a notebook: fast, but nothing is generated and the pipeline shows only three steps.

Research: [pipelines from code](../docs/research/fabric-pipelines-from-code.md).
- A pipeline is a JSON definition (`pipeline-content.json`). There's no Python object model or public schema; the generator builds plain dicts.
- Generated definitions reach Fabric through Git (a `<name>.DataPipeline/` folder in `fabric/`) or the REST API. `fabric-cicd` can deploy them to test and prod.
- Limits: 120 activities per pipeline, 50 parameters, ForEach parallelism 50.
- Notebook activities share a Spark session (up to 5) when high concurrency for pipelines is on and they use the same **session tag**, user, default lakehouse and Spark settings.

## Options considered
1. **Generated pipelines:** code writes one Notebook activity per config row, with `dependsOn` from `depends_on`.
2. **Runtime `runMultiple`** (ADR 0016): fastest on F2, but nothing generated; pipeline shows three steps.
3. **Lookup → ForEach** (Microsoft's samples): no generation, and can't express dependencies inside a layer.

## Decision
Option 1.

- A Python generator reads the run config and writes pipeline definitions into `fabric/` on the `dev` branch. They reach the workspace by **Update all**, and test/prod by deployment.
- One pipeline per layer, one **Notebook activity per object**:
  - `dependsOn` (on success) from the config's `depends_on`
  - `retry` 2, retry interval 300 seconds, timeout from the config
  - base parameters: the object's `parameters`, plus `batch_id` and `load_date` from the pipeline
  - one **session tag** per layer, so a layer's notebooks share a Spark session
- A domain pipeline, `<domain>_daily_run`, runs the layer pipelines in order (Invoke pipeline, on success) and owns the schedule, the failure email and the `load_date` / `batch_id` parameters.
- Generated files are never edited by hand. To change a pipeline, change the config and regenerate.
- Notebooks are referenced by their logical ID from Git (`.platform`), so generated pipelines work in every environment.
- `runMultiple` (`run_<layer>` notebooks) stays as a fallback if F2 proves too slow; decided after a timing test.

**Config lives in a file in the repo:** `config/run_config.json` holds the Bronze sources (`bronze_metadata`) and the run rows (`run_config`). It's the single source of truth, and changes are reviewed in pull requests.
- The generator reads it and writes the layer pipelines **and** the `setup_run_config` notebook (whose rows load the same config into `control.config.*` for the notebooks that read it, such as `bronze_load`). Fabric notebooks can't read repo files, so the generator copies the rows in.
- Generator: `scripts/generate_pipelines.py`, run locally before committing to `dev`.

**Pipeline names:** `<domain>_<layer>_run` for the generated layer pipelines (`marketing_bronze_run`, `marketing_silver_run`, `marketing_gold_run`), called in order by `<domain>_daily_run` (`marketing_daily_run`).

## Consequences
- Each object is its own activity in the pipeline: visible, monitored, retried and timed out on its own.
- Changing the config means regenerating and syncing the pipelines; "add a row and the next run picks it up" no longer holds.
- Restart: re-run with the same `batch_id` (all notebooks are idempotent). Skipping already-succeeded objects inside a generated pipeline needs an extra check per activity; to be designed.
- Each layer pipeline is limited to 120 activities; larger layers are split into several generated pipelines.
- To test first: session sharing with a session tag on F2, and its speed compared with `runMultiple`.
