# Visit Ready: agentic web edition (POC)

One web app where a clinic's AI agents check insurance for the next two weeks of
appointments, manage prior authorizations, and work with a health plan's own agent on another
website. Built for the [Open Agentic Web Challenge](https://cognizant-agenticweb.devpost.com/).

**Open one page: `clinic/`.** The health plan site (`health_plan/`) is the partner the clinic's
agents call in the background; nobody needs to open it.

All patients, plans and prices are synthetic. No real PHI.

## The problem

When a patient books, the clinic must confirm their insurance before the visit: is coverage
active on the visit date, is the service covered, does it need prior authorization (PA), and what
will the patient pay. Staff do this by phone and payer portal. Misses become denied claims,
cancelled visits, late PAs and surprise bills.

## What the app does

| Section | What staff get |
| --- | --- |
| Work queue | Every appointment for today and the next 14 days, filtered by Today, Tomorrow, This week, Next week or all. Each visit is Ready, Waiting on the plan, or Needs a person, with the next step. |
| Prior authorizations | Each visit whose service needs PA: status, the send-by date (visit date minus the plan's decision time), the documents the plan requires, and buttons to draft, submit (simulated) and record the decision. |
| Cost estimates | Visits above the cost threshold get a Send estimate button (simulated, confirmed first). |
| ROI | Yearly staff hours and cost saved, denials avoided, rework saved, return on platform cost and payback. Every input is a parameter. |
| Ask the agents | Chat with the agents (bring your own LLM key). |

### Rules and next steps

| Code | Meaning | Next step |
| --- | --- | --- |
| COV0 | Health plan API unreachable | Check by phone or portal |
| COV1 | Plan not recognized | Ask for a current card |
| COV2 | Coverage ends before the visit | New insurance or self-pay |
| COV3 | Service not covered | Self-pay or an alternative |
| PA1 | PA needed, not sent | Send by the send-by date |
| PA2 | PA can't be decided before the visit | Ask the plan for an urgent review, or reschedule |
| PA3 | PA submitted | Wait; follow up if no decision by the expected date |
| PA4 | PA denied | Peer-to-peer review or appeal, or reschedule |
| EST1 | Patient cost above the threshold | Send a cost estimate |

### Agents (three, one page)

| Agent | Where it runs | What it does |
| --- | --- | --- |
| `visit_ready_agent` (front) | Clinic page | Runs clearance, explains flags, sends estimates (confirmed), works out ROI. Delegates PA work and asks the partner. |
| `prior_auth_agent` | Clinic page | Reads a visit's PA needs, drafts the packet, submits it (confirmed), records the plan's decision. |
| `health_plan_agent` | Maple Care's site, called across sites | Answers plan-level coverage, PA and cost questions. Receives only plan id, procedure code and deductible owed, never patient details. |

**Principle:** the LLM handles language, rules handle policy, people approve what matters.

## Run it on your computer

Needs Python 3 (any OS). From this folder, in two terminals:

```
python serve.py 8081
python serve.py 8080
```

Open **http://127.0.0.1:8080/** (it opens the clinic app) (type `127.0.0.1`, not `localhost`: the two sites must be
on different addresses for the consent card to appear). Then:

1. **Run clearance**. You should see 12 visits: 4 ready, 1 waiting on the plan, 7 need a person. Try the Today, Tomorrow, This week and Next week filters.
2. Tick **Simulate health plan outage** and run again: every visit shows COV0.
3. In **Ask the clinic agent**, open the AI model settings and add your Otari key (set a spending
   limit), then try:
   - "Run clearance and tell me which visits next week need a person."
   - "What does A-109 need before the surgery, and by when?"
   - "Draft and submit the prior authorization for A-109." (the confirmation dialog appears)
   - "What is the ROI for a clinic with 200 visits a day?"
   - "Ask Maple Care whether a knee MRI on HMO Silver needs prior authorization." (approve the
     consent card)
4. Delete the saved key in settings when you finish.

## Run it on Databricks Free Edition (no laptop server)

One Databricks App hosts both sites. `app.yaml` starts `serve.py`, which points the clinic's
agent at the health plan inside the same app.

1. **Workspace → your Git folder for this repo → branch menu → Pull** (or switch to the branch
   that has this folder).
2. **Compute → Apps → Create app → Create a custom app.** Name it `visit-ready`, then **Create**.
3. On the app page click **Deploy**, choose the folder
   `.../healthcare-eligibility-mcp/visit_ready_web`, and click **Deploy**.
4. When it shows **Running**, open the app URL. It opens the clinic app.

Databricks Apps open only for people signed in to your workspace, so use this for your own
testing and the manager demo. Judges need the public GitHub Pages link.

## Tests

```
cd health_plan && node --test "tests/*.test.mjs"   # 7 tests
cd ../clinic && node --test "tests/*.test.mjs"     # 11 tests
```

The tests use the real agent runtime with a scripted model: rule codes and costs per visit,
outage and threshold settings, the irreversible estimate being cancelled when the visitor
declines, stale-version refusals, and the network and manifest files.

## Publish

`.github/workflows/visit-ready-pages.yml` runs the tests, points the clinic at the published
health plan (`tools/set_partner_url.mjs`), and publishes this folder to GitHub Pages. One-time
setup: repo **Settings → Pages → Source: GitHub Actions**.

On GitHub Pages both sites share one origin, so the consent card doesn't appear there. To show
it publicly, host `health_plan/` on a second host (for example Netlify, using `_headers`) and run
`node tools/set_partner_url.mjs <its URL>/maple_care_health_plan --skill <agentify-website folder>`.

## Rebuild after editing a .hocon

```
node <agentic-web>/skills/agentify-website/scripts/build_network.mjs visit_ready_clinic.hocon --manifest agent-manifest.json
```

Never edit generated files (`*.network.json`, `agent-mcp.json`, `.well-known/`, `bridge/action-bridge.html`) or `runtime/` by hand.

## Limits (POC)

- Real member eligibility would go through a clearinghouse (X12 270/271); the demo plan answers
  plan-level questions only.
- PA submissions and estimates are simulated: nothing leaves the browser.
- Dates are relative to today, so the demo schedule never goes stale.
- A clearance check is not a payer decision.

## Licence

MIT (see `LICENSE`). `*/runtime/` is copied unchanged from
[cognizant-ai-labs/agentic-web](https://github.com/cognizant-ai-labs/agentic-web) under the Apache License 2.0.
