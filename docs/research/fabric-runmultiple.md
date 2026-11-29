# Fabric `notebookutils.notebook.runMultiple`: syntax, failures, limits

Researched 2026-11-29. The goal is to check whether a pipeline with three orchestrator notebooks (`run_bronze` -> `run_silver` -> `run_gold`), each calling `runMultiple` on config-driven child notebooks, works on an F2 capacity. Facts come from Microsoft Learn unless a line is labelled **community/unverified**. The Fabric community forum returned 403 to direct fetches, so forum items are cited from search snippets only.

Main sources:
- [NotebookUtils notebook run and orchestration](https://learn.microsoft.com/en-us/fabric/data-engineering/notebookutils/notebookutils-notebook-run) (updated 2026-11-23), called **[Run page]** below.
- [Develop, execute, and manage notebooks](https://learn.microsoft.com/en-us/fabric/data-engineering/author-execute-notebook) (2026-08-07), called **[Author page]**.
- [NotebookUtils overview](https://learn.microsoft.com/en-us/fabric/data-engineering/notebook-utilities) (2026-11-19).

## Summary

| Question | Answer | Source |
|---|---|---|
| Forms | List of notebook names, or a DAG dict. `runMultiple(dag, config=None)` | [Run page] |
| Defaults | `timeoutInSeconds` 43200 (12 h); `concurrency` 3 x CPU cores (`0` = unlimited); `timeoutPerCellInSeconds` **90**; `retry` 0; `retryIntervalInSeconds` 0 | [Run page] |
| Args vs parameters cell | `args` replace the values in the child's marked parameters cell, like a pipeline | [Run page] |
| Return value | `dict[activity name] -> {"exitVal": str, "exception": error or None}` | [Run page] |
| One child fails | Raises `RunMultipleFailedException`; partial results in `ex.result`. Whether dependents are skipped is **not documented** | [Run page] |
| Shared session | Yes. Children run as threads in the caller's one Spark session and share its compute | [Run page] |
| Child with a different default lakehouse | **Blocked** unless `useRootDefaultLakehouse: True` is passed in args (then the child uses the root's lakehouse) | [Run page] |
| `%%configure` in a child | Ignored under `notebookutils.notebook.run` | [Author page] |
| `%run` in a child | No documented restriction; `%run` works in pipelines, depth limit 5, same workspace only | [Author page] |
| Max notebooks per DAG | Not documented. Community: keep under ~50 (**unverified**) | forum |
| F2 | 4 Spark VCores (20 with burst), queue limit 4; starter pool = 1 Medium node | [Concurrency](https://learn.microsoft.com/en-us/fabric/data-engineering/spark-job-concurrency-and-queueing), [Starter pools](https://learn.microsoft.com/en-us/fabric/data-engineering/configure-starter-pools) |
| Status | GA, no preview label. `mssparkutils` still works but will be retired | [Overview](https://learn.microsoft.com/en-us/fabric/data-engineering/notebook-utilities) |

**Plan breakers to handle:**
1. **90-second per-cell default.** Any child cell running longer than 90 s times out unless each activity sets `timeoutPerCellInSeconds`.
2. **Default lakehouse.** Children whose default lakehouse differs from the orchestrator's are blocked. Give each layer's orchestrator the same default lakehouse as its children, or pass `useRootDefaultLakehouse`.
3. **Failure handling.** If the orchestrator catches `RunMultipleFailedException` to log results, it must re-raise, or the pipeline activity succeeds and the next layer runs on bad data.

## 1. Signatures

From the [Run page]:

| Method | Signature |
|---|---|
| `run` | `run(path: str, timeout_seconds: int = 90, arguments: dict = None, workspace: str = ""): str` |
| `runMultiple` | `runMultiple(dag: Any, config: dict = None): dict[str, dict[str, Any]]` |
| `validateDAG` | `validateDAG(dag: Any): bool` |
| `exit` | `exit(value: str): None` |

- "The `config` parameter in `runMultiple()` is only available in Python. Scala and R don't support this parameter." The only documented `config` key is `{"displayDAGViaGraphviz": False}`.
- **List form:** `notebookutils.notebook.runMultiple(["NotebookSimple", "NotebookSimple2"])` runs all in parallel with no args and no dependencies.
- **DAG form fields** (table from the [Run page]):

| Field | Level | Required | Default / meaning |
|---|---|---|---|
| `activities` | Root | Yes | List of activity objects |
| `timeoutInSeconds` | Root | No | 43200 (12 hours), whole DAG |
| `concurrency` | Root | No | "3 times the available CPU core count"; `0` = unlimited |
| `name` | Activity | Yes | Unique; used for results and dependencies |
| `path` | Activity | Yes | Notebook item name or path |
| `timeoutPerCellInSeconds` | Activity | No | **90 seconds** per cell |
| `args` | Activity | No | Dict of parameters for the child |
| `workspace` | Activity | No | Name or ID; default is the caller's workspace |
| `retry` | Activity | No | 0 |
| `retryIntervalInSeconds` | Activity | No | 0 |
| `dependencies` | Activity | No | List of activity names that must finish first |

- Exit values can be passed downstream: `"args": {"data_path": "@activity('Extract').exitValue()"}` ([Run page]).
- `mssparkutils.notebook.runMultiple` is the old namespace. "MsSparkUtils is officially renamed to NotebookUtils ... backward compatible ... The mssparkutils namespace will be retired in the future." NotebookUtils targets Spark 3.4 (Runtime 1.2) and later ([Overview](https://learn.microsoft.com/en-us/fabric/data-engineering/notebook-utilities)).

## 2. Args, exit values, failures

- **Args override the parameters cell.** "During execution, the parameter cell values are replaced with the arguments passed from the parent." Parameter names must start with an ASCII letter or `_` and use only letters, digits and `_`; match them exactly ([Run page]). This is the same mechanism the pipeline Notebook activity uses: "The execution engine adds a new cell beneath the parameters cell with input parameters" ([Author page]).
- **Exit values.** `exitVal` is "the string returned by the child notebook's `exit()` call, or an empty string". "Exit values are always strings"; convert with `int(...)` etc. ([Run page]).
- **Do not wrap `exit()` in try/except.** "The exit won't take effect when wrapped in exception handling." Call it in its own cell because it overwrites the cell output ([Run page]).
- **Failures.** The documented pattern ([Run page]):

  ```python
  from notebookutils.common.exceptions import RunMultipleFailedException
  try:
      results = notebookutils.notebook.runMultiple(DAG)
  except RunMultipleFailedException as ex:
      results = ex.result
  ```

  So `runMultiple` raises when any activity fails, and `ex.result` still holds every activity's `exitVal` and `exception`.
- **Dependents of a failed activity:** not stated on Learn. That they are not run is the likely reading but **unverified**; test it with one failing child.
- **Retry** with `retry` and `retryIntervalInSeconds` is recommended "for activities that might fail due to transient issues" ([Run page]).
- Community: an older thread says a single failure "results in the entire command failing" so results could not be collected; that predates the documented `ex.result` pattern (**community/unverified**, [forum](https://community.fabric.microsoft.com/t5/Fabric-platform/mssparkutils-notebook-runMultiple-doesn-t-return-notebook-Status/m-p/4320276)).

## 3. Limits, sessions, F2

- **One session.** "The API uses a multithreaded implementation within a Spark session, which means referenced notebook runs share compute resources." "The parallelism degree ... is restricted to the total available compute resource of a Spark session" ([Run page]). The children do not start new Spark sessions, so on F2 the orchestrator's one session does all the work.
- **Concurrency.** Default is 3 x CPU cores; "excessive parallelism might lead to stability and performance issues". If issues arise, split into several `runMultiple` calls or lower `concurrency`. "Monitor resource utilization to avoid memory pressure and CPU contention" ([Run page]). Whether "CPU cores" means driver cores or the whole session is **unverified**.
- **No documented max number of notebooks.** Community: Microsoft support reportedly advised at most ~50 activities per DAG, and one user saw a 1000-activity DAG stall around 950 (**community/unverified**, [forum](https://community.fabric.microsoft.com/t5/Data-Engineering/Parallel-Execution/m-p/3853233)).
- **F2 sizing.** F2 has 4 Spark VCores, 20 with burst, queue limit 4 ([Concurrency and queueing](https://learn.microsoft.com/en-us/fabric/data-engineering/spark-job-concurrency-and-queueing)). The starter pool on F2 is 1 Medium node maximum ([Starter pools](https://learn.microsoft.com/en-us/fabric/data-engineering/configure-starter-pools)). Pipeline-triggered jobs queue when capacity is full; interactive runs get HTTP 430 instead ([Concurrency and queueing](https://learn.microsoft.com/en-us/fabric/data-engineering/spark-job-concurrency-and-queueing)). Recommendation (own inference): set `concurrency` explicitly to a small number (2 to 4) on F2 rather than the default.
- **Timeouts.** DAG 12 h, per cell 90 s, `run()` default 90 s ([Run page]).
- **Pure Python notebooks** also support `run()` and `runMultiple()`; they run on 2 vCores / 16 GB by default ([Python notebooks](https://learn.microsoft.com/en-us/fabric/data-engineering/using-python-experience-on-notebook)). Only relevant if children don't need Spark.

## 4. Monitoring and validation

- Output shows a snapshot per child run: "View the Snapshots of each notebook run record in the output". For `run()`: "Open the snapshot link in the cell output to inspect the reference run" ([Run page]).
- `notebookutils.notebook.validateDAG(DAG)` returns `True` or raises; catches "duplicate activity names, missing dependencies, and circular references". "Always call `validateDAG()` before `runMultiple()` in production" ([Run page]).
- Visualization: `runMultiple(DAG, {"displayDAGViaGraphviz": False})` turns the graph off; on by default (inferred from the sample) ([Run page]). `notebookutils.notebook.help("runMultiple")` shows more options.
- How child runs appear in the Monitor hub (as separate items or only under the orchestrator) is **unverified**. Children share the parent's session, so they are not separate Spark applications.
- Community: the results table is not displayed when the orchestrator runs from a pipeline, only interactively (**community/unverified**, [forum](https://community.fabric.microsoft.com/t5/Data-Engineering/notebookutils-notebook-runMultiple-no-longer-display-the/m-p/4730242)). Log `results` to a table yourself.

## 5. Interactions

- **Pipeline Notebook activity -> orchestrator -> runMultiple.** Supported: "You can run nesting function calls in a notebook interactively or in a pipeline" ([Run page]). Each pipeline Notebook activity starts its own Spark session ([High concurrency in pipelines](https://learn.microsoft.com/en-us/fabric/data-engineering/configure-high-concurrency-session-notebooks-in-pipelines)), so three sequential activities mean three session starts on F2. With **high concurrency for pipelines** enabled and a shared **session tag**, they can reuse one session, but only if the notebooks have "the same default lakehouse", same Spark configuration, same libraries and same user; max 5 notebooks per session (same source).
- **`%run data_quality_checks` inside a child.** Learn documents no restriction for `%run` inside a reference-run child. `%run` "works in both interactive mode and pipeline", is limited to the same workspace, and to nesting depth 5 ([Author page]). Combined behavior under `runMultiple` is **unverified**; a community thread reports `%run` working manually but failing in a pipeline in some setups ([forum](https://community.fabric.microsoft.com/t5/Data-Engineering/run-magic-works-manually-but-fails-in-pipeline-when-using/m-p/5137906), **community/unverified**).
- **Default lakehouse (critical).** "Reference run allows child notebooks to run only if they use the same lakehouse as the parent, inherit the parent's lakehouse, or neither defines one. The execution is blocked if the child specifies a different lakehouse than the parent notebook. To bypass this check, set `useRootDefaultLakehouse: True` in the arguments" ([Run page]). This sits under `run()` considerations; that it also applies to `runMultiple` is consistent with community reports of the error "Cannot reference a Notebook that attaching to a different default lakehouse" (**community**, [forum](https://community.fabric.microsoft.com/t5/Data-Engineering/Cannot-reference-a-Notebook-quot-that-attaching-quot-to-a/td-p/4154956)). The session's lakehouse is the orchestrator's; a child cannot switch it with `%%configure` because "The %%configure used in notebookutils.notebook.run is ignored" ([Author page]). Safest options: each orchestrator has the same default lakehouse as its layer's children, or children have no default lakehouse and use full table paths.
- **High concurrency (interactive)** is separate from `runMultiple`; `runMultiple` already shares one session without it.

## 6. Changes 2025-2026

- No preview label on `runMultiple`, `validateDAG` or `run` on the current [Run page]; treat as GA. The Run page has `ms.date` 2025-03-31 and was refreshed 2026-11-23; it now documents `RunMultipleFailedException`/`ex.result`, `@activity('...').exitValue()` and dynamic DAGs.
- I found no Fabric blog post or "what's new" entry specific to `runMultiple` in 2025-2026 (**unverified** whether one exists).

## Example DAG for the plan

Orchestrator `run_silver`, with its default lakehouse set to the silver lakehouse (same as its children). Config rows come from a Delta table.

```python
# parameters cell
layer = "silver"
run_date = ""
```

```python
from notebookutils.common.exceptions import RunMultipleFailedException

rows = spark.sql(f"""
    SELECT activity_name, notebook_name, depends_on, source_table
    FROM orchestration_config
    WHERE layer = '{layer}' AND is_enabled = true
""").collect()

dag = {
    "activities": [
        {
            "name": r.activity_name,
            "path": r.notebook_name,
            "timeoutPerCellInSeconds": 1800,  # default is 90 s
            "args": {"source_table": r.source_table, "run_date": run_date},
            "retry": 1,
            "retryIntervalInSeconds": 30,
            "dependencies": r.depends_on or [],
        }
        for r in rows
    ],
    "timeoutInSeconds": 4 * 3600,
    "concurrency": 3,  # small on F2; default is 3 x CPU cores
}

notebookutils.notebook.validateDAG(dag)

try:
    results = notebookutils.notebook.runMultiple(dag, {"displayDAGViaGraphviz": False})
    failed = []
except RunMultipleFailedException as ex:
    results = ex.result
    failed = [name for name, r in results.items() if r["exception"]]
# write `results` to a run log table here
if failed:
    raise Exception(f"{layer} failed: {failed}")  # fail the pipeline activity so gold does not run
```

`raise` is used, not `notebookutils.notebook.exit`, so the pipeline activity fails; `exit()` must not sit inside `try/except`.

## Unverified

- Whether dependents of a failed activity are skipped (likely, not documented).
- Whether "3 x CPU cores" counts driver cores or all session cores; the real default on an F2 Medium node.
- Maximum number of activities per DAG (community says ~50).
- How child runs appear in the Monitor hub.
- `%run` inside a `runMultiple` child in a pipeline run (documented separately, not together).
- Whether the lakehouse check text under `run()` is meant to cover `runMultiple` (community reports say yes).
