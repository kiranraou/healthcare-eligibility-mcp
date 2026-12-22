"""Visit Ready: from the patient's call to the claim, with five agents. Streamlit app for Databricks Apps.

Run locally with:  streamlit run app.py   (uses the built-in synthetic master data)
"""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
import streamlit as st

import agents
import data
import x12

st.set_page_config(page_title="Visit Ready agents", page_icon="🩺", layout="wide")
st.markdown("""
<style>
.block-container {padding-top: 2rem; max-width: 1320px}
.vr-band {background: linear-gradient(120deg, #0B2545 0%, #13406E 100%); color: #fff; border-radius: 14px;
  padding: 22px 28px; margin-bottom: 14px}
.vr-band .eyebrow {font-size: .8rem; font-weight: 600; color: #9CC3EA; letter-spacing: .06em}
.vr-band h1 {color: #fff; font-size: 1.9rem; font-weight: 700; margin: 6px 0 8px; padding: 0}
.vr-band p {color: #D6E4F2; margin: 0; max-width: 66rem}
[data-testid="stMetric"] {background: #fff; border: 1px solid #DCE3EC; border-left: 4px solid #1F5C99;
  border-radius: 10px; padding: 10px 16px}
</style>
""", unsafe_allow_html=True)


@st.cache_data(ttl=300, show_spinner="Loading master data...")
def get_master():
    return data.load()


tables, source = get_master()
M = agents.Master(tables)
today = date.today()
ss = st.session_state
for key, value in {"booked": set(), "bookings": [], "auth_queue": [], "claims": [], "journey": None,
                   "n_appt": 200, "n_claim": 0, "n_auth": 70000, "ctrl": 0}.items():
    ss.setdefault(key, value)

with st.sidebar:
    st.header("Visit Ready")
    use_claude = st.toggle("Use Claude to read visit notes", value=agents.has_key(), disabled=not agents.has_key(),
                           help="Needs the Anthropic key app resource. Without it, a keyword coder is used.")
    st.caption(f"Data: {source}")
    if st.button("Reload master data", width="stretch"):
        get_master.clear()
        st.rerun()
    if st.button("Reset demo", width="stretch"):
        for k in ["booked", "bookings", "auth_queue", "claims", "journey"]:
            del ss[k]
        st.rerun()
    st.caption("Synthetic data only. Simplified X12 5010. Not medical, coding or billing advice.")

st.markdown("""
<div class="vr-band">
  <div class="eyebrow">VISIT READY · PATIENT CALL TO CLAIM · FIVE AGENTS</div>
  <h1>Check coverage, book the doctor, code the visit, queue what needs approval</h1>
  <p>The Eligibility Agent sends an X12 270 to the health plan and reads the 271. The Scheduling Agent books an
  in-network doctor. The Prior Auth Agent queues services that need authorization. After the visit, the Coding &amp;
  Billing Agent reads the doctor's note and builds the claim. People approve every authorization and every claim.</p>
</div>
""", unsafe_allow_html=True)

pending_auth = sum(a["status"] == "Pending approval" for a in ss.auth_queue)
open_claims = sum(c["status"] != "Submitted" for c in ss.claims)
c = st.columns(4)
c[0].metric("Appointments booked", len(ss.bookings))
c[1].metric("Authorizations to approve", pending_auth)
c[2].metric("Claims to review", open_claims)
c[3].metric("Claims submitted", sum(x["status"] == "Submitted" for x in ss.claims))

t_call, t_auth, t_claims, t_sched, t_agents = st.tabs(
    ["1 · Patient call", f"2 · Authorization queue ({pending_auth})", f"3 · Claims queue ({open_claims})",
     "Schedule", "Agents & master data"])


def money(v):
    return "–" if v is None else f"${v:,.2f}"


# ---------------------------------------------------------------- patient call
with t_call:
    left, right = st.columns([1, 2], gap="large")
    with left:
        st.subheader("Patient calls to book")
        i = st.selectbox("Scenario", range(len(data.SCENARIOS)), format_func=lambda k: data.SCENARIOS[k]["name"])
        s = data.SCENARIOS[i]
        first = st.text_input("First name", s["first"], key=f"first-{i}")
        last = st.text_input("Last name", s["last"], key=f"last-{i}")
        member_id = st.text_input("Member ID (from insurance card)", s["member_id"], key=f"mem-{i}")
        payers = [p["payer_id"] for p in tables["plans"]]
        payer_id = st.selectbox("Health plan (from insurance card)", payers, index=payers.index(s["payer_id"]),
                                format_func=lambda p: M.plan_by_payer[p]["payer"], key=f"payer-{i}")
        bookable = [cpt for cpt, row in M.cpt.items() if row["bookable"]]
        cpt = st.selectbox("Service", bookable, index=bookable.index(s["cpt"]),
                           format_func=lambda k: f"{M.cpt[k]['description']} ({k})", key=f"cpt-{i}")
        preferred = st.date_input("Preferred date", today + timedelta(days=1), min_value=today, key=f"date-{i}")
        if st.button("Run front-office agents", type="primary", width="stretch"):
            elig_agent = agents.EligibilityAgent(M, agents.HealthPlanAgent(M))
            elig_agent.control = ss.ctrl
            elig = elig_agent.verify(member_id.strip(), first, last, payer_id, cpt, preferred.isoformat())
            ss.ctrl = elig_agent.control
            booking = agents.SchedulingAgent(M).book(cpt, elig, preferred.isoformat(), ss.booked, today)
            appt, pa = None, None
            if booking["booked"]:
                ss.n_appt += 1
                appt = {**booking["appointment"], "appt_id": f"A-{ss.n_appt}", "member_id": member_id.strip(), "first": first.upper(),
                        "last": last.upper(), "patient": f"{first.title()} {last.title()}", "cpt": cpt,
                        "service": M.cpt[cpt]["description"], "plan": elig["plan"]["plan_name"]}
                ss.booked.add((appt["doctor_id"], appt["date"], appt["time"]))
                ss.bookings.append(appt)
                pa = agents.PriorAuthAgent(M).request(appt, elig, today)
                if pa:
                    pa["id"] = f"AQ-{len(ss.auth_queue) + 1:03d}"
                    ss.auth_queue.append(pa)
            ss.journey = {"scenario": i, "elig": elig, "booking": booking, "appt": appt, "pa": pa, "coding": None, "claim": None}
            st.rerun()

    with right:
        j = ss.journey
        if not j:
            st.info("Pick a scenario and press **Run front-office agents**.")
        else:
            p, elig = j["elig"]["parsed"], j["elig"]
            with st.container(border=True):
                st.markdown("**Step 1 · Eligibility Agent ↔ Health Plan Agent** (X12 270 → 271)")
                if not p["found"]:
                    st.error("Member not found: " + "; ".join(p["errors"]))
                else:
                    st.dataframe(pd.DataFrame([
                        ("Plan", p["plan_name"]), ("Coverage", "Active" if p["active"] else "Not active"),
                        ("Coverage dates", f"{p['coverage_start']} to {p['coverage_end']}"),
                        ("Service covered", {True: "Yes", False: "No", None: "–"}[p["covered"]]),
                        ("Prior authorization required", "Yes" if p["auth_required"] else "No"),
                        ("In network", {True: "Yes", False: "No", None: "–"}[p["in_network"]]),
                        ("Deductible / remaining", f"{money(p['deductible'])} / {money(p['deductible_remaining'])}"),
                        ("Copay", money(p["copay"])), ("Coinsurance", "–" if p["coinsurance_pct"] is None else f"{p['coinsurance_pct']:.0f}%"),
                    ], columns=["271 field", "Value"]), hide_index=True, width="stretch")
                a, b = st.columns(2)
                with a.expander("X12 270 sent"):
                    st.code(elig["x270"], language=None)
                with b.expander("X12 271 received"):
                    st.code(elig["x271"], language=None)
            with st.container(border=True):
                st.markdown("**Step 2 · Scheduling Agent**")
                if j["booking"]["booked"]:
                    ap = j["appt"]
                    st.success(f"{ap['appt_id']} · {ap['doctor']} ({ap['specialty']}) · {ap['date']} {ap['time']} · {ap['status']}")
                    st.caption(j["booking"]["reason"])
                else:
                    st.warning(j["booking"]["reason"])
            with st.container(border=True):
                st.markdown("**Step 3 · Prior Auth Agent**")
                if j["pa"]:
                    st.info(f"Added {j['pa']['id']} to the authorization queue: {j['pa']['service']} for {j['pa']['payer']}. "
                            f"Documents needed: {'; '.join(j['pa']['documents'])}.")
                elif j["booking"]["booked"]:
                    st.write("No authorization needed for this service.")
                else:
                    st.write("Nothing to do: no appointment.")
            if j["appt"]:
                with st.container(border=True):
                    st.markdown("**Step 4 · After the visit: Coding & Billing Agent**")
                    note = st.text_area("Doctor's visit note (synthetic, editable)", data.SCENARIOS[j["scenario"]]["note"],
                                        height=120, key=f"note-{j['appt']['appt_id']}")
                    if st.button("Code the note and build the claim", type="primary"):
                        with st.spinner("Reading the note..."):
                            coding = agents.code_note(note, j["appt"]["cpt"], M, use_claude)
                        ss.n_claim += 1
                        claim = agents.build_claim(j["appt"], coding, elig, M, ss.n_claim)
                        ss.claims = [x for x in ss.claims if x["appt_id"] != claim["appt_id"]] + [claim]
                        j["coding"], j["claim"] = coding, claim
                        st.rerun()
                    if j["coding"]:
                        cd, cl = j["coding"], j["claim"]
                        st.caption(cd["source"])
                        for w in cd["warnings"]:
                            st.warning(w)
                        st.dataframe(pd.DataFrame([{"ICD-10": d["code"], "Diagnosis": M.icd[d["code"]]["description"],
                                                    "Evidence in note": d["evidence"]} for d in cd["diagnoses"]]),
                                     hide_index=True, width="stretch")
                        st.dataframe(pd.DataFrame([{"CPT": x["cpt"], "Service": x["description"], "Units": x["units"],
                                                    "Charge": x["charge"], "Patient pays": x["patient"], "Plan pays": x["plan_pays"]}
                                                   for x in cl["lines"]]), hide_index=True, width="stretch",
                                     column_config={k: st.column_config.NumberColumn(format="$%.2f") for k in ["Charge", "Patient pays", "Plan pays"]})
                        hold = agents.claim_hold(cl, ss.auth_queue)
                        st.markdown(f"**Claim {cl['claim_id']}** · total {money(cl['total_charge'])} · patient owes {money(cl['patient_total'])} · "
                                    + (f":orange[On hold: {hold}]" if hold else ":green[Ready for review in the claims queue]"))
                        for n in cl["notes"]:
                            st.caption(n)

# ---------------------------------------------------------------- authorization queue
with t_auth:
    st.caption("The Prior Auth Agent queues these. Approving means staff send the request; the plan's decision is simulated as approved.")
    if not ss.auth_queue:
        st.success("No authorizations waiting.")
    for a in ss.auth_queue:
        with st.container(border=True):
            l, r = st.columns([4, 1])
            l.markdown(f"**{a['id']} · {a['patient']} · {a['service']} ({a['cpt']})**  \n{a['payer']} · visit {a['visit_date']} · "
                       f"send by {a['send_by']} · status **{a['status']}**" + (f" · auth number `{a['auth_number']}`" if a["auth_number"] else ""))
            l.caption("Documents to attach: " + "; ".join(a["documents"]))
            if a["status"] == "Pending approval":
                if r.button("Approve and send", key=f"pa-ok-{a['id']}", type="primary", width="stretch"):
                    ss.n_auth += 1
                    a["status"], a["auth_number"] = "Approved", f"PA-{ss.n_auth}"
                    for b in ss.bookings:
                        if b["appt_id"] == a["appt_id"]:
                            b["status"] = "Booked, authorization approved"
                    st.rerun()
                if r.button("Reject", key=f"pa-no-{a['id']}", width="stretch"):
                    a["status"] = "Rejected by staff"
                    st.rerun()

# ---------------------------------------------------------------- claims queue
with t_claims:
    st.caption("Every claim waits for a person. Claims stay on hold until any required authorization is approved.")
    if not ss.claims:
        st.info("No claims yet. Book a visit, then use Step 4 on the Patient call tab.")
    for cl in ss.claims:
        auth = next((a["auth_number"] for a in ss.auth_queue if a["appt_id"] == cl["appt_id"] and a["status"] == "Approved"), "")
        cl["auth_number"] = auth
        hold = agents.claim_hold(cl, ss.auth_queue)
        with st.container(border=True):
            l, r = st.columns([4, 1])
            status = cl["status"] if cl["status"] == "Submitted" else (f"On hold: {hold}" if hold else "Ready to submit")
            l.markdown(f"**{cl['claim_id']} · {cl['appt_id']} · {cl['first'].title()} {cl['last'].title()}** · {cl['payer']}  \n"
                       f"Diagnoses: {', '.join(d['code'] for d in cl['diagnoses']) or 'none'} · Services: {', '.join(x['cpt'] for x in cl['lines'])} · "
                       f"total {money(cl['total_charge'])} · patient {money(cl['patient_total'])}  \nStatus: **{status}**")
            with l.expander("837P claim preview"):
                st.code(x12.build_837p(cl, int(cl["claim_id"][3:])), language=None)
            if cl["status"] != "Submitted":
                if r.button("Approve and submit", key=f"cl-{cl['claim_id']}", type="primary", width="stretch", disabled=bool(hold)):
                    cl["status"] = "Submitted"
                    st.rerun()

# ---------------------------------------------------------------- schedule
with t_sched:
    if ss.bookings:
        st.dataframe(pd.DataFrame([{k: b[k] for k in ["appt_id", "date", "time", "patient", "service", "doctor", "plan", "status"]}
                                   for b in sorted(ss.bookings, key=lambda b: (b["date"], b["time"]))]), hide_index=True, width="stretch")
    else:
        st.info("No appointments booked yet.")

# ---------------------------------------------------------------- agents and data
with t_agents:
    cols = st.columns(5)
    for col, (name, side, job) in zip(cols, agents.AGENT_CARDS):
        with col.container(border=True):
            st.markdown(f"**{name}**  \n{side} side")
            st.caption(job)
    st.markdown("**Rules and the 271 decide coverage, booking and holds. Claude only reads notes, and only picks codes "
                "from the master tables. People approve every authorization and claim.**")
    st.caption(f"Master data source: {source}")
    tbl = st.selectbox("Master table", data.TABLES)
    st.dataframe(pd.DataFrame(tables[tbl]), hide_index=True, width="stretch")
