# Visit Ready handbook

Visit Ready is a proof of concept in which a hospital's clinic agent checks each patient's insurance with the health plan's API at booking and again before the visit, then flags only the visits that need a person. All data is synthetic.

## Part A: Running the Databricks cells

The 12 cells take about 5 minutes end to end on Databricks Free Edition. Cells 1–10 need no API key. Cells 11–12 are optional and use Claude.

### Before you start

- [ ] Log in to Databricks Free Edition.
- [ ] Workspace → your folder → Create → Notebook. Name it `Visit Ready POC`. Language: Python. (Or Import `visit_ready_notebook.py`.)
- [ ] Connect it to Serverless compute.
- [ ] Open [`databricks_cells.md`](databricks_cells.md). Each block is one cell. Run them in order with Shift+Enter.
- [ ] Only for Cell 12: secret scope `ambient` with key `anthropic_api_key`. Never paste a key into a cell.

### Cell by cell

| Cell | What it does | What you should see | If it fails |
| --- | --- | --- | --- |
| 1 Setup | Creates schema `workspace.visit_ready` and helpers `save()` / `load()`. | `Using workspace.visit_ready` | "Catalog not found": change `workspace` to your catalog name. |
| 2 Health-plan data | The plans' own tables: 2 plans, 8 benefits, 4 members, 1 prior auth. | Four `saved plan_...` lines | Run Cell 1 first. |
| 3 Clinic settings | 3 plan APIs (Birch offline on purpose), agent settings, rules COV0–COV5, 8 appointments. | Four `saved ...` lines | Run Cell 1 first. |
| 4 Health-plan agents | `health_plan_agent()` answers an eligibility request. Tests A-102. | JSON with `"inforce": true`, `"authorizationRequired": true`, `"deductibleRemaining": 1300.0` | A cell above was skipped. |
| 5 Clinic agent | Sends requests (with retries), turns replies into facts, applies rules, decides. Runs all 8. | `saved clearance_results: 8 rows`, `saved agent_audit_log: 10 rows` | 10–30 seconds is normal. |
| 6 Results | Results table and counts per action. | A-101, A-105 ready; A-107 estimate sent; 5 needs_person (2 / 1 / 5) | — |
| 7 Audit log | Every agent-to-agent call plus one full request/response. | 10 rows; A-108 has 3 "no answer" attempts | — |
| 8 Change settings | Autonomy `suggest`, Birch online, re-run, then restore. No code changes. | A-107 → needs_person; A-108 COV0 → COV1 | Re-run Cells 2–3 if tables are missing. |
| 9 Undo | Staff withdraw the A-107 estimate. | A-107 needs_person, "Estimate withdrawn by front-desk" | Run Cell 8 first. |
| 10 ROI | ROI assumptions as a table, then the return. | $266,900; 5.4x year one; payback 2.2 months; ~14x later | — |
| 11 Claude SDK (optional) | Installs `anthropic`; Python restarts. | Restart note | — |
| 12 Claude notes (optional) | Re-run Cell 1 first. Claude writes a note per flagged visit. | One short note per flagged visit | `Secret does not exist` or `401`: check the scope, key and API credit. |

`patient_cost` is NaN for visits with no active coverage; nothing to estimate.

Try your own scenario: change a table and re-run Cell 5, e.g. `spark.sql("UPDATE cfg_agent SET high_cost_threshold = 900")` makes A-107 ready.

## Part B: Using the demo app

Open `index.html` in any browser (desktop or phone). The three health-plan APIs run inside the page, so they are always on. If Claude is available (the hosted version on claude.ai), the chat uses it; otherwise a built-in rules assistant answers.

| Tab | What you do | What to point out |
| --- | --- | --- |
| Clearance board | Run clearance; open a visit; Undo, Re-check, View API call, Draft staff note; + Add an appointment | 3 cleared, 1 handled, 4 need a person, each with a plain-English reason |
| Ask the agent | Type a question or click a chip | The agent calls tools that use the same APIs and changes nothing on its own |
| API console | Pick plan and endpoint, edit JSON, Send | 200, 403 without consent, 404, 503 when a plan is offline |
| Settings & rules | Autonomy, high-cost alert, plan APIs on/off, rules on/off | Nothing is hard-coded |
| ROI | Edit assumptions | $266,900 a year, 5.4x year one (illustrative) |
| How it works | Read the flow and POC → pilot → scale | Hospital runs the check, insurer holds the answer, agent re-checks before the visit |

With all plans online the app shows 3 / 1 / 4. Switch Birch off in Settings to match the Databricks numbers (2 / 1 / 5).

## Part C: The 10-minute manager demo

1. **Problem (1 min):** patients call to book; staff check insurance by hand in portals or by phone; misses cause denials and day-of cancellations.
2. **Run it (2 min):** Run clearance; read the counts.
3. **Why flagged (1 min):** A-102 prior auth missing, A-103 coverage ended Nov 30; Draft staff note.
4. **Control (1 min):** Undo A-107; set autonomy to Suggest only and run again.
5. **Resilience (1 min):** switch Birch off; A-108 goes to a person.
6. **Ask the agent (1 min):** "Which visits need prior auth?"
7. **Under the hood (1 min):** API console, then Databricks Cells 6–7.
8. **Value (1 min):** ROI tab with the client's visit volume.
9. **Ask (1 min):** approval for an 8–12 week pilot with one clinic.

| Question | Answer |
| --- | --- |
| Real patient data? | No. Everything is synthetic. |
| Real payer APIs? | Demo APIs that behave like real ones; the pilot uses a clearinghouse sandbox (X12 270/271 or FHIR). |
| Does AI decide? | No. Rules decide; Claude writes notes and answers; staff approve. |
| Plan system down? | Retries, then a person with the reason (COV0). |
| ROI source? | Editable assumptions; the pilot measures the real numbers. |
| Cost? | About $49,000 year one, $19,000 a year after (defaults). |
| HIPAA? | The pilot adds a BAA, access controls and the existing audit log. |

## Troubleshooting

| Problem | Fix |
| --- | --- |
| `Catalog not found` | Change `CATALOG` in Cell 1, run from Cell 1 again |
| `NameError: name 'load' is not defined` | Python restarted; run Cell 1 again |
| `NameError: run_clearance` | Run Cells 4 and 5 again |
| Results differ | Run Cells 2 and 3 to reset, then Cell 5 |
| Cell 12 `Secret does not exist` / `401` | Fix the scope/key or API credit, or skip 11–12 |
| App shows "rules-only mode" | Claude isn't available to this viewer; everything else works |
| A plan shows "down · 503" | Tick it back on in Settings & rules |

## Next steps

- [ ] Run all cells once and rehearse the demo twice.
- [ ] Agree the pilot scope: one clinic, services, success measures.
- [ ] Pilot weeks 1–4: clearinghouse sandbox, synthetic patients, staff approve every action.
- [ ] Pilot weeks 5–12: real schedule under a BAA, measure against the manual baseline.
- [ ] Scale: FHIR Da Vinci prior auth, more payers, EHR feed, Databricks dashboard.
