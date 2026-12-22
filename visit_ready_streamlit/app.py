"""Visit Ready: a Streamlit demo for Databricks Apps.

Patients book with the clinic. Before each visit, three agents check the patient's plan with the health plan,
start prior authorizations in time and flag high costs, so the front desk only works the visits that need a person.
All data is synthetic.
"""

from __future__ import annotations

import pandas as pd
import streamlit as st

import agents
import core

st.set_page_config(page_title="Visit Ready", page_icon="🩺", layout="wide")

st.markdown("""
<style>
h1, h2, h3 {letter-spacing: -0.015em; color: #10233F}
.block-container {padding-top: 2.2rem; max-width: 1320px}
.vr-band {background: linear-gradient(120deg, #0B2545 0%, #13406E 100%); color: #FFFFFF; border-radius: 14px;
  padding: 26px 30px 24px; margin-bottom: 18px}
.vr-band .vr-eyebrow {font-size: 0.8rem; font-weight: 600; color: #9CC3EA; letter-spacing: 0.06em}
.vr-band h1 {color: #FFFFFF; font-size: 2.1rem; font-weight: 700; margin: 6px 0 8px; padding: 0; line-height: 1.15}
.vr-band p {color: #D6E4F2; font-size: 1.02rem; margin: 0; max-width: 64rem}
.vr-band .vr-tag {display: inline-block; margin-top: 14px; padding: 3px 10px; border-radius: 999px;
  background: rgba(255,255,255,0.12); color: #E6EFF8; font-size: 0.8rem}
[data-testid="stMetric"] {background: #FFFFFF; border: 1px solid #DCE3EC; border-left: 4px solid #1F5C99;
  border-radius: 10px; padding: 14px 18px}
[data-testid="stMetricValue"] {font-size: 2.3rem; font-weight: 700; color: #10233F}
[data-testid="stMetricLabel"] p {font-size: 0.9rem; color: #52637A}
.st-key-metrics [data-testid="stColumn"]:nth-child(2) [data-testid="stMetric"] {border-left-color: #067647}
.st-key-metrics [data-testid="stColumn"]:nth-child(3) [data-testid="stMetric"] {border-left-color: #B54708}
.st-key-metrics [data-testid="stColumn"]:nth-child(4) [data-testid="stMetric"] {border-left-color: #B42318}
.stTabs [data-baseweb="tab"] {font-weight: 600}
</style>
""", unsafe_allow_html=True)

# ---- Session state ----
ss = st.session_state
if "state" not in ss:
    ss.state = core.fresh()
    ss.pending = []          # actions waiting for a person to confirm
    ss.log = []              # what the agents did
    ss.chat = []             # (role, text) shown in the chat
    ss.history = []          # the clearance agent's API conversation
    ss.roi = core.default_roi()
    ss.flash = None
S = ss.state


def money(n) -> str:
    return "—" if n is None else f"${n:,.2f}".replace(".00", "")


def queue(kind: str, visit_id: str, by: str = "Staff", approved: bool | None = None) -> None:
    if not any(p["kind"] == kind and p["visitId"] == visit_id for p in ss.pending):
        ss.pending.append({"kind": kind, "visitId": visit_id, "by": by, "approved": approved})


def describe(p: dict) -> str:
    c = S["checks"][p["visitId"]]
    if p["kind"] == "send_estimate":
        return f"Send {c['patient']} a cost estimate of {money(c['patientCost'])} for the {c['service']} on {core.fmt(c['date'])}. ({c['basis']})"
    if p["kind"] == "submit_pa":
        return f"Submit the prior authorization for {c['patient']}'s {c['service']} ({p['visitId']}) to {core.PAYER}. It can't be recalled."
    return f"Record that {core.PAYER} {'approved' if p['approved'] else 'denied'} the prior authorization for {p['visitId']}."


def apply(p: dict) -> str:
    if p["kind"] == "send_estimate":
        core.send_estimate(S, p["visitId"])
        return f"Estimate sent for {p['visitId']}."
    if p["kind"] == "submit_pa":
        core.submit_prior_auth(S, p["visitId"])
        return f"Prior authorization for {p['visitId']} submitted to {core.PAYER}."
    core.record_decision(S, p["visitId"], bool(p["approved"]))
    return f"Decision recorded for {p['visitId']}."


# ---- Sidebar: settings ----
with st.sidebar:
    st.header("Settings")
    window = st.radio("Which visits", list(core.WINDOWS), index=4, format_func=lambda w: core.WINDOWS[w],
                      key="window")
    threshold = st.number_input("Send an estimate when the patient pays over ($)", min_value=0, step=25,
                                value=int(S["settings"]["highCostThreshold"]))
    outage = st.toggle("Health plan API down", value=S["settings"]["simulateOutage"])
    if threshold != S["settings"]["highCostThreshold"] or outage != S["settings"]["simulateOutage"]:
        S["settings"].update(highCostThreshold=threshold, simulateOutage=outage)
        core.run_clearance(S)
    if st.button("Run clearance again", width="stretch"):
        core.run_clearance(S)
        ss.flash = "Clearance run again."
    if st.button("Reset demo", width="stretch"):
        for k in ("state", "pending", "log", "chat", "history", "flash"):
            ss.pop(k, None)
        st.rerun()
    st.divider()
    st.caption(f"Agents: {'on' if agents.has_key() else 'off (no API key)'} · model {agents.MODEL}")
    st.caption("Synthetic patients, plans and prices. Not medical or billing advice.")

# ---- Header ----
st.markdown("""
<div class="vr-band">
  <div class="vr-eyebrow">VISIT READY CLINIC · PRE-VISIT CLEARANCE</div>
  <h1>Every booked visit, cleared before the patient arrives</h1>
  <p>Patients book with the clinic. Before each visit, three agents check the patient's plan with the health plan,
  start prior authorizations in time and flag high costs, so the front desk only works the visits that need a person.</p>
  <span class="vr-tag">Demo · synthetic patients and plans</span>
</div>
""", unsafe_allow_html=True)

s = core.summary(S, window)
cols = st.container(key="metrics").columns(4)
cols[0].metric(f"Visits · {s['window'].lower()}", s["visits"])
cols[1].metric("Ready", s["ready"])
cols[2].metric("Waiting on the plan", s["waiting"])
cols[3].metric("Need a person", s["needsPerson"])

# ---- Confirmations (from buttons or agents) ----
if ss.flash:
    st.success(ss.flash)
    ss.flash = None
for i, p in enumerate(list(ss.pending)):
    with st.container(border=True):
        st.markdown(f"**Waiting for your confirmation** · asked by {p['by']}")
        st.write(describe(p))
        a, b, _ = st.columns([1, 1, 6])
        if a.button("Confirm", key=f"yes-{i}-{p['kind']}-{p['visitId']}", type="primary"):
            try:
                ss.flash = apply(p)
                ss.log.append(("Staff", f"confirmed: {ss.flash}"))
            except ValueError as err:
                ss.flash = str(err)
            ss.pending.remove(p)
            st.rerun()
        if b.button("Cancel", key=f"no-{i}-{p['kind']}-{p['visitId']}"):
            ss.pending.remove(p)
            ss.log.append(("Staff", f"cancelled {p['kind'].replace('_', ' ')} for {p['visitId']}"))
            st.rerun()

tab_queue, tab_pa, tab_agents, tab_roi, tab_how = st.tabs(
    ["Work queue", "Prior authorizations", "Ask the agents", "ROI", "How it works"])

# ---- Work queue ----
with tab_queue:
    rows = core.visits(S, window)
    st.subheader(f"{core.WINDOWS[window]}: {len(rows)} visits")
    if not rows:
        st.info("No visits booked in this window.")
    else:
        df = pd.DataFrame([{
            "When": f"{core.fmt(c['date'])} {c['time']}",
            "Patient": f"{c['patient']} ({c['visitId']})",
            "Service": f"{c['service']} · {c['cpt']}",
            "Plan": core.PLANS.get(c["planId"], {}).get("name", c["planId"]),
            "Status": core.STATUS_LABEL[c["status"]],
            "Next step": "\n".join([f"{x['code']}: {x['nextStep']}" for x in c["codes"]] + c["notes"]) or "Nothing to do.",
            "Patient pays": money(c["patientCost"]),
        } for c in rows])

        def color(v):
            return {"Needs a person": "color:#B42318;background-color:#FEF3F2;font-weight:600",
                    "Waiting": "color:#B54708;background-color:#FFFAEB;font-weight:600",
                    "Ready": "color:#067647;background-color:#ECFDF3;font-weight:600"}.get(v, "")

        st.dataframe(df.style.map(color, subset=["Status"]), hide_index=True, width="stretch",
                     column_config={"Next step": st.column_config.TextColumn(width="large")})
        est = [c for c in rows if any(x["code"] == "EST1" for x in c["codes"])]
        if est:
            st.markdown("**Cost estimates to send**")
            for c in est:
                if st.button(f"Send estimate · {c['patient']} · {c['service']} · {money(c['patientCost'])}",
                             key=f"est-{c['visitId']}"):
                    queue("send_estimate", c["visitId"])
                    st.rerun()

# ---- Prior authorizations ----
with tab_pa:
    st.write("The plan needs approval before these services. The send-by date is the visit date minus the plan's "
             "decision time. Submitting goes to the plan only after you confirm.")
    pa_rows = [c for c in core.visits(S) if c["priorAuth"]]
    for c in pa_rows:
        p = c["priorAuth"]
        with st.container(border=True):
            left, mid, right = st.columns([3, 3, 2])
            left.markdown(f"**{c['patient']} · {c['service']}**  \n{c['visitId']} · "
                          f"{core.PLANS[c['planId']]['name']} · visit {core.fmt(c['date'])}")
            left.markdown(f"Status: **{p['status'].replace('_', ' ').capitalize()}**"
                          + (f" · {p['authNumber']}" if p["authNumber"] else ""))
            dates = [f"Plan decides in {p['turnaroundDays']} days"]
            if p["status"] in ("not_started", "draft"):
                dates.append(f"Send by {core.fmt(p['submitBy'])}")
            if p["status"] == "submitted":
                dates.append(f"Decision by {core.fmt(p['expectedDecision'])}")
            left.caption(" · ".join(dates))
            mid.markdown("Documents the plan needs:\n" + "\n".join(f"- {d}" for d in p["documents"]))
            vid = c["visitId"]
            if p["status"] == "not_started" and right.button("Draft request", key=f"draft-{vid}"):
                core.draft_prior_auth(S, vid)
                ss.flash = f"Draft created for {vid}."
                st.rerun()
            if p["status"] == "draft" and right.button("Submit to plan", key=f"submit-{vid}", type="primary"):
                queue("submit_pa", vid)
                st.rerun()
            if p["status"] == "submitted":
                if right.button("Plan approved", key=f"ok-{vid}"):
                    queue("decision", vid, approved=True)
                    st.rerun()
                if right.button("Plan denied", key=f"deny-{vid}"):
                    queue("decision", vid, approved=False)
                    st.rerun()
            if p["status"] == "denied":
                right.write("Next: peer-to-peer review or appeal, or reschedule.")
            for x in c["codes"]:
                if x["code"].startswith("PA"):
                    st.markdown(f":orange-badge[{x['code']}] {x['nextStep']}")

# ---- Ask the agents ----
PRESETS = [
    "Which visits next week need a person, and what should staff do first?",
    "Draft the prior authorization for Patient B's knee MRI and tell me the deadline.",
    "What will Patient I pay for the knee arthroscopy, and why?",
    "Patient K's surgery authorization was denied. What are our options?",
    "What is the yearly ROI at 200 visits a day?",
]
with tab_agents:
    a1, a2, a3 = st.columns(3)
    a1.markdown("**1 · Clearance agent**  \nThe clinic's front desk. Reads the schedule, answers staff, asks for estimates to be sent.")
    a2.markdown("**2 · Prior auth agent**  \nThe clinic's authorization desk. Deadlines, documents, drafts, asks to submit.")
    a3.markdown("**3 · Health plan agent**  \nMaple Care's benefits desk. Plan rules only; never sees patient names or visit ids.")
    if not agents.has_key():
        st.warning("The agents are off because the app has no Anthropic API key. Add the secret as an app resource "
                   "(see the README), then redeploy. Everything else works without it.")
    else:
        question = None
        st.caption("Try one:")
        pcols = st.columns(2)
        for i, q in enumerate(PRESETS):
            if pcols[i % 2].button(q, key=f"preset-{i}", width="stretch"):
                question = question or q
        for role, text in ss.chat:
            with st.chat_message(role):
                st.write(text)
        typed = st.chat_input("Ask the agents, e.g. which visits tomorrow need a person?")
        question = typed or question
        if question:
            with st.chat_message("user"):
                st.write(question)
            ss.chat.append(("user", question))
            keep = len(ss.history)
            with st.chat_message("assistant"):
                with st.spinner("The agents are working… (30–90 seconds when they hand off)"):
                    try:
                        answer = agents.VisitReadyAgents(S, ss.pending, ss.log, ss.roi).ask(ss.history, question)
                    except Exception as err:  # keep the app usable; drop the half-finished turn
                        del ss.history[keep:]
                        answer = f"The agents couldn't finish: {err}"
                st.write(answer)
            ss.chat.append(("assistant", answer))
            st.rerun()
    with st.expander("What the agents did", expanded=bool(ss.log)):
        if not ss.log:
            st.caption("Nothing yet. Each agent's reads, hand-offs and requests show here.")
        for who, what in ss.log[-60:]:
            st.markdown(f"**{who}** · {what}")

# ---- ROI ----
with tab_roi:
    st.write("Change any assumption. The share of visits needing no person comes from the latest clearance run.")
    keys = list(core.ROI_FIELDS)
    rcols = st.columns(4)
    for i, k in enumerate(keys):
        label, _ = core.ROI_FIELDS[k]
        ss.roi[k] = rcols[i % 4].number_input(label, min_value=0.0, value=float(ss.roi[k]), step=1.0, format="%.0f", key=f"roi-{k}")
    r = core.roi(ss.roi, core.auto_cleared_share(S))
    st.subheader(f"{money(r['totalSavings'])} saved a year, {r['roiMultiple'] or '—'}× the platform cost")
    m = st.columns(3)
    m[0].metric("Saved a year", money(r["totalSavings"]))
    m[1].metric("Return on platform cost", f"{r['roiMultiple']}×" if r["roiMultiple"] is not None else "—")
    m[2].metric("Months to pay back", r["paybackMonths"] if r["paybackMonths"] is not None else "—")
    m = st.columns(3)
    m[0].metric("Staff hours freed a year", f"{r['staffHoursSaved']:,}")
    m[1].metric("Denied claims avoided", f"{r['denialsAvoided']:,}")
    m[2].metric("Visits needing no person", f"{r['autoClearedPct']}%")
    st.bar_chart(pd.DataFrame({"USD a year": [r["staffSavings"], r["reworkSavings"], r["platformCost"]]},
                              index=["Staff time saved", "Denial rework saved", "Platform cost"]), horizontal=True)

# ---- How it works ----
with tab_how:
    h1, h2, h3 = st.columns(3)
    h1.markdown("**The clinic keeps the patient data**  \nSchedule, insurance card details, deductible still owed and "
                "authorization history stay with the clinic. That is who the patient calls to book.")
    h2.markdown("**The health plan publishes its rules**  \nCoverage, allowed amounts, authorization decision times and "
                "required documents come from the plan's agent. It answers by plan and service code only.")
    h3.markdown("**People stay in charge**  \nAgents read, draft and recommend. Submitting an authorization or sending an "
                "estimate happens only when staff confirm in this app.")
    st.markdown("**Rule codes**")
    st.dataframe(pd.DataFrame([{"Code": k, "Next step": v} for k, v in core.RULES.items()]), hide_index=True,
                 width="stretch")
    st.caption("Patients, plans, prices and rules are invented for this demo. The open-web version for the Cognizant "
               "Open Agentic Web Challenge is in the visit_ready_web folder of this repository.")
