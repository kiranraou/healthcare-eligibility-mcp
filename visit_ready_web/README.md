# Visit Ready: agentic web edition (POC)

Two agentified websites that work together on the open agentic web, built for the
[Open Agentic Web Challenge](https://cognizant-agenticweb.devpost.com/).

| Site | Folder | What it does |
| --- | --- | --- |
| **Visit Ready Clinic** | `clinic/` | The hospital side. Its agent runs insurance clearance on tomorrow's appointments, explains which visits need a person and why, asks the health plan's agent about coverage, and sends a patient a cost estimate only after staff confirm. |
| **Maple Care Health Plan** | `health_plan/` | A demo payer. It publishes a public benefit API (`api/benefits.json`) and its own agent, which answers plan-level coverage, prior-authorization and cost questions. |

All patients, plans and prices are synthetic. No real PHI.

## The problem

When a patient calls to book, the hospital's scheduling team checks their insurance by phone or
payer portal: is coverage active, is the service covered, is prior authorization needed, what
will the patient pay. Misses turn into denied claims, cancelled visits and surprise bills.

## How it works

1. The patient books with the clinic. The clinic keeps the card details: plan, coverage dates,
   deductible owed, any authorization on file.
2. The clinic page reads Maple Care's public benefit API and applies rules:

   | Rule | Meaning | What a person does |
   | --- | --- | --- |
   | COV0 | Health plan API unreachable | Check by phone or portal |
   | COV1 | Plan not recognized | Ask for a current card |
   | COV2 | Coverage not active on the visit date | New insurance or self-pay |
   | COV3 | Service not covered | Discuss self-pay or an alternative |
   | COV4 | Prior auth required, none on file | Request it before the visit |
   | COV5 | Patient cost above the threshold | Send a cost estimate |

3. For a question the API doesn't answer, the clinic agent asks **Maple Care's own agent**
   (agent-to-agent, across sites). The visitor approves a consent card first. Only the plan id,
   procedure code and deductible go across, never patient details.
4. Staff see a short list (3 ready, 5 need a person in the demo data). Sending a cost estimate
   is irreversible, so the browser always asks first.

**Principle:** the LLM handles language, rules handle policy, people approve what matters.

## Agents

| Agent | Site | Tools |
| --- | --- | --- |
| `visit_ready_agent` (front) | Clinic | get_schedule, get_visit_check (read); update_clearance_settings, run_clearance (write); send_cost_estimate (irreversible, confirmed); the Maple Care partner network |
| `health_plan_agent` (front) | Health plan | get_plan_benefits, check_service (read, shared with every site through the action bridge) |

Each site's assistant runs in the browser. The visitor brings their own LLM key (default
router: Mozilla Otari, model `alibaba/qwen3.8-flash`) in the site's AI model settings. No key is
stored in this repo.

## Run it on your computer

Needs Python 3 (any OS). From this folder, in two terminals:

```
python serve.py 8081
python serve.py 8080
```

Open **http://127.0.0.1:8080/clinic/** (type `127.0.0.1`, not `localhost`: the two sites must be
on different addresses for the consent card to appear). Then:

1. **Run clearance** on the board. You should see 3 ready, 5 need a person.
2. Tick **Simulate health plan outage** and run again: every visit shows COV0.
3. In **Ask the clinic agent**, open the AI model settings and add your Otari key (set a spending
   limit), then try:
   - "Run clearance for tomorrow and tell me which visits need a person."
   - "Why does A-102 need a person?"
   - "Ask Maple Care whether a knee MRI on HMO Silver needs prior authorization." (approve the
     consent card)
   - "Send the cost estimate for A-107." (the confirmation dialog appears)
4. Delete the saved key in settings when you finish.

## Run it on Databricks Free Edition (no laptop server)

One Databricks App hosts both sites. `app.yaml` starts `serve.py`, which points the clinic's
agent at the health plan inside the same app.

1. **Workspace → your Git folder for this repo → branch menu → Pull** (or switch to the branch
   that has this folder).
2. **Compute → Apps → Create app → Create a custom app.** Name it `visit-ready`, then **Create**.
3. On the app page click **Deploy**, choose the folder
   `.../healthcare-eligibility-mcp/visit_ready_web`, and click **Deploy**.
4. When it shows **Running**, open the app URL and add `/clinic/` to it, e.g.
   `https://visit-ready-<workspace-id>.aws.databricksapps.com/clinic/`.

Databricks Apps open only for people signed in to your workspace, so use this for your own
testing and the manager demo. Judges need the public GitHub Pages link.

## Tests

```
cd health_plan && node --test "tests/*.test.mjs"   # 7 tests
cd ../clinic && node --test "tests/*.test.mjs"     # 8 tests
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
- Sending an estimate is simulated: nothing leaves the browser.
- A clearance check is not a payer decision.

## Licence

MIT (see `LICENSE`). `*/runtime/` is copied unchanged from
[cognizant-ai-labs/agentic-web](https://github.com/cognizant-ai-labs/agentic-web) under the Apache License 2.0.
