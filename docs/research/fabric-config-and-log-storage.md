# Where to store orchestration config and run logs in Fabric

Researched 2026-11-29. The goal is to choose a home for three tables of a notebook-driven medallion framework on an F2 capacity: a run config table (one row per object per layer), a Bronze source-metadata table, and a run log table (plus data-quality rows). Options under review: (a) two lakehouses `config` and `logging` with schemas off, (b) the same with schemas on, (c) one lakehouse with schemas `config` and `logging`, (d) a Fabric SQL database, (e) a Warehouse. Facts come from Microsoft Learn or Microsoft-published repos unless a line is labelled **community/unverified**. The Fabric blog and community forum returned 403 to direct fetches, so items from them are cited from search snippets only.

Main sources:
- [Lakehouse schemas](https://learn.microsoft.com/en-us/fabric/data-engineering/lakehouse-schemas) (updated 2026-08-04), called **[Schemas page]** below.
- [Lakehouse git integration and deployment pipelines](https://learn.microsoft.com/en-us/fabric/data-engineering/lakehouse-git-deployment-pipelines) (2026-10-13), called **[Lakehouse ALM]**.
- [Concurrency control for Delta tables](https://learn.microsoft.com/en-us/fabric/data-engineering/delta-lake-concurrency-control) (2026-05-20), called **[Delta concurrency]**.
- [SQL database overview](https://learn.microsoft.com/en-us/fabric/database/sql/overview) (2026-10-05) and [Billing and utilization](https://learn.microsoft.com/en-us/fabric/database/sql/usage-reporting) (2026-07-10), called **[SQL DB billing]**.

## Summary

| Question | Answer | Source |
|---|---|---|
| Where Microsoft puts control tables | A SQL database (Azure SQL / SQL Server) in every Microsoft sample found; no Microsoft sample keeps them in a lakehouse | [ADF metadata-driven copy](https://learn.microsoft.com/en-us/azure/data-factory/copy-data-tool-metadata-driven), [AnalyticsinaBox](https://github.com/Azure/AnalyticsinaBox/tree/main/Fabric/src/deployment/Pattern1and2) |
| Microsoft's term | "control table" (main + connection control table); "metadata" for the database | [ADF metadata-driven copy] |
| Biggest community frameworks | FMD and bennyaustin's ELT framework both use a SQL database with separate config and logging schemas | [FMD](https://github.com/edkreuk/FMD_FRAMEWORK), [elt-framework](https://github.com/bennyaustin/elt-framework) |
| Lakehouse schemas | GA; **on by default** in the portal, **off by default** in the REST API; cannot be switched on or off after creation (no migration tool yet) | [Schemas page] |
| Lakehouse tables in Git / deployment pipelines | **Not tracked.** Only lakehouse metadata and shortcuts. Config rows must be seeded by code | [Lakehouse ALM] |
| SQL database | GA (Nov 2025). Git and deployment pipelines supported, including a post-deployment script that can hold static config rows | [SQL source control](https://learn.microsoft.com/en-us/fabric/database/sql/source-control) |
| SQL database on F2 | Supported, but minimum 2 GB memory while online ~ 1.74 CU of F2's 2 CU, kept 15 min after last query (own calculation from Microsoft's formula) | [SQL DB billing] |
| Many notebooks appending to one Delta table | Two blind appends do not conflict; Delta retries the commit automatically. MERGE/UPDATE on a log table can conflict | [Delta concurrency] |
| Warehouse for logs | Not suited: Microsoft says avoid trickle (single-row) inserts; each makes a new Parquet file | [Warehouse performance](https://learn.microsoft.com/en-us/fabric/data-warehouse/guidelines-warehouse-performance) |

**Things that rule an option out or constrain it:**
1. **Schemas cannot be toggled later.** "Migration tools that convert a non-schema lakehouse to a schema-enabled lakehouse without moving data or downtime aren't yet available" ([Schemas page]). Option (a) is a one-way choice into the older model.
2. **Warehouse** is a poor fit for per-notebook log rows (trickle inserts, table-level write-write conflicts). Rule it out for logs.
3. **SQL database on F2** competes with Spark for the same 2 CU while it is online. Not ruled out, but a real cost on F2.

## 1. Microsoft guidance and samples on control and log tables

- **ADF / Synapse metadata-driven copy (Learn).** The copy data tool generates SQL scripts "to create external control tables ... in your SQL database". Two tables: the **main control table** ("Each row in control table contains the metadata for one object") and an optional **connection control table**. Columns include `SourceObjectSettings`, `SinkObjectSettings`, `DataLoadingBehaviorSettings`, `TaskId`, `CopyEnabled`. A stored procedure writes the watermark back. Host must be SQL Server 2016+ (uses `OPENJSON`) ([ADF metadata-driven copy](https://learn.microsoft.com/en-us/azure/data-factory/copy-data-tool-metadata-driven), refreshed 2026-11-26). No separate log table; results go to pipeline monitoring.
- **Microsoft FastTrack "Metadata-driven pipelines for Microsoft Fabric" (Aug 2023, Microsoft author).** Config tables per load pattern; run results (rows inserted/updated, status, max date) are written back into the **same config tables**, no separate log table. The companion repo creates an **Azure SQL DB named `FabricMetadataOrchestration`** for "Metadata Driven Pipeline Configurations", with tables such as `dbo.PipelineOrchestrator_FabricLakehouse` ([blog](https://techcommunity.microsoft.com/blog/fasttrackforazureblog/metadata-driven-pipelines-for-microsoft-fabric/3891651), [repo](https://github.com/Azure/AnalyticsinaBox/tree/main/Fabric/src/deployment/Pattern1and2)). A Microsoft commenter (Mark Kromer, Nov 2023) wrote: "SQL DB is currently the best option for storing data pipeline metadata for these scenarios." This predates Fabric SQL database.
- **Microsoft DataOps sample for Fabric** (Azure-Samples). Config lives as **files** (`application.cfg`, `lakehouse_ddls.yaml`) in Git, uploaded to ADLS Gen2 by the release pipeline; telemetry goes to **Application Insights / Log Analytics**, not a Fabric table ([repo](https://github.com/Azure-Samples/modern-data-warehouse-dataops/tree/main/fabric/fabric_dataops_sample)).
- **Fabric blog "Playbook for metadata-driven Lakehouse implementation"** mentions "control tables" to orchestrate ingestion, validation and processing in a Lakehouse, including a "serve control table" for gold. Page returned 403; storage location **unverified** (search snippet only, [blog](https://blog.fabric.microsoft.com/es/blog/playbook-for-metadata-driven-lakehouse-implementation-in-microsoft-fabric)).
- **Fabric blog "Mastering Enterprise T-SQL ETL/ELT"** uses a metadata table in a **Fabric Warehouse** to drive parent/child pipelines (search snippet only, **unverified**, [blog](https://blog.fabric.microsoft.com/blog/mastering-enterprise-t-sql-etl-elt-a-guide-with-data-warehouse-and-fabric-pipelines)).
- I found **no Learn page or Microsoft repo** that stores a framework's control table or run log as a lakehouse Delta table. `microsoft/fabric-toolbox` (Fabric CAT) has no metadata-driven orchestration accelerator.
- **Naming used by Microsoft:** "control table", "main control table", "connection control table", "metadata", "orchestration". None uses "run config".

## 2. Lakehouse schemas

From the [Schemas page] unless stated.

- **Status.** No preview label on the Learn page. A Fabric blog post titled "Lakehouse Schemas (Generally Available)" exists; its date could not be read (403) ([blog](https://blog.fabric.microsoft.com/en-au/blog/lakehouse-schemas-generally-available)). Materialized lake views, which require schemas, are also GA (search snippet).
- **Default.** "Schemas are enabled by default when you create a lakehouse in the Fabric portal." You can uncheck the box. "When you create a lakehouse through the Create Lakehouse REST API, schemas aren't enabled by default"; pass `"enableSchemas": true`.
- **Toggle after creation.** No. Non-schema lakehouses stay supported, but "Migration tools ... aren't yet available". Microsoft suggests writing `workspace.lakehouse.dbo.table` now so code is ready when migration arrives. There is no documented way to turn schemas **off**.
- **`dbo`.** "Every schema-enabled lakehouse includes a dbo default schema under Tables that can't be renamed or removed." A table saved without a schema goes to `dbo`.
- **Names.** Four-part `workspace.lakehouse.schema.table`. "If you omit any part of the namespace, Spark resolves it using defaults — for example, a bare table name resolves to the dbo schema of the default lakehouse." For a non-schema lakehouse, Learn documents `lakehouse.table` and `workspace.lakehouse.table`, and both kinds can be joined in one query.
  - **Option (a) names** (`config.run_config` on a non-schema lakehouse) are documented to work.
  - **Option (b) names** (`config.dbo.run_config`) and **option (c) names** (`orchestration.config.run_config`) are three-part. Learn shows only four-part examples for schema lakehouses. How Spark resolves a three-part name (lakehouse.schema.table vs workspace.lakehouse.table) is **unverified**; four-part names are the safe form.
  - **Ambiguity risk (own inference):** inside a notebook whose default lakehouse is schema-enabled (bronze/silver/gold), a two-part name `config.run_config` could be read as schema `config` of the default lakehouse. Test before relying on it.
- **Notebook rule.** "To use schemas in your notebook code, the default lakehouse for the notebook must be schema-enabled or there's no default lakehouse selected."
- **Limitations** (current table): a schema-enabled lakehouse can't be shared through workspace-level sharing (use shortcuts); external ADLS table metadata isn't supported (use shortcuts).
- **Git / deployment pipelines** treat both kinds the same: only metadata, shortcuts and (preview) data access roles are tracked. "Tables (Delta and non-Delta) ... aren't tracked or versioned in git." A deployment creates "a new empty lakehouse with the same name" in the target stage ([Lakehouse ALM]). So config rows in a lakehouse must be created by a seed notebook in each stage.

## 3. Fabric SQL database

- **Status.** GA, announced at Ignite in November 2025 (Fabric blog and Message Center AZ525388, search snippets: [blog](https://blog.fabric.microsoft.com/en-us/blog/announcing-sql-database-in-fabric-is-now-generally-available-ga)). Same engine as Azure SQL Database; data is replicated to OneLake as Delta with a SQL analytics endpoint ([overview](https://learn.microsoft.com/en-us/fabric/database/sql/overview)).
- **Git and deployment pipelines.** Listed without a preview marker in both [Git supported items](https://learn.microsoft.com/en-us/fabric/cicd/git-integration/intro-to-git-integration) and [deployment pipeline supported items](https://learn.microsoft.com/en-us/fabric/cicd/deployment-pipelines/intro-to-deployment-pipelines) (both updated 2026-11-24). Objects are stored as a SQL project. **Static data can be versioned**: a `MERGE` saved as a post-deployment script "automatically runs as part of any update from source control or deployment pipeline deployment" ([SQL source control](https://learn.microsoft.com/en-us/fabric/database/sql/source-control)). This is the only option where config rows live in Git natively.
- **Cost on small capacity** ([SQL DB billing]):
  - "1 Database vCore corresponds to 2.611 Fabric capacity unit." F2 = 0.766 vCores.
  - "SQL database in Fabric autoscales compute and provisions a minimum of 2 GB memory, billed as compute while the database is online." Memory is billed at 3 GB per vCore, so the floor is 0.667 vCore = **~1.74 CU** (own calculation), against F2's 2 CU.
  - "After 15 minutes of inactivity, all compute resources ... are released, and the compute bill is zero." A run that logs every few minutes keeps it online for the whole run plus 15 minutes.
  - Operations are mostly *interactive* with 5-minute smoothing. Storage is billed separately.
  - A max vCore cap exists (2, 4 or 32; preview) but does not lower the 2 GB floor ([Control compute](https://learn.microsoft.com/en-us/fabric/database/sql/control-compute-usage)).
  - Effect on F2 (own inference): a SQL database online during a Spark run uses most of the capacity's steady rate on top of Spark, relying on bursting and smoothing. Watch the Capacity Metrics app.
- **Access from Spark notebooks.** The **Spark connector for SQL databases** is preinstalled; Entra auth is automatic: `df.write.mode("append").option("url", url).mssql("logging.pipeline_run")` and `spark.read...mssql(...)`. Needs `db_datareader`/`db_datawriter` plus Read on the item ([Spark SQL connector](https://learn.microsoft.com/en-us/fabric/data-engineering/spark-sql-connector), 2026-09-04; the Learn page has no preview label, the launch blog was titled "Preview"). It does bulk inserts, not stored-procedure calls; calling procedures needs JDBC/pyodbc (not documented for Fabric Spark, **unverified**). Python notebooks can use `%%tsql -artifact <db> -type SQLDatabase` ([Connect](https://learn.microsoft.com/en-us/fabric/database/sql/connect)); community reports `UnsupportedArtifactException` for that in some tenants (**community/unverified**, [forum](https://community.fabric.microsoft.com/t5/Data-Engineering/UnsupportedArtifactException-SQLDatabase-in-Python-notebook-tsql/m-p/4786628)).
- **Suitability.** Row-level locking OLTP engine: frequent single-row inserts and updates (start/end status, watermarks) are its design case. Lakehouses and SQL endpoints can read the mirrored copy for reporting.

## 4. Concurrency of many notebooks appending to one Delta table

From [Delta concurrency] unless stated.

- **Appends.** "Two INSERT (append) operations — No [conflict]. Each adds new files without reading existing ones." Delta "automatically retries a commit when it detects that another transaction committed first ... two blind appends racing for the same version slot — are resolved automatically". "Append-only pipelines ... are the simplest way to avoid conflicts entirely." Same in open-source Delta: INSERT vs INSERT "Cannot conflict" ([Delta docs](https://docs.delta.io/latest/concurrency-control.html)).
- **Caveat on the same page.** The exception table also says "Under Serializable isolation, even blind appends (plain INSERT operations) can trigger [ConcurrentAppendException]". Community reports this on a shared log table hit by parallel notebooks (**community/unverified**, [forum](https://community.fabric.microsoft.com/t5/Data-Engineering/Delta-ConcurrentAppendException-when-loading-different-tables-in/td-p/4418120)). Add a small retry around log writes.
- **MERGE / UPDATE.** Conflict if they touch the same files, and `INSERT` + `MERGE/UPDATE/DELETE` can conflict under Serializable. So "insert a row at start, UPDATE it at end" on a lakehouse log table is the risky pattern. Microsoft's remedies: append to a staging table then one `MERGE`; partition by the writer column and put it in the merge condition; retry with backoff.
- **Small files.** Each append is one commit and at least one small Parquet file. Microsoft recommends **auto compaction** (`delta.autoOptimize.autoCompact`) over scheduled OPTIMIZE, and optimize write "for tables with frequent small inserts" ([Table compaction](https://learn.microsoft.com/en-us/fabric/data-engineering/table-compaction), [Tune file size](https://learn.microsoft.com/en-us/fabric/data-engineering/tune-file-size)). Run OPTIMIZE/VACUUM outside write windows.
- **Warehouse comparison.** Table-level locking; `UPDATE/DELETE/MERGE` on the same table conflict even on different rows; "INSERT statements always create new parquet files, which means fewer conflicts" ([Warehouse transactions](https://learn.microsoft.com/en-us/fabric/data-warehouse/transactions)). Microsoft: "avoid using many small INSERT, UPDATE, and DELETE transactions" ([Warehouse performance]).
- **Recommendation (own inference from the above):** append-only log rows (one row for "finished" with start and end times, not insert-then-update); have each `runMultiple` orchestrator write the results dict in **one** append after the DAG, rather than every child writing its own row; turn on auto compaction for the log tables; wrap the write in a 3-try retry.

## 5. Community and open-source frameworks

| Framework | Store for config | Store for logs | Naming | Source |
|---|---|---|---|---|
| **FMD Framework** (edkreuk, 167 stars, active Nov 2026) | Fabric SQL database ("Built on Fabric SQL Database"), project folder `Config_Database` | Same database, schema `logging` | Schemas `integration` (definitions: `DataSource`, `Connection`, `LandingzoneEntity`, `BronzeLayerEntity`, `SilverLayerEntity`), `execution` (run state, views like `vw_LoadToBronzeLayer`), `logging` (tables `NotebookExecution`, `CopyActivityExecution`; procs `sp_AuditNotebook`, `sp_AuditPipeline`, `sp_AuditCopyActivity`) | [repo](https://github.com/edkreuk/FMD_FRAMEWORK) |
| **Fabric Accelerator + ELT Framework** (bennyaustin, 155 stars) | "ANSI-compatible control database" named `controlDB` (`controldb-fabric-accelerator`); likely a Fabric SQL database (inferred from variable `FABRIC_SQL_DB_NAME`) | Same database | Schema `ELT`; pairs of `...Definition` (config) and `...Instance` (run log) tables: `IngestDefinition`/`IngestInstance`, `L1TransformDefinition`/`L1TransformInstance` | [accelerator](https://github.com/bennyaustin/fabric-accelerator), [elt-framework](https://github.com/bennyaustin/elt-framework) |
| **AnalyticsinaBox** (Microsoft, Azure org) | Azure SQL DB `FabricMetadataOrchestration` | Results written back to the config tables | `dbo.PipelineOrchestrator_FabricLakehouse` | [repo](https://github.com/Azure/AnalyticsinaBox/tree/main/Fabric/src/deployment/Pattern1and2) |
| **Fabric DataOps sample** (Microsoft, Azure-Samples) | Config files in Git -> ADLS Gen2 | Application Insights / Log Analytics | `application.cfg`, `lakehouse_ddls.yaml` | [repo](https://github.com/Azure-Samples/modern-data-warehouse-dataops/tree/main/fabric/fabric_dataops_sample) |

- All other GitHub hits for "fabric metadata driven" have 0 to 3 stars (personal demos), so they are not evidence of common practice.
- Community forum advice (**community/unverified**): a "config" schema in the gold Warehouse ([forum](https://community.fabric.microsoft.com/t5/Data-Pipeline/Best-practice-for-using-meta-config-quot-table-quot-for/m-p/3750962)); Git for structural metadata plus an optional config lakehouse for file-based config ([forum](https://community.fabric.microsoft.com/t5/Data-Engineering/Handling-version-controlled-Metadata-files-in-Fabric/m-p/4824304)).
- **Common pattern:** one database with **separate schemas for config and logging**, which is the same shape as option (c) or (d). No major framework uses two separate items.

## 6. Comparison

| Option | Pros | Cons |
|---|---|---|
| (a) Two lakehouses, schemas off (`config.run_config`, `logging.pipeline_run`) | Short two-part names, documented for non-schema lakehouses; pure Spark, no extra CU | Mixes schema and non-schema lakehouses; cannot be converted later (no migration tool); Microsoft treats non-schema as the path to migrate away from; two items; REST/portal defaults differ, so creation must uncheck the box; table rows not in Git |
| (b) Two lakehouses, schemas on (`config.dbo.run_config`) | Consistent with bronze/silver/gold; future-proof | `dbo` adds noise; three-part name resolution **unverified** (use four-part); two items for what one schema split does; rows not in Git |
| (c) One lakehouse, schemas `config` and `logging` (for example `orchestration.config.run_config`) | Matches how FMD and ELT framework split config/logging by schema; one item to deploy and secure; consistent with medallion lakehouses; no extra CU on F2 | Needs four-part names to be safe; config rows not in Git (seed notebook per stage); log appends need retry and compaction |
| (d) Fabric SQL database, schemas `config` and `logging` | What Microsoft samples and the two main frameworks use; GA; Git + deployment pipelines with post-deployment script for config rows; row-level OLTP suits status updates and watermarks; mirrored to OneLake for reporting | ~1.74 CU floor while online on a 2 CU F2, kept 15 min after last use; Spark writes via connector (`.mssql`), not `saveAsTable`; another engine and permissions model to learn |
| (e) Warehouse | T-SQL, Git and deployment pipelines supported | Microsoft says avoid trickle inserts; table-level write-write conflicts on UPDATE/MERGE; rules it out for logs |

**What most sources recommend:** Microsoft samples and the two most-used community frameworks put config **and** logs in a **SQL database**, split by **schema** (`config`/`integration`, `execution`, `logging`), with "control table" or "definition / instance" naming. No primary source recommends separate config and logging items. For a Spark-only framework on F2, option (c) is the lakehouse equivalent of that pattern and avoids the SQL database's capacity floor; option (d) wins if config rows must be versioned in Git or if logs need frequent updates (own inference).

## Unverified

- How Spark resolves three-part names (`lakehouse.schema.table`) and two-part names that match both a lakehouse and a schema in the default lakehouse.
- Exact GA date of lakehouse schemas (blog unreadable).
- Whether the Spark connector for SQL databases is still labelled preview anywhere (Learn page shows no label).
- Calling stored procedures in a Fabric SQL database from a Spark notebook (JDBC/pyodbc), and whether `%%tsql -type SQLDatabase` works in all tenants.
- Real CU cost of an always-online SQL database on F2 (calculated, not measured).
- Fabric blog "playbook" storage choice for its control tables (403).
