# Visit Ready: agent network proof of concept

A browser-only demo of five agents running a clinic front office, organised like an open agentic website:

| Part the hackathon asks for | File |
|---|---|
| Agent network `.json` describing the agents and their capabilities | `agent-network.json` |
| Runtime that runs the agent network in the browser | `runtime.js` |
| Interface for people to use the agents | `index.html` |
| LLM settings | "Language model settings" on the page (Claude through claude.ai here; bring-your-own key in the hackathon build) |
| Callable by other sites | Health Plan Agent answers `postMessage({type:"x12-270", body})` with `{type:"x12-271", body}` |

Flow: Eligibility Agent sends an X12 270 to the Health Plan Agent and reads the 271, Scheduling Agent books an in-network doctor, Prior Auth Agent queues what needs authorization, Coding & Billing Agent turns the visit note into a claim (837P preview). Staff approve every authorization and claim; a claim is held until its authorization is approved.

Synthetic data only. Simplified X12 5010. This POC is modeled on the open agentic web specification; the hackathon entry will use the specification's exact file format and runtime.

Demo script: run "Knee MRI" → see 270/271 → booked after the 5-day prior-auth window → AQ-001 queued → code the note → claim on hold → approve the authorization → submit the claim.
