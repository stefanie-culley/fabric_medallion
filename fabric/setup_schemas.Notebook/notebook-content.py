# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "924faa29-9881-4382-a5f7-c4f6a453d720",
# META       "default_lakehouse_name": "gold",
# META       "default_lakehouse_workspace_id": "1f08d74b-706f-411a-addc-3aff5193ed8a",
# META       "known_lakehouses": [
# META         {
# META           "id": "924faa29-9881-4382-a5f7-c4f6a453d720"
# META         },
# META         {
# META           "id": "1f69982a-5763-4a78-9382-ca4e2c953b06"
# META         },
# META         {
# META           "id": "51833135-d74f-4bcc-8342-4780f21f5a85"
# META         }
# META       ]
# META     }
# META   }
# META }

# CELL ********************

# MAGIC %%sql
# MAGIC CREATE SCHEMA IF NOT EXISTS bronze.ads;
# MAGIC CREATE SCHEMA IF NOT EXISTS bronze.web;
# MAGIC CREATE SCHEMA IF NOT EXISTS bronze.crm;
# MAGIC CREATE SCHEMA IF NOT EXISTS bronze.logging;
# MAGIC CREATE SCHEMA IF NOT EXISTS silver.marketing;
# MAGIC CREATE SCHEMA IF NOT EXISTS silver.logging;
# MAGIC CREATE SCHEMA IF NOT EXISTS gold.marketing;
# MAGIC CREATE SCHEMA IF NOT EXISTS gold.logging;

# METADATA ********************

# META {
# META   "language": "sparksql",
# META   "language_group": "synapse_pyspark"
# META }
