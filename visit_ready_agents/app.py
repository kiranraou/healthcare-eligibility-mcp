"""CareFlow AI: agentic revenue cycle, appointment to claim, with six agents. Streamlit app for Databricks Apps.

Tabs: Overview · 1 Book visit · 2 Check insurance · 3 Fix problems · 4 Visit & bill · The agents
Run locally with:  streamlit run app.py   (uses the built-in synthetic master data)
"""

from __future__ import annotations

import json
import os
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import agents
import data
import hero
import store
import x12

HERE = os.path.dirname(os.path.abspath(__file__))
st.set_page_config(page_title="CareFlow AI", page_icon="🩺", layout="wide", initial_sidebar_state="collapsed")
st.markdown("""
<style>
.block-container {padding-top: 1.6rem; max-width: 1280px}
[data-testid="stSidebarCollapsedControl"] {display: none}
.eyebrow {color: #1557B0; font-weight: 600; font-size: .85rem; letter-spacing: .02em}
.title {font-size: 2.9rem; letter-spacing: -.02em; font-weight: 700; line-height: 1.08; margin: .2rem 0 .6rem; color: #14213D}
.sub {font-size: 1.08rem; color: #4A5568; max-width: 36rem; margin-bottom: .9rem}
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


@st.cache_resource
def get_store():
    return store.from_env()


def _max_num(ids, prefix: str, floor: int) -> int:
    nums = [int(i[len(prefix):]) for i in ids if i and i.startswith(prefix) and i[len(prefix):].isdigit()]
    return max(nums + [floor])


tables, source = get_master()
M = agents.Master(tables)
S = get_store()
today = date.today()
ss = st.session_state
if "appts" not in ss:
    S.flush(10)  # finish writes from an earlier page load before reading
    saved = S.load_all() if S.enabled else None
    appts = [store.appointment_from_row(r) for r in saved["appointments"]] if saved else []
    if not any(a["date"] >= today.isoformat() for a in appts):  # nothing saved yet, or only past visits
        if appts:
            S.reset()
        appts, saved = agents.generate_week(M, today), None
        S.save("appointments", [store.appointment_row(a) for a in appts])
        S.log("Scheduling Agent", "Loaded demo appointments", detail=f"{len(appts)} visits over the next 10 days")
    ss.appts = sorted(appts, key=lambda a: a["appt_id"])
    ss.rcm = sorted((json.loads(r["item_json"]) for r in saved["work_queue_items"]), key=lambda i: i["id"]) if saved else []
    ss.auth = sorted((json.loads(r["request_json"]) for r in saved["prior_auth_requests"]), key=lambda x: x["id"]) if saved else []
    ss.claims = sorted((json.loads(r["claim_json"]) for r in saved["claims"]), key=lambda c: c["claim_id"]) if saved else []
    ss.actions = sorted(saved["agent_actions"], key=lambda r: str(r["action_at"]))[-50:] if saved else []
    ss.batches = []
    ss.booked = {(a["doctor_id"], a["date"], a["time"]) for a in ss.appts}
    ss.n_appt = _max_num([a["appt_id"] for a in ss.appts], "A-", 2000)
    ss.n_claim = _max_num([c["claim_id"] for c in ss.claims], "CLM", 0)
    ss.n_auth = _max_num([x["auth_number"] for x in ss.auth], "PA-", 70000)
    ss.ctrl = len(saved["x12_files"]) // 2 if saved else 0
    ss.use_claude = agents.has_key()
APPT = {a["appt_id"]: a for a in ss.appts}


def log(actor: str, action: str, appt_id: str = "", detail: str = "") -> None:
    log_many([store.action_row(actor, action, appt_id, detail)])


def log_many(rows: list[dict]) -> None:
    ss.actions = (ss.actions + rows)[-50:]
    S.save("agent_actions", rows)


def save_appts(appts: list[dict]) -> None:
    S.save("appointments", [store.appointment_row(a) for a in appts])


def record_checks(batches: list[dict]) -> None:
    """Save the X12 files, every insurance answer and the updated appointments, then let triage and prior auth react."""
    by_id = {a["appt_id"]: a for a in ss.appts}
    checked = []
    for b in batches:
        appts = [by_id[i] for i in b["appt_ids"]]
        checked += appts
        S.save("x12_files", store.x12_rows(b))
        S.save("eligibility_checks", [store.check_row(a, b["ref"]) for a in appts])
        log("Eligibility Agent", f"Sent {b['via']} to {b['payer']}", appts[0]["appt_id"] if len(appts) == 1 else "",
            f"{b['sent']} patients: {b['active']} covered, {b['rejected']} rejected, {b['inactive']} ended, {b['not_covered']} not covered, {b.get('out_of_network', 0)} out of network")
    save_appts(checked)
    after_check(checked)


def eligibility_agent() -> agents.EligibilityAgent:
    el = agents.EligibilityAgent(M, agents.HealthPlanAgent(M, today))
    el.control = ss.ctrl
    return el


def after_check(checked: list[dict]) -> None:
    """Triage Agent and Prior Auth Agent react to new 271 results."""
    tri, pa = agents.TriageAgent(M), agents.PriorAuthAgent(M)
    items, reqs, acts = [], [], []
    for a in checked:
        open_item = next((i for i in ss.rcm if i["appt_id"] == a["appt_id"] and i["status"] == "Open"), None)
        if a["bucket"] in agents.PROBLEMS:
            item = tri.triage(a)
            if open_item:
                open_item.update(item)
                item = open_item
            else:
                item["id"] = f"WQ-{len(ss.rcm) + 1:03d}"
                ss.rcm.append(item)
            items.append(item)
            acts.append(store.action_row("Triage Agent", f"Routed to: {item['route']}", a["appt_id"], item["finding"]))
        elif open_item:
            open_item.update(status="Closed", outcome=f"Resent: {a['elig_status']}")
            items.append(open_item)
            acts.append(store.action_row("Triage Agent", "Closed work item", a["appt_id"], open_item["outcome"]))
        if a["bucket"] == "active" and not any(x["appt_id"] == a["appt_id"] for x in ss.auth):
            req = pa.request(a, today)
            if req:
                req["id"] = f"AQ-{len(ss.auth) + 1:03d}"
                ss.auth.append(req)
                reqs.append(req)
                acts.append(store.action_row("Prior Auth Agent", "Queued prior authorization", a["appt_id"], req["service"]))
    S.save("work_queue_items", [store.item_row(i) for i in items])
    S.save("prior_auth_requests", [store.auth_row(x) for x in reqs])
    log_many(acts)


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
    st.markdown('<div class="eyebrow">Agentic AI for the revenue cycle · demo with made-up data</div>'
                '<div class="title">CareFlow <span style="color:#1557B0">AI</span></div>'
                '<div class="sub">A team of six AI agents takes every patient from booking to a paid claim: they check '
                'insurance, fix rejections, queue approvals and bill the visit. Staff approve every important step.</div>',
                unsafe_allow_html=True)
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
    st.markdown("#### Try it in 2 minutes")
    st.markdown(
        "1. Open **2 · Check insurance** and press **Run tonight's insurance check**.\n"
        "2. Open **3 · Fix problems**: approve the fix for **Priya Niar** (the help desk misspelled Nair) and see her insurance turn verified. Approve the MRI authorization.\n"
        "3. Open **4 · Visit & bill**: pick Maria Santos, press **Visit done**, then **Submit claim**.\n"
        "4. Optional: in **1 · Book visit**, book a visit with a typo and tick *Urgent* to see an instant rejection.")
    st.caption(f"Master data: {source}. Saving work to Delta: {S.status.rstrip('.')}. "
               "All names, member IDs and insurers are made up. Not medical, coding or billing advice.")
    if st.button("Start the demo again", help="Clears the saved appointments, checks, queues and claims (the agent_actions audit log is kept)"):
        S.reset()
        for k in list(ss.keys()):
            del ss[k]
        st.rerun()

# ---------------------------------------------------------------- 1 book
with t_book:
    what("The patient calls the help desk. The <b>Scheduling Agent</b> books their <b>PCP on file</b> for primary care, or the doctor "
         "they ask for. That doctor's <b>NPI goes in the 270</b>, and the insurer's 271 says whether the doctor is in network and who "
         "the plan's PCP is. Insurers only confirm coverage for visits in the next 7 days, so later visits wait until then.")
    l, r = st.columns([1, 2], gap="large")
    with l:
        pats = tables["patients"]
        pi = st.selectbox("Patient", range(len(pats)),
                          format_func=lambda k: f"{pats[k]['first_name'].title()} {pats[k]['last_name'].title()} ({pats[k]['patient_id']})")
        p = pats[pi]
        cpts = [k for k, v in M.cpt.items() if v["bookable"]]
        cpt = st.selectbox("Service", cpts, format_func=lambda k: M.cpt[k]["description"])
        auto, why = agents.SchedulingAgent(M).choose_doctor(cpt, p["patient_id"])
        spec_docs = [d for d in tables["doctors"] if d["specialty"] == M.cpt[cpt]["specialty"]]
        auto_label = f"{auto[0]['name']} ({why})" if len(auto) == 1 else f"First available ({why})"
        doc_pick = st.selectbox("Doctor", [""] + [d["doctor_id"] for d in spec_docs],
                                format_func=lambda k: auto_label if not k else f"{M.doctors[k]['name']} · NPI {M.doctors[k]['npi']}",
                                help="Default is the PCP on file for primary care. The insurer confirms the network in the 271.")
        with st.form("book"):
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
            slot = agents.SchedulingAgent(M).book(cpt, when.isoformat(), ss.booked, today, patient_id=p["patient_id"], doctor_id=doc_pick)
            if not slot["booked"]:
                st.warning(slot["reason"])
            else:
                ss.n_appt += 1
                a = agents.new_appointment(f"A-{ss.n_appt}", {"patient_id": p["patient_id"], "first": first.strip(), "last": last.strip(),
                                           "dob": dob.strip(), "member_id": member.strip(), "payer_id": p["payer_id"], "cpt": cpt}, slot, M)
                ss.appts.append(a)
                ss.booked.add((a["doctor_id"], a["date"], a["time"]))
                save_appts([a])
                log("Scheduling Agent", "Booked visit", a["appt_id"], f"{a['service']} with {a['doctor']} on {a['date']} {a['time']}")
                msg = f"Booked {a['appt_id']} with {a['doctor']} ({slot['why']}) on {a['date']} at {a['time']}."
                if urgent and agents.in_window(a["date"], today):
                    el = eligibility_agent()
                    ss.batches.insert(0, el.check_one(a))
                    ss.ctrl = el.control
                    record_checks(ss.batches[:1])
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
               show == "Has a problem" and a["bucket"] not in agents.PROBLEMS:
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
        ss.batches = new + ss.batches
        record_checks(new)
        st.rerun()
    checked = [a for a in ss.appts if a["elig"]]
    if not checked:
        st.info(f"{len(due)} visits are waiting to be checked.")
    else:
        k = st.columns(5)
        k[0].metric("Covered", sum(a["bucket"] == "active" for a in checked))
        k[1].metric("Rejected (typo or not found)", sum(a["bucket"] == "rejected" for a in checked))
        k[2].metric("Coverage ended", sum(a["bucket"] == "inactive" for a in checked))
        k[3].metric("Service not covered", sum(a["bucket"] == "not_covered" for a in checked))
        k[4].metric("Doctor out of network", sum(a["bucket"] == "out_of_network" for a in checked))
        network = {True: "In network", False: "Out of network", None: "–"}
        st.dataframe(pd.DataFrame([{"Date": a["date"], "Patient": f"{a['first'].title()} {a['last'].title()}",
                                    "Doctor (NPI sent in 270)": f"{a['doctor']} ({a['npi']})",
                                    "Insurer": M.plan_by_payer[a["payer_id"]]["payer"], "Answer": a["elig_status"],
                                    "Network (271)": network[a["elig"].get("in_network")],
                                    "Plan's PCP (271)": a["elig"].get("pcp_name") or "–",
                                    "Copay": cash(a["elig"]["copay"]), "Deductible left": cash(a["elig"]["deductible_remaining"])} for a in checked]),
                     hide_index=True, width="stretch", height=380)
        if ss.batches:
            with st.expander("Technical view: the X12 files sent and received"):
                st.dataframe(pd.DataFrame([{"File": b["ref"], "Type": b["via"], "Insurer": b["payer"], "Patients": b["sent"],
                                            "Covered": b["active"], "Rejected": b["rejected"], "Ended": b["inactive"], "Not covered": b["not_covered"], "Out of network": b.get("out_of_network", 0)}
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
    what("The <b>Triage Agent</b> reads each problem 271 and compares it with the registration record. It can fix typos, and a "
         "doctor the 271 says is out of network when the 271 names the plan's PCP (you approve). Everything else goes to the right person. The <b>Prior Auth Agent</b> "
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
    if not ss.batches and not ss.rcm and not ss.auth:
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
                    S.save("prior_auth_requests", [store.auth_row(x)])
                    log("RCM staff", "Approved prior authorization", x["appt_id"], f"{x['service']} · {x['auth_number']}")
                    st.rerun()
                if r.button("Reject", key=f"pr{x['id']}", width="stretch"):
                    x["status"] = "Rejected by staff"
                    S.save("prior_auth_requests", [store.auth_row(x)])
                    log("RCM staff", "Rejected prior authorization", x["appt_id"], x["service"])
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
                        a = agents.apply_fix(M, APPT[i["appt_id"]], i["fix"], ss.booked, today)
                        log("RCM staff", "Approved agent fix", a["appt_id"], i["finding"])
                        el = eligibility_agent()
                        ss.batches.insert(0, el.check_one(a))
                        ss.ctrl = el.control
                        record_checks(ss.batches[:1])
                        st.rerun()
                    if r.button("Send to front desk", key=f"desk{i['id']}", width="stretch"):
                        i["route"] = agents.ROUTE_DESK
                        S.save("work_queue_items", [store.item_row(i)])
                        log("RCM staff", "Sent to front desk", i["appt_id"])
                        st.rerun()
                elif route == agents.ROUTE_PORTAL:
                    if r.button("Found on portal", key=f"pok{i['id']}", type="primary", width="stretch"):
                        i.update(status="Closed", outcome="Resolved by RCM on the insurer portal")
                        S.save("work_queue_items", [store.item_row(i)])
                        log("RCM staff", "Resolved on insurer portal", i["appt_id"])
                        st.rerun()
                    if r.button("Not found: call patient", key=f"pnf{i['id']}", width="stretch"):
                        i.update(route=agents.ROUTE_DESK, action=f"Call {i['phone']}: the insurer has no record. Ask for the new insurance card.")
                        S.save("work_queue_items", [store.item_row(i)])
                        log("RCM staff", "Not found on portal: sent to front desk", i["appt_id"])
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
                                save_appts([APPT[i["appt_id"]]])
                        S.save("work_queue_items", [store.item_row(i)])
                        log("Front desk", f"Call result: {outcome}", i["appt_id"])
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
                S.save("claims", [store.claim_row(claim)])
                log("Coding & Billing Agent", "Built claim", a["appt_id"],
                    f"{claim['claim_id']}: ICD-10 {', '.join(d['code'] for d in claim['diagnoses'])}; "
                    f"CPT {', '.join(x['cpt'] for x in claim['lines'])} ({coding['source']})")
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
                    S.save("claims", [store.claim_row(cl)])
                    log("Biller", "Submitted claim", cl["appt_id"], f"{cl['claim_id']} · total {cl['total_charge']:.2f}")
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
    if agents.LAST_CLAUDE_ERROR:
        st.caption(f"Claude could not read the last note, so the keyword rules coded it. Reason from the API: {agents.LAST_CLAUDE_ERROR}")
    st.markdown("**Agent activity log**")
    st.caption(f"Saving to Delta: {S.status}")
    if ss.actions:
        st.dataframe(pd.DataFrame([{"Time (UTC)": str(r["action_at"])[:19], "Who": r["actor"], "Action": r["action"], "Visit": r["appt_id"],
                                    "Detail": r["detail"]} for r in reversed(ss.actions)]), hide_index=True, width="stretch", height=300)
    else:
        st.caption("No activity yet.")
    with st.expander("Master data used by the agents"):
        st.caption(f"Source: {source}")
        tbl = st.selectbox("Table", data.TABLES)
        st.dataframe(pd.DataFrame(tables[tbl]), hide_index=True, width="stretch")
