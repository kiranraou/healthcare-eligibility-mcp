# Visit Ready: Databricks cells

Paste each block into its own cell of a Python notebook in Databricks Free Edition (serverless) and run them in order with Shift+Enter. Cells 1–10 need no API key. Cells 11–12 are optional and use Claude through the secret scope `ambient` / key `anthropic_api_key`.

All data is synthetic. See [HANDBOOK.md](HANDBOOK.md) for what each cell does and what to expect.


## Cell 1: setup

```python
CATALOG, SCHEMA = "workspace", "visit_ready"
spark.sql(f"CREATE SCHEMA IF NOT EXISTS {CATALOG}.{SCHEMA}")
spark.sql(f"USE {CATALOG}.{SCHEMA}")
import json, time, datetime
import pandas as pd

def save(rows, name):
    spark.createDataFrame(pd.DataFrame(rows)).write.mode("overwrite").option("overwriteSchema", "true").saveAsTable(name)
    print(f"saved {name}: {len(rows)} rows")

def load(name):
    return spark.table(name).toPandas().to_dict("records")

print("Using", f"{CATALOG}.{SCHEMA}")
```


## Cell 2: health-plan data (owned by each plan, not by the clinic)

```python
save([
    {"plan_id": "PPO_GOLD",   "payer_id": "CEDAR", "plan_name": "Cedar PPO Gold",   "deductible": 500.0,  "copay": 25.0, "coinsurance_pct": 20.0},
    {"plan_id": "HMO_SILVER", "payer_id": "MAPLE", "plan_name": "Maple HMO Silver", "deductible": 1500.0, "copay": 40.0, "coinsurance_pct": 30.0},
], "plan_plans")

save([dict(zip(["plan_id", "cpt", "covered", "auth_required", "allowed_amount", "copay_applies"], r)) for r in [
    ("PPO_GOLD", "99213", True, False, 110.0, True),  ("HMO_SILVER", "99213", True, False, 95.0, True),
    ("PPO_GOLD", "71046", True, False, 90.0, False),  ("HMO_SILVER", "71046", True, False, 80.0, False),
    ("PPO_GOLD", "73721", True, True, 950.0, False),  ("HMO_SILVER", "73721", True, True, 820.0, False),
    ("PPO_GOLD", "97110", True, False, 60.0, False),  ("HMO_SILVER", "97110", False, False, 0.0, False),
]], "plan_benefits")

save([
    {"member_id": "M-001", "plan_id": "PPO_GOLD",   "coverage_start": "2026-01-01", "coverage_end": "2026-12-31", "deductible_met": 500.0},
    {"member_id": "M-002", "plan_id": "HMO_SILVER", "coverage_start": "2026-01-01", "coverage_end": "2026-12-31", "deductible_met": 200.0},
    {"member_id": "M-003", "plan_id": "PPO_GOLD",   "coverage_start": "2026-01-01", "coverage_end": "2026-11-30", "deductible_met": 0.0},
    {"member_id": "M-004", "plan_id": "HMO_SILVER", "coverage_start": "2026-01-01", "coverage_end": "2026-12-31", "deductible_met": 1500.0},
], "plan_members")

save([{"auth_number": "PA-55012", "member_id": "M-002", "cpt": "73721", "status": "approved"}], "plan_authorizations")
```


## Cell 3: clinic settings, rules and tomorrow's schedule (all editable tables)

```python
save([
    {"payer_id": "CEDAR", "payer_name": "Cedar Health Plan", "agent_address": "agent.cedar-health.example",  "online": True,  "retries": 2},
    {"payer_id": "MAPLE", "payer_name": "Maple Care HMO",    "agent_address": "agent.maple-care.example",    "online": True,  "retries": 2},
    {"payer_id": "BIRCH", "payer_name": "Birch Mutual",      "agent_address": "agent.birch-mutual.example",  "online": False, "retries": 2},
], "cfg_payers")

save([{"agent": "clinic_agent", "autonomy": "auto_with_undo", "high_cost_threshold": 200.0, "service_date": "2026-12-22",
       "use_llm": False, "model": "claude-opus-5-5", "max_tokens": 1000}], "cfg_agent")

save([
    {"rule_id": "COV0", "check_name": "payer_unreachable", "auto_fixable": False, "enabled": True,
     "message": "Could not reach {payer_name}'s agent. Check eligibility by phone or portal."},
    {"rule_id": "COV1", "check_name": "member_not_found",  "auto_fixable": False, "enabled": True,
     "message": "{payer_name} has no member {member_id}. Ask the patient for their current card."},
    {"rule_id": "COV2", "check_name": "coverage_inactive", "auto_fixable": False, "enabled": True,
     "message": "Coverage not active on {service_date}. Ask the patient about new insurance."},
    {"rule_id": "COV3", "check_name": "not_covered",       "auto_fixable": False, "enabled": True,
     "message": "CPT {cpt} is not covered by {plan_name}. Discuss self-pay or an alternative."},
    {"rule_id": "COV4", "check_name": "auth_missing",      "auto_fixable": False, "enabled": True,
     "message": "CPT {cpt} needs prior authorization on {plan_name}, and none is on file."},
    {"rule_id": "COV5", "check_name": "high_patient_cost", "auto_fixable": True,  "enabled": True,
     "message": "Patient may owe about ${patient_cost:.2f}. Send a cost estimate before the visit."},
], "cfg_rules")

save([dict(zip(["appt_id", "appt_time", "patient", "payer_id", "member_id", "cpt", "service", "auth_number"], r)) for r in [
    ("A-101", "08:30", "Asha Verma",    "CEDAR", "M-001", "99213", "Office visit",     ""),
    ("A-102", "09:00", "Daniel Okafor", "MAPLE", "M-002", "73721", "Knee MRI",         ""),
    ("A-103", "09:45", "Lena Fischer",  "CEDAR", "M-003", "99213", "Office visit",     ""),
    ("A-104", "10:30", "Ravi Menon",    "MAPLE", "M-004", "97110", "Physical therapy", ""),
    ("A-105", "11:15", "Daniel Okafor", "MAPLE", "M-002", "71046", "Chest X-ray",      ""),
    ("A-106", "13:00", "Maria Santos",  "CEDAR", "M-009", "99213", "Office visit",     ""),
    ("A-107", "14:00", "Daniel Okafor", "MAPLE", "M-002", "73721", "Knee MRI",         "PA-55012"),
    ("A-108", "15:30", "Tom Becker",    "BIRCH", "M-777", "99213", "Office visit",     ""),
]], "appointments")
```


## Cell 4: the health-plan agents (each answers a FHIR-style eligibility request)

```python
def health_plan_agent(payer_id, request):
    """What a health plan's agent does: look up its own data and answer. The clinic never sees these tables."""
    plans    = {p["plan_id"]: p for p in load("plan_plans") if p["payer_id"] == payer_id}
    members  = {m["member_id"]: m for m in load("plan_members") if m["plan_id"] in plans}
    benefits = {(b["plan_id"], b["cpt"]): b for b in load("plan_benefits")}
    auths    = {a["auth_number"]: a for a in load("plan_authorizations")}

    member_id, date = request["patient"]["identifier"], request["servicedDate"]
    m = members.get(member_id)
    if not m:
        return {"resourceType": "CoverageEligibilityResponse", "outcome": "error", "error": [{"code": "member-not-found"}]}
    plan = plans[m["plan_id"]]
    item = request["item"][0]; cpt = item["productOrService"]
    b = benefits.get((m["plan_id"], cpt))
    a = auths.get(item.get("authorizationNumber", ""))
    return {"resourceType": "CoverageEligibilityResponse", "outcome": "complete", "servicedDate": date,
            "insurance": [{"coverage": m["plan_id"], "planName": plan["plan_name"],
                           "inforce": m["coverage_start"] <= date <= m["coverage_end"],
                           "item": [{"code": cpt,
                                     "excluded": not (b and b["covered"]),
                                     "authorizationRequired": bool(b and b["auth_required"]),
                                     "authorizationOnFile": bool(a and a["member_id"] == member_id and a["cpt"] == cpt and a["status"] == "approved"),
                                     "benefit": None if not (b and b["covered"]) else {
                                         "allowedAmount": b["allowed_amount"], "copayApplies": bool(b["copay_applies"]),
                                         "copay": plan["copay"], "coinsurancePct": plan["coinsurance_pct"],
                                         "deductibleRemaining": max(plan["deductible"] - m["deductible_met"], 0.0)}}]}]}

# quick test: ask Maple Care about A-102
print(json.dumps(health_plan_agent("MAPLE", {"patient": {"identifier": "M-002"}, "servicedDate": "2026-12-22",
                                             "item": [{"productOrService": "73721"}]}), indent=2))
```


## Cell 5: the clinic agent (calls the plan agents, applies the rules, decides)

```python
AUDIT = []

def ask_plan(appt, payer, date):
    request = {"resourceType": "CoverageEligibilityRequest", "purpose": ["benefits", "auth-requirements"],
               "patient": {"identifier": appt["member_id"]}, "servicedDate": date, "insurer": payer["payer_name"],
               "consent": "CONSENT-" + appt["appt_id"],
               "item": [{"productOrService": appt["cpt"], **({"authorizationNumber": appt["auth_number"]} if appt["auth_number"] else {})}]}
    for attempt in range(1, int(payer["retries"]) + 2):
        t0 = time.time()
        try:
            if not payer["online"]:
                raise TimeoutError("no answer")
            response, error = health_plan_agent(payer["payer_id"], request), ""
        except Exception as e:
            response, error = None, str(e)
        AUDIT.append({"at": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds"),
                      "appt_id": appt["appt_id"], "to_agent": payer["agent_address"], "attempt": attempt,
                      "ms": round((time.time() - t0) * 1000, 1), "result": error or response["outcome"],
                      "request": json.dumps(request), "response": json.dumps(response)})
        if response:
            return response, ""
    return None, error

def facts(appt, payer, date, response, error):
    f = dict(reachable=not error, found=False, active=False, covered=False, auth_required=False, auth_on_file=False,
             patient_cost=0.0, plan_name="", payer_name=payer["payer_name"], member_id=appt["member_id"],
             cpt=appt["cpt"], service_date=date)
    if error or response["outcome"] == "error":
        return f
    ins = response["insurance"][0]; item = ins["item"][0]; b = item["benefit"]
    f.update(found=True, active=ins["inforce"], covered=not item["excluded"], plan_name=ins["planName"],
             auth_required=item["authorizationRequired"], auth_on_file=item["authorizationOnFile"])
    if f["covered"] and f["active"]:
        if b["copayApplies"]:
            cost = min(b["copay"], b["allowedAmount"])
        else:
            ded = min(b["deductibleRemaining"], b["allowedAmount"])
            cost = ded + (b["allowedAmount"] - ded) * b["coinsurancePct"] / 100
        f["patient_cost"] = round(cost, 2)
    return f

CHECKS = {
    "payer_unreachable": lambda f, s: not f["reachable"],
    "member_not_found":  lambda f, s: f["reachable"] and not f["found"],
    "coverage_inactive": lambda f, s: f["found"] and not f["active"],
    "not_covered":       lambda f, s: f["found"] and f["active"] and not f["covered"],
    "auth_missing":      lambda f, s: f["covered"] and f["auth_required"] and not f["auth_on_file"],
    "high_patient_cost": lambda f, s: f["covered"] and f["active"] and f["patient_cost"] >= s["high_cost_threshold"],
}

def decide(findings, s):
    if not findings:
        return "ready"
    if not all(x["auto_fixable"] for x in findings) or s["autonomy"] in ("suggest", "draft"):
        return "needs_person"
    return "estimate_sent (undo available)" if s["autonomy"] == "auto_with_undo" else "estimate_sent"

def run_clearance():
    AUDIT.clear()
    s = load("cfg_agent")[0]
    payers = {p["payer_id"]: p for p in load("cfg_payers")}
    rules = [r for r in load("cfg_rules") if r["enabled"]]
    out = []
    for appt in sorted(load("appointments"), key=lambda a: a["appt_id"]):
        payer = payers[appt["payer_id"]]
        response, error = ask_plan(appt, payer, s["service_date"])
        f = facts(appt, payer, s["service_date"], response, error)
        findings = [{"rule": r["rule_id"], "auto_fixable": bool(r["auto_fixable"]), "text": r["message"].format(**f)}
                    for r in rules if CHECKS[r["check_name"]](f, s)]
        out.append({"appt_id": appt["appt_id"], "time": appt["appt_time"], "patient": appt["patient"],
                    "service": appt["service"], "payer": payer["payer_name"],
                    "patient_cost": f["patient_cost"] if f["covered"] and f["active"] else None,
                    "rules_hit": ",".join(x["rule"] for x in findings),
                    "action": decide(findings, s),
                    "reason": " | ".join(x["text"] for x in findings) or "Covered, active, no prior auth needed.",
                    "staff_note": ""})
    save(out, "clearance_results")
    save(AUDIT, "agent_audit_log")
    print(f"autonomy={s['autonomy']}  alert at ${s['high_cost_threshold']:.0f}")
    return out

results = run_clearance()
```


## Cell 6: see the results

```python
display(spark.sql("""
  SELECT appt_id, time, patient, service, payer, patient_cost, rules_hit, action, reason
  FROM clearance_results ORDER BY appt_id"""))
display(spark.sql("""
  SELECT action, COUNT(*) AS visits FROM clearance_results GROUP BY action ORDER BY action"""))
```


## Cell 7: the agent-to-agent audit log

```python
display(spark.sql("SELECT at, appt_id, to_agent, attempt, ms, result FROM agent_audit_log ORDER BY at, appt_id, attempt"))
print(json.dumps({"request": json.loads(AUDIT[1]["request"]), "response": json.loads(AUDIT[1]["response"])}, indent=2))
```


## Cell 8: change settings without touching code, then run again

```python
spark.sql("UPDATE cfg_agent SET autonomy = 'suggest'")
spark.sql("UPDATE cfg_payers SET online = true WHERE payer_id = 'BIRCH'")
results = run_clearance()
display(spark.sql("SELECT appt_id, rules_hit, action, reason FROM clearance_results ORDER BY appt_id"))

# put the demo settings back
spark.sql("UPDATE cfg_agent SET autonomy = 'auto_with_undo'")
spark.sql("UPDATE cfg_payers SET online = false WHERE payer_id = 'BIRCH'")
results = run_clearance()
```


## Cell 9: staff undo an action the agent took

```python
def undo(appt_id, who="front-desk"):
    spark.sql(f"""UPDATE clearance_results
                  SET action = 'needs_person', staff_note = 'Estimate withdrawn by {who}'
                  WHERE appt_id = '{appt_id}' AND action LIKE 'estimate_sent%'""")
    print("undone:", appt_id)

undo("A-107")
display(spark.sql("SELECT appt_id, action, staff_note FROM clearance_results WHERE appt_id = 'A-107'"))
```


## Cell 10: ROI calculator (assumptions are a table you can edit)

```python
save([{"visits_per_year": 60000, "minutes_saved_per_visit": 5, "staff_cost_per_hour": 28.0,
       "denials_avoided_pct": 1.5, "cost_per_denial": 61.0, "cancellations_avoided": 120, "value_per_slot": 100.0,
       "extra_collected_up_front": 60000.0, "year1_cost": 49000.0, "running_cost_after": 19000.0}], "cfg_roi")

r = load("cfg_roi")[0]
benefit = {
    "Staff time":            r["visits_per_year"] * r["minutes_saved_per_visit"] / 60 * r["staff_cost_per_hour"],
    "Denials avoided":       r["visits_per_year"] * r["denials_avoided_pct"] / 100 * r["cost_per_denial"],
    "Cancellations avoided": r["cancellations_avoided"] * r["value_per_slot"],
    "Collected up front":    r["extra_collected_up_front"],
}
total = sum(benefit.values())
for k, v in benefit.items():
    print(f"{k:<24} ${v:>10,.0f}")
print(f"{'Total yearly benefit':<24} ${total:>10,.0f}")
print(f"Year-one return  {total / r['year1_cost']:.1f}x   payback {r['year1_cost'] / (total / 12):.1f} months")
print(f"Later years      {total / r['running_cost_after']:.0f}x")
```


## Cell 11 (optional): Claude writes a short note for each visit that needs a person

```python
%pip install -q -U anthropic
```


## Cell 12 (optional): run after Cell 11 restarts Python; re-run Cell 1 first

```python
import os, anthropic
os.environ["ANTHROPIC_API_KEY"] = dbutils.secrets.get("ambient", "anthropic_api_key")
client = anthropic.Anthropic()
s = load("cfg_agent")[0]

SYSTEM = ("You help a clinic front desk. For one appointment, write 2 short sentences for staff: "
          "what the problem is and the next step. Use only the facts given. Do not give medical advice.")

for row in load("clearance_results"):
    if row["action"] != "needs_person":
        continue
    msg = client.messages.create(
        model=s["model"], max_tokens=int(s["max_tokens"]), system=SYSTEM,
        messages=[{"role": "user", "content": json.dumps(
            {k: row[k] for k in ["appt_id", "time", "service", "payer", "rules_hit", "reason"]})}])
    note = "".join(b.text for b in msg.content if b.type == "text").strip()
    print(row["appt_id"], "→", note, "\n")
```
