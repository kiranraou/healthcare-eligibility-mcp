"""CareFlow AI agents: appointment to claim, the way a clinic's revenue cycle actually runs.

Step 1  Scheduling Agent        help desk books the visit with the patient's PCP on file or the doctor they ask for
Step 2  Eligibility Agent       each night, one X12 270 batch per payer for visits in the next 7 days
        Health Plan Agent       (payer side) answers with a 271 batch: active, inactive, not covered, doctor in or out
                                of network (EB12), the plan's PCP (2120C), or AAA rejections
        Triage Agent            sorts every rejection: fix it (RCM approves the resubmission), front desk calls
                                the patient, or RCM checks the payer portal by hand
        Prior Auth Agent        queues services the 271 says need authorization
Step 3  Coding & Billing Agent  after the visit, reads the note / ambient transcript, codes it, builds the claim

Rules and the 271 decide coverage, routing and holds. Claude (optional) only reads visit notes and may only use
codes from the master tables. People approve every fix, authorization and claim.
"""

from __future__ import annotations

import difflib
import json
import os
import sys
import random
import re
from datetime import date, timedelta

import x12

WINDOW_DAYS = 7  # payers answer eligibility for dates of service up to 7 days out
SLOTS = ["09:00", "10:00", "11:00", "14:00", "15:00", "16:00"]
WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
BUCKETS = ("active", "rejected", "inactive", "not_covered", "out_of_network")
PROBLEMS = ("rejected", "inactive", "not_covered", "out_of_network")  # buckets the Triage Agent works
ROUTE_FIX, ROUTE_DESK, ROUTE_PORTAL = "Agent fix, RCM approves", "Front desk calls patient", "RCM checks payer portal"

AGENT_CARDS = [
    ("Scheduling Agent", "Step 1 · Book visit", "Books the patient's PCP on file for primary care, or the doctor the patient asks for. The insurer, not the clinic, confirms the network in the 271. Visits more than 7 days out wait for the eligibility window."),
    ("Eligibility Agent", "Step 2 · Check insurance", "Each night builds one X12 270 batch per payer for visits in the next 7 days, sends it and reads the 271 batch. Also runs one real-time 270 for urgent visits and resubmissions."),
    ("Health Plan Agent", "Step 2 · Check insurance (insurer side)", "Answers each subscriber in the 270: coverage and benefits, or an AAA rejection (name, birth date, member ID, not found, date window)."),
    ("Triage Agent", "Step 3 · Fix problems", "Reads each rejection's reason code, compares the appointment with the registration record and routes it: fix and resubmit, front desk call, or payer portal check."),
    ("Prior Auth Agent", "Step 3 · Fix problems", "Queues services the 271 flags as needing authorization, with the documents the plan wants."),
    ("Coding & Billing Agent", "Step 4 · Visit & bill", "Reads the visit note or ambient transcript, picks ICD-10 and CPT codes from the master tables and builds the claim with an 837P preview."),
]


class Master:
    def __init__(self, tables: dict) -> None:
        self.t = tables
        self.plans = {p["plan_id"]: p for p in tables["plans"]}
        self.plan_by_payer = {p["payer_id"]: p for p in tables["plans"]}
        self.members = {m["member_id"]: m for m in tables["members"]}
        self.patients = {p["patient_id"]: p for p in tables["patients"]}
        self.benefits = {(b["plan_id"], b["cpt"]): b for b in tables["benefits"]}
        self.cpt = {c["cpt"]: c for c in tables["cpt_codes"]}
        self.icd = {c["code"]: c for c in tables["icd10_codes"]}
        self.doctors = {d["doctor_id"]: d for d in tables["doctors"]}
        self.doctor_by_npi = {d["npi"]: d for d in tables["doctors"]}
        self.docs: dict[str, list[str]] = {}
        for d in tables["pa_documents"]:
            self.docs.setdefault(d["cpt"], []).append(d["document"])


def in_window(appt_date: str, today: date) -> bool:
    return today <= date.fromisoformat(appt_date) <= today + timedelta(days=WINDOW_DAYS)


# ---------------------------------------------------------------- Step 1: scheduling


def provider_of(doctor: dict) -> dict:
    """A doctor as an X12 provider (NM1 last, first, NPI)."""
    parts = doctor["name"].replace("Dr. ", "").split()
    return {"npi": doctor["npi"], "first": parts[0], "last": " ".join(parts[1:])}


class SchedulingAgent:
    """Books like a help desk does: the doctor the patient asks for, else their PCP on file for primary care,
    else the first open slot in that specialty. It does not decide network status: the payer answers that in the 271."""

    def __init__(self, m: Master) -> None:
        self.m = m

    def choose_doctor(self, cpt: str, patient_id: str = "", doctor_id: str = "") -> tuple[list[dict], str]:
        spec = self.m.cpt[cpt]["specialty"]
        if doctor_id in self.m.doctors and self.m.doctors[doctor_id]["specialty"] == spec:
            return [self.m.doctors[doctor_id]], "requested by the patient"
        pcp = self.m.patients.get(patient_id, {}).get("pcp_doctor_id", "")
        if pcp in self.m.doctors and self.m.doctors[pcp]["specialty"] == spec:
            return [self.m.doctors[pcp]], "PCP on file"
        return [d for d in self.m.t["doctors"] if d["specialty"] == spec], f"first open {spec} slot"

    def book(self, cpt: str, preferred: str, booked: set, today: date, patient_id: str = "", doctor_id: str = "") -> dict:
        doctors, why = self.choose_doctor(cpt, patient_id, doctor_id)
        spec = self.m.cpt[cpt]["specialty"]
        if not doctors:
            return {"booked": False, "reason": f"No {spec} doctor at the clinic."}
        start = max(date.fromisoformat(preferred), today)
        for offset in range(60):
            day = start + timedelta(days=offset)
            for slot in SLOTS:
                for d in doctors:
                    if WEEKDAYS[day.weekday()] in d["days"].split("|") and (d["doctor_id"], day.isoformat(), slot) not in booked:
                        return {"booked": True, "doctor_id": d["doctor_id"], "doctor": d["name"], "npi": d["npi"],
                                "specialty": spec, "date": day.isoformat(), "time": slot, "why": why}
        return {"booked": False, "reason": "No free slot in the next 60 days."}


def new_appointment(appt_id: str, req: dict, slot: dict, m: Master) -> dict:
    return {"appt_id": appt_id, "patient_id": req["patient_id"], "first": req["first"].upper(), "last": req["last"].upper(),
            "dob": req["dob"], "member_id": req["member_id"], "payer_id": req["payer_id"], "cpt": req["cpt"],
            "service": m.cpt[req["cpt"]]["description"], "doctor_id": slot["doctor_id"], "doctor": slot["doctor"], "npi": slot["npi"],
            "specialty": slot["specialty"], "date": slot["date"], "time": slot["time"], "status": "Scheduled",
            "elig": None, "elig_status": "Not checked", "bucket": "", "trace": "", "checked_via": "", "encounter": False}


def generate_week(m: Master, today: date, extra: int = 50, rng_seed: int = 11) -> list[dict]:
    """The help desk's bookings: the named demo cases plus random visits over the next 10 days, some with typos."""
    rng, booked, out = random.Random(rng_seed), set(), []
    sched = SchedulingAgent(m)
    typed = {"P-007": {"last": "NIAR"}, "P-008": {"dob": "1975-12-30"}, "P-009": {"member_id": "M009"}}  # help desk typos
    named = [("P-001", "99213", 1), ("P-002", "73721", 2), ("P-005", "99214", 1), ("P-003", "99213", 3), ("P-004", "97110", 2),
             ("P-007", "99213", 1), ("P-008", "71046", 4), ("P-009", "99213", 2), ("P-010", "99213", 5), ("P-006", "99213", 9), ("P-011", "99213", 2)]
    named = [n for n in named if n[0] in m.patients]
    extra_patients = [p for p in m.t["patients"] if p["patient_id"] >= "P-100"]
    wanted = named + [(rng.choice(extra_patients)["patient_id"], rng.choice(["99213", "99213", "99213", "71046", "99214", "97110"]),
                       rng.randint(0, 10)) for _ in range(extra if extra_patients else 0)]
    for i, (pid, cpt, offset) in enumerate(wanted):
        p = m.patients[pid]
        req = {"patient_id": pid, "first": p["first_name"], "last": p["last_name"], "dob": p["dob"], "member_id": p["member_id"],
               "payer_id": p["payer_id"], "cpt": cpt}
        req.update(typed.get(pid, {}))
        if pid >= "P-100":
            r = rng.random()
            if r < 0.06:  # swapped letters in the last name
                n = req["last"]
                k = rng.randint(0, max(len(n) - 2, 0))
                req["last"] = n[:k] + n[k + 1:k + 2] + n[k:k + 1] + n[k + 2:]
            elif r < 0.10:  # wrong day of birth
                req["dob"] = req["dob"][:8] + f"{(int(req['dob'][8:]) % 28) + 1:02d}"
            elif r < 0.13:  # member ID typed without the dash
                req["member_id"] = req["member_id"].replace("-", "")
        slot = sched.book(cpt, (today + timedelta(days=offset)).isoformat(), booked, today, patient_id=pid)
        if slot["booked"]:
            booked.add((slot["doctor_id"], slot["date"], slot["time"]))
            out.append(new_appointment(f"A-{1001 + i}", req, slot, m))
    return out


# ---------------------------------------------------------------- Step 2: eligibility


class HealthPlanAgent:
    """Payer side: checks each subscriber in a 270 against the plan's roster."""

    def __init__(self, m: Master, today: date) -> None:
        self.m, self.today = m, today

    def decide(self, req: dict, payer_id: str) -> list[str]:
        sd = date.fromisoformat(req["service_date"])
        if not (self.today - timedelta(days=1) <= sd <= self.today + timedelta(days=WINDOW_DAYS)):
            return x12.subscriber_271(req, reject="62")
        if not re.fullmatch(r"M-\d{3,}", req.get("member_id", "")):
            return x12.subscriber_271(req, reject="72")
        mem = self.m.members.get(req["member_id"])
        plan = self.m.plans.get(mem["plan_id"]) if mem else None
        if not mem or plan["payer_id"] != payer_id:
            return x12.subscriber_271(req, reject="75")
        if (req["first"].upper(), req["last"].upper()) != (mem["first_name"].upper(), mem["last_name"].upper()):
            return x12.subscriber_271(req, reject="73")
        if req.get("dob") != mem["dob"]:
            return x12.subscriber_271(req, reject="71")
        cpts = [c for c, row in self.m.cpt.items() if row["service_type"] == req["service_type"]]
        code = "99213" if req["service_type"] == "98" else (cpts[0] if cpts else "")
        active = mem["coverage_start"] <= req["service_date"] <= mem["coverage_end"]
        doc = self.m.doctor_by_npi.get((req.get("provider") or {}).get("npi", ""))
        in_network = bool(doc) and plan["plan_id"] in doc["networks"].split("|")  # the payer's own network directory
        pcp_doc = self.m.doctor_by_npi.get(mem.get("pcp_npi", ""))
        return x12.subscriber_271(req, member=mem, plan=plan, benefit=self.m.benefits.get((plan["plan_id"], code)), active=active,
                                  in_network=in_network, pcp=provider_of(pcp_doc) if pcp_doc else None)

    def respond(self, x270: str, control: int = 1) -> str:
        req = x12.parse_270(x270)
        payer = self.m.plan_by_payer[req["payer_id"]]
        blocks = [self.decide(s, req["payer_id"]) for s in req["subscribers"]]
        return x12.build_271(blocks, payer["payer"], req["payer_id"], "R" + str(control), control,
                             providers=[s.get("provider") for s in req["subscribers"]])


def status_of(r: dict) -> tuple[str, str]:
    """(label, bucket) for a parsed 271 result."""
    if r["rejected"]:
        return f"Rejected: {r['reject_reason']} (AAA {r['reject_code']})", "rejected"
    if not r["active"]:
        return f"Inactive: coverage ended {r['coverage_end']}", "inactive"
    if r["covered"] is False:
        return "Active, service not covered", "not_covered"
    if r["in_network"] is False:
        return "Active, doctor out of network", "out_of_network"
    if r["auth_required"]:
        return "Active, prior auth required", "active"
    return "Active", "active"


class EligibilityAgent:
    def __init__(self, m: Master, payer_agent: HealthPlanAgent) -> None:
        self.m, self.payer, self.control = m, payer_agent, 0

    def _request(self, a: dict) -> dict:
        doc = self.m.doctors.get(a["doctor_id"]) or {"name": a["doctor"], "npi": a["npi"]}
        return {"trace": a["trace"], "member_id": a["member_id"], "first": a["first"], "last": a["last"], "dob": a["dob"],
                "service_date": a["date"], "service_type": self.m.cpt[a["cpt"]]["service_type"], "provider": provider_of(doc)}

    def _send(self, appts: list[dict], payer_id: str, via: str) -> dict:
        self.control += 1
        payer = self.m.plan_by_payer[payer_id]
        for i, a in enumerate(appts, 1):
            a["trace"] = f"T{self.control:04d}{i:05d}"
        ref = f"B{date.today().strftime('%m%d')}{self.control:03d}"
        x270 = x12.build_270([self._request(a) for a in appts], payer["payer"], payer_id, ref, self.control)
        x271 = self.payer.respond(x270, self.control)
        results = x12.parse_271(x271)
        for a in appts:
            r = results.get(a["trace"])
            a["elig"], a["checked_via"] = r, via
            a["elig_status"], a["bucket"] = status_of(r)
        counts = {b: sum(a["bucket"] == b for a in appts) for b in BUCKETS}
        return {"ref": ref, "payer": payer["payer"], "payer_id": payer_id, "x270": x270, "x271": x271, "sent": len(appts),
                "via": via, "appt_ids": [a["appt_id"] for a in appts], **counts}

    def run_batch(self, appts: list[dict], today: date) -> list[dict]:
        """One 270 file per payer for every unchecked visit in the next 7 days."""
        due = [a for a in appts if a["elig"] is None and a["status"] == "Scheduled" and in_window(a["date"], today)]
        batches = []
        for payer_id in sorted({a["payer_id"] for a in due}):
            if payer_id in self.m.plan_by_payer:
                batches.append(self._send([a for a in due if a["payer_id"] == payer_id], payer_id, "Batch 270"))
        return batches

    def check_one(self, appt: dict) -> dict:
        """Real-time 270 for one visit: urgent or same-day visits, and resubmissions after a fix."""
        return self._send([appt], appt["payer_id"], "Real-time 270")


class TriageAgent:
    """Reads a rejected, inactive or not-covered 271 and decides who works it."""

    def __init__(self, m: Master) -> None:
        self.m = m

    def triage(self, a: dict) -> dict:
        r, reg = a["elig"], self.m.patients.get(a["patient_id"], {})
        phone = reg.get("phone", "")
        item = {"appt_id": a["appt_id"], "patient": f"{a['first'].title()} {a['last'].title()}", "phone": phone,
                "visit": f"{a['date']} {a['time']}", "reason": a["elig_status"], "fix": {}, "status": "Open", "outcome": ""}
        code = r.get("reject_code", "")
        if code == "73":
            typed, card = f"{a['first']} {a['last']}", f"{reg.get('first_name', '')} {reg.get('last_name', '')}"
            if reg and typed != card:
                sim = difflib.SequenceMatcher(None, typed, card).ratio()
                item.update(route=ROUTE_FIX, fix={"first": reg["first_name"], "last": reg["last_name"]},
                            finding=f"Name on the appointment '{typed}' differs from the registration record '{card}' ({sim:.0%} similar, likely a typo).",
                            action=f"Correct the name to '{card}' and resend a real-time 270.")
            else:
                item.update(route=ROUTE_DESK, finding="The name matches the registration record but not the payer's.",
                            action=f"Call {phone}: confirm the exact name on the insurance card (married name, suffix).")
        elif code == "71":
            if reg and a["dob"] != reg.get("dob"):
                item.update(route=ROUTE_FIX, fix={"dob": reg["dob"]},
                            finding=f"Birth date on the appointment {a['dob']} differs from the registration record {reg['dob']}.",
                            action=f"Correct the birth date to {reg['dob']} and resend a real-time 270.")
            else:
                item.update(route=ROUTE_DESK, finding="The birth date matches registration but not the payer's records.",
                            action=f"Call {phone}: confirm the birth date and the subscriber on the card.")
        elif code == "72":
            if reg and re.fullmatch(r"M-\d{3,}", reg.get("member_id", "")) and reg["member_id"] != a["member_id"]:
                item.update(route=ROUTE_FIX, fix={"member_id": reg["member_id"]},
                            finding=f"Member ID '{a['member_id']}' is not in the payer's format; the registration record has '{reg['member_id']}'.",
                            action=f"Correct the member ID to {reg['member_id']} and resend a real-time 270.")
            else:
                item.update(route=ROUTE_DESK, finding="The member ID is not valid and registration has no better one.",
                            action=f"Call {phone}: ask the patient to read the member ID from the front of the card.")
        elif code == "75":
            item.update(route=ROUTE_PORTAL, finding=f"The payer has no record of member ID {a['member_id']}. The patient may have changed plans or employers.",
                        action="Look the patient up on the payer portal by name and birth date. If not found, send to the front desk for the new card.")
        elif code == "62":
            item.update(route=ROUTE_DESK, finding="The visit date is outside the payer's 7-day inquiry window.",
                        action="No call needed: the nightly batch will check it once the visit is within 7 days.")
        elif a["bucket"] == "out_of_network":
            plan_name, spec = r["plan_name"], a["specialty"]
            pcp = self.m.doctor_by_npi.get(r.get("pcp_npi", ""))
            reg_pcp = self.m.doctors.get(reg.get("pcp_doctor_id", ""), {})
            if pcp and pcp["specialty"] == spec and pcp["npi"] != a["npi"]:
                stale = f" The clinic's registration record still lists {reg_pcp['name']} as PCP." if reg_pcp and reg_pcp["npi"] != pcp["npi"] else ""
                item.update(route=ROUTE_FIX, fix={"doctor_id": pcp["doctor_id"], "doctor": pcp["name"], "npi": pcp["npi"]},
                            finding=f"The insurer's 271 says {a['doctor']} (NPI {a['npi']}) is out of network for {plan_name}, "
                                    f"and lists the patient's PCP as {pcp['name']} (NPI {pcp['npi']}).{stale}",
                            action=f"Move the visit to {pcp['name']}, update the PCP on the registration record, and resend a real-time 270.")
            else:
                plan = self.m.plan_by_payer.get(a["payer_id"], {})
                options = [d["name"] for d in self.m.t["doctors"] if d["specialty"] == spec and plan.get("plan_id") in d["networks"].split("|")]
                item.update(route=ROUTE_DESK, finding=f"The insurer's 271 says {a['doctor']} (NPI {a['npi']}) is out of network for {plan_name}.",
                            action=f"Call {phone}: offer an in-network {spec} doctor ({', '.join(options) or 'none at this clinic'}), "
                                   "or explain the out-of-network cost before the visit.")
        elif a["bucket"] == "inactive":
            item.update(route=ROUTE_DESK, finding=f"Coverage ended {r['coverage_end']}.",
                        action=f"Call {phone} before the visit: ask for new insurance, or offer self-pay or rescheduling.")
        else:
            plan = self.m.plan_by_payer.get(a["payer_id"], {})
            b = self.m.benefits.get((plan.get("plan_id"), a["cpt"]), {})
            item.update(route=ROUTE_DESK, finding=f"{a['service']} is not covered by {r['plan_name']}.",
                        action=f"Call {phone}: self-pay estimate ${float(b.get('allowed_amount') or 0):,.2f} at the clinic rate, or offer another service.")
        return item


def apply_fix(m: Master, a: dict, fix: dict, booked: set, today: date) -> dict:
    """Apply an approved fix. A doctor change rebooks the visit with that doctor, on the same day if a slot is free."""
    if "doctor_id" in fix and fix["doctor_id"] != a["doctor_id"]:
        old = (a["doctor_id"], a["date"], a["time"])
        slot = SchedulingAgent(m).book(a["cpt"], a["date"], booked - {old}, today, doctor_id=fix["doctor_id"])
        if slot["booked"]:
            booked.discard(old)
            booked.add((slot["doctor_id"], slot["date"], slot["time"]))
            a.update(doctor_id=slot["doctor_id"], doctor=slot["doctor"], npi=slot["npi"], date=slot["date"], time=slot["time"])
        return a
    a.update(fix)
    return a


class PriorAuthAgent:
    def __init__(self, m: Master) -> None:
        self.m = m

    def request(self, a: dict, today: date) -> dict | None:
        if not a["elig"] or not a["elig"]["auth_required"]:
            return None
        plan = self.m.plan_by_payer[a["payer_id"]]
        decision = today + timedelta(days=int(plan["pa_turnaround_days"]))
        late = decision > date.fromisoformat(a["date"])
        return {"appt_id": a["appt_id"], "patient": f"{a['first'].title()} {a['last'].title()}", "cpt": a["cpt"], "service": a["service"],
                "payer": plan["payer"], "visit_date": a["date"], "decision_by": decision.isoformat(), "documents": self.m.docs.get(a["cpt"], []),
                "warning": "The plan's decision may come after the visit date: consider rescheduling." if late else "",
                "status": "Pending approval", "auth_number": ""}


# ---------------------------------------------------------------- Step 3: coding and billing


def _sentence(note: str, word: str) -> str:
    for s in re.split(r"(?<=[.;])\s+", note):
        if word.lower() in s.lower():
            return s.strip()
    return ""


def code_with_rules(note: str, cpt: str, m: Master) -> dict:
    low = note.lower()
    dx = []
    for code, row in m.icd.items():
        hits = [k for k in row["keywords"].split("|") if k and k in low]
        if hits:
            first = min(hits, key=low.index)
            dx.append({"code": code, "evidence": _sentence(note, first), "_at": low.index(first)})
    replaced = {r for d in dx for r in m.icd[d["code"]]["replaces"].split("|") if r}
    dx = [{"code": d["code"], "evidence": d["evidence"]} for d in sorted(dx, key=lambda d: d["_at"]) if d["code"] not in replaced]
    px = [{"cpt": cpt, "units": 1, "evidence": "Scheduled service"}]
    for code, row in m.cpt.items():
        hit = next((k for k in row["keywords"].split("|") if k and k in low), None)
        if hit and code != cpt and not row["bookable"]:
            px.append({"cpt": code, "units": 1, "evidence": _sentence(note, hit)})
    return {"source": "Rules (keyword match against the master code tables)", "diagnoses": dx, "procedures": px, "warnings": []}


def code_with_claude(note: str, cpt: str, m: Master, client=None) -> dict:
    import anthropic

    client = client or anthropic.Anthropic()
    icd_list = "\n".join(f"{c}: {r['description']}" for c, r in m.icd.items())
    cpt_list = "\n".join(f"{c}: {r['description']}" for c, r in m.cpt.items())
    prompt = (f"Visit note or transcript:\n{note}\n\nScheduled service CPT: {cpt}\n\nAllowed ICD-10 codes:\n{icd_list}\n\n"
              f"Allowed CPT codes:\n{cpt_list}\n\n"
              'Return JSON only: {"diagnoses":[{"code":"...","evidence":"exact sentence from the note"}],'
              '"procedures":[{"cpt":"...","units":1,"evidence":"exact sentence from the note"}]}. '
              "List the principal diagnosis first. Do not code a symptom when a related definitive diagnosis is documented.")
    request = dict(
        model=os.environ.get("VISIT_READY_MODEL", "claude-opus-5-5"), max_tokens=4000,
        system="You are a careful medical coding assistant for a demo with synthetic notes. Choose codes only from the "
               "allowed lists and only when the note documents them. Never invent codes.",
        messages=[{"role": "user", "content": prompt}], output_config={"effort": "medium"})
    try:  # server-side fallback re-runs a declined request on another model
        response = client.beta.messages.create(**request, betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    except anthropic.BadRequestError:
        response = client.messages.create(**request)  # some organizations don't accept the beta; try the plain request
    if response.stop_reason == "refusal":
        raise ValueError("model declined")
    text = "".join(b.text for b in response.content if b.type == "text")
    found = re.search(r"\{.*\}", text, re.S)
    raw = json.loads(found.group(0)) if found else {}
    warnings, dx, px = [], [], []
    for d in raw.get("diagnoses", []):
        if d.get("code") in m.icd:
            dx.append({"code": d["code"], "evidence": d.get("evidence", "")})
        else:
            warnings.append(f"Dropped unknown ICD-10 code {d.get('code')}")
    for p in raw.get("procedures", []):
        if p.get("cpt") in m.cpt:
            px.append({"cpt": p["cpt"], "units": int(p.get("units") or 1), "evidence": p.get("evidence", "")})
        else:
            warnings.append(f"Dropped unknown CPT code {p.get('cpt')}")
    if not any(p["cpt"] == cpt for p in px):
        px.insert(0, {"cpt": cpt, "units": 1, "evidence": "Scheduled service"})
    return {"source": "Claude (codes limited to the master code tables)", "diagnoses": dx, "procedures": px, "warnings": warnings}


LAST_CLAUDE_ERROR = ""  # shown on The agents tab, not in the billing screen


def code_note(note: str, cpt: str, m: Master, use_claude: bool, client=None) -> dict:
    if use_claude:
        try:
            return code_with_claude(note, cpt, m, client)
        except Exception as err:  # noqa: BLE001 - fall back to rules so billing still works
            global LAST_CLAUDE_ERROR
            LAST_CLAUDE_ERROR = f"{type(err).__name__}: {getattr(err, 'message', None) or err}"[:400]
            print(f"Claude coding failed, rules used instead: {LAST_CLAUDE_ERROR}", file=sys.stderr)
            return code_with_rules(note, cpt, m)
    return code_with_rules(note, cpt, m)


def build_claim(a: dict, coding: dict, m: Master, claim_no: int) -> dict:
    plan, r = m.plan_by_payer[a["payer_id"]], a["elig"]
    remaining = float(r["deductible_remaining"] or 0)
    coins = float(plan["coinsurance_pct"]) / 100
    lines, notes = [], []
    for proc in coding["procedures"]:
        b = m.benefits.get((plan["plan_id"], proc["cpt"]))
        allowed = float(b["allowed_amount"]) * proc["units"] if b else 0.0
        if not b or not b["covered"]:
            notes.append(f"{proc['cpt']} is not covered by {plan['plan_name']}: patient responsibility.")
            patient = allowed
        elif b["copay_applies"]:
            patient = min(float(plan["copay"]), allowed)
        else:
            ded = min(remaining, allowed)
            remaining -= ded
            patient = ded + (allowed - ded) * coins
        lines.append({"cpt": proc["cpt"], "description": m.cpt[proc["cpt"]]["description"], "units": proc["units"],
                      "charge": allowed, "patient": round(patient, 2), "plan_pays": round(allowed - patient, 2),
                      "needs_auth": bool(b and b["pa_required"])})
    claim = {"claim_id": f"CLM{claim_no:05d}", "appt_id": a["appt_id"], "member_id": a["member_id"], "first": a["first"],
             "last": a["last"], "payer": plan["payer"], "payer_id": plan["payer_id"], "service_date": a["date"],
             "doctor_npi": a["npi"], "doctor_first": a["doctor"].replace("Dr. ", "").split()[0].upper(),
             "doctor_last": a["doctor"].split()[-1].upper(),
             "diagnoses": [{"code": d["code"], "description": m.icd[d["code"]]["description"]} for d in coding["diagnoses"]],
             "lines": lines, "total_charge": round(sum(x["charge"] for x in lines), 2),
             "patient_total": round(sum(x["patient"] for x in lines), 2), "notes": notes, "status": "Pending review", "auth_number": ""}
    if not claim["diagnoses"]:
        notes.append("No diagnosis found in the note: a coder must add one before submitting.")
    return claim


def claim_hold(claim: dict, auth_queue: list[dict]) -> str:
    if not claim["diagnoses"]:
        return "No diagnosis code."
    for line in claim["lines"]:
        if line["needs_auth"]:
            item = next((x for x in auth_queue if x["appt_id"] == claim["appt_id"]), None)
            if not item or item["status"] != "Approved":
                return f"{line['cpt']} needs prior authorization, which is not approved yet."
    return ""


def has_key() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def simulate_bulk(m: Master, n: int, today: date, rng_seed: int = 3) -> list[dict]:
    """n visits over the next 7 days for a large-volume batch test (no slot booking), with the same typo rates."""
    rng, out = random.Random(rng_seed), []
    pats = [p for p in m.t["patients"] if p["payer_id"] in m.plan_by_payer]
    doc = m.t["doctors"][0]
    for i in range(n):
        p = rng.choice(pats)
        req = {"patient_id": p["patient_id"], "first": p["first_name"], "last": p["last_name"], "dob": p["dob"],
               "member_id": p["member_id"], "payer_id": p["payer_id"], "cpt": rng.choice(["99213", "99213", "71046", "99214", "97110", "73721"])}
        r = rng.random()
        if r < 0.03:
            req["last"] = req["last"][::-1].title().upper()
        elif r < 0.05:
            req["dob"] = req["dob"][:8] + f"{(int(req['dob'][8:]) % 28) + 1:02d}"
        elif r < 0.06:
            req["member_id"] = req["member_id"].replace("-", "")
        slot = {"doctor_id": doc["doctor_id"], "doctor": doc["name"], "npi": doc["npi"], "specialty": doc["specialty"],
                "date": (today + timedelta(days=rng.randint(0, WINDOW_DAYS))).isoformat(), "time": "09:00"}
        out.append(new_appointment(f"B-{i + 1:06d}", req, slot, m))
    return out
