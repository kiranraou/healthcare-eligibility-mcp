# Databricks notebook source
# MAGIC %md
# MAGIC # Visit Ready: Streamlit demo, step by step
# MAGIC
# MAGIC Patients book with the clinic. Before each visit, three agents check the patient's plan with the health plan,
# MAGIC start prior authorizations in time and flag high costs, so the front desk only works the visits that need a person.
# MAGIC
# MAGIC This notebook lives in the `visit_ready_streamlit` folder of your Git folder. Run the cells in order:
# MAGIC
# MAGIC | Cells | What they do |
# MAGIC |---|---|
# MAGIC | 1 to 2 | Install the Anthropic SDK and load the demo code from this folder |
# MAGIC | 3 to 6 | Run the clearance rules, prior authorization flow and ROI, with no AI |
# MAGIC | 7 | Run the unit tests |
# MAGIC | 8 | Ask the three agents a question (needs your Anthropic key in the `ambient` secret scope) |
# MAGIC | 9 | Deploy the Streamlit app (steps in the last cell) |
# MAGIC
# MAGIC All patients, plans and prices are synthetic.

# COMMAND ----------

# Cell 1: install the Anthropic SDK (the version the app uses), then restart Python
%pip install anthropic==1.11.0 --quiet
dbutils.library.restartPython()

# COMMAND ----------

# Cell 2: load the demo code from this folder
import os, sys
import pandas as pd

sys.path.insert(0, os.getcwd())   # this notebook's folder: visit_ready_streamlit
import core, agents

state = core.fresh()              # 12 synthetic visits over the next 14 days, dated from today
print("Today:", core.fmt(state["today"]))
print("Model the agents use:", agents.MODEL)

# COMMAND ----------

# Cell 3: the work queue for the next 2 weeks, with each visit's status and next step
def queue(window="all"):
    return pd.DataFrame([{
        "When": f"{core.fmt(c['date'])} {c['time']}", "Visit": c["visitId"], "Patient": c["patient"],
        "Service": c["service"], "Plan": c["planId"], "Status": core.STATUS_LABEL[c["status"]],
        "Next step": " | ".join([f"{x['code']}: {x['nextStep']}" for x in c["codes"]] + c["notes"]) or "Nothing to do.",
        "Patient pays": c["patientCost"],
    } for c in core.visits(state, window)])

print(core.summary(state, "all"))
display(queue("all"))

# COMMAND ----------

# Cell 4: any window: today, tomorrow, this_week, next_week or all
print(core.summary(state, "next_week"))
display(queue("next_week"))

# COMMAND ----------

# Cell 5: the prior authorization flow for Patient I's knee surgery (A-109)
print(core.draft_prior_auth(state, "A-109"))            # draft: stays in the clinic
core.submit_prior_auth(state, "A-109")                   # in the app this needs a person's Confirm
print("After submitting:", [x["code"] for x in state["checks"]["A-109"]["codes"]])
core.record_decision(state, "A-109", approved=True)
core.send_estimate(state, "A-109")
print("After approval and estimate:", state["checks"]["A-109"]["status"], state["checks"]["A-109"]["notes"])

# COMMAND ----------

# Cell 6: ROI. Change any assumption and run again
inputs = core.default_roi()
inputs["visitsPerDay"] = 200
result = core.roi(inputs, core.auto_cleared_share(state))
display(pd.DataFrame([result]))

# COMMAND ----------

# Cell 7: unit tests (rules, ROI and the agents with a scripted model; no API calls)
import unittest
suite = unittest.defaultTestLoader.discover(os.path.join(os.getcwd(), "tests"))
outcome = unittest.TextTestRunner(verbosity=2).run(suite)
print("ALL PASSED" if outcome.wasSuccessful() else "SOME FAILED")

# COMMAND ----------

# Cell 8: ask the three agents. The key is read from the Databricks secret, never typed here.
os.environ["ANTHROPIC_API_KEY"] = dbutils.secrets.get("ambient", "anthropic_api_key")

state, pending, log, history = core.fresh(), [], [], []
team = agents.VisitReadyAgents(state, pending, log, core.default_roi())
answer = team.ask(history, "Which visits next week need a person, and what should staff do first?")

print(answer)
print("\nWhat the agents did:")
for who, what in log:
    print(f"  {who}: {what}")
print("\nWaiting for a person to confirm:", pending)

# COMMAND ----------

# MAGIC %md
# MAGIC ## Cell 9: deploy the Streamlit app
# MAGIC
# MAGIC 1. **Compute → Apps → Create app → Create a custom app.** Name: `visit-ready-streamlit`.
# MAGIC 2. **Add resource → Secret.** Scope `ambient`, key `anthropic_api_key`, permission *Can read*,
# MAGIC    resource key **`anthropic-key`** (must match `app.yaml`).
# MAGIC 3. Create the app, then **Deploy** and choose this folder: `.../visit_ready_streamlit`.
# MAGIC 4. When it says *Running*, open the app URL. Share it under **Permissions** (people need a Databricks login).
# MAGIC
# MAGIC Free Edition can run only a limited number of apps: if Create is blocked, stop the other app first.
