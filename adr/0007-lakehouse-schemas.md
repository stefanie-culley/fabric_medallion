# ADR 0007 — Lakehouse schemas, lakehouses named by layer

- **Status:** Accepted
- **Date:** 2026-11-25
- **Deciders:** Data team

## Context
Tables in a lakehouse can sit in one flat list or be grouped into schemas. Lakehouse names also needed a convention.

## Options considered
1. **Schemas enabled** — group tables by source (Bronze) or subject (Silver/Gold).
2. **No schemas** — flat list; grouping by name prefix (`ads_campaign`).

## Decision
- Create every lakehouse with schemas enabled.
- Bronze schemas are per source system (`bronze.ads.campaign`); Silver and Gold schemas are per subject (`silver.marketing.campaign`, `gold.marketing.ad_spend_daily`).
- Operational tables live in a `logging` schema (`logging.run_log`, `logging.data_quality_result`). **Superseded by [ADR 0016](0016-metadata-driven-orchestration.md):** they now live in a separate `control` lakehouse (`control.logging.medallion_pipeline`).
- Lakehouses are named `bronze`, `silver`, `gold` with no `lh_` prefix.

## Consequences
- Schemas must be chosen when a lakehouse is created; an existing lakehouse without schemas can't be switched on later.
- Table references use `<lakehouse>.<schema>.<table>`.
