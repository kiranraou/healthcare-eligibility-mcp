# Databricks notebook source
# MAGIC %md
# MAGIC # Ambient listening pipeline
# MAGIC
# MAGIC Visit transcripts → Claude drafts the clinical note → safety checks → payer checks → Delta tables.
# MAGIC
# MAGIC Runs inside a Databricks **Git folder** cloned from this repository, on serverless compute
# MAGIC (Databricks Free Edition works). Tables go to `workspace.eligibility` unless you change the widgets.
# MAGIC
# MAGIC **One-time setup:** store your Anthropic API key as a secret (see the README, "Run it inside Databricks").
# MAGIC All data is synthetic.

# COMMAND ----------

# MAGIC %pip install anthropic==1.11.0 python-dotenv==1.2.4

# COMMAND ----------

dbutils.library.restartPython()

# COMMAND ----------

import os
import sys

dbutils.widgets.text("catalog", "workspace")
dbutils.widgets.text("schema", "eligibility")
dbutils.widgets.text("secret_scope", "ambient")
catalog = dbutils.widgets.get("catalog")
schema = dbutils.widgets.get("schema")

# Make the repository importable (this notebook lives in <repo>/databricks/).
repo_root = os.path.dirname(os.getcwd())
if repo_root not in sys.path:
    sys.path.insert(0, repo_root)

# The payer checks use a small local SQLite database of synthetic patients; keep it off the Git folder.
os.environ["ELIGIBILITY_DB_PATH"] = "/tmp/ambient/eligibility.db"
os.environ["AUDIT_LOG_PATH"] = "/tmp/ambient/audit.log"
os.environ["ANTHROPIC_API_KEY"] = dbutils.secrets.get(dbutils.widgets.get("secret_scope"), "anthropic_api_key")

# COMMAND ----------

import json

from src.ambient import pipeline
from src.pipeline.sinks import SparkSink

sink = SparkSink(spark, catalog, schema)
summary = pipeline.run(sink=sink)
print(json.dumps(summary, indent=2))
if summary["failed"]:
    print("Some visits failed; they are retried on the next run.")

# COMMAND ----------

# MAGIC %md
# MAGIC ## Gold tables

# COMMAND ----------

for name in pipeline.GOLD_TABLES:
    print(name)
    display(spark.table(sink.table(name)))

# COMMAND ----------

# MAGIC %md
# MAGIC ## Review queue: high-severity flags

# COMMAND ----------

display(spark.sql(f"""
    SELECT n.encounter_id, n.specialty, f.flag_type, f.detail
    FROM {sink.table('silver_ambient_flags')} f
    JOIN {sink.table('silver_ambient_notes')} n ON f.encounter_id = n.encounter_id
    WHERE f.severity = 'high'
    ORDER BY n.encounter_id
"""))

# COMMAND ----------

# MAGIC %md
# MAGIC ## One drafted note

# COMMAND ----------

dbutils.widgets.dropdown("encounter", "E001", ["E001", "E002", "E003", "E004", "E005", "E006"])
row = spark.table(sink.table("silver_ambient_notes")).where(f"encounter_id = '{dbutils.widgets.get('encounter')}'").first()
if row:
    note = json.loads(row.note_json)
    for s in note["statements"]:
        print(f"{s['section']:<16} {s['text']}   [turn {', '.join(map(str, s['evidence_turns']))}]")
    print("\nPatient summary (" + note["patient_summary"]["language"] + "):\n" + note["patient_summary"]["text"])
