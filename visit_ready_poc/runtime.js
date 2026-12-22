/* Visit Ready runtime: runs the agent network in the browser. Synthetic data only.
   Agents: Eligibility (clinic) <-> Health Plan (payer) over X12 270/271, Scheduling, Prior Auth, Coding & Billing.
   Simplified X12 5010: real segment order and element positions, fewer segments. */
(function () {
  "use strict";

  // ------------------------------------------------------------ dates (local)
  const pad = n => String(n).padStart(2, "0");
  const iso = d => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
  const parseISO = s => { const [y, m, d] = s.split("-").map(Number); return new Date(y, m - 1, d); };
  const addDays = (d, n) => { const x = new Date(d); x.setDate(x.getDate() + n); return x; };
  const today = () => { const t = new Date(); t.setHours(0, 0, 0, 0); return t; };
  const WEEK = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

  // ------------------------------------------------------------ master data
  function seed(t) {
    t = t || today();
    const d = n => iso(addDays(t, n));
    const rows = (cols, list) => list.map(r => Object.fromEntries(cols.map((c, i) => [c, r[i]])));
    const plans = rows(["plan_id", "payer", "payer_id", "plan_name", "insurance_type", "deductible", "copay", "coinsurance_pct", "pa_turnaround_days"], [
      ["PPO_GOLD", "Cedar Health Plan", "CEDAR01", "Cedar PPO Gold", "PR", 500, 25, 20, 3],
      ["HMO_SILVER", "Maple Care", "MAPLE01", "Maple HMO Silver", "HM", 1500, 40, 30, 5],
      ["BASIC", "Birch Mutual", "BIRCH01", "Birch Basic", "C1", 1000, 30, 25, 4]]);
    const members = rows(["member_id", "first_name", "last_name", "plan_id", "coverage_start", "coverage_end", "deductible_met"], [
      ["M-001", "ASHA", "RAO", "PPO_GOLD", d(-200), d(165), 500],
      ["M-002", "DANIEL", "OKAFOR", "HMO_SILVER", d(-200), d(165), 200],
      ["M-003", "LENA", "FISCHER", "PPO_GOLD", d(-200), d(-1), 0],
      ["M-004", "RAVI", "MENON", "HMO_SILVER", d(-200), d(165), 1500],
      ["M-005", "MARIA", "SANTOS", "PPO_GOLD", d(-30), d(335), 0],
      ["M-006", "TOM", "BECKER", "BASIC", d(-200), d(165), 1000]]);
    const cpt = rows(["cpt", "description", "service_type", "specialty", "bookable", "keywords"], [
      ["99213", "Office visit, established patient, low complexity", "98", "Family Medicine", true, ""],
      ["99214", "Office visit, established patient, moderate complexity", "98", "Orthopedics", true, ""],
      ["71046", "Chest X-ray, 2 views", "4", "Radiology", true, ""],
      ["73721", "MRI of knee without contrast", "62", "Radiology", true, ""],
      ["97110", "Physical therapy, therapeutic exercises, 15 min", "PT", "Physical Therapy", true, ""],
      ["20610", "Injection or aspiration, major joint (knee)", "98", "Orthopedics", false, "injection|aspiration"]]);
    const allowed = { "99213": [110, 95, 100], "99214": [150, 140, 145], "71046": [90, 80, 85], "73721": [950, 820, 900], "97110": [60, 0, 65], "20610": [120, 110, 115] };
    const benefits = [];
    for (const [code, amts] of Object.entries(allowed))
      ["PPO_GOLD", "HMO_SILVER", "BASIC"].forEach((p, i) => benefits.push({
        plan_id: p, cpt: code, covered: !(p === "HMO_SILVER" && code === "97110"), pa_required: code === "73721",
        allowed_amount: amts[i], copay_applies: code === "99213" || code === "99214" }));
    const doctors = rows(["doctor_id", "name", "specialty", "npi", "networks", "days"], [
      ["D-01", "Dr. Meera Iyer", "Family Medicine", "1000000011", "PPO_GOLD|HMO_SILVER|BASIC", "Mon|Tue|Wed|Thu|Fri"],
      ["D-02", "Dr. Samuel Ortiz", "Orthopedics", "1000000029", "PPO_GOLD|HMO_SILVER", "Mon|Wed|Fri"],
      ["D-03", "Dr. Lina Park", "Radiology", "1000000037", "PPO_GOLD|HMO_SILVER|BASIC", "Mon|Tue|Wed|Thu|Fri"],
      ["D-04", "Dr. Omar Haddad", "Physical Therapy", "1000000045", "PPO_GOLD|BASIC", "Tue|Thu"]]);
    const icd = rows(["code", "description", "keywords", "replaces"], [
      ["R05.9", "Cough, unspecified", "cough", ""],
      ["J20.9", "Acute bronchitis, unspecified", "bronchitis", "R05.9"],
      ["I10", "Essential (primary) hypertension", "hypertension|high blood pressure", ""],
      ["E11.9", "Type 2 diabetes mellitus without complications", "type 2 diabetes", ""],
      ["M25.561", "Pain in right knee", "right knee pain", ""],
      ["M17.11", "Unilateral primary osteoarthritis, right knee", "osteoarthritis of the right knee|right knee osteoarthritis", "M25.561"],
      ["M54.50", "Low back pain, unspecified", "low back pain", ""]]);
    const pa_documents = rows(["cpt", "document"], [
      ["73721", "Clinical notes (last 60 days)"], ["73721", "6 weeks of conservative treatment documented"], ["73721", "Knee X-ray report"]]);
    return { plans, members, benefits, doctors, cpt_codes: cpt, icd10_codes: icd, pa_documents };
  }

  const SCENARIOS = [
    { name: "Cough, office visit", member_id: "M-001", payer_id: "CEDAR01", first: "ASHA", last: "RAO", cpt: "99213",
      note: "Established patient seen for cough for 10 days with low-grade fever. Lungs: scattered rhonchi, no wheeze. Assessment: acute bronchitis. Plan: supportive care and fluids, return if worse. Low complexity visit." },
    { name: "Knee MRI, needs prior authorization", member_id: "M-002", payer_id: "MAPLE01", first: "DANIEL", last: "OKAFOR", cpt: "73721",
      note: "MRI of the right knee without contrast performed. Indication: right knee pain for 4 months despite 6 weeks of physical therapy. Impression: findings consistent with osteoarthritis of the right knee, medial compartment." },
    { name: "Knee follow-up with injection", member_id: "M-005", payer_id: "CEDAR01", first: "MARIA", last: "SANTOS", cpt: "99214",
      note: "Established patient for right knee osteoarthritis follow-up; pain worse on stairs. Moderate complexity decision making. Procedure: corticosteroid injection into the right knee under sterile technique. Hypertension, stable on current medication." },
    { name: "Coverage ended", member_id: "M-003", payer_id: "CEDAR01", first: "LENA", last: "FISCHER", cpt: "99213", note: "" },
    { name: "Member not found", member_id: "M-999", payer_id: "CEDAR01", first: "SAM", last: "PATEL", cpt: "99213", note: "" },
    { name: "Physical therapy not covered", member_id: "M-004", payer_id: "MAPLE01", first: "RAVI", last: "MENON", cpt: "97110", note: "" }
  ];

  function index(t) {
    const m = { t };
    const by = (list, k) => Object.fromEntries(list.map(r => [r[k], r]));
    m.plans = by(t.plans, "plan_id"); m.planByPayer = by(t.plans, "payer_id"); m.members = by(t.members, "member_id");
    m.cpt = by(t.cpt_codes, "cpt"); m.icd = by(t.icd10_codes, "code");
    m.benefits = Object.fromEntries(t.benefits.map(b => [b.plan_id + "|" + b.cpt, b]));
    m.docs = {}; t.pa_documents.forEach(d => (m.docs[d.cpt] = m.docs[d.cpt] || []).push(d.document));
    return m;
  }

  // ------------------------------------------------------------ X12
  const seg = (...e) => { const p = e.map(x => (x == null ? "" : String(x))); while (p.length && p[p.length - 1] === "") p.pop(); return p.join("*") + "~"; };
  const segments = txt => txt.replace(/\n/g, "").split("~").map(s => s.trim()).filter(Boolean).map(s => s.split("*"));
  const stamp = () => { const n = new Date(); return { d8: iso(n).replace(/-/g, ""), d6: iso(n).replace(/-/g, "").slice(2), hm: pad(n.getHours()) + pad(n.getMinutes()) }; };

  function envelope(body, kind, version, sender, receiver, ctl) {
    const s = stamp(), c9 = String(ctl).padStart(9, "0"), fg = { "270": "HS", "271": "HB", "837": "HC" }[kind];
    const st = [seg("ST", kind, "0001", version), ...body]; st.push(seg("SE", st.length + 1, "0001"));
    return [seg("ISA", "00", " ".repeat(10), "00", " ".repeat(10), "ZZ", sender.padEnd(15), "ZZ", receiver.padEnd(15), s.d6, s.hm, "^", "00501", c9, "0", "T", ":"),
      seg("GS", fg, sender, receiver, s.d8, s.hm, ctl, "X", version), ...st, seg("GE", 1, ctl), seg("IEA", 1, c9)].join("\n");
  }

  function build270(r, ctl) {
    const s = stamp();
    return envelope([seg("BHT", "0022", "13", r.trace, s.d8, s.hm), seg("HL", 1, "", 20, 1), seg("NM1", "PR", 2, r.payer.toUpperCase(), "", "", "", "", "PI", r.payer_id),
      seg("HL", 2, 1, 21, 1), seg("NM1", "1P", 2, "VISIT READY CLINIC", "", "", "", "", "XX", "1000000003"), seg("HL", 3, 2, 22, 0), seg("TRN", 1, r.trace, "9CLINIC001"),
      seg("NM1", "IL", 1, r.last.toUpperCase(), r.first.toUpperCase(), "", "", "", "MI", r.member_id), seg("DTP", "291", "D8", r.service_date.replace(/-/g, "")), seg("EQ", r.service_type)],
      "270", "005010X279A1", "CLINIC01", r.payer_id, ctl);
  }

  function parse270(txt) {
    const o = {};
    for (const s of segments(txt)) {
      if (s[0] === "NM1" && s[1] === "PR") o.payer_id = s[9] || "";
      else if (s[0] === "NM1" && s[1] === "IL") Object.assign(o, { last: s[3], first: s[4] || "", member_id: s[9] || "" });
      else if (s[0] === "DTP" && s[1] === "291") o.service_date = `${s[3].slice(0, 4)}-${s[3].slice(4, 6)}-${s[3].slice(6, 8)}`;
      else if (s[0] === "EQ") o.service_type = s[1];
      else if (s[0] === "TRN") o.trace = s[2];
    }
    return o;
  }

  function build271(req, member, plan, benefit, active, ctl) {
    const s = stamp(), stc = req.service_type, f2 = n => Number(n).toFixed(2);
    const body = [seg("BHT", "0022", "11", req.trace, s.d8, s.hm), seg("HL", 1, "", 20, 1), seg("NM1", "PR", 2, (plan ? plan.payer : "HEALTH PLAN").toUpperCase(), "", "", "", "", "PI", req.payer_id),
      seg("HL", 2, 1, 21, 1), seg("NM1", "1P", 2, "VISIT READY CLINIC", "", "", "", "", "XX", "1000000003"), seg("HL", 3, 2, 22, 0), seg("TRN", 2, req.trace, "9CLINIC001"),
      seg("NM1", "IL", 1, req.last, req.first, "", "", "", "MI", req.member_id)];
    if (!member) body.push(seg("AAA", "Y", "", "75", "C"));
    else {
      const it = plan.insurance_type, nm = plan.plan_name;
      body.push(seg("DTP", "291", "RD8", member.coverage_start.replace(/-/g, "") + "-" + member.coverage_end.replace(/-/g, "")));
      body.push(seg("EB", active ? "1" : "6", "IND", "30", it, nm));
      if (active) {
        body.push(seg("EB", "C", "IND", "30", it, "", "23", f2(plan.deductible)));
        body.push(seg("EB", "C", "IND", "30", it, "", "29", f2(Math.max(plan.deductible - member.deductible_met, 0))));
        if (benefit && benefit.covered) {
          body.push(seg("EB", "1", "IND", stc, it, nm, "", "", "", "", "", benefit.pa_required ? "Y" : "N", "Y"));
          if (benefit.copay_applies) body.push(seg("EB", "B", "IND", stc, it, "", "27", f2(plan.copay)));
          body.push(seg("EB", "A", "IND", stc, it, "", "", "", (plan.coinsurance_pct / 100).toFixed(2)));
        } else body.push(seg("EB", "I", "IND", stc, it));
      }
    }
    return envelope(body, "271", "005010X279A1", req.payer_id || "PAYER", "CLINIC01", ctl);
  }

  function parse271(txt, stc) {
    const o = { found: true, active: false, plan_name: "", coverage_start: "", coverage_end: "", covered: null, auth_required: false, in_network: null,
      deductible: null, deductible_remaining: null, copay: null, coinsurance_pct: null, errors: [] };
    for (const s of segments(txt)) {
      const e = i => s[i] || "";
      if (s[0] === "AAA") { o.found = false; o.errors.push({ "75": "Subscriber/insured not found", "72": "Invalid member ID" }[e(3)] || e(3)); }
      else if (s[0] === "DTP" && e(1) === "291" && e(2) === "RD8") {
        const [a, b] = e(3).split("-"); const f = x => `${x.slice(0, 4)}-${x.slice(4, 6)}-${x.slice(6)}`;
        o.coverage_start = f(a); o.coverage_end = f(b);
      } else if (s[0] === "EB") {
        const code = e(1), st = e(3);
        if (st === "30" && (code === "1" || code === "6")) { o.active = code === "1"; o.plan_name = e(5); }
        else if (code === "C" && e(6) === "23") o.deductible = +e(7);
        else if (code === "C" && e(6) === "29") o.deductible_remaining = +e(7);
        else if (st === stc && code === "1") { o.covered = true; o.auth_required = e(11) === "Y"; o.in_network = e(12) === "Y"; }
        else if (st === stc && code === "I") o.covered = false;
        else if (st === stc && code === "B") o.copay = +e(7);
        else if (st === stc && code === "A") o.coinsurance_pct = Math.round(+e(8) * 100);
      }
    }
    return o;
  }

  function build837(c, ctl) {
    const s = stamp(), dt = c.service_date.replace(/-/g, "");
    const hi = c.diagnoses.map((d, i) => (i ? "ABF:" : "ABK:") + d.code.replace(".", ""));
    const ptr = Array.from({ length: Math.min(c.diagnoses.length, 4) }, (_, i) => i + 1).join(":");
    const body = [seg("BHT", "0019", "00", c.claim_id, s.d8, s.hm, "CH"), seg("NM1", "85", 2, "VISIT READY CLINIC", "", "", "", "", "XX", "1000000003"),
      seg("NM1", "IL", 1, c.last, c.first, "", "", "", "MI", c.member_id), seg("NM1", "PR", 2, c.payer.toUpperCase(), "", "", "", "", "PI", c.payer_id),
      seg("CLM", c.claim_id, c.total_charge.toFixed(2), "", "", "11:B:1", "Y", "A", "Y", "Y")];
    if (c.auth_number) body.push(seg("REF", "G1", c.auth_number));
    if (hi.length) body.push(seg("HI", ...hi));
    body.push(seg("NM1", "82", 1, c.doctor_last, c.doctor_first, "", "", "", "XX", c.doctor_npi));
    c.lines.forEach((l, i) => body.push(seg("LX", i + 1), seg("SV1", "HC:" + l.cpt, l.charge.toFixed(2), "UN", l.units, "", "", ptr), seg("DTP", "472", "D8", dt)));
    return envelope(body, "837", "005010X222A1", "CLINIC01", c.payer_id, ctl);
  }

  // ------------------------------------------------------------ agents
  function HealthPlanAgent(m) {
    return {
      name: "Health Plan Agent",
      receive270(x270) {
        const req = parse270(x270), plan = m.planByPayer[req.payer_id], member = m.members[req.member_id];
        if (!plan || !member || member.plan_id !== plan.plan_id) return build271(req, null, plan, null, false, 1);
        const code = req.service_type === "98" ? "99213" : (m.t.cpt_codes.find(c => c.service_type === req.service_type) || {}).cpt;
        const active = member.coverage_start <= req.service_date && req.service_date <= member.coverage_end;
        return build271(req, member, plan, m.benefits[plan.plan_id + "|" + code], active, 1);
      }
    };
  }

  let ctl = 0;
  function eligibility(m, payer, r) {
    ctl += 1;
    const plan = m.planByPayer[r.payer_id], stc = m.cpt[r.cpt].service_type;
    const trace = "VR" + iso(today()).replace(/-/g, "").slice(4) + String(ctl).padStart(4, "0");
    const x270 = build270({ ...r, payer: plan.payer, service_type: stc, trace }, ctl);
    const x271 = payer.receive270(x270);
    return { x270, x271, service_type: stc, plan, parsed: parse271(x271, stc) };
  }

  function schedule(m, cpt, el, preferred, booked) {
    const p = el.parsed, plan = el.plan, desc = m.cpt[cpt].description;
    if (!p.found) return { booked: false, reason: "The health plan could not find this member (271 AAA*75). Ask the patient for their current insurance card. Nothing booked." };
    if (!p.active) return { booked: false, reason: `Coverage is not active (271 EB*6, ended ${p.coverage_end}). Ask about new insurance or self-pay. Nothing booked.` };
    if (p.covered === false) return { booked: false, reason: `${desc} is not covered by ${plan.plan_name} (271 EB*I). Offer self-pay or another service. Nothing booked.` };
    const spec = m.cpt[cpt].specialty;
    const docs = m.t.doctors.filter(d => d.specialty === spec && d.networks.split("|").includes(plan.plan_id));
    if (!docs.length) return { booked: false, reason: `No in-network ${spec} doctor for ${plan.plan_name}.` };
    let earliest = parseISO(preferred) < today() ? today() : parseISO(preferred), note = "";
    if (p.auth_required) {
      const ready = addDays(today(), plan.pa_turnaround_days);
      if (ready > earliest) { earliest = ready; note = ` Booked after the plan's ${plan.pa_turnaround_days}-day prior-auth decision time.`; }
    }
    for (let off = 0; off < 60; off++) {
      const day = addDays(earliest, off), dayISO = iso(day);
      for (const slot of ["09:00", "11:00", "14:00", "16:00"])
        for (const d of docs)
          if (d.days.split("|").includes(WEEK[day.getDay()]) && !booked.has(`${d.doctor_id}|${dayISO}|${slot}`))
            return { booked: true, reason: `In-network ${spec} slot found.${note}`,
              appointment: { doctor_id: d.doctor_id, doctor: d.name, npi: d.npi, specialty: spec, date: dayISO, time: slot,
                status: p.auth_required ? "Booked, pending prior authorization" : "Booked" } };
    }
    return { booked: false, reason: "No free slot in the next 60 days." };
  }

  function priorAuth(m, appt, el) {
    if (!el.parsed.auth_required) return null;
    return { appt_id: appt.appt_id, patient: appt.patient, cpt: appt.cpt, service: m.cpt[appt.cpt].description, payer: el.plan.payer,
      visit_date: appt.date, documents: m.docs[appt.cpt] || [], send_by: iso(today()), status: "Pending approval", auth_number: "" };
  }

  const sentence = (note, word) => (note.split(/(?<=[.;])\s+/).find(s => s.toLowerCase().includes(word.toLowerCase())) || "").trim();

  function codeWithRules(m, note, cpt) {
    const low = note.toLowerCase(); let dx = [];
    for (const r of m.t.icd10_codes) {
      const hits = r.keywords.split("|").filter(k => k && low.includes(k));
      if (hits.length) { const first = hits.sort((a, b) => low.indexOf(a) - low.indexOf(b))[0]; dx.push({ code: r.code, evidence: sentence(note, first), at: low.indexOf(first) }); }
    }
    const replaced = new Set(dx.flatMap(d => m.icd[d.code].replaces.split("|").filter(Boolean)));
    dx = dx.filter(d => !replaced.has(d.code)).sort((a, b) => a.at - b.at).map(({ code, evidence }) => ({ code, evidence }));
    const px = [{ cpt, units: 1, evidence: "Scheduled service" }];
    for (const r of m.t.cpt_codes) {
      const hit = r.keywords.split("|").find(k => k && low.includes(k));
      if (hit && r.cpt !== cpt && !r.bookable) px.push({ cpt: r.cpt, units: 1, evidence: sentence(note, hit) });
    }
    return { source: "Rules: keyword match against the master code tables", diagnoses: dx, procedures: px, warnings: [] };
  }

  function codingPrompt(m, note, cpt) {
    return `Visit note:\n${note}\n\nScheduled service CPT: ${cpt}\n\nAllowed ICD-10 codes:\n` +
      m.t.icd10_codes.map(c => `${c.code}: ${c.description}`).join("\n") + "\n\nAllowed CPT codes:\n" +
      m.t.cpt_codes.map(c => `${c.cpt}: ${c.description}`).join("\n") +
      '\n\nYou are a careful medical coding assistant for a demo with synthetic notes. Choose codes only from the allowed lists and only when the note documents them. ' +
      'List the principal diagnosis first. Do not code a symptom when a related definitive diagnosis is documented. Return JSON only: ' +
      '{"diagnoses":[{"code":"...","evidence":"exact sentence from the note"}],"procedures":[{"cpt":"...","units":1,"evidence":"exact sentence from the note"}]}';
  }

  function validateCoding(m, raw, cpt) {
    const warnings = [], dx = [], px = [];
    for (const d of (raw && raw.diagnoses) || []) m.icd[d.code] ? dx.push({ code: d.code, evidence: String(d.evidence || "") }) : warnings.push(`Dropped unknown ICD-10 code ${d.code}`);
    for (const p of (raw && raw.procedures) || []) m.cpt[p.cpt] ? px.push({ cpt: p.cpt, units: Math.max(1, parseInt(p.units, 10) || 1), evidence: String(p.evidence || "") }) : warnings.push(`Dropped unknown CPT code ${p.cpt}`);
    if (!px.some(p => p.cpt === cpt)) px.unshift({ cpt, units: 1, evidence: "Scheduled service" });
    return { source: "Claude: codes limited to the master code tables", diagnoses: dx, procedures: px, warnings };
  }

  let claimNo = 0;
  function buildClaim(m, appt, coding, el) {
    const plan = el.plan; let remaining = el.parsed.deductible_remaining || 0; const coins = plan.coinsurance_pct / 100;
    const notes = [], lines = coding.procedures.map(p => {
      const b = m.benefits[plan.plan_id + "|" + p.cpt], allowed = b ? b.allowed_amount * p.units : 0; let pt;
      if (!b || !b.covered) { notes.push(`${p.cpt} is not covered by ${plan.plan_name}: patient responsibility.`); pt = allowed; }
      else if (b.copay_applies) pt = Math.min(plan.copay, allowed);
      else { const ded = Math.min(remaining, allowed); remaining -= ded; pt = ded + (allowed - ded) * coins; }
      pt = Math.round(pt * 100) / 100;
      return { cpt: p.cpt, description: m.cpt[p.cpt].description, units: p.units, charge: allowed, patient: pt, plan_pays: Math.round((allowed - pt) * 100) / 100, needs_auth: !!(b && b.pa_required) };
    });
    claimNo += 1;
    const c = { claim_id: "CLM" + String(claimNo).padStart(5, "0"), appt_id: appt.appt_id, member_id: appt.member_id, first: appt.first, last: appt.last,
      payer: plan.payer, payer_id: plan.payer_id, service_date: appt.date, doctor_npi: appt.npi,
      doctor_first: appt.doctor.replace("Dr. ", "").split(" ")[0].toUpperCase(), doctor_last: appt.doctor.split(" ").pop().toUpperCase(),
      diagnoses: coding.diagnoses.map(d => ({ code: d.code, description: m.icd[d.code].description })), lines,
      total_charge: lines.reduce((a, l) => a + l.charge, 0), patient_total: Math.round(lines.reduce((a, l) => a + l.patient, 0) * 100) / 100,
      notes, status: "Pending review", auth_number: "" };
    if (!c.diagnoses.length) notes.push("No diagnosis found in the note: a coder must add one before submitting.");
    return c;
  }

  function claimHold(c, authQueue) {
    if (!c.diagnoses.length) return "No diagnosis code.";
    for (const l of c.lines) if (l.needs_auth) {
      const a = authQueue.find(x => x.appt_id === c.appt_id);
      if (!a || a.status !== "Approved") return `${l.cpt} needs prior authorization, which is not approved yet.`;
    }
    return "";
  }

  // ------------------------------------------------------------ public API
  const master = index(seed());
  const payer = HealthPlanAgent(master);
  window.VisitReady = {
    master, scenarios: SCENARIOS, today: () => iso(today()), addDaysISO: (s, n) => iso(addDays(parseISO(s), n)),
    x12: { build270, parse270, build271, parse271, build837 },
    agents: {
      eligibility: r => eligibility(master, payer, r),
      healthPlan: payer,
      schedule: (cpt, el, preferred, booked) => schedule(master, cpt, el, preferred, booked),
      priorAuth: (appt, el) => priorAuth(master, appt, el),
      codeWithRules: (note, cpt) => codeWithRules(master, note, cpt),
      codingPrompt: (note, cpt) => codingPrompt(master, note, cpt),
      validateCoding: (raw, cpt) => validateCoding(master, raw, cpt),
      buildClaim: (appt, coding, el) => buildClaim(master, appt, coding, el),
      claimHold
    }
  };

  // Other agentic sites (or a test page) can call the Health Plan Agent: postMessage {type:"x12-270", body}.
  window.addEventListener("message", ev => {
    if (!ev.data || ev.data.type !== "x12-270" || typeof ev.data.body !== "string" || !ev.source) return;
    ev.source.postMessage({ type: "x12-271", body: payer.receive270(ev.data.body) }, ev.origin === "null" ? "*" : ev.origin);
  });
})();
