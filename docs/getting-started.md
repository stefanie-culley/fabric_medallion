# Getting started: run this standard in a Fabric trial

This guide takes you from no Fabric account to sample data in Bronze and a clean `campaign` table in Silver. It takes about an hour.

What you need:
- A **work or school account** (Microsoft Entra ID). Personal addresses such as Gmail or Outlook.com can't start a Fabric trial. No work account? Do step 0 first.
- A **GitHub account** and a copy (fork) of this repo.

## 0. No work account? Make one with Azure
This is Microsoft's documented route ([Fabric trial with a personal email](https://learn.microsoft.com/en-us/fabric/fundamentals/free-trial-account-personal-email)). Background: [research notes](research/fabric-trial-without-work-account.md).
1. Create an [Azure free account](https://azure.microsoft.com/en-us/pricing/purchase-options/azure-account) with your personal email. A card and phone may be needed for verification; you are not charged. This creates your own Entra directory, and you are its Global Administrator.
2. In [entra.microsoft.com](https://entra.microsoft.com): **Users** → **New user** → **Create new user**. Set a password. No roles are needed.
3. Copy the new user's **User principal name** (`<name>@<directory>.onmicrosoft.com`). Use this account for every step below.

## 1. Start the trial
1. Go to [app.fabric.microsoft.com](https://app.fabric.microsoft.com) and sign in with your work or school account.
2. Select your profile picture (top right) → **Start trial**, then confirm.
3. Note the end date (60 days). See [08 Trial & cost](../standards/08-trial-and-cost.md) for the rules during the trial.

### If the Fabric trial isn't available
New directories are often refused ("A Fabric trial isn't available for your account"), even with the trial settings on. Microsoft doesn't say why ([research notes](research/fabric-trial-without-work-account.md)). Use a small paid capacity instead, paid from the Azure free credit:
1. Sign in to [portal.azure.com](https://portal.azure.com) as your **work account** (the `onmicrosoft.com` user). A personal account can't create a capacity. If it sees no subscription, sign in as the personal account and give the work account **Contributor** on the subscription (**Access control (IAM)**).
2. **Create a resource** → **Microsoft Fabric** → **Create**: size **F2**, a region near you, your work account as capacity administrator, **capacity overage Off**.
3. Don't upgrade the subscription. On the free subscription, charges come out of the $200 credit and never reach your card.
4. F2 costs about $0.36 per hour while **Active** and nothing while **Paused**. You pay for running time, not for queries. **Pause it** (capacity page → **Pause**) whenever you stop, and **Resume** before you start. Costs show in **Cost Management** 8–24 hours later.

## 2. Create the workspace
1. **Workspaces** → **New workspace**. Name it `marketing-dev`.
2. Under **Advanced**, choose the **Trial** license mode (or **Fabric** and your F2 capacity), then **Apply**.

3. **Shorten the Spark session timeout:** **Workspace settings** → **Data Engineering/Science** → **Spark settings** → **Jobs** → session timeout **5 minutes** → **Save**. A notebook keeps its Spark session open after it finishes, about 20 minutes by default. On F2 only one session fits, so the next notebook fails with `TooManyRequestsForCapacity` until it closes. You can also stop a session with the red square in the notebook toolbar.

The trial uses one workspace. Test and prod workspaces come later ([ADR 0003](../adr/0003-workspace-per-environment.md)).

## 3. Create the three lakehouses
In `marketing-dev`, select **New item** → **Lakehouse** three times. Name them `bronze`, `silver` and `gold`. Tick **Lakehouse schemas** if the option is shown ([ADR 0007](../adr/0007-lakehouse-schemas.md)).

## 4. Connect to GitHub on day one
When the trial ends, items go inactive. Git is how you keep the work.
1. In your fork on GitHub, create a branch named `dev`.
2. Create a fine-grained personal access token for the fork with **Contents: Read and write**.
3. If **GitHub** is greyed out: **Admin portal** → **Tenant settings** → **Git integration**, enable **Users can synchronize workspace items with their Git repositories** and **Users can sync workspace items with GitHub repositories**. This needs the Fabric Administrator role.
4. In Fabric: workspace **settings** → **Git integration** → **GitHub**. Paste the token, then pick your fork, branch `dev` and folder `fabric`.
5. Select **Connect and sync**.

Changes reach `main` by pull request ([07 DevOps](../standards/07-devops-and-environments.md)).

## 5. Create the schemas
Create a notebook named `setup_schemas`, add the `bronze`, `silver` and `gold` lakehouses to it, and run:

```sql
%%sql
CREATE SCHEMA IF NOT EXISTS bronze.ads;
CREATE SCHEMA IF NOT EXISTS bronze.logging;
CREATE SCHEMA IF NOT EXISTS silver.marketing;
CREATE SCHEMA IF NOT EXISTS silver.logging;
CREATE SCHEMA IF NOT EXISTS gold.marketing;
CREATE SCHEMA IF NOT EXISTS gold.logging;
```

## 6. Add the notebooks
Import each notebook: in `marketing-dev`, **Import** → **Notebook** → **From this computer** → pick the `.ipynb` file. Cells and the parameters cell come in ready. Then rename the notebook as below.

| Notebook | Import | Default lakehouse |
|---|---|---|
| `generate_sample_data` | [generate_sample_data.ipynb](../templates/notebooks/generate_sample_data.ipynb) | `bronze` |
| `data_quality_checks` | [data_quality_checks.ipynb](../templates/notebooks/data_quality_checks.ipynb) | none |
| `bronze_load_ads_campaign` | [bronze_load_template.ipynb](../templates/notebooks/bronze_load_template.ipynb) | `bronze` |
| `silver_clean_campaign` | [silver_clean_template.ipynb](../templates/notebooks/silver_clean_template.ipynb) | `silver` (also add `bronze`) |

The `.py` files next to them hold the same code for reading on GitHub. If you paste a `.py` file instead, Fabric puts it all in one cell; split it at each `# %%` line, and keep `%run` alone in its cell.

**The parameters cell matters.** A pipeline passes values (such as `batch_id`) by adding them right after the cell marked **Parameters**. If no cell is marked, the notebook's own defaults overwrite them and the run silently uses `batch_id = manual`. Check that the parameters cell shows the **Parameters** label (cell **...** → **Toggle parameter cell**).

Set the default lakehouse in the notebook's **Explorer** pane: **Add data items** → pick the lakehouse.

## 7. Run it
1. **Run** `generate_sample_data`. Check that `bronze` → **Files** now has `ads`, `crm` and `web` folders.
2. In `bronze_load_ads_campaign`, set `load_date = "2026-05-01"`, then run it. Table `bronze.ads.campaign` should have 13 rows.
3. Run `silver_clean_campaign`. Table `silver.marketing.campaign` should have 12 rows: one duplicate is removed.
4. Check the logs:

```sql
%%sql
SELECT * FROM bronze.logging.run_log;
SELECT * FROM silver.logging.data_quality_result;
```

One warning is expected: a campaign with an unknown channel. See [samples/README.md](../samples/README.md) for every planted problem.

## 8. Commit
Workspace **Source control** → select the changed items → **Commit**. Then open a pull request from `dev` to `main` on GitHub.

## Next steps
- Ads end to end (files → Bronze → Silver → Gold) is in the `fabric/` folder: `bronze_load_ads_ad_spend`, `silver_clean_ad_spend`, `gold_build_campaign`, `gold_build_ad_spend_daily`. Get them with **Source control** → **Update all**.
- Add Silver notebooks for `session`, `lead` and `conversion`, then Gold with the [dimension](../templates/notebooks/gold_build_dimension_template.py) and [fact](../templates/notebooks/gold_build_fact_template.py) templates.
- Wire the notebooks into a `marketing_daily_run` pipeline ([04 Ingestion](../standards/04-ingestion-and-orchestration.md)).
