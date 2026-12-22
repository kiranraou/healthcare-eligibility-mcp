"""Visit Ready: appointment to claim, with six agents. Streamlit app for Databricks Apps.

Step 1  help desk books the visit
Step 2  nightly 270 batch per payer, 271 back, rejections triaged to RCM / front desk, prior auth queued
Step 3  active patients see the doctor, the note or ambient transcript is coded, the claim is built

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
.block-container {padding-top: 2rem; max-width: 1360px}
.vr-band {background: linear-gradient(120deg, #0B2545 0%, #13406E 100%); color: #fff; border-radius: 14px;
  padding: 22px 28px; margin-bottom: 14px}
.vr-band .eyebrow {font-size: .8rem; font-weight: 600; color: #9CC3EA; letter-spacing: .06em}
.vr-band h1 {color: #fff; font-size: 1.85rem; font-weight: 700; margin: 6px 0 8px; padding: 0}
.vr-band p {color: #D6E4F2; margin: 0; max-width: 70rem}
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
if "appts" not in ss:
    ss.appts = agents.generate_week(M, today)
    ss.booked = {(a["doctor_id"], a["date"], a["time"]) for a in ss.appts}
    ss.batches, ss.rcm, ss.auth, ss.claims = [], [], [], []
    ss.n_appt, ss.n_claim, ss.n_auth, ss.ctrl = 2000, 0, 70000, 0
APPT = {a["appt_id"]: a for a in ss.appts}


def eligibility_agent() -> agents.EligibilityAgent:
    el = agents.EligibilityAgent(M, agents.HealthPlanAgent(M, today))
    el.control = ss.ctrl
    return el


def after_check(checked: list[dict]) -> None:
    """Triage Agent and Prior Auth Agent react to new 271 results."""
    tri, pa = agents.TriageAgent(M), agents.PriorAuthAgent(M)
    for a in checked:
        open_item = next((i for i in ss.rcm if i["appt_id"] == a["appt_id"] and i["status"] == "Open"), None)
        if a["bucket"] in ("rejected", "inactive", "not_covered"):
            item = tri.triage(a)
            if open_item:
                open_item.update(item)
            else:
                item["id"] = f"WQ-{len(ss.rcm) + 1:03d}"
                ss.rcm.append(item)
        elif open_item:
            open_item.update(status="Closed", outcome=f"Resent 270: {a['elig_status']}")
        if a["bucket"] == "active" and not any(x["appt_id"] == a["appt_id"] for x in ss.auth):
            req = pa.request(a, today)
            if req:
                req["id"] = f"AQ-{len(ss.auth) + 1:03d}"
                ss.auth.append(req)


def money(v):
    return "–" if v is None else f"${v:,.2f}"


with st.sidebar:
    st.header("Visit Ready")
    use_claude = st.toggle("Use Claude to read visit notes", value=agents.has_key(), disabled=not agents.has_key(),
                           help="Needs the Anthropic key app resource. Without it, a keyword coder is used.")
    st.caption(f"Data: {source}")
    if st.button("Reload master data", width="stretch"):
        get_master.clear()
        st.rerun()
    if st.button("Reset demo", width="stretch"):
        for k in list(ss.keys()):
            del ss[k]
        st.rerun()
    st.caption("Synthetic data only. Simplified X12 5010. Not medical, coding or billing advice.")

st.markdown("""
<div class="vr-band">
  <div class="eyebrow">VISIT READY · APPOINTMENT TO CLAIM · SIX AGENTS</div>
  <h1>Book the visit, verify coverage in one nightly batch, work the rejections, bill the encounter</h1>
  <p>Step 1: the help desk books visits. Step 2: the Eligibility Agent sends one X12 270 file per payer for visits in the
  next 7 days (payers don't answer further out) and reads the 271. The Triage Agent routes each rejection to an agent fix,
  the front desk or a payer portal check, and the Prior Auth Agent queues authorizations. Step 3: active patients see the
  doctor, and the Coding &amp; Billing Agent turns the note or ambient transcript into a claim. People approve every fix,
  authorization and claim.</p>
</div>
""", unsafe_allow_html=True)

window = [a for a in ss.appts if agents.in_window(a["date"], today) and a["status"] == "Scheduled"]
rcm_open = [i for i in ss.rcm if i["status"] == "Open"]
c = st.columns(5)
c[0].metric("Visits in the next 7 days", len(window))
c[1].metric("Not yet checked", sum(a["elig"] is None for a in window))
c[2].metric("Verified active", sum(a["bucket"] == "active" for a in window))
c[3].metric("RCM work queue", len(rcm_open))
c[4].metric("Claims to review", sum(x["status"] != "Submitted" for x in ss.claims))

tabs = st.tabs(["Step 1 · Appointments", "Step 2 · Batch eligibility (270/271)", f"Step 2 · RCM work queue ({len(rcm_open)})",
                f"Prior auth ({sum(x['status'] == 'Pending approval' for x in ss.auth)})", "Step 3 · Visits & claims", "Agents & data"])

# ---------------------------------------------------------------- Step 1
with tabs[0]:
    left, right = st.columns([1, 2], gap="large")
    with left:
        st.subheader("Help desk books a visit")
        pats = tables["patients"]
        pi = st.selectbox("Registered patient", range(len(pats)),
                          format_func=lambda k: f"{pats[k]['first_name'].title()} {pats[k]['last_name'].title()} · {pats[k]['patient_id']}")
        p = pats[pi]
        with st.form("book"):
            st.caption("Typed by the help desk from the caller. A typo here is what the payer will reject.")
            first = st.text_input("First name", p["first_name"])
            last = st.text_input("Last name", p["last_name"])
            dob = st.text_input("Birth date (YYYY-MM-DD)", p["dob"])
            member = st.text_input("Member ID", p["member_id"])
            payers = [x["payer_id"] for x in tables["plans"]]
            payer = st.selectbox("Health plan", payers, index=payers.index(p["payer_id"]) if p["payer_id"] in payers else 0,
                                 format_func=lambda x: M.plan_by_payer[x]["payer"])
            cpts = [k for k, v in M.cpt.items() if v["bookable"]]
            cpt = st.selectbox("Service", cpts, format_func=lambda k: f"{M.cpt[k]['description']} ({k})")
            when = st.date_input("Preferred date", today + timedelta(days=1), min_value=today, max_value=today + timedelta(days=30))
            urgent = st.checkbox("Urgent or same-day: check eligibility now with a real-time 270")
            go = st.form_submit_button("Book the visit", type="primary", width="stretch")
        if go:
            slot = agents.SchedulingAgent(M).book(cpt, payer, when.isoformat(), ss.booked, today)
            if not slot["booked"]:
                st.warning(slot["reason"])
            else:
                ss.n_appt += 1
                a = agents.new_appointment(f"A-{ss.n_appt}", {"patient_id": p["patient_id"], "first": first.strip(), "last": last.strip(),
                                           "dob": dob.strip(), "member_id": member.strip(), "payer_id": payer, "cpt": cpt}, slot, M)
                ss.appts.append(a)
                ss.booked.add((a["doctor_id"], a["date"], a["time"]))
                msg = f"Scheduling Agent booked {a['appt_id']}: {a['doctor']}, {a['date']} {a['time']}."
                if urgent and agents.in_window(a["date"], today):
                    el = eligibility_agent()
                    ss.batches.insert(0, el.check_one(a))
                    ss.ctrl = el.control
                    after_check([a])
                    msg += f" Real-time 271: {a['elig_status']}."
                elif not agents.in_window(a["date"], today):
                    msg += " More than 7 days out: the nightly batch will check it when it is within the window."
                else:
                    msg += " It will go out in tonight's 270 batch."
                ss.flash = msg
                st.rerun()
        if ss.get("flash"):
            st.success(ss.pop("flash"))
    with right:
        st.subheader("Appointments, next 10 days")
        show = st.segmented_control("Show", ["All", "Within 7 days", "Waiting for window", "Needs work"], default="All")
        rows = []
        for a in sorted(ss.appts, key=lambda a: (a["date"], a["time"])):
            inw = agents.in_window(a["date"], today)
            if show == "Within 7 days" and not inw or show == "Waiting for window" and inw or \
               show == "Needs work" and a["bucket"] not in ("rejected", "inactive", "not_covered"):
                continue
            status = a["elig_status"] if a["elig"] else ("Not checked" if inw else "Waiting for 7-day window")
            rows.append({"Visit": a["appt_id"], "Date": a["date"], "Time": a["time"], "Patient": f"{a['first'].title()} {a['last'].title()}",
                         "Member ID": a["member_id"], "Plan": M.plan_by_payer[a["payer_id"]]["payer"], "Service": a["cpt"],
                         "Doctor": a["doctor"], "Eligibility": status, "Checked by": a["checked_via"]})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=520)

# ---------------------------------------------------------------- Step 2: batch
with tabs[1]:
    due = [a for a in window if a["elig"] is None]
    st.markdown(f"**{len(due)} visits** in the next 7 days have not been checked. The Eligibility Agent puts them in one X12 270 file "
                "per payer (how clinics send thousands of patients overnight), the Health Plan Agent answers with a 271 file, "
                "and every rejection goes to the RCM work queue.")
    if st.button(f"Run tonight's 270 batch ({len(due)} visits)", type="primary", disabled=not due):
        el = eligibility_agent()
        new = el.run_batch(ss.appts, today)
        ss.ctrl = el.control
        after_check([APPT[i] for b in new for i in b["appt_ids"]])
        ss.batches = new + ss.batches
        st.rerun()
    if ss.batches:
        st.dataframe(pd.DataFrame([{"Batch": b["ref"], "Type": b["via"], "Payer": b["payer"], "Sent": b["sent"], "Active": b["active"],
                                    "Rejected (AAA)": b["rejected"], "Inactive": b["inactive"], "Not covered": b["not_covered"]}
                                   for b in ss.batches]), hide_index=True, width="stretch")
        for b in ss.batches[:6]:
            with st.expander(f"{b['ref']} · {b['payer']} · {b['sent']} subscriber(s): X12 files"):
                l, r = st.columns(2)
                l.download_button("Download 270", b["x270"], f"{b['ref']}_270.x12", key=f"d270{b['ref']}")
                r.download_button("Download 271", b["x271"], f"{b['ref']}_271.x12", key=f"d271{b['ref']}")
                l.code("\n".join(b["x270"].split("\n")[:40]) + ("\n..." if b["x270"].count("\n") > 40 else ""), language=None)
                r.code("\n".join(b["x271"].split("\n")[:40]) + ("\n..." if b["x271"].count("\n") > 40 else ""), language=None)
        checked = [a for a in ss.appts if a["elig"]]
        st.markdown("**271 results**")
        st.dataframe(pd.DataFrame([{"Visit": a["appt_id"], "Date": a["date"], "Patient": f"{a['first'].title()} {a['last'].title()}",
                                    "Plan": M.plan_by_payer[a["payer_id"]]["payer"], "Result": a["elig_status"],
                                    "Deductible left": a["elig"]["deductible_remaining"], "Copay": a["elig"]["copay"],
                                    "Coinsurance %": a["elig"]["coinsurance_pct"]} for a in checked]),
                     hide_index=True, width="stretch",
                     column_config={"Deductible left": st.column_config.NumberColumn(format="$%.2f"),
                                    "Copay": st.column_config.NumberColumn(format="$%.2f")})

# ---------------------------------------------------------------- Step 2: RCM work queue
with tabs[2]:
    st.caption("The Triage Agent reads each rejection's reason code and compares the appointment with the patient's registration "
               "record. Most rejections are typos the agent can fix; the rest go to the front desk or to RCM staff for a payer portal check.")
    groups = [(agents.ROUTE_FIX, "Agent fixes waiting for RCM approval"), (agents.ROUTE_PORTAL, "RCM: check the payer portal"),
              (agents.ROUTE_DESK, "Front desk: call the patient")]
    for route, title in groups:
        items = [i for i in rcm_open if i["route"] == route]
        st.markdown(f"#### {title} ({len(items)})")
        if not items:
            st.caption("Nothing here." if ss.batches else "Run the 270 batch first.")
        for i in items:
            with st.container(border=True):
                l, r = st.columns([4, 1])
                l.markdown(f"**{i['id']} · {i['patient']}** · visit {i['visit']} · {i['phone']}  \n:orange-badge[{i['reason']}]")
                l.markdown(f"**Finding:** {i['finding']}  \n**Next step:** {i['action']}")
                if route == agents.ROUTE_FIX and i["fix"]:
                    if r.button("Approve fix, resend", key=f"fix{i['id']}", type="primary", width="stretch"):
                        a = APPT[i["appt_id"]]
                        a.update(i["fix"])
                        el = eligibility_agent()
                        ss.batches.insert(0, el.check_one(a))
                        ss.ctrl = el.control
                        after_check([a])
                        st.rerun()
                    if r.button("Send to front desk", key=f"desk{i['id']}", width="stretch"):
                        i["route"] = agents.ROUTE_DESK
                        st.rerun()
                elif route == agents.ROUTE_PORTAL:
                    if r.button("Not found: front desk", key=f"pnf{i['id']}", width="stretch"):
                        i.update(route=agents.ROUTE_DESK, action=f"Call {i['phone']}: the payer has no record. Ask for the new insurance card.")
                        st.rerun()
                    if r.button("Resolved on portal", key=f"pok{i['id']}", width="stretch"):
                        i.update(status="Closed", outcome="Resolved by RCM on the payer portal")
                        st.rerun()
                else:
                    outcome = r.selectbox("Call outcome", ["New insurance collected", "Patient will self-pay", "Rescheduled", "Cancelled", "No answer"],
                                          key=f"oc{i['id']}", label_visibility="collapsed")
                    if r.button("Log call", key=f"call{i['id']}", width="stretch"):
                        if outcome != "No answer":
                            i.update(status="Closed", outcome=f"Front desk: {outcome}")
                            if outcome == "Cancelled":
                                APPT[i["appt_id"]]["status"] = "Cancelled"
                        else:
                            i["action"] = "No answer, try again. " + i["action"]
                        st.rerun()
    closed = [i for i in ss.rcm if i["status"] == "Closed"]
    if closed:
        st.markdown(f"#### Closed ({len(closed)})")
        st.dataframe(pd.DataFrame([{"Item": i["id"], "Visit": i["appt_id"], "Patient": i["patient"], "Reason": i["reason"], "Outcome": i["outcome"]}
                                   for i in closed]), hide_index=True, width="stretch")

# ---------------------------------------------------------------- prior auth
with tabs[3]:
    st.caption("The Prior Auth Agent queues these from the 271. Approving means staff send the request; the plan's decision is simulated as approved.")
    if not ss.auth:
        st.info("No authorizations yet. The knee MRI visit needs one once the batch runs.")
    for x in ss.auth:
        with st.container(border=True):
            l, r = st.columns([4, 1])
            l.markdown(f"**{x['id']} · {x['patient']} · {x['service']} ({x['cpt']})**  \n{x['payer']} · visit {x['visit_date']} · "
                       f"decision expected by {x['decision_by']} · **{x['status']}**" + (f" · `{x['auth_number']}`" if x["auth_number"] else ""))
            l.caption("Documents: " + "; ".join(x["documents"]))
            if x["warning"]:
                l.warning(x["warning"])
            if x["status"] == "Pending approval":
                if r.button("Approve and send", key=f"pa{x['id']}", type="primary", width="stretch"):
                    ss.n_auth += 1
                    x.update(status="Approved", auth_number=f"PA-{ss.n_auth}")
                    st.rerun()
                if r.button("Reject", key=f"pr{x['id']}", width="stretch"):
                    x["status"] = "Rejected by staff"
                    st.rerun()

# ---------------------------------------------------------------- Step 3
with tabs[4]:
    ready = [a for a in sorted(ss.appts, key=lambda a: (a["date"], a["time"])) if a["bucket"] == "active" and a["status"] == "Scheduled"]
    if not ready:
        st.info("No verified patients yet. Run the 270 batch in Step 2.")
    else:
        l, r = st.columns([1, 2], gap="large")
        with l:
            st.subheader("Encounter")
            k = st.selectbox("Verified visit", range(len(ready)),
                             format_func=lambda n: f"{ready[n]['appt_id']} · {ready[n]['first'].title()} {ready[n]['last'].title()} · {ready[n]['cpt']} · {ready[n]['date']}")
            a = ready[k]
            st.caption(f"{a['doctor']} · {a['service']} · {a['elig_status']}")
            note = st.text_area("Doctor's note or ambient-listening transcript (synthetic, editable)", data.VISIT_NOTES.get(a["cpt"], ""),
                                height=180, key=f"note{a['appt_id']}")
            if st.button("Visit done: code it and build the claim", type="primary", width="stretch"):
                with st.spinner("Reading the note..."):
                    coding = agents.code_note(note, a["cpt"], M, use_claude)
                ss.n_claim += 1
                claim = agents.build_claim(a, coding, M, ss.n_claim)
                claim["coding"] = coding
                ss.claims = [x for x in ss.claims if x["appt_id"] != a["appt_id"]] + [claim]
                a["encounter"] = True
                st.rerun()
        with r:
            mine = next((x for x in ss.claims if x["appt_id"] == a["appt_id"]), None)
            if mine:
                cd = mine["coding"]
                st.subheader(f"Coding & Billing Agent · {mine['claim_id']}")
                st.caption(cd["source"])
                for w in cd["warnings"]:
                    st.warning(w)
                st.dataframe(pd.DataFrame([{"ICD-10": d["code"], "Diagnosis": M.icd[d["code"]]["description"], "Evidence": d["evidence"]}
                                           for d in cd["diagnoses"]]), hide_index=True, width="stretch")
                st.dataframe(pd.DataFrame([{"CPT": x["cpt"], "Service": x["description"], "Units": x["units"], "Charge": x["charge"],
                                            "Patient pays": x["patient"], "Plan pays": x["plan_pays"]} for x in mine["lines"]]),
                             hide_index=True, width="stretch",
                             column_config={n: st.column_config.NumberColumn(format="$%.2f") for n in ["Charge", "Patient pays", "Plan pays"]})
            else:
                st.info("Press **Visit done** to code this encounter.")
    st.subheader("Claims queue")
    if not ss.claims:
        st.caption("No claims yet.")
    for cl in ss.claims:
        au = next((x for x in ss.auth if x["appt_id"] == cl["appt_id"] and x["status"] == "Approved"), None)
        cl["auth_number"] = au["auth_number"] if au else ""
        hold = agents.claim_hold(cl, ss.auth)
        with st.container(border=True):
            l, r = st.columns([4, 1])
            status = "Submitted" if cl["status"] == "Submitted" else (f"On hold: {hold}" if hold else "Ready to submit")
            l.markdown(f"**{cl['claim_id']} · {cl['appt_id']} · {cl['first'].title()} {cl['last'].title()}** · {cl['payer']}  \n"
                       f"Diagnoses {', '.join(d['code'] for d in cl['diagnoses']) or 'none'} · services {', '.join(x['cpt'] for x in cl['lines'])} · "
                       f"total {money(cl['total_charge'])} · patient {money(cl['patient_total'])} · **{status}**")
            with l.expander("837P claim preview"):
                st.code(x12.build_837p(cl, int(cl["claim_id"][3:])), language=None)
            if cl["status"] != "Submitted" and r.button("Approve and submit", key=f"sub{cl['claim_id']}", type="primary",
                                                        width="stretch", disabled=bool(hold)):
                cl["status"] = "Submitted"
                st.rerun()

# ---------------------------------------------------------------- agents and data
with tabs[5]:
    cols = st.columns(3)
    for n, (name, step, job) in enumerate(agents.AGENT_CARDS):
        with cols[n % 3].container(border=True):
            st.markdown(f"**{name}**  \n{step}")
            st.caption(job)
    st.markdown("**Rules and the 271 decide coverage, routing and holds. Claude only reads visit notes, and only picks codes "
                "from the master tables. People approve every fix, authorization and claim.**")
    st.caption(f"Master data source: {source}")
    tbl = st.selectbox("Master table", data.TABLES)
    st.dataframe(pd.DataFrame(tables[tbl]), hide_index=True, width="stretch")
