# Databricks notebook source
# MAGIC %md
# MAGIC # Visit Ready: master data and a test run of the agents
# MAGIC Creates seven Delta tables in `workspace.visit_ready` (plans, members, benefits, doctors, CPT and ICD-10 codes,
# MAGIC prior-auth documents) and runs the five agents on them. All data is synthetic. Run the cells in order.

# COMMAND ----------

import os, sys
sys.path.insert(0, os.getcwd())  # this notebook sits next to data.py, x12.py and agents.py
import data, agents, x12
from datetime import date, timedelta

CATALOG, SCHEMA = "workspace", "visit_ready"
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
print("Schema ready:", f"{CATALOG}.{SCHEMA}")

# COMMAND ----------

# Write the master tables as Delta (overwrite = refresh the coverage dates)
from pyspark.sql import functions as F

rows = data.seed()
for table in data.TABLES:
    df = spark.createDataFrame(rows[table])
    if table == "members":
        df = df.withColumn("coverage_start", F.to_date("coverage_start")).withColumn("coverage_end", F.to_date("coverage_end"))
    df.write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(f"{CATALOG}.{SCHEMA}.{table}")
    print(f"{table:<13} {df.count():>3} rows")

# COMMAND ----------

# Step 1: Eligibility Agent sends a 270 and reads the 271 (knee MRI scenario)
M = agents.Master(data.load_from_spark(spark, CATALOG, SCHEMA))
s = data.SCENARIOS[1]
elig = agents.EligibilityAgent(M, agents.HealthPlanAgent(M)).verify(
    s["member_id"], s["first"], s["last"], s["payer_id"], s["cpt"], (date.today() + timedelta(days=1)).isoformat())
print(elig["x270"], "\n")
print(elig["x271"], "\n")
print(elig["parsed"])

# COMMAND ----------

# Steps 2-4 for every scenario: book, queue prior auth, code the note, build the claim
out, booked = [], set()
for n, s in enumerate(data.SCENARIOS, 1):
    e = agents.EligibilityAgent(M, agents.HealthPlanAgent(M)).verify(
        s["member_id"], s["first"], s["last"], s["payer_id"], s["cpt"], (date.today() + timedelta(days=1)).isoformat())
    b = agents.SchedulingAgent(M).book(s["cpt"], e, (date.today() + timedelta(days=1)).isoformat(), booked, date.today())
    row = {"scenario": s["name"], "booked": b["booked"], "result": b["reason"], "prior_auth": "", "codes": "", "claim": ""}
    if b["booked"]:
        a = b["appointment"]; booked.add((a["doctor_id"], a["date"], a["time"]))
        appt = {**a, "appt_id": f"A-{200 + n}", "member_id": s["member_id"], "first": s["first"], "last": s["last"],
                "patient": s["first"].title() + " " + s["last"].title(), "cpt": s["cpt"]}
        pa = agents.PriorAuthAgent(M).request(appt, e, date.today())
        coding = agents.code_note(s["note"], s["cpt"], M, use_claude=False)
        claim = agents.build_claim(appt, coding, e, M, n)
        row.update(result=f"{a['doctor']} {a['date']} {a['time']}", prior_auth="queued" if pa else "not needed",
                   codes=", ".join([d["code"] for d in coding["diagnoses"]] + [p["cpt"] for p in coding["procedures"]]),
                   claim=f"${claim['total_charge']:.2f}, patient ${claim['patient_total']:.2f}, "
                         + (agents.claim_hold(claim, []) or "ready for review"))
    out.append(row)
display(spark.createDataFrame(out))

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
