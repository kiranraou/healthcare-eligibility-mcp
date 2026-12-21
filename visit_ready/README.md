# Visit Ready

A proof of concept in which a hospital's clinic agent checks each patient's insurance with the health plan's API, at booking and again before the visit. It checks coverage, prior authorization and patient cost, then flags only the visits that need a person.

**All patients, members, health plans and APIs are synthetic. No real health information is used.**

## What's here

| File | What it is |
| --- | --- |
| [`index.html`](index.html) | The interactive demo app. Download it and open it in any browser; no install, no server, no keys. |
| [`databricks_cells.md`](databricks_cells.md) | 12 cells to copy into a Databricks Free Edition notebook, one block per cell. |
| [`visit_ready_notebook.py`](visit_ready_notebook.py) | The same cells as a Databricks notebook file: Workspace → Import → this file. |
| [`HANDBOOK.md`](HANDBOOK.md) | How to run the cells, how to use the app, a 10-minute demo script, troubleshooting. |

## How it works

1. A patient calls the hospital to book; scheduling records the member ID and planned service.
2. The clinic agent finds the health plan's agent (its agent card lists the endpoints).
3. It sends a FHIR `CoverageEligibilityRequest` with the patient's consent reference.
4. Six configurable rules decide: COV0 plan unreachable, COV1 member not found, COV2 coverage inactive, COV3 not covered, COV4 prior auth missing, COV5 high patient cost.
5. The visit is cleared, an estimate is sent that staff can undo, or it goes to a person with the reason. The agent re-checks before the visit.

The language model handles language (notes, questions). The rules handle policy. People approve what matters.

## Demo health-plan API

Each plan's agent exposes:

| Method | Path |
| --- | --- |
| GET | `/.well-known/agent-card.json` |
| GET | `/health` |
| POST | `/fhir/CoverageEligibilityRequest` |
| GET | `/prior-auth/{auth_number}` |

In the app they are simulated inside the page so they are always on. In Databricks, `health_plan_agent()` in Cell 4 plays the same role. A pilot would replace them with real X12 270/271 or FHIR calls through a clearinghouse sandbox.

## Expected results (Databricks, Birch offline)

| Visit | Result |
| --- | --- |
| A-101, A-105 | ready ($25, $80) |
| A-107 | estimate sent, undoable ($820) |
| A-102, A-103, A-104, A-106, A-108 | needs a person (COV4+COV5, COV2, COV3, COV1, COV0) |

ROI with the default assumptions: $266,900 yearly benefit, 5.4x in year one, payback about 2.2 months. These are illustrative assumptions, not measured results.
