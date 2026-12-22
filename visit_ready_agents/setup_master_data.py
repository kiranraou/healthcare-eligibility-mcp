# Databricks notebook source
# MAGIC %md
# MAGIC # Visit Ready: set up the master data
# MAGIC Creates six small Delta tables in `workspace.visit_ready` from the synthetic rows in `data.py`.
# MAGIC Run the cells in order. Re-run any time to refresh the dates (visits are always "the next 14 days").

# COMMAND ----------

import os, sys
sys.path.insert(0, os.getcwd())  # this notebook sits next to data.py and agents.py
import data, agents

CATALOG, SCHEMA = "workspace", "visit_ready"
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
print("Schema ready:", f"{CATALOG}.{SCHEMA}")

# COMMAND ----------

# Write each table as Delta (overwrite = refresh)
from pyspark.sql import functions as F

rows = data.seed()
DATE_COLS = {"members": ["coverage_start", "coverage_end"], "prior_auths": ["valid_to"], "appointments": ["visit_date"]}
for table in data.TABLES:
    df = spark.createDataFrame(rows[table])
    for c in DATE_COLS.get(table, []):
        df = df.withColumn(c, F.to_date(c))
    df.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{CATALOG}.{SCHEMA}.{table}")
    print(f"{table:<13} {df.count():>3} rows")

# COMMAND ----------

# Look at the appointments the agents will clear
display(spark.table(f"{CATALOG}.{SCHEMA}.appointments").orderBy("visit_date", "visit_time"))

# COMMAND ----------

# Run the three agents on the Delta tables, right here in the notebook
master = data.load_from_spark(spark, CATALOG, SCHEMA)
results = agents.clear_all(master, "0000-01-01", "9999-12-31", threshold=300, approved=set())
display(spark.createDataFrame([{
    "visit": r["appt"]["appt_id"], "date": r["appt"]["visit_date"], "service": r["appt"]["service_name"],
    "plan": r["plan"], "status": agents.ROUTES[r["route"]],
    "next_step": (r["reasons"] or [a["label"] for a in r["actions"]] or ["Nothing to do"])[0]} for r in results]))
# Expected: 4 Ready, 3 Needs approval, 5 Needs a person

# COMMAND ----------

# One visit's agent-to-agent messages
import json
r = next(x for x in results if x["appt"]["appt_id"] == "A-109")
for m in r["messages"]:
    print(f"{m['from']} -> {m['to']} : {m['skill']}")
    print("  request :", json.dumps(m["request"]))
    print("  response:", json.dumps(m["response"])[:300], "\n")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Let the app read these tables
# MAGIC The app reads through a SQL warehouse as its own service principal. After creating the app,
# MAGIC run the cell below with the app's service principal name (App page → Authorization / Service principal).

# COMMAND ----------

APP_SP = ""  # paste the app's service principal application ID (a UUID), then run
if APP_SP:
    spark.sql(f"GRANT USE CATALOG ON CATALOG {CATALOG} TO `{APP_SP}`")
    spark.sql(f"GRANT USE SCHEMA, SELECT ON SCHEMA {CATALOG}.{SCHEMA} TO `{APP_SP}`")
    print("Granted read access to", APP_SP)
else:
    print("Set APP_SP first")
