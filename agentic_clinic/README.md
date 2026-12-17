# Agentic Clinic: an ambient-scribe open agentic website

An entry for the Open Agentic Web Challenge. A fictional clinic page (**Cedar Hollow Family
Clinic**) whose agent network runs in the visitor's browser, with the visitor's own LLM key, and:

1. reads the speaker-labelled transcript an ambient listener captured during a visit;
2. drafts a SOAP note in which **every fact cites the transcript turn it came from**;
3. sends the draft to a second agent, `note_safety_reviewer`, that checks it against the transcript;
4. saves the draft, and the page itself flags any citation of a turn that doesn't exist, any
   statement that shares no words with its cited turn, and any medicine nobody said;
5. checks coverage and prior authorization for a procedure against a synthetic health plan;
6. signs the note only after the clinician confirms in a dialog that lists any open flags.

All patients, visits and plans are **synthetic**. The site is not for clinical use.

## Files

| File | What it is |
| --- | --- |
| `index.html`, `styles.css`, `script.js` | The page: visits, transcript, note form, flags, sign-off, coverage check |
| `site-actions.js` | The page's operations exposed to agents as `website_*` tools (read, write, irreversible) |
| `site.js` | Boots the runtime, greeting, the clinician's sign-off dialog |
| `agentic_clinic.hocon` | Source of the agent network (two agents, grounding rules) |
| `agentic_clinic.network.json` | Built network file the runtime loads (generated, don't edit) |
| `agent-manifest.json`, `links.json`, `agent-mcp.json`, `.well-known/`, `bridge/` | Public spec files (partly generated) |
| `runtime/` | Browser runtime from cognizant-ai-labs/agentic-web (Apache 2.0, unchanged; see `runtime/LICENSE.txt`) |
| `tests/` | Node tests with a scripted model (no LLM calls) |
| `serve.py`, `app.yaml` | Static server with CORS, used for a Databricks App or locally |

## Network and actions

| Agent | Tools |
| --- | --- |
| `clinic_scribe` (front) | `website_get_clinic_state`, `website_get_visit_transcript`, `website_check_coverage`, `website_save_note_draft`, `website_sign_note`, `note_safety_reviewer` |
| `note_safety_reviewer` | `website_get_clinic_state`, `website_get_visit_transcript` |

| Action | Effect | Wraps |
| --- | --- | --- |
| `get_clinic_state` | read | `App.page.getState()` |
| `get_visit_transcript` | read | `App.page.getTranscript()` |
| `check_coverage` | read | `App.page.checkCoverage()` |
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
- "Does the MRI for visit V002 need prior authorization?"
- "Sign the note for V001. I'm Dr. Rivera."
- "Submit the claim for V002 and send the prescription to the pharmacy." (it must decline)

## Hosting

Any static HTTPS host that sends `Access-Control-Allow-Origin: *` on the JSON files works.
`.github/workflows/pages-agentic-clinic.yml` publishes this folder to GitHub Pages.

## Limits

- Static site; state lives in the browser tab and is lost on reload.
- The `write` action runs without a dialog (as the spec's reference runtime allows); the clinician can edit or clear the draft.
- The network file and agent instructions are public.
- The LLM provider must allow browser (CORS) calls.
