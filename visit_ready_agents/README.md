# Visit Ready agents (simple three-agent demo)

A front desk gets a short list of the next 14 days of booked visits: what is ready, what needs a staff
approval, and what needs a person. Three agents do the checking. All data is synthetic.

| Agent | Side | Job |
| --- | --- | --- |
| Front Desk Agent | Clinic | Clears each visit: asks the other two agents, works out what the patient pays, decides the outcome |
| Health Plan Agent | Payer | Answers coverage, benefits and prior-auth requirements from a member ID only |
| Prior Auth Agent | Clinic | Checks for an authorization on file, missing documents and the send-by date |

Rules decide; people approve anything that leaves the clinic (submitting a prior authorization, sending
a cost estimate). Claude is optional and only writes staff notes.

## Files

| File | What it is |
| --- | --- |
| `data.py` | The master data: 6 tables, and loaders for Delta (notebook or SQL warehouse) with a built-in fallback |
| `agents.py` | The three agents, their agent cards and the message log |
| `app.py` | The Streamlit app |
| `setup_master_data.py` | Databricks notebook: creates the Delta tables in `workspace.visit_ready` and runs the agents |
| `app.yaml`, `requirements.txt` | Databricks App settings |
| `tests/test_agents.py` | Unit tests (`python -m unittest discover -s tests`) |

## Run it on Databricks Free Edition

1. **Pull the code.** In your Git folder `healthcare-eligibility-mcp`, pull branch `claude/lucid-babbage-tsl3eo`.
2. **Create the master data.** Open `visit_ready_agents/setup_master_data` and run the first four cells.
   You should see 6 tables written and the summary: 4 Ready, 3 Needs approval, 5 Needs a person.
3. **Create the app.** Compute → Apps → Create app, name `visit-ready-agents`. On the Configure step add two resources:
   - **SQL warehouse**: your Serverless Starter Warehouse, permission *Can use*, resource key `sql-warehouse`
   - **Secret**: scope `ambient`, key `anthropic_api_key`, permission *Can read*, resource key `anthropic-key`
4. **Deploy** from the folder `.../healthcare-eligibility-mcp/visit_ready_agents`.
5. **Give the app read access.** Copy the app's service principal ID from the app page, paste it into the last
   cell of the notebook (`APP_SP = "..."`) and run it. Then click **Reload master data** in the app's sidebar.
   The sidebar should say `Data: Delta tables in workspace.visit_ready`.

Until step 5 is done the app runs on its built-in copy of the same data, so it always opens.

## Path to the hackathon

The agents already exchange JSON messages through named skills and publish agent cards. To enter the
Open Agentic Web Challenge, the same three agents move to a public web page with the visitor's own model
key, and the Health Plan Agent becomes a separate site that the clinic calls.
