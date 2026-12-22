# Visit Ready agents: from the patient's call to the claim

A Streamlit app for **Databricks Apps** with five agents that handle a clinic's front office for one patient request:

| Step | Agent | What it does |
|---|---|---|
| 1 | **Eligibility Agent** (clinic) ↔ **Health Plan Agent** (payer) | Builds an **X12 270** eligibility request, sends it to the health plan agent, which answers with an **X12 271**. The clinic agent parses the 271: active coverage, service covered, in network, deductible remaining, copay, coinsurance, prior-auth flag (EB11). |
| 2 | **Scheduling Agent** | No booking if the member isn't found (AAA*75), coverage isn't active (EB*6) or the service isn't covered (EB*I). Otherwise it books the earliest in-network doctor of the right specialty, after the plan's prior-auth decision time if authorization is needed. |
| 3 | **Prior Auth Agent** | If the 271 says authorization is required, it adds the service to the **Authorization queue** with the documents the plan needs. Staff approve and send it (the plan's decision is simulated). |
| 4 | **Coding & Billing Agent** | After the visit it reads the doctor's note, picks ICD-10 and CPT codes **only from the master code tables** (Claude if a key is set, otherwise keyword rules) and builds the claim with the patient/plan split from the 271. The claim goes to the **Claims queue**, is **held until any required authorization is approved**, and shows an **837P preview**. |

People approve every authorization and every claim. Rules and the 271 decide coverage, booking and holds; Claude only reads notes, and codes it returns that aren't in the master tables are dropped.

All data is synthetic. The X12 is a simplified 5010 subset (real segment order and element positions, fewer segments).

## Files

| File | Purpose |
|---|---|
| `app.py` | Streamlit app: Patient call, Authorization queue, Claims queue, Schedule, Agents & master data |
| `agents.py` | The five agents |
| `x12.py` | 270 build/parse, 271 build/parse, 837P preview |
| `data.py` | Master data (seven tables), six demo scenarios, loaders for Delta tables |
| `setup_master_data.py` | Databricks notebook: creates the Delta tables and runs every scenario |
| `app.yaml`, `requirements.txt`, `.streamlit/config.toml` | Databricks App settings |
| `tests/test_agents.py` | 12 unit tests |

## Run it on Databricks Free Edition

1. **Pull** the latest code into your workspace Git folder (branch `claude/lucid-babbage-tsl3eo`).
2. Open `visit_ready_agents/setup_master_data.py` as a notebook and **Run all**. It writes seven tables into `workspace.visit_ready` (`plans`, `members`, `benefits`, `doctors`, `cpt_codes`, `icd10_codes`, `pa_documents`) and shows every scenario's result.
3. **Compute → Apps → your app → Deploy** from the `visit_ready_agents` folder. App resources: `sql-warehouse` (Can use) and, optionally, secret `ambient / anthropic_api_key` as `anthropic-key`.
4. Give the app's service principal read access: paste its ID into the last notebook cell and run it.

Without the tables or the warehouse the app still runs on the built-in copy of the same data (the sidebar says which).

## Demo script (5 minutes)

1. **Cough office visit**: covered, $25 copay, booked with Dr. Iyer. Step 4: the note becomes J20.9 + 99213 (cough R05.9 dropped because bronchitis is documented). Claim ready.
2. **Knee MRI**: 271 says prior auth required, so the visit is booked after the 5-day decision window and AQ-001 lands in the authorization queue. Build the claim: it is **on hold**. Approve the authorization, and the claim can be submitted with the auth number on the 837P (REF*G1).
3. **Knee follow-up with injection**: deductible not met. The note gives M17.11 + I10, 99214 + 20610; the patient pays $25 copay + $120 toward the deductible.
4. **Coverage ended / Member not found / PT not covered**: the 271 stops the booking, with the reason staff tell the patient.

## Tests

```
cd visit_ready_agents && python -m unittest discover -s tests
```
