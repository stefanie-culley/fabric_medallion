# Generating Fabric Data Factory pipelines from code

Researched 2026-11-29. The goal is to check whether `DataPipeline` items can be generated from the config table (`control.config.run_config`) with Python, the way past medallion and Data Vault frameworks generated ADF pipelines, and how that compares with the `runMultiple` design in [ADR 0016](../../adr/0016-metadata-driven-orchestration.md). Facts come from Microsoft Learn or Microsoft GitHub repos unless a line is labelled **community/unverified**.

Main sources:
- [DataPipeline definition](https://learn.microsoft.com/en-us/rest/api/fabric/articles/item-management/definitions/datapipeline-definition) (ms.date 2025-02-19, updated 2025-10-16), called **[Definition]** below.
- [Items - Create Data Pipeline](https://learn.microsoft.com/en-us/rest/api/fabric/datapipeline/items/create-data-pipeline), [Items - Create Item](https://learn.microsoft.com/en-us/rest/api/fabric/core/items/create-item), [Items - Update Item Definition](https://learn.microsoft.com/en-us/rest/api/fabric/core/items/update-item-definition) (all updated Nov 2026).
- [REST API capabilities for Fabric Data Factory](https://learn.microsoft.com/en-us/fabric/data-factory/pipeline-rest-api-capabilities) (2025-08-28), called **[DF REST]**.
- [Git source code format](https://learn.microsoft.com/en-us/fabric/cicd/git-integration/source-code-format) (2025-12-15), called **[Git format]**.
- [microsoft/fabric-cicd](https://github.com/microsoft/fabric-cicd) source, release v1.4.0 (2026-10-07).

## Summary

| Question | Answer | Source |
|---|---|---|
| Can a pipeline be created/updated from code? | Yes. `POST .../dataPipelines` (or `.../items`) with a `definition`, and `POST .../items/{id}/updateDefinition` | [Create Data Pipeline], [Update Item Definition] |
| Definition format | Parts: `pipeline-content.json` (required) and `.platform` (optional), each `payloadType: InlineBase64` | [Definition] |
| Service principal / managed identity | Supported for Create Data Pipeline | [Create Data Pipeline] |
| Public JSON schema for `pipeline-content.json` | **None found.** The [Definition] article is the reference; `microsoft/json-schemas/fabric` has no pipeline schema | [Definition], [json-schemas repo](https://github.com/microsoft/json-schemas/tree/main/fabric) |
| Python object model (like `azure-mgmt-datafactory`) | **None.** No official Fabric pipeline model classes; the ADF SDK has no `TridentNotebook` type. Build plain dicts | see section 5 |
| sempy / semantic-link-labs | Create (empty), get definition, list, delete. **No create-with-definition, no update** | section 4 |
| Git route | Generate `<name>.DataPipeline/` with `.platform` + `pipeline-content.json`, commit to `dev`, Update from Git | [Git format] |
| Notebook reference in Git | `notebookId` = notebook's `logicalId`, `workspaceId` = `00000000-0000-0000-0000-000000000000` | this repo + fabric-cicd source |
| fabric-cicd | Deploys `DataPipeline` from the repo, swaps logicalIds for real item IDs and the zero workspace ID for the target workspace | fabric-cicd source |
| Max activities per pipeline | **120**, including activities inside containers | [Limits](https://learn.microsoft.com/en-us/fabric/data-factory/data-factory-limitations) |
| Session start cost | Each Notebook activity starts a Spark session, unless high concurrency for pipelines is on and activities share a session tag (max 5 notebooks per session) | [HC pipelines](https://learn.microsoft.com/en-us/fabric/data-engineering/configure-high-concurrency-session-notebooks-in-pipelines) |

**Main conclusions:**
1. Generating pipelines is fully possible: it's plain JSON. The cleanest route for this repo is to **generate the `.DataPipeline` folder in Git** (the workspace is already Git-connected), because notebook references then use stable logicalIds and need no ID lookups.
2. Generated pipelines and the `runMultiple` design solve different problems. A generated pipeline gives one monitored activity per object; `runMultiple` gives one Spark session per layer. High concurrency for pipelines narrows the session gap (see section 7).

## 1. REST API

### Endpoints

| Action | Request | Source |
|---|---|---|
| Create with definition | `POST https://api.fabric.microsoft.com/v1/workspaces/{workspaceId}/dataPipelines` body `{displayName, description?, folderId?, definition}` | [Create Data Pipeline] |
| Generic create | `POST .../workspaces/{workspaceId}/items` with `"type": "DataPipeline"`. "Use either `creationPayload` or `definition`" | [Create Item] |
| Get definition | `POST .../workspaces/{workspaceId}/items/{itemId}/getDefinition` | [DF REST] |
| Update definition | `POST .../workspaces/{workspaceId}/items/{itemId}/updateDefinition[?updateMetadata=true]` body `{definition}`. "Overrides the definition" | [Update Item Definition] |
| Run | `POST .../items/{itemId}/jobs/instances?jobType=Pipeline` | [DF REST] |
| Activity runs | `POST .../workspaces/{ws}/datapipelines/pipelineruns/{jobId}/queryactivityruns` | [DF REST] |

- `updateMetadata=true`: "When set to true and the .platform file is provided as part of the definition, the item's metadata is updated using the metadata in the .platform file" ([Update Item Definition]).
- Permissions: Create needs the *contributor* workspace role; update needs read and write on the item. Delegated scopes: `DataPipeline.ReadWrite.All` or `Item.ReadWrite.All` ([Create Data Pipeline]).
- Throttling: 200 calls/min per API, 500 calls/min unified quota; `429` returns `Retry-After` ([Create Item], [Update Item Definition]).
- Errors to handle: `ItemDisplayNameAlreadyInUse`, `CorruptedPayload` ([Create Data Pipeline]).

### Payload

```json
{
  "displayName": "silver_daily_run",
  "definition": {
    "parts": [
      {"path": "pipeline-content.json", "payload": "<base64 of the JSON>", "payloadType": "InlineBase64"},
      {"path": ".platform", "payload": "<base64>", "payloadType": "InlineBase64"}
    ]
  }
}
```

`.platform` is optional ([Definition]). `InlineBase64` is the only `PayloadType` ([Create Item]).

### Long-running operations

Create and update may return `202` with `Location`, `x-ms-operation-id` and `Retry-After`. Poll `GET /v1/operations/{operationId}` until `status` is `Succeeded` or `Failed`, waiting `Retry-After` seconds; then `GET /v1/operations/{operationId}/result` for the created item ([LRO](https://learn.microsoft.com/en-us/rest/api/fabric/articles/long-running-operation)). Not every LRO has a result.

### Authentication from Python

| Option | How | Notes | Source |
|---|---|---|---|
| `azure-identity` (outside Fabric) | `credential.get_token("https://api.fabric.microsoft.com/.default")` with `AzureCliCredential`, `InteractiveBrowserCredential` or `ClientSecretCredential` | Service principals need the tenant setting "Service principals can call Fabric public APIs" | [Notebook activity](https://learn.microsoft.com/en-us/fabric/data-factory/notebook-activity); scope string is the standard Fabric `.default` scope (**unverified on a fetched page**) |
| `notebookutils.credentials.getToken('pbi')` (inside a notebook) | Bearer token for "Power BI and Fabric REST APIs" | Under a **service principal** the token is limited to Lakehouse, MLExperiment, MLModel, Notebook, SparkJobDefinition, Workspace, Dataset scopes: **no `DataPipeline` or `Item` scope**. Under a user it has full scope "but this might change". Learn recommends MSAL for full scope | [Credentials](https://learn.microsoft.com/en-us/fabric/data-engineering/notebookutils/notebookutils-credentials) (2026-09-23) |
| `sempy.fabric.FabricRestClient` (inside a notebook) | `FabricRestClient().post(path, json=..., lro_wait=True)`; tokens "automatically acquired from the execution environment" | Class is **experimental**. Its supported list includes Create Items but **not** updateDefinition / getDefinition ("Use of any other functionality is discouraged") | [FabricRestClient](https://learn.microsoft.com/en-us/python/api/semantic-link-sempy/sempy.fabric.fabricrestclient) |

### Activity JSON (from [Definition])

- Activity: `name`, `type`, `dependsOn[]`, `typeProperties`, `policy`, `state` (`Active`/`InActive`), `onInactiveMarkAs`, `externalReferences.connection`.
- `dependsOn`: `{"activity": "<name>", "dependencyConditions": ["Succeeded"|"Failed"|"Skipped"|"Completed"]}`.
- `policy`: `timeout` (default 7 days), `retry` (default 0), `retryIntervalInSeconds` (default 30, min 30), `secureInput`, `secureOutput`. Platform max activity timeout is 24 hours ([Limits]).
- `DataPipelineProperties` lists only `activities` and `description`. Pipeline `parameters` and `variables` aren't in that table, but the existing `marketing_daily_run` uses `properties.parameters` and it works, so they're accepted (observed, not documented on [Definition]).

| Activity | `type` | Key `typeProperties` |
|---|---|---|
| Notebook | `TridentNotebook` | `notebookId` (req), `workspaceId` (req), `parameters`, `sessionTag`. `externalReferences` optional |
| Copy | `Copy` | `source`, `sink`/`destination`, `translator`, `enableStaging` |
| Lookup | `Lookup` | `source`, `datasetSettings` (e.g. `LakehouseTable` with `linkedService.properties.typeProperties.{workspaceId, artifactId, rootFolder}`) |
| ForEach | `ForEach` | `items` (expression), `activities[]`, `isSequential`, `batchCount` |
| Execute pipeline | `ExecutePipeline` | `pipeline` (reference), `parameters`, `waitOnCompletion` (default true). `policy` required |
| Invoke pipeline (legacy) | `InvokePipeline` | "deprecated, use ExecutePipeline"; `workspaceId`, `pipelineId`, `waitOnCompletion`; needs `externalReferences` |
| If Condition | `IfCondition` | `expression`, `ifTrueActivities`, `ifFalseActivities` |
| Outlook email | `Office365Email` | `to`, `subject`, `body`, ...; `externalReferences` (Office 365 connection) **required** |

Notebook parameters use the shape already in `marketing_daily_run`: `"batch_id": {"value": {"value": "@pipeline().RunId", "type": "Expression"}, "type": "string"}`. Names must start with a letter or `_` and use only ASCII letters, digits and `_` ([Notebook activity]).

**Notebook references.** Through REST, `notebookId` and `workspaceId` are the real item and workspace GUIDs ([Definition] example). In Git, this repo's `marketing_daily_run` stores `notebookId` = the notebook's `.platform` `logicalId` (e.g. `bronze_load_ads_campaign` = `04d164d7-...`) and `workspaceId` = `00000000-0000-0000-0000-000000000000`. Learn doesn't spell this out for pipelines; fabric-cicd's source confirms the convention: `_replace_logical_ids` swaps logicalIds for deployed GUIDs, and `_replace_workspace_ids` replaces the zero GUID in any `workspaceId` field with the target workspace ([fabric_workspace.py](https://github.com/microsoft/fabric-cicd/blob/main/src/fabric_cicd/fabric_workspace.py)).

## 2. Git route

- Folder name: `{display name}.{type}`, e.g. `silver_daily_run.DataPipeline` ([Git format]).
- `.platform` v2: `$schema`, `metadata.type` (`DataPipeline`, case-sensitive), `metadata.displayName`, `config.version` `"2.0"`, `config.logicalId` ([Git format]).
- **logicalId rules** ([Git format]): "Items with the same logicalIds are assumed to be the same." "a single workspace can't have two items with the same logicalId." "it's essential not to change it." When "creating a new item by copying an existing item directory ... you do need to change the *logicalId* and the *display name* to something unique in the repository." So a generator must create a new GUID **once** per pipeline and reuse it on every regeneration (read it from the existing `.platform`).
- Sync: commit to `dev`, then **Source control > Updates > Update all** in the workspace ([CI/CD for pipelines](https://learn.microsoft.com/en-us/fabric/data-factory/cicd-pipelines), 2025-06-10). That creates or overwrites the pipeline and resolves logicalIds to the workspace's notebooks. A REST `Git - Update From Git` API also exists (**not fetched in this research**).
- Schedules are stored in a `.schedules` file in the pipeline folder ([CI/CD for pipelines]). A generator should leave that file alone.
- **Deployment pipelines:** items are paired and autobound; "If there's a connection between two items, deployment pipelines always tries to maintain this connection", and deployment fails if the item it depends on isn't in the target stage ([Deployment process](https://learn.microsoft.com/en-us/fabric/cicd/deployment-pipelines/understand-the-deployment-process), 2026-09-24). Max 300 items per deployment. Known limits for pipelines: Teams and Outlook activities need a manual sign-in in each higher environment; workspace variables aren't supported in CI/CD ([CI/CD for pipelines]). Notebooks autobind default lakehouse and environment in the same workspace ([Notebook source control](https://learn.microsoft.com/en-us/fabric/data-engineering/notebook-source-control-deployment), 2026-03-05). That pipeline→notebook references autobind is implied by the general rule but not stated for pipelines specifically (**unverified**).

## 3. microsoft/fabric-cicd

- "a Python library designed for use with Microsoft Fabric workspaces ... to seamlessly integrate Source Controlled workspaces into a deployment framework" ([README](https://github.com/microsoft/fabric-cicd)). Install `pip install fabric-cicd` (Python 3.9-3.14). `DataPipeline` is a supported item type ([docs](https://microsoft.github.io/fabric-cicd/latest/)). Microsoft copyright, open source; the docs don't state a formal support level.
- Usage ([docs](https://microsoft.github.io/fabric-cicd/latest/)):

  ```python
  from azure.identity import AzureCliCredential
  from fabric_cicd import FabricWorkspace, publish_all_items, unpublish_all_orphan_items

  ws = FabricWorkspace(
      workspace_id="<target workspace id>",
      environment="PROD",                 # key in parameter.yml
      repository_directory="fabric",
      item_type_in_scope=["Notebook", "DataPipeline", "Lakehouse"],
      token_credential=AzureCliCredential(),
  )
  publish_all_items(ws)
  unpublish_all_orphan_items(ws)
  ```
- It assumes a full deployment every time and only deploys items with source control and public create/update APIs ([docs]).
- Pipeline handling (source [_datapipeline.py](https://github.com/microsoft/fabric-cicd/blob/main/src/fabric_cicd/_items/_datapipeline.py)): it walks `ExecutePipeline` / `InvokePipeline` references, including inside `activities`, `ifTrueActivities`, `ifFalseActivities`, `defaultActivities` and `cases`, to publish pipelines in dependency order. It rejects empty and duplicate logicalIds.
- `parameter.yml` ([parameterization](https://microsoft.github.io/fabric-cicd/latest/how_to/parameterization/)): `find_replace`, `key_value_replace` (JSONPath, e.g. `$.properties.activities[?(@.name=="...")]...`), `spark_pool`, `semantic_model_binding`; dynamic values like `$items.Notebook.<name>.$id` and `$workspace.$id`. Useful for connection IDs (Outlook, Lookup) per environment.
- **Fit:** fabric-cicd deploys whatever is in `fabric/`, so generated `.DataPipeline` folders deploy to test/prod with no extra work. It's an alternative to Fabric deployment pipelines, not to generation.

## 4. semantic-link-labs and sempy

- `sempy_labs` data pipeline functions: `create_data_pipeline(name, description=None, workspace=None)`, `delete_data_pipeline`, `get_data_pipeline_definition(name, workspace=None, decode=True)`, `list_data_pipelines`. **`create_data_pipeline` takes no definition and there's no update function** ([sempy_labs.data_pipeline](https://semantic-link-labs.readthedocs.io/en/latest/sempy_labs.data_pipeline.html)). semantic-link-labs is a Microsoft GitHub project but not an officially supported product (**unverified** wording; not checked this session).
- So from a Fabric notebook, use `FabricRestClient` or `requests` for create-with-definition and `updateDefinition` (section 1), keeping the token caveats in mind.
- Also seen, not tested: `microsoft-fabric-api` on PyPI (publisher Microsoft Corporation, **beta** 0.1.0b31, 2026-10-28) is a generated REST client with `FabricClient`; its page shows no pipeline examples ([PyPI](https://pypi.org/project/microsoft-fabric-api/)). The Fabric CLI has `fab import <path> -i <folder>` for "All workspace item types that support definition import"; DataPipeline isn't named ([fab import](https://microsoft.github.io/fabric-cli/commands/fs/import/)).

## 5. Azure Data Factory comparison

- ADF Python: `azure-mgmt-datafactory` model classes (`PipelineResource`, `CopyActivity`, `DatasetReference`, ...) and `adf_client.pipelines.create_or_update(rg, factory, name, PipelineResource(activities=[...], parameters={}))` ([ADF Python quickstart](https://learn.microsoft.com/en-us/azure/data-factory/quickstart-create-data-factory-python), 2025-02-13). It targets ARM (`Microsoft.DataFactory/factories`), not Fabric workspaces.
- The same page now says "Data Factory in Microsoft Fabric is the next generation of Azure Data Factory"; Fabric's own CI/CD page contrasts Fabric item-level updates with ADF's ARM templates ([CI/CD for pipelines]).
- The ADF SDK has no `TridentNotebook` model (GitHub code search for `TridentNotebook` in `Azure/azure-sdk-for-python`: 0 hits). I found **no Microsoft statement** of an official Fabric pipeline object model or SDK. Fabric pipeline JSON is ADF-shaped (same `activities`, `dependsOn`, `policy`, expression syntax), so ADF models could serialize generic activities, but that's untested and not supported (**unverified**).
- Microsoft's conversion tool `Microsoft.FabricPipelineUpgrade` (PowerShell 7.4.2+) turns ADF JSON into Fabric definitions ([upgrade module](https://learn.microsoft.com/en-us/fabric/data-factory/migrate-pipelines-powershell-upgrade-module-for-azure-data-factory-to-fabric)). Migration only; not a generator.

## 6. Examples and limits

**Examples**
- Microsoft's published metadata-driven Fabric patterns are **runtime** patterns (a Lookup over a metadata table feeding a ForEach), not pipeline generators: [Fabric blog: Create Metadata Driven Data Pipelines](https://blog.fabric.microsoft.com/en-us/blog/create-metadata-driven-data-pipelines-in-microsoft-fabric) (returned 403 to fetch; seen in search only) and FastTrack's [Metadata-driven pipelines for Microsoft Fabric](https://techcommunity.microsoft.com/blog/fasttrackforazureblog/metadata-driven-pipelines-for-microsoft-fabric/3891651).
- Microsoft Learn has a tutorial that generates pipeline JSON with Python (from an AI model) and posts it via REST ([image to pipeline](https://learn.microsoft.com/en-us/fabric/data-factory/image-to-pipeline-with-ai)). Shows the mechanics only.
- I found **no Microsoft sample that generates Fabric pipelines from a metadata table**. Community answer: pipelines "are basically JSON", manage it and deploy via Git or deployment pipelines (**community/unverified**, [forum](https://community.fabric.microsoft.com/t5/Data-Pipeline/Template-or-code-generation-of-data-pipelines/m-p/4025026)).

**Limits and pitfalls** ([Limits], 2026-07-30, unless noted)

| Limit | Value |
|---|---|
| Activities per pipeline, including inner activities of containers | 120 |
| Parameters per pipeline | 50 |
| Pipelines per workspace | 1,000 |
| ForEach parallelism | default 20, max 50 |
| ForEach items / Lookup rows | 100,000 / 5,000 |
| Activity run timeout | 24 hours |
| Bytes per pipeline object | 200 KB |
| Concurrent Lookup/GetMetadata/Delete per workspace | 100 |
| Nested ForEach | Not allowed in ADF ("You can't nest a ForEach loop inside another ForEach loop (or an Until loop)"; use Execute Pipeline). Fabric's ForEach page states no nesting limit; assume the same (**unverified for Fabric**) ([ADF ForEach](https://learn.microsoft.com/en-us/azure/data-factory/control-flow-for-each-activity)) |

- **Spark session per Notebook activity.** "When you execute a notebook step within a pipeline, an Apache Spark session is started" ([HC pipelines], 2024-09-18, updated 2026-10-02).
- **High concurrency for pipelines.** Workspace settings > Data Engineering/Science > Spark settings > High concurrency > **"For pipeline running multiple notebooks"**. Then notebook sessions are "automatically packed into the existing spark sessions". Sharing requires: same user, **same default lakehouse** (or none), same Spark compute configuration, same library packages, same workspace. "a single high-concurrency session can share resources across a maximum of 5 notebooks identified by the same session tag"; a sixth gets a new session ([HC pipelines]). Set `sessionTag` on the activity (`typeProperties.sessionTag`); it "instructs Spark to reuse any existing Spark session" and requires the workspace setting ([Notebook activity], [Definition]).
- In this repo each layer's notebooks share a default lakehouse (`bronze_*` → bronze, `silver_*` and `data_quality_checks` → silver, `gold_*` → gold), so a per-layer session tag meets the lakehouse condition.
- Whether high concurrency for pipelines works on F2 and how much it saves there is **unverified**; F2 queues pipeline Spark jobs rather than rejecting them (see [runMultiple research](fabric-runmultiple.md)).
- Notebook activity has no cross-region calls; service principal runs limit Semantic Link features ([Notebook activity]).

## 7. Options for this repo (F2)

| | A. Generated pipeline per layer (or one for all) | B. Runtime `runMultiple` (ADR 0016) | C. Lookup → ForEach → Notebook |
|---|---|---|---|
| How | Python reads `run_config`, emits one `TridentNotebook` per row with `dependsOn` from `depends_on`, timeout/retry from config, `sessionTag` per layer | Orchestrator notebook builds a DAG at run time | Pipeline reads config at run time |
| Config change | Regenerate + commit + Update from Git (or fabric-cicd) | None | None |
| Dependencies within a layer | Yes, native `dependsOn` | Yes, `dependencies` | **No** (ForEach items are independent) |
| Per-object monitoring, retry, timeout | Yes, each object is a pipeline activity in the Monitor hub | Only inside the orchestrator output and the run log | Yes, per iteration |
| Spark sessions | One per activity; with high concurrency + session tag, up to 5 notebooks share one | One per layer | One per iteration (session tag possible) |
| Size limit | 120 activities per pipeline; split by layer and use `ExecutePipeline` | ~50 per DAG (community) | 100,000 items |
| Default lakehouse | Per activity; no constraint | All children must match the orchestrator | Per activity |
| Restart a failed run | Pipeline "rerun from failed activity" (**unverified in Fabric**) or `batch_id` skip logic | `batch_id` skip logic | `batch_id` skip logic |

**Sketch (own inference, for discussion):** Option A fits the stated goal (generate pipelines from metadata) and is a small step from what exists: `marketing_daily_run` is already the generated shape, just hand-made. Generate `<domain>_<layer>_run` pipelines (or one pipeline while under 120 activities) into `fabric/` from the same config that `setup_run_config` loads, give every activity in a layer the same `sessionTag`, turn on high concurrency for pipelines, and keep `runMultiple` as the fallback if session start cost on F2 is still too high. Test first: how long 2-3 tagged notebooks take on F2 versus one `runMultiple` orchestrator.

## Minimal working example

Builds a pipeline with two dependent Notebook activities from config rows, then either writes it to the Git folder (logicalIds) or posts it via REST (real IDs). The Git part needs only the standard library; the REST part needs `azure-identity` and `requests`.

```python
import base64, json, time, uuid
from pathlib import Path

ZERO_WS = "00000000-0000-0000-0000-000000000000"
REPO = Path("fabric")

# Stand-in for rows from control.config.run_config
rows = [
    {"notebook_name": "silver_clean_campaign", "depends_on": [], "timeout_seconds": 1800,
     "parameters": {}},
    {"notebook_name": "silver_clean_ad_spend", "depends_on": ["silver_clean_campaign"],
     "timeout_seconds": 1800, "parameters": {"source_time_zone": "America/Los_Angeles"}},
]

def logical_id(item_folder: Path) -> str:
    return json.loads((item_folder / ".platform").read_text())["config"]["logicalId"]

def timespan(seconds: int) -> str:          # "d.hh:mm:ss"
    d, r = divmod(seconds, 86400); h, r = divmod(r, 3600); m, s = divmod(r, 60)
    return f"{d}.{h:02}:{m:02}:{s:02}"

def expr(value: str) -> dict:
    return {"value": {"value": value, "type": "Expression"}, "type": "string"}

def build_pipeline(rows, notebook_id, workspace_id, session_tag=None) -> dict:
    activities = []
    for r in rows:
        params = {"batch_id": expr("@pipeline().RunId"),
                  "load_date": expr("@pipeline().parameters.load_date")}
        for k, v in r["parameters"].items():
            params[k] = {"value": str(v), "type": "string"}
        tp = {"notebookId": notebook_id(r["notebook_name"]), "workspaceId": workspace_id,
              "parameters": params}
        if session_tag:
            tp["sessionTag"] = session_tag
        activities.append({
            "name": r["notebook_name"],
            "type": "TridentNotebook",
            "dependsOn": [{"activity": d, "dependencyConditions": ["Succeeded"]}
                          for d in r["depends_on"]],
            "policy": {"timeout": timespan(r["timeout_seconds"]), "retry": 2,
                       "retryIntervalInSeconds": 300, "secureInput": False, "secureOutput": False},
            "typeProperties": tp,
        })
    return {"properties": {"activities": activities,
                           "parameters": {"load_date": {"type": "string", "defaultValue": "*"}}}}

# --- Route 1: write to the Git folder, then commit to dev and "Update all" in the workspace
def write_to_git(name: str, content: dict) -> None:
    folder = REPO / f"{name}.DataPipeline"
    folder.mkdir(exist_ok=True)
    platform = folder / ".platform"
    # Keep the logicalId stable across regenerations; create it only once
    lid = logical_id(folder) if platform.exists() else str(uuid.uuid4())
    platform.write_text(json.dumps({
        "$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
        "metadata": {"type": "DataPipeline", "displayName": name},
        "config": {"version": "2.0", "logicalId": lid},
    }, indent=2) + "\n")
    (folder / "pipeline-content.json").write_text(json.dumps(content, indent=2) + "\n")

git_content = build_pipeline(rows, lambda nb: logical_id(REPO / f"{nb}.Notebook"), ZERO_WS,
                             session_tag="silver")
write_to_git("silver_daily_run", git_content)

# --- Route 2: post via REST (real item IDs, not logicalIds)
def post_via_rest(workspace_id: str, name: str) -> dict:
    import requests
    from azure.identity import AzureCliCredential
    token = AzureCliCredential().get_token("https://api.fabric.microsoft.com/.default").token
    h = {"Authorization": f"Bearer {token}"}
    base = f"https://api.fabric.microsoft.com/v1/workspaces/{workspace_id}"
    items = requests.get(f"{base}/items?type=Notebook", headers=h).json()["value"]
    ids = {i["displayName"]: i["id"] for i in items}   # ignores continuationToken paging
    content = build_pipeline(rows, ids.__getitem__, workspace_id, session_tag="silver")
    b64 = base64.b64encode(json.dumps(content).encode()).decode()
    body = {"displayName": name, "definition": {"parts": [
        {"path": "pipeline-content.json", "payload": b64, "payloadType": "InlineBase64"}]}}
    resp = requests.post(f"{base}/dataPipelines", headers=h, json=body)
    if resp.status_code == 202:                              # long-running operation
        op = resp.headers["Location"]
        while True:
            time.sleep(int(resp.headers.get("Retry-After", 5)))
            resp = requests.get(op, headers=h)
            if resp.json().get("status") in ("Succeeded", "Failed"):
                break
        return requests.get(f"{op.rstrip('/')}/result", headers=h).json()
    resp.raise_for_status()
    return resp.json()
# To update an existing pipeline instead: POST {base}/items/{itemId}/updateDefinition with {"definition": ...}
```

Notes:
- Don't mix routes on a Git-connected workspace: an item created via REST shows as an uncommitted change and must be committed; edits via REST are overwritten by the next Update from Git (own inference).
- The Git route needs no workspace or item IDs at all, which is why it suits this repo.
- Activity names must be unique per pipeline and are what `dependsOn` refers to; using `notebook_name` assumes one row per notebook per pipeline. With one generic `bronze_load` notebook (ADR 0016), name activities by `object_name` instead.

## Conflicts with ADR 0016

1. **Option 1 was rejected because "one Spark session per notebook".** High concurrency for pipelines with a session tag packs up to 5 notebooks into one session, and each layer already shares a default lakehouse. The ADR doesn't consider this.
2. **The ADR doesn't list a generated pipeline** (one activity per config row with `dependsOn`). Its Option 1 is the runtime Lookup → ForEach, which can't express `depends_on` within a layer; generation can.
3. **"Adding a source ... The pipeline doesn't change."** With generation, a config change means regenerating and syncing the pipeline. That's acceptable here because config rows already live in Git (`setup_run_config`), but it changes the consequence.
4. **"Errors inside children ... not as separate pipeline activities."** A generated pipeline restores per-object activity status, retry and timeout in the Monitor hub.
5. `runMultiple`'s default-lakehouse constraint and 90-second cell timeout go away with Notebook activities; the 120-activity limit and the 5-notebooks-per-session cap come in.

## Unverified

- Public JSON schema for `pipeline-content.json`: none found.
- Whether high concurrency for pipelines is available and effective on F2, and the real time saved.
- That deployment pipelines autobind a pipeline's `notebookId` to the paired notebook (implied by the general autobinding rule).
- Nested ForEach in Fabric (documented only for ADF).
- Rerun-from-failed-activity behavior in Fabric pipelines.
- `https://api.fabric.microsoft.com/.default` scope string (standard, but not on a page fetched here).
- semantic-link-labs support status.
