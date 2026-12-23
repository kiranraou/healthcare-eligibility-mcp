# CareFlow AI: solution overview

**Agentic AI for the clinic revenue cycle: from appointment to claim**

For BAs, product owners and directors. Proof of concept on Databricks Free Edition. All data is synthetic.

---

## 1. Summary

| | |
|---|---|
| **Problem** | Before a clinic is paid, staff book the visit, check insurance one patient at a time, chase rejections by phone and portal, catch prior authorizations, and code each visit by hand. It is slow, repetitive and error-prone, and errors turn into denied claims. |
| **Solution** | Six AI agents share the work. Each has one job and passes its result to the next. People approve every fix, authorization and claim. |
| **Where it runs** | Databricks: data in Unity Catalog Delta tables, a setup notebook, and a Streamlit app (Databricks Apps). |
| **Outputs** | A web app for staff, 17 Delta tables (master data, batch results, and app write-back with a full audit log), standard X12 files (270, 271, 837P), and a user handbook. |
| **Scale tested** | 20,000 visits checked in under a second in the notebook. |

---

## 2. Where everything lives

| Item | Location |
|---|---|
| Code (GitHub) | Repository `healthcare-eligibility-mcp`, branch `claude/lucid-babbage-tsl3eo`, folder `visit_ready_agents/` |
| Code (Databricks) | Workspace → your Git folder `healthcare-eligibility-mcp` → `visit_ready_agents/` |
| Setup notebook | `visit_ready_agents/setup_master_data.py` |
| Web app | Compute → Apps → `visit-ready-agents` |
| Data | Catalog → `workspace` → `visit_ready` |
| This document and diagram | `visit_ready_agents/docs/` |
| User handbook (PDF) | `visit_ready_agents/docs/CareFlow_AI_Handbook.pdf` |

---

## 3. Data: datasets and Unity Catalog tables

**Catalog:** `workspace` · **Schema:** `visit_ready` · **Format:** Delta · **Created by:** `setup_master_data.py`

The data is synthetic (made up in `data.py`): no real patients, members, insurers or doctors. In production these tables would be loaded from the practice management system, the EHR and the payer contracts.

### 3.1 Master tables (read by the agents)

| Table | Rows | What it holds | Columns |
|---|---|---|---|
| `plans` | 3 | One health plan per insurer: Cedar Health Plan (PPO), Maple Care (HMO), Birch Mutual (basic) | plan_id, payer, payer_id, plan_name, insurance_type, deductible, copay, coinsurance_pct, pa_turnaround_days |
| `members` | 50 | **The insurer's member list** (what the payer knows), with the plan-assigned PCP for HMO members | member_id, first_name, last_name, dob, plan_id, coverage_start, coverage_end, deductible_met, pcp_npi |
| `patients` | 51 | **The clinic's registrations** (what the clinic typed; may contain typos or an old PCP) | patient_id, first_name, last_name, dob, member_id, payer_id, phone, pcp_doctor_id |
| `benefits` | 18 | What each plan covers per service, and whether prior auth is needed | plan_id, cpt, covered, pa_required, allowed_amount, copay_applies |
| `doctors` | 5 | Doctors, NPI, specialty, working days, and the plan networks each belongs to (used only by the simulated insurer: the clinic learns network status from the 271) | doctor_id, name, specialty, npi, networks, days |
| `cpt_codes` | 6 | Services that can be booked and billed | cpt, description, service_type, specialty, bookable, keywords |
| `icd10_codes` | 7 | Diagnosis codes the coding agent may use | code, description, keywords, replaces |
| `pa_documents` | 3 | Documents each prior auth needs | cpt, document |

`members` and `patients` are kept separate on purpose. Real rejections come from the gap between what the clinic typed and what the insurer has on file. The same goes for the PCP: the clinic's record can still name an old PCP, while the HMO's 271 names the current one.

### 3.2 Result tables (written by the agents)

| Table | Rows | What it holds | Columns |
|---|---|---|---|
| `eligibility_results` | 20,000 | The insurer's answer for every visit in the 20,000-visit batch | visit_id, patient_id, payer_id, service_date, cpt, result, bucket, reject_code, deductible_remaining, copay |
| `rcm_work_queue` | 3,056 | Every problem visit, with the agent's finding and the route it chose | appt_id, patient, visit, reason, route, finding, action |

### 3.3 App tables: appointments and write-back (read and written by the app)

The app saves everything it does to these tables as it happens, and reads them back when anyone opens it. So work survives a page refresh, everyone sees the same queues, and every step is auditable.

| Table | Key | What it holds | Written when |
|---|---|---|---|
| `appointments` | appt_id | Every booked visit, with its current insurance status and the latest 271 answer | Notebook loads the demo week; app saves each booking, fix and cancellation |
| `eligibility_checks` | check_id | Every insurance answer received (batch or real-time): result, reject code, copay, deductible left, prior-auth flag | Each 271 |
| `x12_files` | file_ref | The actual 270 and 271 files exchanged with each insurer | Each batch or real-time check |
| `work_queue_items` | item_id | Problems routed by the Triage Agent, with status (Open / Closed) and outcome | Triage, staff fixes, calls, portal checks |
| `prior_auth_requests` | request_id | Prior authorizations queued by the Prior Auth Agent, with approval and auth number | Queued, approved or rejected |
| `claims` | claim_id | Claims built by the Coding & Billing Agent: ICD-10 and CPT codes, totals, coding source, status | Visit done, claim submitted |
| `agent_actions` | action_id | **Audit log**: who did what, when (agent or person), for which visit | Every action; never deleted |

"Start the demo again" in the app clears all of these except `agent_actions`.

**Check them in Databricks** (SQL editor or a notebook cell):

```sql
SHOW TABLES IN workspace.visit_ready;
SELECT bucket, COUNT(*) FROM workspace.visit_ready.eligibility_results GROUP BY bucket;
SELECT route, COUNT(*) FROM workspace.visit_ready.rcm_work_queue GROUP BY route;

-- What the app has done (audit log), newest first
SELECT action_at, actor, action, appt_id, detail FROM workspace.visit_ready.agent_actions ORDER BY action_at DESC;
-- Live work queue and claims
SELECT route, status, COUNT(*) FROM workspace.visit_ready.work_queue_items GROUP BY route, status;
SELECT claim_id, payer, icd10_codes, cpt_codes, total_charge, status FROM workspace.visit_ready.claims;
```

---

## 4. The agents

**Six agents.** Five follow fixed rules and the insurer's answer, so every decision can be explained and audited. One, the Coding & Billing Agent, uses Claude (an LLM) to read free-text doctor's notes.

| # | Agent | Step | Input | What it does | Output | AI? |
|---|---|---|---|---|---|---|
| 1 | **Scheduling Agent** | 1 · Book visit | Patient, service, preferred date, doctor asked for; `patients` (PCP on file), `doctors` | Books the doctor the patient asks for, else their **PCP on file** for primary care, else the first open slot in that specialty. It does **not** decide network status: the insurer answers that in the 271 | Appointment with the doctor's NPI | Rules |
| 2 | **Eligibility Agent** | 2 · Check insurance | Visits in the next 7 days | Builds **one X12 270 file per insurer** each night, with each booked doctor as the information receiver (`NM1*1P` + **NPI**), sends it, reads the 271 reply, labels every visit. Sends a single real-time 270 for urgent visits and fixes. | 270/271 files, `eligibility_results` | Rules |
| 3 | **Health Plan Agent** | 2 · Check insurance (insurer side) | 270 file; `members`, `benefits`, its network directory | Plays the insurer: returns coverage and costs, whether the doctor's NPI is **in network** (EB12), the plan's **PCP** for HMO members (loop 2120C, `NM1*P3`), or a rejection code (AAA 71 birth date, 72 member ID, 73 name, 75 not found, 62 date window) | 271 file | Simulated insurer |
| 4 | **Triage Agent** | 3 · Fix problems | Rejected, inactive, not-covered or out-of-network visits; `patients` | Compares the 271 with the registration record and routes it (an out-of-network doctor with a PCP in the 271 becomes "move the visit to the plan's PCP"): **agent fix** (RCM approves), **front desk calls patient**, or **RCM checks payer portal** | `rcm_work_queue` | Rules + fuzzy matching |
| 5 | **Prior Auth Agent** | 3 · Fix problems | Covered visits flagged "auth required" | Queues the authorization with the documents the plan needs, and warns if the decision may come after the visit | Prior-auth queue | Rules |
| 6 | **Coding & Billing Agent** | 4 · Visit & bill | Doctor's note or ambient-listening transcript; `cpt_codes`, `icd10_codes`, 271 benefits | Picks ICD-10 and CPT codes **only from the clinic's tables**, shows the sentence each came from, splits patient and insurer cost, and builds the claim | Claim + 837P file | **Claude** (keyword rules if no API key) |

**People in the loop:** the help desk books, RCM staff approve fixes and prior auths, the front desk calls patients, and billers review and submit claims.

---

## 5. Step-by-step flow

| Step | Who | What happens | Data used | Result |
|---|---|---|---|---|
| 1 | Patient → help desk → **Scheduling Agent** | Patient calls; the agent books the doctor they ask for, or their PCP on file for primary care | `patients`, `doctors`, `cpt_codes` | Appointment with doctor NPI |
| 2a | **Eligibility Agent** | Each night, collects visits in the next 7 days (insurers only answer inside that window), builds one 270 per insurer, grouped by doctor NPI | `patients`, appointments | 3 batch 270 files |
| 2b | **Health Plan Agent** | Checks each patient against its member list, benefits and network directory; returns network status (EB12) and the HMO PCP (2120C) | `members`, `benefits`, `plans`, `doctors.networks` | 3 batch 271 files |
| 2c | **Eligibility Agent** | Reads each 271: Covered / Rejected / Coverage ended / Service not covered / Doctor out of network | 271 files | `eligibility_results` |
| 3a | **Triage Agent** | For each problem, compares with the registration record and picks a route | `patients`, 271 reason codes | `rcm_work_queue` |
| 3b | **Prior Auth Agent** | Queues authorizations for covered services that need one | `benefits`, `pa_documents` | Prior-auth queue |
| 3c | RCM & front desk (people) | Approve agent fixes (a real-time 270 is resent), call patients, check the portal, approve prior auths | Work queue | Visits turn "verified" |
| 4a | Patient sees doctor | Doctor writes a note, or ambient listening produces a transcript | | Note / transcript |
| 4b | **Coding & Billing Agent** | Reads the note, picks codes, calculates costs from the 271, builds the claim. Holds the claim if its prior auth is not approved. | `cpt_codes`, `icd10_codes`, 271 | Claim + 837P |
| 4c | Biller (person) | Reviews and submits the claim | | Submitted claim |

---

## 6. Swim lane diagram

![CareFlow AI swim lane](careflow_swimlane.png)

The same flow as a Mermaid diagram (renders on GitHub):

```mermaid
sequenceDiagram
    autonumber
    participant P as Patient & help desk
    participant S as Scheduling Agent
    participant E as Eligibility Agent
    participant H as Health Plan Agent
    participant T as Triage Agent
    participant A as Prior Auth Agent
    participant R as RCM & front desk
    participant C as Coding & Billing Agent (Claude)
    participant B as Biller
    participant U as Unity Catalog
    P->>S: Book a visit
    U-->>S: patients (PCP on file), doctors
    S->>E: Appointment (checked when within 7 days)
    E->>H: Nightly X12 270, one file per insurer, doctor NPI per patient
    H-->>E: X12 271: covered / rejected (AAA) / in or out of network (EB12) / PCP (2120C)
    E->>U: eligibility_results
    E->>T: Rejected, inactive or out-of-network visits
    T->>U: rcm_work_queue
    T->>R: Agent fix / call patient / check portal
    E->>A: Covered but needs prior auth
    A->>R: Prior-auth request with documents
    R->>E: Fix approved: real-time 270
    R->>P: Insurance verified
    P->>C: Visit note or ambient transcript
    C->>B: Codes, costs, claim (837P)
    B->>B: Review and submit
```

### Data flow

```mermaid
flowchart LR
    subgraph UC["Unity Catalog · workspace.visit_ready"]
        M[(8 master tables)]
        R1[(eligibility_results)]
        R2[(rcm_work_queue)]
        W[(7 app tables:<br/>appointments, eligibility_checks,<br/>x12_files, work_queue_items,<br/>prior_auth_requests, claims,<br/>agent_actions)]
    end
    NB[setup_master_data notebook] -->|creates| M
    NB -->|20,000-visit batch| R1
    NB --> R2
    NB -->|creates, loads appointments| W
    M -->|SQL warehouse| APP[CareFlow AI app<br/>6 agents]
    APP <-->|reads on open, writes every action| W
    APP --> X[X12 270 / 271 / 837P files]
    APP --> Q[Work queues for staff]
    APP --> CL[Claims]
    CLAUDE[Claude API] <-->|reads doctor's notes| APP
```

---

## 7. Outputs: what people actually get

| Output | Type | Who uses it | What it gives them |
|---|---|---|---|
| **CareFlow AI web app** | Databricks App (Streamlit) | Help desk, RCM team, front desk, billers, managers | Six tabs: book visits, run the insurance check, work the problem queues, bill visits, see the agents |
| **Setup notebook** | Databricks notebook (can be scheduled as a nightly **Job**) | Data / ops team | Creates the tables and runs the nightly 20,000-visit insurance check |
| **Delta tables** | Unity Catalog | Analysts, managers, dashboards | Insurance results and work queue for reporting (denial reasons, workload by route, payer performance) |
| **Write-back and audit log** | 7 app tables in Unity Catalog | Managers, compliance, analysts | Every booking, insurance answer, fix, call, prior auth and claim saved as it happens, with who did it and when |
| **X12 files** | 270, 271, 837P (simplified 5010) | Clearinghouse (in production) | Industry-standard files, ready to swap the simulated insurer for a real connection |
| **User handbook** | PDF | Everyone | How to set up, use each tab, and demo it |

**For the customer (clinic):**
- fewer denied claims, because problems are fixed before the visit
- less manual insurance checking
- patients know their copay before they arrive
- prior auths are caught the night before, not at the front desk

---

## 8. Results from the 20,000-visit run

| Insurer | Visits sent | Covered | Rejected | Coverage ended | Not covered |
|---|---:|---:|---:|---:|---:|
| Cedar Health Plan | 9,880 | 8,638 | 598 | 644 | 0 |
| Birch Mutual | 5,127 | 4,562 | 291 | 274 | 0 |
| Maple Care | 4,993 | 3,744 | 293 | 241 | 715 |
| **Total** | **20,000** | **16,944 (85%)** | **1,182** | **1,159** | **715** |

| Work queue route | Visits | Share of problems |
|---|---:|---:|
| Agent fix, RCM approves (name, birth date or member ID typo) | 1,176 | 38% |
| Front desk calls patient (coverage ended, service not covered) | 1,874 | 61% |
| RCM checks payer portal (not found) | 6 | <1% |
| **Total** | **3,056** | |

Also, 2,887 covered visits need prior authorization; the Prior Auth Agent queues these the night before.

These numbers come from synthetic data, where the typo and coverage rates were set by us. Real rates must be measured in a pilot.

---

## 9. How much it could save (illustrative estimate)

The estimate below is **an illustration built on assumptions, not a measured result**. Change the minutes and the hourly cost to match the client, then confirm them in a pilot.

**Assumptions:** fully loaded staff cost **$25 per hour**; one batch = 20,000 visits (roughly one week for a large clinic group).

| Task | Volume | Manual minutes each | Minutes with agents | Hours saved | Cost saved |
|---|---:|---:|---:|---:|---:|
| Insurance check (every visit) | 20,000 | 4 | 0 | 1,333 | $33,333 |
| Typo rejections fixed by agent | 1,176 | 10 | 1 | 176 | $4,410 |
| Front-desk calls prepared by agent | 1,874 | 8 | 5 | 94 | $2,342 |
| Prior auths found the night before | 2,887 | 15 | 10 | 241 | $6,015 |
| Coding a visit from the note | 16,944 | 6 | 2 | 1,130 | $28,240 |
| **Total per 20,000 visits** | | | | **≈ 2,970 hours** | **≈ $74,000** |

That is about **74 staff-weeks of work per 20,000 visits** (at 40 hours a week).

**Not counted, but likely larger:**
- **Fewer denied claims:** a denial costs rework and delays cash.
- **Faster payment:** clean claims go out the same day.
- **Better patient experience:** cost is known up front, with fewer day-of surprises.

**Running cost to weigh against it:**
- Databricks compute (small for this workload)
- Claude API calls for notes (a few cents per visit, depending on note length and model)
- A clearinghouse connection in production

---

## 10. Guardrails

| Risk | How the POC handles it |
|---|---|
| AI invents a code | The Coding Agent may only choose codes from `cpt_codes` / `icd10_codes`. Anything else is dropped and shown as a warning. |
| Wrong automatic change | Agents propose; a person approves every fix, prior auth and claim. |
| Unexplainable decisions | Coverage, routing and claim holds follow rules and the insurer's reply; each code shows the sentence it came from. |
| Claim sent too early | A claim is held until its prior auth is approved. |
| Patient privacy | Synthetic data only. Production needs HIPAA controls, a BAA with each vendor, Unity Catalog access controls and audit logging. |
| AI unavailable | Without a Claude key, or if the API call fails, keyword rules read the notes so billing keeps working. The reason is shown on The agents tab. |
| No audit trail | Every agent and staff action is written to `agent_actions` with a timestamp, and is never deleted by the app. |

---

## 11. How to run it (Databricks Free Edition)

1. **Pull** the branch `claude/lucid-babbage-tsl3eo` in your workspace Git folder.
2. Open `visit_ready_agents/setup_master_data.py`, attach **Serverless**, and click **Run all**. This creates the 17 tables and loads this week's appointments.
3. **Compute → Apps → visit-ready-agents → Deploy**, choosing the `visit_ready_agents` folder.
4. Add the app resources:
   - `sql-warehouse` (required)
   - the secret `ambient / anthropic_api_key` as `anthropic-key` (optional; lets Claude read the notes)
5. Grant the app read and write access: put its service principal ID in `APP_SP` in the last notebook cell and run it (it grants SELECT and MODIFY on the schema).
6. Open the app. The Overview tab should say "Master data: Delta tables in workspace.visit_ready" and "Saving work to Delta: On".
7. Optional: **Workflows → Create job** on the notebook with a nightly schedule, so the batch runs every night.

---

## 12. Next steps

| Phase | What | Value |
|---|---|---|
| Done | Appointments table and write-back of every agent action and approval (7 app tables, audit log) | Audit trail, shared queues, reporting |
| Next | Dashboard on the result and app tables: denial reasons, workload by route, payer turnaround | Management view |
| Later | Connect a clearinghouse sandbox for real 270/271 and 837P | Real insurer answers |
| Later | Claude drafts front-desk call scripts and prior-auth letters | More staff time saved |
| Later | Feed the Ambient Listening transcript straight into step 4 | Note to claim with no typing |
| Hackathon | Publish the agents as an open agentic-web site (agent-network.json, public repo) | Meets the Open Agentic Web Challenge format |
