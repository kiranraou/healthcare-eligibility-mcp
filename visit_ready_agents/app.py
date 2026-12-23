"""Visit Ready: appointment to claim, with six agents. Streamlit app for Databricks Apps.

Tabs: Overview · 1 Book visit · 2 Check insurance · 3 Fix problems · 4 Visit & bill · The agents
Run locally with:  streamlit run app.py   (uses the built-in synthetic master data)
"""

from __future__ import annotations

import os
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import agents
import data
import hero
import x12

HERE = os.path.dirname(os.path.abspath(__file__))
st.set_page_config(page_title="Visit Ready", page_icon="🩺", layout="wide", initial_sidebar_state="collapsed")
st.markdown("""
<style>
.block-container {padding-top: 1.6rem; max-width: 1280px}
[data-testid="stSidebarCollapsedControl"] {display: none}
.eyebrow {color: #1557B0; font-weight: 600; font-size: .85rem; letter-spacing: .02em}
.title {font-size: 2.5rem; font-weight: 700; line-height: 1.08; margin: .2rem 0 .6rem; color: #14213D}
.sub {font-size: 1.08rem; color: #4A5568; max-width: 36rem; margin-bottom: .9rem}
.chips span {display: inline-block; background: #EAF2FD; color: #1557B0; border-radius: 999px; padding: 4px 12px;
  margin: 0 6px 6px 0; font-size: .9rem; font-weight: 500}
[data-testid="stMetric"] {background: #F3F6FA; border-radius: 12px; padding: 12px 16px}
[data-testid="stMetricValue"] {font-weight: 700}
.stTabs [data-baseweb="tab-list"] {gap: 6px; border-bottom: 1px solid #E3E8EF}
.stTabs [data-baseweb="tab"] {font-weight: 600; padding: 10px 14px}
.what {background: #F3F6FA; border-radius: 10px; padding: 10px 14px; color: #34405A; margin-bottom: 12px}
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
    ss.use_claude = agents.has_key()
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
            open_item.update(status="Closed", outcome=f"Resent: {a['elig_status']}")
        if a["bucket"] == "active" and not any(x["appt_id"] == a["appt_id"] for x in ss.auth):
            req = pa.request(a, today)
            if req:
                req["id"] = f"AQ-{len(ss.auth) + 1:03d}"
                ss.auth.append(req)


def money(v):
    return "–" if v is None else f"\\${v:,.2f}"  # escaped: Streamlit markdown reads $...$ as math


def md(text: str) -> str:
    return str(text).replace("$", "\\$")


def cash(v):
    return "–" if v is None else f"${v:,.2f}"


def what(text: str) -> None:
    st.markdown(f'<div class="what">{text}</div>', unsafe_allow_html=True)


def plain(status: str) -> str:
    return {"Not checked": "Not checked yet"}.get(status, status)


# ---------------------------------------------------------------- header
left, right = st.columns([1.15, 1], gap="large", vertical_alignment="center")
with left:
    st.markdown('<div class="eyebrow">AI agents for the clinic front office · demo with made-up data</div>'
                '<div class="title">Visit Ready</div>'
                '<div class="sub">Six AI agents take a patient from booking to a paid claim: they check insurance, fix '
                'rejections, queue approvals and bill the visit. Staff approve every important step.</div>'
                '<div class="chips"><span>1 Book</span><span>2 Check insurance</span><span>3 Fix problems</span>'
                '<span>4 Visit &amp; bill</span></div>', unsafe_allow_html=True)
with right:
    photo = os.path.join(HERE, "hero.jpg")
    if os.path.exists(photo):
        st.image(photo, width="stretch")
    else:
        st.markdown(hero.svg(), unsafe_allow_html=True)

window = [a for a in ss.appts if agents.in_window(a["date"], today) and a["status"] == "Scheduled"]
rcm_open = [i for i in ss.rcm if i["status"] == "Open"]
pa_open = [x for x in ss.auth if x["status"] == "Pending approval"]
m = st.columns(4)
m[0].metric("Visits in the next 7 days", len(window))
m[1].metric("Insurance verified", sum(a["bucket"] == "active" for a in window))
m[2].metric("Problems to fix", len(rcm_open) + len(pa_open))
m[3].metric("Claims to submit", sum(x["status"] != "Submitted" for x in ss.claims))

t_over, t_book, t_check, t_fix, t_bill, t_agents = st.tabs(
    ["Overview", "1 · Book visit", "2 · Check insurance", f"3 · Fix problems ({len(rcm_open) + len(pa_open)})", "4 · Visit & bill", "The agents"])

# ---------------------------------------------------------------- overview
with t_over:
    steps = [
        ("1", "Book visit", "Scheduling Agent", "Finds the first free in-network doctor for the patient's plan.", "Help desk"),
        ("2", "Check insurance", "Eligibility Agent + Health Plan Agent", "Every night, sends one insurance check file (X12 270) per insurer "
         "for visits in the next 7 days and reads the reply (271).", "Automatic"),
        ("3", "Fix problems", "Triage Agent + Prior Auth Agent", "Sorts each rejection: fixes typos, lists calls for the front desk, "
         "flags portal checks, and queues prior authorizations.", "RCM team approves"),
        ("4", "Visit & bill", "Coding & Billing Agent", "Reads the doctor's note or ambient-listening transcript, picks the codes "
         "and builds the claim.", "Biller approves"),
    ]
    cols = st.columns(4)
    for col, (n, name, agent, does, who) in zip(cols, steps):
        with col.container(border=True, height="stretch"):
            st.markdown(f"**Step {n} · {name}**")
            st.caption(agent)
            st.write(does)
            st.markdown(f":blue-badge[{who}]")
    st.markdown("#### Try it in 2 minutes")
    st.markdown(
        "1. Open **2 · Check insurance** and press **Run tonight's insurance check**.\n"
        "2. Open **3 · Fix problems**: approve the fix for **Priya Niar** (the help desk misspelled Nair) and see her insurance turn verified. Approve the MRI authorization.\n"
        "3. Open **4 · Visit & bill**: pick Maria Santos, press **Visit done**, then **Submit claim**.\n"
        "4. Optional: in **1 · Book visit**, book a visit with a typo and tick *Urgent* to see an instant rejection.")
    st.caption(f"Data: {source}. All names, member IDs and insurers are made up. Not medical, coding or billing advice.")
    if st.button("Start the demo again"):
        for k in list(ss.keys()):
            del ss[k]
        st.rerun()

# ---------------------------------------------------------------- 1 book
with t_book:
    what("The patient calls the help desk. The <b>Scheduling Agent</b> books the first free in-network doctor. "
         "Insurers only confirm coverage for visits in the next 7 days, so later visits wait until then.")
    l, r = st.columns([1, 2], gap="large")
    with l:
        pats = tables["patients"]
        pi = st.selectbox("Patient", range(len(pats)),
                          format_func=lambda k: f"{pats[k]['first_name'].title()} {pats[k]['last_name'].title()} ({pats[k]['patient_id']})")
        p = pats[pi]
        with st.form("book"):
            cpts = [k for k, v in M.cpt.items() if v["bookable"]]
            cpt = st.selectbox("Service", cpts, format_func=lambda k: M.cpt[k]["description"])
            when = st.date_input("Preferred date", today + timedelta(days=1), min_value=today, max_value=today + timedelta(days=30))
            with st.expander("Details typed by the help desk"):
                st.caption("Change a letter here to see how the insurer rejects a typo.")
                first = st.text_input("First name", p["first_name"])
                last = st.text_input("Last name", p["last_name"])
                dob = st.text_input("Birth date (YYYY-MM-DD)", p["dob"])
                member = st.text_input("Member ID", p["member_id"])
            urgent = st.checkbox("Urgent: check insurance now")
            go = st.form_submit_button("Book visit", type="primary", width="stretch")
        if go:
            slot = agents.SchedulingAgent(M).book(cpt, p["payer_id"], when.isoformat(), ss.booked, today)
            if not slot["booked"]:
                st.warning(slot["reason"])
            else:
                ss.n_appt += 1
                a = agents.new_appointment(f"A-{ss.n_appt}", {"patient_id": p["patient_id"], "first": first.strip(), "last": last.strip(),
                                           "dob": dob.strip(), "member_id": member.strip(), "payer_id": p["payer_id"], "cpt": cpt}, slot, M)
                ss.appts.append(a)
                ss.booked.add((a["doctor_id"], a["date"], a["time"]))
                msg = f"Booked {a['appt_id']} with {a['doctor']} on {a['date']} at {a['time']}."
                if urgent and agents.in_window(a["date"], today):
                    el = eligibility_agent()
                    ss.batches.insert(0, el.check_one(a))
                    ss.ctrl = el.control
                    after_check([a])
                    msg += f" Insurance answer: {a['elig_status']}."
                elif not agents.in_window(a["date"], today):
                    msg += " It is more than 7 days away, so insurance will be checked later."
                else:
                    msg += " Insurance will be checked in tonight's run."
                ss.flash = msg
                st.rerun()
        if ss.get("flash"):
            st.success(ss.pop("flash"))
    with r:
        show = st.segmented_control("Show", ["All", "Next 7 days", "Later", "Has a problem"], default="All")
        rows = []
        for a in sorted(ss.appts, key=lambda a: (a["date"], a["time"])):
            inw = agents.in_window(a["date"], today)
            if show == "Next 7 days" and not inw or show == "Later" and inw or \
               show == "Has a problem" and a["bucket"] not in ("rejected", "inactive", "not_covered"):
                continue
            status = a["elig_status"] if a["elig"] else ("Not checked yet" if inw else "Waits for 7-day window")
            rows.append({"Date": a["date"], "Time": a["time"], "Patient": f"{a['first'].title()} {a['last'].title()}",
                         "Insurer": M.plan_by_payer[a["payer_id"]]["payer"], "Service": M.cpt[a["cpt"]]["description"],
                         "Doctor": a["doctor"], "Insurance": status})
        st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch", height=480)

# ---------------------------------------------------------------- 2 check insurance
with t_check:
    due = [a for a in window if a["elig"] is None]
    what("Every night the <b>Eligibility Agent</b> collects the visits in the next 7 days and sends <b>one file per insurer</b> "
         "(an X12 270, the standard way clinics check thousands of patients at once). The <b>Health Plan Agent</b> "
         "plays the insurer and answers with a 271 file.")
    if st.button(f"Run tonight's insurance check ({len(due)} visits)", type="primary", disabled=not due):
        el = eligibility_agent()
        new = el.run_batch(ss.appts, today)
        ss.ctrl = el.control
        after_check([APPT[i] for b in new for i in b["appt_ids"]])
        ss.batches = new + ss.batches
        st.rerun()
    checked = [a for a in ss.appts if a["elig"]]
    if not checked:
        st.info(f"{len(due)} visits are waiting to be checked.")
    else:
        k = st.columns(4)
        k[0].metric("Covered", sum(a["bucket"] == "active" for a in checked))
        k[1].metric("Rejected (typo or not found)", sum(a["bucket"] == "rejected" for a in checked))
        k[2].metric("Coverage ended", sum(a["bucket"] == "inactive" for a in checked))
        k[3].metric("Service not covered", sum(a["bucket"] == "not_covered" for a in checked))
        st.dataframe(pd.DataFrame([{"Date": a["date"], "Patient": f"{a['first'].title()} {a['last'].title()}",
                                    "Insurer": M.plan_by_payer[a["payer_id"]]["payer"], "Answer": a["elig_status"],
                                    "Copay": cash(a["elig"]["copay"]), "Deductible left": cash(a["elig"]["deductible_remaining"])} for a in checked]),
                     hide_index=True, width="stretch", height=380)
        with st.expander("Technical view: the X12 files sent and received"):
            st.dataframe(pd.DataFrame([{"File": b["ref"], "Type": b["via"], "Insurer": b["payer"], "Patients": b["sent"],
                                        "Covered": b["active"], "Rejected": b["rejected"], "Ended": b["inactive"], "Not covered": b["not_covered"]}
                                       for b in ss.batches]), hide_index=True, width="stretch")
            b = ss.batches[0]
            c1, c2 = st.columns(2)
            c1.markdown(f"**270 sent · {b['payer']}**")
            c1.code("\n".join(b["x270"].split("\n")[:30]), language=None)
            c1.download_button("Download full 270", b["x270"], f"{b['ref']}_270.x12")
            c2.markdown("**271 received**")
            c2.code("\n".join(b["x271"].split("\n")[:30]), language=None)
            c2.download_button("Download full 271", b["x271"], f"{b['ref']}_271.x12")

# ---------------------------------------------------------------- 3 fix problems
with t_fix:
    what("The <b>Triage Agent</b> reads why each patient was rejected and compares it with the registration record. "
         "Typos it can fix itself (you approve). Everything else goes to the right person. The <b>Prior Auth Agent</b> "
         "lists services the insurer must approve first.")
    groups = {
        f"Agent can fix ({sum(i['route'] == agents.ROUTE_FIX for i in rcm_open)})": agents.ROUTE_FIX,
        f"Front desk to call ({sum(i['route'] == agents.ROUTE_DESK for i in rcm_open)})": agents.ROUTE_DESK,
        f"Check insurer portal ({sum(i['route'] == agents.ROUTE_PORTAL for i in rcm_open)})": agents.ROUTE_PORTAL,
        f"Prior authorization ({len(pa_open)})": "PA",
        f"Done ({sum(i['status'] == 'Closed' for i in ss.rcm) + sum(x['status'] != 'Pending approval' for x in ss.auth)})": "DONE",
    }
    pick = st.segmented_control("Queue", list(groups), default=list(groups)[0], label_visibility="collapsed")
    route = groups.get(pick or list(groups)[0])
    if not ss.batches:
        st.info("Run the insurance check in step 2 first.")
    elif route == "PA":
        if not pa_open:
            st.success("No authorizations waiting.")
        for x in pa_open:
            with st.container(border=True):
                l, r = st.columns([4, 1], vertical_alignment="center")
                l.markdown(f"**{x['patient']}** · {x['service']} · {x['payer']}  \nVisit {x['visit_date']} · insurer decides by {x['decision_by']}")
                l.caption("Send with: " + "; ".join(x["documents"]))
                if x["warning"]:
                    l.warning(x["warning"])
                if r.button("Approve & send", key=f"pa{x['id']}", type="primary", width="stretch"):
                    ss.n_auth += 1
                    x.update(status="Approved", auth_number=f"PA-{ss.n_auth}")
                    st.rerun()
                if r.button("Reject", key=f"pr{x['id']}", width="stretch"):
                    x["status"] = "Rejected by staff"
                    st.rerun()
    elif route == "DONE":
        done = [{"Item": i["id"], "Patient": i["patient"], "Problem": i["reason"], "Result": i["outcome"]} for i in ss.rcm if i["status"] == "Closed"]
        done += [{"Item": x["id"], "Patient": x["patient"], "Problem": f"Prior auth: {x['service']}", "Result": f"{x['status']} {x['auth_number']}".strip()}
                 for x in ss.auth if x["status"] != "Pending approval"]
        st.dataframe(pd.DataFrame(done), hide_index=True, width="stretch") if done else st.caption("Nothing finished yet.")
    else:
        items = [i for i in rcm_open if i["route"] == route]
        if not items:
            st.success("Nothing waiting here.")
        for i in items:
            with st.container(border=True):
                l, r = st.columns([4, 1], vertical_alignment="center")
                l.markdown(f"**{i['patient']}** · visit {i['visit']} · {i['phone']}  \n:orange-badge[{i['reason']}]")
                l.markdown(f"{md(i['finding'])}  \n**Next:** {md(i['action'])}")
                if route == agents.ROUTE_FIX and i["fix"]:
                    if r.button("Approve fix", key=f"fix{i['id']}", type="primary", width="stretch"):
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
                    if r.button("Found on portal", key=f"pok{i['id']}", type="primary", width="stretch"):
                        i.update(status="Closed", outcome="Resolved by RCM on the insurer portal")
                        st.rerun()
                    if r.button("Not found: call patient", key=f"pnf{i['id']}", width="stretch"):
                        i.update(route=agents.ROUTE_DESK, action=f"Call {i['phone']}: the insurer has no record. Ask for the new insurance card.")
                        st.rerun()
                else:
                    outcome = r.selectbox("Call result", ["New insurance collected", "Patient will self-pay", "Rescheduled", "Cancelled", "No answer"],
                                          key=f"oc{i['id']}", label_visibility="collapsed")
                    if r.button("Save call", key=f"call{i['id']}", type="primary", width="stretch"):
                        if outcome == "No answer":
                            i["action"] = "No answer, try again. " + i["action"]
                        else:
                            i.update(status="Closed", outcome=f"Front desk: {outcome}")
                            if outcome == "Cancelled":
                                APPT[i["appt_id"]]["status"] = "Cancelled"
                        st.rerun()

# ---------------------------------------------------------------- 4 visit and bill
with t_bill:
    what("Only patients with verified insurance see the doctor here. After the visit the <b>Coding &amp; Billing Agent</b> "
         "reads the doctor's note (or the ambient-listening transcript), picks the diagnosis and procedure codes, and "
         "builds the claim. A claim waits if its prior authorization is not approved yet.")
    ready = [a for a in sorted(ss.appts, key=lambda a: (a["date"], a["time"])) if a["bucket"] == "active" and a["status"] == "Scheduled"]
    if not ready:
        st.info("No verified patients yet. Run the insurance check in step 2 first.")
    else:
        l, r = st.columns([1, 1.3], gap="large")
        with l:
            k = st.selectbox("Patient visit", range(len(ready)),
                             format_func=lambda n: f"{ready[n]['first'].title()} {ready[n]['last'].title()} · {M.cpt[ready[n]['cpt']]['description']} · {ready[n]['date']}")
            a = ready[k]
            note = st.text_area("Doctor's note or transcript (made up, you can edit it)", data.VISIT_NOTES.get(a["cpt"], ""),
                                height=170, key=f"note{a['appt_id']}")
            if st.button("Visit done: create the claim", type="primary", width="stretch"):
                with st.spinner("Reading the note..."):
                    coding = agents.code_note(note, a["cpt"], M, ss.use_claude)
                ss.n_claim += 1
                claim = agents.build_claim(a, coding, M, ss.n_claim)
                claim["coding"] = coding
                ss.claims = [x for x in ss.claims if x["appt_id"] != a["appt_id"]] + [claim]
                st.rerun()
        with r:
            mine = next((x for x in ss.claims if x["appt_id"] == a["appt_id"]), None)
            if not mine:
                st.caption("The codes and the claim appear here after you press **Visit done**.")
            else:
                cd = mine["coding"]
                for w in cd["warnings"]:
                    st.warning(w)
                st.markdown("**Diagnosis codes (ICD-10)**")
                st.dataframe(pd.DataFrame([{"Code": d["code"], "Meaning": M.icd[d["code"]]["description"], "Found in note": d["evidence"]}
                                           for d in cd["diagnoses"]]), hide_index=True, width="stretch")
                st.markdown("**Services billed (CPT)**")
                st.dataframe(pd.DataFrame([{"Code": x["cpt"], "Service": x["description"], "Charge": x["charge"], "Patient pays": x["patient"],
                                            "Insurer pays": x["plan_pays"]} for x in mine["lines"]]), hide_index=True, width="stretch",
                             column_config={n: st.column_config.NumberColumn(format="$%.2f") for n in ["Charge", "Patient pays", "Insurer pays"]})
                st.caption(cd["source"])
    if ss.claims:
        st.markdown("#### Claims")
        for cl in ss.claims:
            au = next((x for x in ss.auth if x["appt_id"] == cl["appt_id"] and x["status"] == "Approved"), None)
            cl["auth_number"] = au["auth_number"] if au else ""
            hold = agents.claim_hold(cl, ss.auth)
            with st.container(border=True):
                l, r = st.columns([4, 1], vertical_alignment="center")
                badge = ":blue-badge[Submitted]" if cl["status"] == "Submitted" else (":orange-badge[Waiting]" if hold else ":green-badge[Ready]")
                l.markdown(f"**{cl['first'].title()} {cl['last'].title()}** · {cl['payer']} · total {money(cl['total_charge'])} · "
                           f"patient pays {money(cl['patient_total'])} {badge}" + (f"  \n{hold}" if hold and cl["status"] != "Submitted" else ""))
                with l.expander("Technical view: 837P claim file"):
                    st.code(x12.build_837p(cl, int(cl["claim_id"][3:])), language=None)
                if cl["status"] != "Submitted" and r.button("Submit claim", key=f"sub{cl['claim_id']}", type="primary",
                                                            width="stretch", disabled=bool(hold)):
                    cl["status"] = "Submitted"
                    st.rerun()

# ---------------------------------------------------------------- agents
with t_agents:
    what("Each agent has one job and hands its result to the next. Rules and the insurer's answer decide coverage and "
         "routing, so every decision can be explained. AI reads the doctor's notes. People approve fixes, authorizations and claims.")
    cols = st.columns(3)
    for n, (name, step, job) in enumerate(agents.AGENT_CARDS):
        with cols[n % 3].container(border=True, height="stretch"):
            st.markdown(f"**{name}**")
            st.caption(step)
            st.write(job)
    ss.use_claude = st.toggle("Use Claude (AI) to read doctor's notes", value=ss.use_claude, disabled=not agents.has_key(),
                              help="Needs the Anthropic key app resource. Without it, keyword rules read the notes.")
    with st.expander("Master data used by the agents"):
        st.caption(f"Source: {source}")
        tbl = st.selectbox("Table", data.TABLES)
        st.dataframe(pd.DataFrame(tables[tbl]), hide_index=True, width="stretch")
