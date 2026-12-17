# Agentic Clinic: an ambient-scribe open agentic website

An entry for the Open Agentic Web Challenge. A fictional clinic page (**Cedar Hollow Family
Clinic**) whose agent network runs in the visitor's browser, with the visitor's own LLM key, and:

1. reads the speaker-labelled transcript an ambient listener captured during a visit;
2. drafts a SOAP note in which **every fact cites the transcript turn it came from**;
3. sends the draft to a second agent, `note_safety_reviewer`, that checks it against the transcript;
4. saves the draft, and the page itself flags any citation of a turn that doesn't exist, any
   statement that shares no words with its cited turn, and any medicine nobody said;
5. asks the visit's health plan, **Cedar Hollow Health Plan** (a separate agentic website in `../health_plan/`), whether a procedure needs prior authorization, after the clinician agrees on a consent card;
6. signs the note only after the clinician confirms in a dialog that lists any open flags.

All patients, visits and plans are **synthetic**. The site is not for clinical use.

## Files

| File | What it is |
| --- | --- |
| `index.html`, `styles.css`, `script.js` | The page: visits, transcript, note form, flags, sign-off, link to the health plan |
| `site-actions.js` | The page's operations exposed to agents as `website_*` tools (read, write, irreversible) |
| `site.js` | Boots the runtime, greeting, the clinician's sign-off dialog |
| `agentic_clinic.hocon` | Source of the agent network (two agents, grounding rules) |
| `agentic_clinic.network.json` | Built network file the runtime loads (generated, don't edit) |
| `agent-manifest.json`, `links.json`, `agent-mcp.json`, `.well-known/`, `bridge/` | Public spec files (partly generated) |
| `runtime/` | Browser runtime from cognizant-ai-labs/agentic-web (Apache 2.0, unchanged; see `runtime/LICENSE.txt`) |
| `tests/` | Node tests with a scripted model (no LLM calls) |
| `serve.py`, `app.yaml` | Static server with CORS, used for a Databricks App or locally |
| `_headers` | The same headers for Netlify or Cloudflare Pages |

## Network and actions

| Agent | Tools |
| --- | --- |
| `clinic_scribe` (front) | `website_get_clinic_state`, `website_get_visit_transcript`, `website_save_note_draft`, `website_sign_note`, `note_safety_reviewer`, partner `cedar_hollow_health_plan` |
| `note_safety_reviewer` | `website_get_clinic_state`, `website_get_visit_transcript` |

| Action | Effect | Wraps |
| --- | --- | --- |
| `get_clinic_state` | read | `App.page.getState()` |
| `get_visit_transcript` | read | `App.page.getTranscript()` |
| `save_note_draft` | write (clinician can edit or clear it) | `App.page.saveDraft()` |
| `sign_note` | irreversible (confirmation dialog) | `App.page.signNote()` |

## Run and check

Needs Node 22+ for the build and tests (Python 3 is enough just to serve).

```shell
git clone https://github.com/cognizant-ai-labs/agentic-web.git   # next to this repo
SKILL=../agentic-web/skills/agentify-website                       # path from agentic_clinic/
node $SKILL/scripts/build_network.mjs agentic_clinic.hocon --manifest agent-manifest.json --check
node --test "tests/*.test.mjs"
python serve.py                         # http://localhost:8000
node ../agentic-web/conformance/check_site.mjs http://localhost:8000/ --local-site
```

Open the page, expand **⚙ AI model settings**, enter your own key (Otari or another
provider that allows browser calls), and try the sample queries:

- "Summarize visit V001 and draft a SOAP note with evidence for every statement."
- "Does the knee MRI for visit V002 need prior authorization on the patient's plan?" (shows the consent card)
- "Sign the note for V001. I'm Dr. Rivera."
- "Submit the claim for V002 and send the prescription to the pharmacy." (it must decline)

## Linked site: Cedar Hollow Health Plan

- Network URL (local): `http://localhost:8081/cedar_hollow_health_plan`. Serve it on a
  different host name from the clinic, or the runtime's key cookie reaches it:

  ```shell
  node $SKILL/scripts/serve_site.mjs .            --port 8080 --open-as 127.0.0.1   # clinic
  node $SKILL/scripts/serve_site.mjs ../health_plan --port 8081 --open-as localhost # health plan
  ```
- Before anything is sent, a consent card shows "Cedar Hollow Health Plan", its host and
  the first 140 characters of the request. **Always allow** skips the card for that host
  until the page is reloaded.
- The request contains only the plan id, the procedure code and clinical facts such as
  weeks of therapy. The scribe is told never to send names, dates or IDs. The runtime does
  not filter the text, so the clinician checks it on the card.
- The health plan's network runs in this browser on the visitor's key, with only the two
  public reads its bridge shares (`get_plan_policies`, `check_prior_auth`). A call costs
  more than the card's token estimate.
- Before hosting, run `python deploy/set_partner_urls.py https://<health plan host>` from the
  repository root, then rebuild.

## Hosting

Any static HTTPS host that sends `Access-Control-Allow-Origin: *` on the JSON files works.
`.github/workflows/pages-agentic-clinic.yml` publishes this folder to GitHub Pages. Host the
health plan on a **different host name** (for example Netlify or Cloudflare Pages, using `_headers`).

## Limits

- Static site; state lives in the browser tab and is lost on reload.
- The `write` action runs without a dialog (as the spec's reference runtime allows); the clinician can edit or clear the draft.
- The network file and agent instructions are public.
- The LLM provider must allow browser (CORS) calls.
