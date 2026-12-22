# Databricks notebook source
# MAGIC %md
# MAGIC # Visit Ready: master data, a 20,000-patient eligibility batch, and the agent flow
# MAGIC 1. Creates the master Delta tables in `workspace.visit_ready` (plans, payer roster, clinic registrations, benefits, doctors, codes).
# MAGIC 2. Runs a **20,000-visit X12 270/271 batch** and writes `eligibility_results` and `rcm_work_queue` tables.
# MAGIC 3. Lets the Streamlit app read the tables.
# MAGIC
# MAGIC All data is synthetic. Run the cells in order.

# COMMAND ----------

import os, sys
sys.path.insert(0, os.getcwd())  # this notebook sits next to data.py, x12.py and agents.py
import data, agents, x12
from datetime import date
from collections import Counter
from pyspark.sql import functions as F

CATALOG, SCHEMA = "workspace", "visit_ready"
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
TODAY = date.today()
print("Schema ready:", f"{CATALOG}.{SCHEMA}")

# COMMAND ----------

# Step 0: master tables (overwrite refreshes the coverage dates)
rows = data.seed(TODAY)
for table in data.TABLES:
    df = spark.createDataFrame(rows[table])
    if table == "members":
        df = df.withColumn("coverage_start", F.to_date("coverage_start")).withColumn("coverage_end", F.to_date("coverage_end"))
    df.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{CATALOG}.{SCHEMA}.{table}")
    print(f"{table:<13} {df.count():>4} rows")

# COMMAND ----------

# Step 1 + 2 at scale: 20,000 visits in the next 7 days, one 270 file per payer, 271 back, every rejection triaged
N = 20000
big = agents.Master(data.seed(TODAY, extra_people=3000))
visits = agents.simulate_bulk(big, N, TODAY)
eligibility = agents.EligibilityAgent(big, agents.HealthPlanAgent(big, TODAY))
batches = eligibility.run_batch(visits, TODAY)
for b in batches:
    print(f"{b['ref']}  {b['payer']:<18} sent {b['sent']:>6}  active {b['active']:>6}  rejected {b['rejected']:>5}  inactive {b['inactive']:>5}  not covered {b['not_covered']:>4}")
print(Counter(v["elig_status"].split(":")[0] for v in visits))

# COMMAND ----------

# The first lines of one 270 file and its 271 reply
print("\n".join(batches[0]["x270"].split("\n")[:22]))
print("...")
print("\n".join(batches[0]["x271"].split("\n")[:30]))

# COMMAND ----------

# Save results as Delta: eligibility_results (every visit) and rcm_work_queue (what people must work)
res = [{"visit_id": v["appt_id"], "patient_id": v["patient_id"], "payer_id": v["payer_id"], "service_date": v["date"], "cpt": v["cpt"],
        "result": v["elig_status"], "bucket": v["bucket"], "reject_code": v["elig"]["reject_code"],
        "deductible_remaining": v["elig"]["deductible_remaining"], "copay": v["elig"]["copay"]} for v in visits]
spark.createDataFrame(res).withColumn("service_date", F.to_date("service_date")) \
    .write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{CATALOG}.{SCHEMA}.eligibility_results")

triage = agents.TriageAgent(big)
queue = [triage.triage(v) for v in visits if v["bucket"] in ("rejected", "inactive", "not_covered")]
wq = [{k: i[k] for k in ["appt_id", "patient", "visit", "reason", "route", "finding", "action"]} for i in queue]
spark.createDataFrame(wq).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{CATALOG}.{SCHEMA}.rcm_work_queue")
print(f"{len(res)} results saved; {len(wq)} items in the RCM work queue")
display(spark.table(f"{CATALOG}.{SCHEMA}.rcm_work_queue").groupBy("route").count().orderBy(F.desc("count")))

# COMMAND ----------

# How much manual work the agents remove: share of rejections the Triage Agent can fix from the registration record
fixable = sum(i["route"] == agents.ROUTE_FIX for i in queue)
print(f"Rejected or inactive: {len(queue)} of {N} ({len(queue) / N:.1%})")
print(f"Agent can fix (RCM only approves): {fixable} ({fixable / max(len(queue), 1):.0%} of the queue)")
print(f"Front desk calls: {sum(i['route'] == agents.ROUTE_DESK for i in queue)}   Payer portal checks: {sum(i['route'] == agents.ROUTE_PORTAL for i in queue)}")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Let the app read these tables
# MAGIC Paste the app's service principal ID (app page → Authorization) and run the next cell.

# COMMAND ----------

APP_SP = ""  # e.g. "1234abcd-...": the app's service principal application ID
if APP_SP:
    spark.sql(f"GRANT USE CATALOG ON CATALOG {CATALOG} TO `{APP_SP}`")
    spark.sql(f"GRANT USE SCHEMA, SELECT ON SCHEMA {CATALOG}.{SCHEMA} TO `{APP_SP}`")
    print("Granted read access to", APP_SP)
else:
    print("Set APP_SP first")
