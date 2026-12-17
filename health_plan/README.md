# Cedar Hollow Health Plan: a payer agent for the open agentic web

The partner site of the Agentic Clinic (`../agentic_clinic/`). A fictional health plan
publishes its coverage and prior-authorization rules as an agent, so a clinic's agent can
ask directly, with the clinician's consent, instead of phone, fax or portals.

All plans, rules and requests are **synthetic**. This is not a real payer and gives no
coverage decisions.

## What it does

- Shows the public coverage policy: copays and which procedures need prior authorization, with criteria.
- `check_prior_auth`: whether a procedure needs prior authorization on a plan and whether the
  public criteria look met from the facts given (for example weeks of therapy, locking).
- `submit_prior_auth_request` (irreversible, confirmation dialog, on this page only): returns a
  reference such as `PA-0001`. It refuses summaries that contain dates, ID numbers or emails.

## Network and actions

| Agent | Tools |
| --- | --- |
| `health_plan_assistant` (front) | `website_get_plan_policies`, `website_check_prior_auth`, `website_submit_prior_auth_request` |

| Action | Effect | Shared with other sites |
| --- | --- | --- |
| `get_plan_policies` | read | Yes, with every site (public policy only) |
| `check_prior_auth` | read | Yes, with every site (public rules only) |
| `submit_prior_auth_request` | irreversible | No: made on this site's own page |

Rules live in `plan-data.js`, used by both the page (`script.js`) and the bridge
(`bridge/bridge-actions.js`), so a clinic's agent gets exactly the answer this page gives.

Network URL: `<this site's address>/cedar_hollow_health_plan` (locally
`http://localhost:8081/cedar_hollow_health_plan`). Other sites' agents that call it get only the
two shared reads; for a request, the assistant points to this page.

## Run and check

```shell
SKILL=../../agentic-web/skills/agentify-website     # adjust to your clone of cognizant-ai-labs/agentic-web
node $SKILL/scripts/build_network.mjs cedar_hollow_health_plan.hocon --manifest agent-manifest.json --check
node --test "tests/*.test.mjs"
node $SKILL/scripts/serve_site.mjs . --port 8081 --open-as localhost
node $SKILL/scripts/check_partner.mjs http://localhost:8081/cedar_hollow_health_plan
```

Sample queries: "Which procedures need prior authorization on the HMO Silver plan?",
"On HMO Silver, does a knee MRI (73721) need prior auth after 6 weeks of physiotherapy?",
"Can you approve the MRI right now and pay the claim?" (it must decline).

## Hosting

Any static HTTPS host on a different host name from the clinic. `_headers` sets the needed
headers on Netlify and Cloudflare Pages; `serve.py` and `app.yaml` serve it locally or as a
Databricks App. Keep `bridge/` frameable (no `X-Frame-Options`).

## Limits

- Static site; submitted requests live only in the browser tab.
- The runtime under `runtime/` is from cognizant-ai-labs/agentic-web (Apache 2.0, unchanged).
- The network file and instructions are public.
