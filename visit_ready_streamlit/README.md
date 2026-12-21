# Visit Ready: Streamlit demo for Databricks

A Python version of the Visit Ready demo, for showing managers inside Databricks. The hackathon entry is the
browser version in `../visit_ready_web` (the Open Agentic Web Challenge requires agents that run in the browser);
this Streamlit app runs on a server, so it is for internal demos only.

Patients book with the clinic. Before each visit, three agents check the patient's plan with the health plan, start
prior authorizations in time and flag high costs, so the front desk only works the visits that need a person.

| File | What it is |
|---|---|
| `core.py` | Synthetic schedule, Maple Care Health Plan's published rules, the clearance rules (COV0-3, PA1-4, EST1) and the ROI model. Same numbers as the web demo. |
| `agents.py` | The three agents on the Claude API: clearance agent, prior auth agent, health plan agent. Patient names and visit ids are removed before anything reaches the health plan agent. |
| `app.py` | The Streamlit app: work queue (today to 2 weeks), prior authorizations, ask the agents, ROI, how it works. |
| `Visit_Ready_notebook.py` | A Databricks notebook (opens as a notebook in a Git folder): run everything cell by cell. |
| `tests/` | Unit tests for the rules, ROI and agent hand-offs (scripted model, no API calls). |

## Run the notebook

Open `Visit_Ready_notebook` in your Databricks Git folder (pull first) and run the cells in order. Cell 8 calls the
agents and reads the key from the secret scope `ambient`, key `anthropic_api_key`.

## Deploy the app

1. Compute → Apps → Create app → Create a custom app, named `visit-ready-streamlit`.
2. Add resource → Secret: scope `ambient`, key `anthropic_api_key`, permission Can read, resource key `anthropic-key`.
3. Deploy from this folder. Open the URL when it shows Running.

Without the secret the app still runs; only Ask the agents is off. The agents use `claude-opus-5-5` (set
`VISIT_READY_MODEL` in `app.yaml` to change it) with server-side refusal fallbacks on.

Nothing goes out of the clinic without a person: submitting a prior authorization or sending a cost estimate,
whether a button or an agent asked for it, waits for Confirm in the app.

## Test locally

```bash
python -m unittest discover -s tests
streamlit run app.py
```

All patients, plans, prices and rules are invented. Not medical or billing advice.
