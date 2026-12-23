# CareFlow AI: agentic revenue cycle, appointment to claim

A Streamlit app for **Databricks Apps** that follows a clinic's real revenue cycle, with six agents:

| Step | Who | What happens |
|---|---|---|
| 1 | **Scheduling Agent** (help desk) | The patient calls; the help desk books a visit today or later with the doctor the patient asks for, or their **PCP on file** for primary care. The clinic does not guess the network: the doctor's **NPI goes in the 270** and the payer answers. Visits more than **7 days** out wait, because payers only answer eligibility for dates of service within 7 days. Urgent visits can be checked straight away with a real-time 270. |
| 2 | **Eligibility Agent** ↔ **Health Plan Agent** | Each night the clinic sends **one X12 270 file per payer** for every unchecked visit in the next 7 days (the way thousands of patients are verified, not one API call each). The payer answers with a **271 file**: active, inactive, service not covered, doctor **in or out of network** (EB12), the plan's **PCP** for HMO members (loop 2120C), or an **AAA rejection** (73 name, 71 birth date, 72 member ID, 75 not found, 62 outside the date window). |
| 2 | **Triage Agent** (RCM) | Reads every rejection and compares the appointment with the patient's registration record. Typos (misspelled name, wrong birth date, member ID without the dash) become an **agent fix**: RCM approves it and a real-time 270 is resent. A doctor out of network whose 271 names a different PCP becomes an **agent fix** too: move the visit to that PCP. Inactive or not-covered patients go to the **front desk call list** (renew insurance, self-pay, reschedule). "Subscriber not found" goes to **RCM to check the payer portal**. |
| 2 | **Prior Auth Agent** | Services the 271 flags as needing authorization go to the prior-auth queue, with a warning if the plan's decision may come after the visit. |
| 3 | **Coding & Billing Agent** | Verified patients see the doctor. The doctor's note or **ambient-listening transcript** is coded (ICD-10 and CPT from the master tables; Claude if a key is set, otherwise rules) and the claim is built with an **837P preview**, held until any authorization is approved. |

People approve every fix, authorization and claim. Rules and the 271 decide coverage and routing; Claude only reads notes.

The setup notebook also runs a **20,000-visit batch** (under a second) and writes `eligibility_results` and `rcm_work_queue` Delta tables: typically ~85% come back active and the Triage Agent can fix about 40% of the rest without a person looking anything up.

All data is synthetic. The X12 is a simplified 5010 subset (real segment order and element positions, fewer segments).

## Files

| File | Purpose |
|---|---|
| `app.py` | Streamlit app in six short tabs: Overview, 1 Book visit, 2 Check insurance, 3 Fix problems (RCM queue + prior auth), 4 Visit & bill, The agents |
| `hero.py` | Original header illustration drawn in code (free to use). Put a licensed photo named `hero.jpg` next to `app.py` to show that instead |
| `docs/CareFlow_AI_Solution_Overview.md` (+ `.pdf`, `careflow_swimlane.png`) | Solution overview for BAs, POs and directors: tables, agents, flow, swim lane, results, savings estimate |
| `docs/CareFlow_AI_Handbook.pdf` | User handbook with screenshots: setup, each tab, 5-minute demo script, FAQ, glossary |
| `agents.py` | The six agents |
| `store.py` | Write-back to Delta: saves appointments, insurance checks, X12 files, work items, prior auths, claims and an `agent_actions` audit log, and reloads them when the app opens |
| `x12.py` | Batch 270 and 271 build/parse, AAA reason codes, 837P preview |
| `data.py` | Master data (payer roster and clinic registrations kept separate), visit notes, Delta loaders |
| `setup_master_data.py` | Databricks notebook: master tables, 20,000-visit batch, results and work-queue tables |
| `app.yaml`, `requirements.txt`, `.streamlit/config.toml` | Databricks App settings |
| `tests/` | 19 unit tests (agents, X12, write-back) |

## Run it on Databricks Free Edition

1. **Pull** the latest code into your workspace Git folder (branch `claude/lucid-babbage-tsl3eo`).
2. Open `visit_ready_agents/setup_master_data.py` as a notebook and **Run all**. It writes the master tables into `workspace.visit_ready` (`plans`, `members`, `patients`, `benefits`, `doctors`, `cpt_codes`, `icd10_codes`, `pa_documents`), runs the 20,000-visit batch and saves `eligibility_results` and `rcm_work_queue`, then creates the 7 app tables (`appointments`, `eligibility_checks`, `x12_files`, `work_queue_items`, `prior_auth_requests`, `claims`, `agent_actions`) and loads this week's appointments.
3. **Compute → Apps → your app → Deploy** from the `visit_ready_agents` folder. App resources: `sql-warehouse` (Can use) and, optionally, secret `ambient / anthropic_api_key` as `anthropic-key`.
4. Give the app's service principal read and write access (SELECT + MODIFY): paste its ID into the last notebook cell and run it.

Without the tables or the warehouse the app still runs on the built-in copy of the same data (the Overview tab says which).

## Demo script (5 minutes)

1. **Overview**: the header, the four counters and the 2-minute guide.
2. **2 · Check insurance**: press **Run tonight's insurance check**. One 270 file goes to each insurer; the counters show Covered, Rejected, Coverage ended, Not covered. The X12 files are under *Technical view*.
3. **3 · Fix problems**: *Agent can fix* lists typos found by comparing with the registration record (Priya Niar name, James Carter birth date, Kenji Sato member ID). **Approve fix** resends a real-time 270 and the patient turns verified. Elena Rossi is under *Check insurer portal*; Lena Fischer (coverage ended) under *Front desk to call*. Under *Prior authorization*, approve Daniel Okafor's knee MRI.
4. **4 · Visit & bill**: pick Maria Santos, press **Visit done**: M17.11 + I10, 99214 + 20610, patient pays $145. **Submit claim**. The MRI claim waits until its authorization is approved.
5. **1 · Book visit**: book with a typo in the last name and tick **Urgent**: the real-time check rejects it and it appears in Fix problems at once.

## Tests

```
cd visit_ready_agents && python -m unittest discover -s tests
```
