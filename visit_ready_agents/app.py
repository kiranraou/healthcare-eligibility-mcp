"""Visit Ready agents: a simple Streamlit demo for Databricks Apps.

Three agents (Front Desk, Health Plan, Prior Auth) clear booked visits from the master Delta tables.
Run locally with:  streamlit run app.py   (uses the built-in sample data)
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

import agents
import data

st.set_page_config(page_title="Visit Ready agents", page_icon="🩺", layout="wide")
st.markdown("""
<style>
.block-container {padding-top: 2rem; max-width: 1320px}
.vr-band {background: linear-gradient(120deg, #0B2545 0%, #13406E 100%); color: #fff; border-radius: 14px;
  padding: 24px 28px; margin-bottom: 16px}
.vr-band .eyebrow {font-size: .8rem; font-weight: 600; color: #9CC3EA; letter-spacing: .06em}
.vr-band h1 {color: #fff; font-size: 2rem; font-weight: 700; margin: 6px 0 8px; padding: 0}
.vr-band p {color: #D6E4F2; margin: 0; max-width: 64rem}
[data-testid="stMetric"] {background: #fff; border: 1px solid #DCE3EC; border-left: 4px solid #1F5C99;
  border-radius: 10px; padding: 12px 16px}
.st-key-metrics [data-testid="stColumn"]:nth-child(2) [data-testid="stMetric"] {border-left-color: #067647}
.st-key-metrics [data-testid="stColumn"]:nth-child(3) [data-testid="stMetric"] {border-left-color: #1F5C99}
.st-key-metrics [data-testid="stColumn"]:nth-child(4) [data-testid="stMetric"] {border-left-color: #6941C6}
.st-key-metrics [data-testid="stColumn"]:nth-child(5) [data-testid="stMetric"] {border-left-color: #B42318}
</style>
""", unsafe_allow_html=True)


@st.cache_data(ttl=300, show_spinner="Loading master data...")
def get_master():
    return data.load()


master, source = get_master()
ss = st.session_state
ss.setdefault("approved", set())
ss.setdefault("history", [])

# ---------------------------------------------------------------- sidebar
today = date.today()
WINDOWS = {"Today": (0, 0), "Tomorrow": (1, 1), "Next 7 days": (0, 6), "Next 14 days": (0, 13)}
with st.sidebar:
    st.header("Settings")
    window = st.radio("Which visits", list(WINDOWS), index=3)
    threshold = st.number_input("Ask before sending an estimate over ($)", 0, 5000, 300, 50)
    st.divider()
    st.caption(f"Data: {source}")
    if st.button("Reload master data", width="stretch"):
        get_master.clear()
        st.rerun()
    if st.button("Reset approvals", width="stretch"):
        ss.approved, ss.history = set(), []
        st.rerun()
    st.caption("Synthetic data only. Not medical or billing advice.")

lo, hi = WINDOWS[window]
start, end = (today + timedelta(days=lo)).isoformat(), (today + timedelta(days=hi)).isoformat()
results = agents.clear_all(master, start, end, threshold, ss.approved, today)
counts = {k: sum(r["route"] == k for r in results) for k in agents.ROUTES}

# ---------------------------------------------------------------- header
st.markdown("""
<div class="vr-band">
  <div class="eyebrow">VISIT READY · THREE-AGENT DEMO</div>
  <h1>Booked visits, cleared before the patient arrives</h1>
  <p>The Front Desk Agent checks every booked visit with the Health Plan Agent, hands prior authorizations
  to the Prior Auth Agent, and gives staff a short list: what is ready, what needs their approval, and what
  needs a person.</p>
</div>
""", unsafe_allow_html=True)

cols = st.container(key="metrics").columns(5)
cols[0].metric(f"Visits · {window.lower()}", len(results))
cols[1].metric("Ready", counts["ready"])
cols[2].metric("Needs approval", counts["approval"])
cols[3].metric("Waiting on plan", counts["waiting"])
cols[4].metric("Needs a person", counts["person"])

tab_queue, tab_approve, tab_talk, tab_agents, tab_data, tab_roi = st.tabs(
    ["Work queue", f"Approvals ({sum(len(r['actions']) for r in results)})", "Agent conversation",
     "The agents", "Master data", "ROI"])

# ---------------------------------------------------------------- work queue
with tab_queue:
    if not results:
        st.info("No booked visits in this window.")
    else:
        def next_step(r):
            if r["reasons"]:
                return r["reasons"][0]
            if r["actions"]:
                return " · ".join(a["label"] for a in r["actions"])
            return "Prior authorization submitted; waiting for the plan." if r["route"] == "waiting" else "Nothing to do."

        df = pd.DataFrame([{
            "Date": r["appt"]["visit_date"], "Time": r["appt"]["visit_time"], "Visit": r["appt"]["appt_id"],
            "Patient": r["appt"]["patient_label"], "Service": f"{r['appt']['service_name']} · {r['appt']['cpt']}",
            "Plan": r["plan"], "Patient pays": r["patient_cost"], "Status": agents.ROUTES[r["route"]],
            "Next step": next_step(r)} for r in results])
        colour = {"Ready": "color:#067647;background-color:#ECFDF3", "Needs approval": "color:#1F5C99;background-color:#EFF6FF",
                  "Waiting on plan": "color:#6941C6;background-color:#F4F3FF", "Needs a person": "color:#B42318;background-color:#FEF3F2"}
        st.dataframe(df.style.map(lambda v: colour.get(v, "") + ";font-weight:600" if v in colour else "", subset=["Status"]),
                     hide_index=True, width="stretch",
                     column_config={"Patient pays": st.column_config.NumberColumn(format="$%.2f"),
                                    "Next step": st.column_config.TextColumn(width="large")})

# ---------------------------------------------------------------- approvals
with tab_approve:
    st.caption("The agents only propose these. Nothing is sent until a person approves it.")
    pending = [(r, a) for r in results for a in r["actions"]]
    if not pending:
        st.success("Nothing waiting for approval.")
    for r, a in pending:
        with st.container(border=True):
            c1, c2 = st.columns([5, 1])
            c1.markdown(f"**{r['appt']['appt_id']} · {r['appt']['patient_label']} · {r['appt']['service_name']}** "
                        f"on {r['appt']['visit_date']}  \n{a['label']}")
            if c2.button("Approve", key=f"ok-{a['id']}", type="primary", width="stretch"):
                ss.approved.add(a["id"])
                ss.history.append(f"{a['id']} approved: {a['label']}")
                st.rerun()
    if ss.history:
        st.markdown("**Approved this session**")
        for h in ss.history:
            st.write("• " + h)

# ---------------------------------------------------------------- agent conversation
with tab_talk:
    if results:
        pick = st.selectbox("Visit", [r["appt"]["appt_id"] for r in results],
                            format_func=lambda i: next(f"{i} · {r['appt']['patient_label']} · {r['appt']['service_name']} · "
                                                       f"{agents.ROUTES[r['route']]}" for r in results if r["appt"]["appt_id"] == i))
        r = next(x for x in results if x["appt"]["appt_id"] == pick)
        st.markdown(f"**Outcome: {agents.ROUTES[r['route']]}**")
        for line in r["reasons"] + [a["label"] + " (waiting for approval)" for a in r["actions"]]:
            st.write("• " + line)
        for i, m in enumerate(r["messages"], 1):
            with st.container(border=True):
                st.markdown(f"**{i}. {agents.AGENT_CARDS[m['from']]['name']} → {agents.AGENT_CARDS[m['to']]['name']}** · `{m['skill']}`")
                c1, c2 = st.columns(2)
                c1.caption("Request")
                c1.json(m["request"])
                c2.caption("Response")
                c2.json(m["response"])
        if agents.has_key():
            if st.button("Write a staff note with Claude"):
                with st.spinner("Claude is writing..."):
                    try:
                        st.info(agents.staff_note(r))
                    except Exception as err:  # noqa: BLE001
                        st.error(f"Claude call failed: {type(err).__name__}")
        else:
            st.caption("Add the Anthropic key as an app resource to let Claude write staff notes.")

# ---------------------------------------------------------------- agents
with tab_agents:
    st.markdown("Each agent has a card that says what it does, like a published API. "
                "**Rules decide; the language model only writes notes; people approve what goes out.**")
    for col, (key, card) in zip(st.columns(3), agents.AGENT_CARDS.items()):
        with col.container(border=True):
            st.markdown(f"**{card['name']}**  \n{card['side']} side")
            for s in card["skills"]:
                st.markdown(f"Skill `{s['id']}`  \nIn: {s['input']}  \nOut: {s['output']}")
            st.caption(card["privacy"])
    st.markdown("""
**How a visit is cleared**
1. Front Desk asks Health Plan: is this member covered for this service on this date, and is prior authorization needed?
2. If prior authorization is needed, Front Desk asks Prior Auth: is one on file, are the documents complete, what is the send-by date?
3. Front Desk works out what the patient will pay and decides: **Ready**, **Needs approval** (submit a prior authorization, send an estimate), **Waiting on plan**, or **Needs a person** (with the reason).
""")

# ---------------------------------------------------------------- master data
with tab_data:
    st.caption(f"Source: {source}")
    table = st.selectbox("Table", data.TABLES)
    st.dataframe(pd.DataFrame(master[table]), hide_index=True, width="stretch")

# ---------------------------------------------------------------- ROI
with tab_roi:
    st.caption("Illustrative. Replace with the client's figures.")
    c1, c2 = st.columns(2)
    visits = c1.number_input("Visits per day", 0, 100000, 200, 10)
    minutes = c1.number_input("Staff minutes saved per visit", 0.0, 60.0, 5.0, 0.5)
    rate = c2.number_input("Staff cost per hour ($)", 0, 500, 30, 1)
    days = c2.number_input("Working days per year", 0, 366, 250, 5)
    cost = c2.number_input("Platform cost per year ($)", 0, 10_000_000, 40000, 1000)
    hours = visits * minutes / 60 * days
    saved = hours * rate
    m1, m2, m3 = st.columns(3)
    m1.metric("Staff hours saved a year", f"{hours:,.0f}")
    m2.metric("Staff cost saved a year", f"${saved:,.0f}")
    m3.metric("Return on platform cost", f"{saved / cost:.1f}x" if cost else "–")
