// The Visit Ready Clinic page. The page's buttons and the assistant share these methods.
import { ClinicData } from "./clinic-data.js";

const WINDOW_LABELS = {today: "Today", tomorrow: "Tomorrow", this_week: "This week", next_week: "Next week", all: "Next 2 weeks"};
const STATUS_LABELS = {ready: "Ready", waiting: "Waiting on plan", needs_person: "Needs a person"};
const PA_LABELS = {not_started: "Not started", drafted: "Drafted", submitted: "Submitted", approved: "Approved", denied: "Denied"};

/**
 * The page object: schedule, clearance results, prior authorizations, estimates, ROI.
 */
export class App {
  static page = null;

  /**
   * :param today: YYYY-MM-DD; today in the visitor's time zone when not given.
   */
  constructor(today = ClinicData.todayIso()) {
    this.today = today;
    const built = ClinicData.build(today);
    this.appointments = built.appointments;
    this.priorAuth = built.priorAuth;
    this.settings = {...ClinicData.DEFAULT_SETTINGS};
    this.roiInputs = {...ClinicData.DEFAULT_ROI};
    this.window = "all";
    this.benefits = undefined;
    this.results = {};
    this.estimates = {};
    this.lastRun = null;
    this.version = 0;
  }

  visitIds() {
    return ClinicData.APPOINTMENT_SEEDS.map((a) => a.id);
  }

  appt(visitId) {
    return this.appointments.find((a) => a.id === visitId);
  }

  /**
   * The health plan site's address, resolved against this page.
   */
  planSite() {
    return new URL(ClinicData.PLAN_SITE, document.baseURI || globalThis.location?.href).href;
  }

  /**
   * Visits in a window, with each one's latest check.
   */
  visitsIn(window) {
    return this.appointments.filter((a) => ClinicData.inWindow(a, window, this.today)).map((a) => ({
      id: a.id, patient: a.patient, date: a.date, time: a.time, cpt: a.cpt, planId: a.planId,
      check: this.results[a.id] || null, priorAuth: this.priorAuth[a.id] || null, estimateSent: this.estimates[a.id] || null,
    }));
  }

  /**
   * Counts by status for a set of checks.
   */
  static counts(checks) {
    return {
      ready: checks.filter((c) => c.status === "ready").length,
      waiting: checks.filter((c) => c.status === "waiting").length,
      needsPerson: checks.filter((c) => c.status === "needs_person").length,
    };
  }

  /**
   * A fresh copy of what the page shows.
   *
   * :param window: today, tomorrow, this_week, next_week or all (next 2 weeks).
   */
  getState(window = "all") {
    const visits = this.visitsIn(window);
    return JSON.parse(JSON.stringify({
      clinic: ClinicData.CLINIC,
      today: this.today,
      window,
      version: this.version,
      settings: this.settings,
      lastRun: this.lastRun,
      summary: this.lastRun ? App.counts(visits.filter((v) => v.check).map((v) => v.check)) : null,
      visits,
      rules: ClinicData.RULES,
      healthPlanPage: this.planSite(),
      facts: [
        "All patients are synthetic. The clinic keeps patient details; only the plan id, procedure code and deductible owed go to the health plan.",
        "The schedule covers today and the next 14 days. Clearance reads the health plan's public benefit API and applies the rule codes.",
        "Prior authorization submissions and cost estimates are simulated in this demo: nothing leaves the browser.",
      ],
    }));
  }

  /**
   * Read the health plan's public benefit API.
   */
  async readBenefits() {
    if (this.settings.simulateOutage) {
      return null;
    }
    try {
      const response = await fetch(new URL("api/benefits.json", this.planSite()).href, {cache: "no-store"});
      return response.ok ? await response.json() : null;
    } catch {
      return null;
    }
  }

  updateSettings(args) {
    if (args.highCostThreshold !== undefined) {
      this.settings.highCostThreshold = args.highCostThreshold;
    }
    if (args.simulateOutage !== undefined) {
      this.settings.simulateOutage = args.simulateOutage;
    }
    this.version += 1;
    this.render();
    return {ok: true, settings: {...this.settings}, version: this.version, note: "Run clearance again to apply the new settings."};
  }

  /**
   * Check one visit again with the benefits already read.
   */
  recheck(visitId) {
    if (this.benefits !== undefined) {
      this.results[visitId] = ClinicData.clear(this.appt(visitId), this.benefits, this.settings, this.priorAuth[visitId], this.today);
    }
  }

  /**
   * Check every appointment in the next two weeks against the health plan's rules.
   *
   * :param window: Which visits to report back; all are checked.
   */
  async runClearance(window = "all") {
    this.benefits = await this.readBenefits();
    for (const appt of this.appointments) {
      this.recheck(appt.id);
    }
    const all = Object.values(this.results);
    this.lastRun = {at: new Date().toISOString(), planApi: this.benefits ? "reachable" : "unreachable", ...App.counts(all)};
    this.version += 1;
    this.render();
    const checks = this.visitsIn(window).map((v) => v.check);
    return {ok: true, version: this.version, window, summary: {planApi: this.lastRun.planApi, ...App.counts(checks)},
      checks: JSON.parse(JSON.stringify(checks))};
  }

  getVisitCheck(visitId) {
    const appt = this.appt(visitId);
    if (!appt) {
      return {ok: false, reason: `No visit ${visitId}.`};
    }
    if (!this.results[visitId]) {
      return {ok: false, reason: "Clearance has not run yet. Run clearance first."};
    }
    return {ok: true, visit: {id: appt.id, date: appt.date, time: appt.time, cpt: appt.cpt, planId: appt.planId},
      check: JSON.parse(JSON.stringify(this.results[visitId])), priorAuth: JSON.parse(JSON.stringify(this.priorAuth[visitId] || null)),
      estimateSent: this.estimates[visitId] || null, version: this.version};
  }

  /**
   * Whether a prior authorization step can happen for a visit, without doing it.
   *
   * :param visitId: The visit.
   * :param from: The PA statuses this step starts from.
   * :return: {ok, appt, check, pa} or {ok: false, reason}.
   */
  checkPriorAuthStep(visitId, from) {
    const appt = this.appt(visitId);
    const check = this.results[visitId];
    if (!appt) {
      return {ok: false, reason: `No visit ${visitId}.`};
    }
    if (!check) {
      return {ok: false, reason: "Clearance has not run for this visit. Run clearance first."};
    }
    if (!check.priorAuth) {
      return {ok: false, reason: `${visitId} does not need prior authorization on its plan.`};
    }
    const pa = this.priorAuth[visitId] || {status: "not_started"};
    if (!from.includes(pa.status)) {
      return {ok: false, reason: `Prior authorization for ${visitId} is ${PA_LABELS[pa.status].toLowerCase()}, so this step doesn't apply.`};
    }
    return {ok: true, appt, check, pa};
  }

  /**
   * Draft the prior authorization request packet: what to send, by when.
   */
  preparePriorAuth(args) {
    const step = this.checkPriorAuthStep(args.visitId, ["not_started", "drafted"]);
    if (!step.ok) {
      return step;
    }
    const packet = {
      visitId: step.appt.id, planId: step.appt.planId, cpt: step.appt.cpt, service: step.check.service,
      visitDate: step.appt.date, submitBy: step.check.priorAuth.submitBy, decisionDays: step.check.priorAuth.turnaroundDays,
      documents: step.check.priorAuth.documents.map((d) => ({document: d, attached: false})),
      urgent: step.check.priorAuth.submitBy < this.today,
    };
    this.priorAuth[args.visitId] = {status: "drafted", authNumber: null, submittedOn: null, packet};
    this.recheck(args.visitId);
    this.version += 1;
    this.render();
    return {ok: true, version: this.version, packet};
  }

  checkSubmit(args) {
    const step = this.checkPriorAuthStep(args.visitId, ["drafted"]);
    if (!step.ok) {
      return step.reason.includes("not started") ? {ok: false, reason: "Draft the request first."} : step;
    }
    if (args.expectedVersion !== this.version) {
      return {ok: false, reason: `The page changed (version ${this.version}). Read it again first.`};
    }
    return step;
  }

  /**
   * Send the drafted request to the plan's provider portal (simulated).
   */
  submitPriorAuth(args) {
    const step = this.checkSubmit(args);
    if (!step.ok) {
      return step;
    }
    step.pa.status = "submitted";
    step.pa.submittedOn = this.today;
    this.recheck(args.visitId);
    this.version += 1;
    this.render();
    return {ok: true, version: this.version, visitId: args.visitId, submittedOn: this.today,
      expectedDecision: this.results[args.visitId].priorAuth.expectedDecision, channel: "Maple Care provider portal (simulated)",
      nextStep: this.results[args.visitId].codes.map((c) => c.nextStep).join(" ")};
  }

  /**
   * Record the plan's decision on a submitted request.
   */
  recordPriorAuthDecision(args) {
    const step = this.checkPriorAuthStep(args.visitId, ["submitted"]);
    if (!step.ok) {
      return step;
    }
    if (args.decision === "approved" && !args.authNumber) {
      return {ok: false, reason: "An approval needs the plan's authorization number."};
    }
    step.pa.status = args.decision;
    step.pa.authNumber = args.decision === "approved" ? args.authNumber : null;
    this.recheck(args.visitId);
    this.version += 1;
    this.render();
    return {ok: true, version: this.version, visitId: args.visitId, priorAuth: {...step.pa, packet: undefined},
      check: JSON.parse(JSON.stringify(this.results[args.visitId]))};
  }

  checkEstimate(args) {
    const appt = this.appt(args.visitId);
    const check = this.results[args.visitId];
    if (!appt) {
      return {ok: false, reason: `No visit ${args.visitId}.`};
    }
    if (args.expectedVersion !== this.version) {
      return {ok: false, reason: `The page changed (version ${this.version}). Read it again first.`};
    }
    if (!check) {
      return {ok: false, reason: "Clearance has not run for this visit."};
    }
    if (check.patientCost === null) {
      return {ok: false, reason: "This visit has no cost estimate: resolve its other flags first."};
    }
    if (this.estimates[args.visitId]) {
      return {ok: false, reason: "An estimate was already sent for this visit."};
    }
    return {ok: true, appt, check};
  }

  /**
   * Send the patient a cost estimate through the patient portal (simulated).
   */
  sendCostEstimate(args) {
    const ok = this.checkEstimate(args);
    if (!ok.ok) {
      return ok;
    }
    const sent = {estimate: ok.check.patientCost, basis: ok.check.basis, channel: "patient portal (simulated)", sentAt: new Date().toISOString()};
    this.estimates[args.visitId] = sent;
    this.version += 1;
    this.render();
    return {ok: true, visitId: args.visitId, version: this.version, ...sent};
  }

  /**
   * The yearly ROI for a clinic, from the page's assumptions and any overrides.
   */
  estimateRoi(overrides = {}) {
    const inputs = {...this.roiInputs, ...overrides};
    const all = Object.values(this.results);
    const share = all.length ? all.filter((c) => c.status === "ready").length / all.length : 0.5;
    return {ok: true, inputs, basis: all.length ? "auto-cleared share from the latest clearance run" : "no clearance run yet: assumes 50% auto-cleared",
      ...ClinicData.roi(inputs, share)};
  }

  setRoiInputs(values) {
    this.roiInputs = {...this.roiInputs, ...values};
    this.render();
  }

  // ---- Drawing -------------------------------------------------------------------------

  static cell(row, text, className) {
    const td = document.createElement("td");
    td.textContent = text;
    if (className) {
      td.setAttribute("class", className);
    }
    row.appendChild(td);
    return td;
  }

  static button(parent, label, handler) {
    const b = document.createElement("button");
    b.setAttribute("type", "button");
    b.setAttribute("class", "small");
    b.textContent = label;
    b.addEventListener("click", handler);
    parent.appendChild(b);
  }

  static money(n) {
    return `$${Number(n).toLocaleString("en-US")}`;
  }

  render() {
    const summary = document.querySelector("#summary");
    const visits = this.visitsIn(this.window);
    if (summary) {
      const c = App.counts(visits.filter((v) => v.check).map((v) => v.check));
      summary.textContent = this.lastRun
        ? `${WINDOW_LABELS[this.window]}: ${visits.length} visits. ${c.ready} ready, ${c.waiting} waiting on the plan, ${c.needsPerson} need a person. Health plan API ${this.lastRun.planApi}.`
        : `${WINDOW_LABELS[this.window]}: ${visits.length} visits. Clearance has not run yet.`;
    }
    for (const w of ClinicData.WINDOWS) {
      document.querySelector(`#win-${w}`)?.setAttribute("aria-pressed", String(w === this.window));
    }
    this.renderSchedule(visits);
    this.renderPriorAuth();
    this.renderRoi();
  }

  renderSchedule(visits) {
    const body = document.querySelector("#schedule-body");
    if (!body) {
      return;
    }
    body.textContent = "";
    for (const v of visits) {
      const check = v.check;
      const row = document.createElement("tr");
      App.cell(row, v.date);
      App.cell(row, v.time);
      App.cell(row, v.id);
      App.cell(row, v.patient);
      App.cell(row, v.planId);
      App.cell(row, check?.service || v.cpt);
      App.cell(row, check ? STATUS_LABELS[check.status] : "Not checked", check ? `st-${check.status}` : "");
      App.cell(row, check?.codes.map((c) => `${c.code}: ${c.nextStep}`).join(" ") || (check ? "None" : ""), "wrap");
      App.cell(row, check?.patientCost == null ? "" : `$${check.patientCost.toFixed(2)}`);
      const actions = App.cell(row, v.estimateSent ? "Estimate sent" : "");
      if (check?.patientCost != null && !v.estimateSent && check.codes.some((c) => c.code === "EST1")) {
        App.button(actions, "Send estimate", () => {
          if (globalThis.confirm && !globalThis.confirm(`Send ${v.id}'s patient an estimate of $${check.patientCost.toFixed(2)}? It cannot be unsent.`)) {
            return;
          }
          this.sendCostEstimate({visitId: v.id, expectedVersion: this.version});
        });
      }
      body.appendChild(row);
    }
  }

  renderPriorAuth() {
    const body = document.querySelector("#pa-body");
    if (!body) {
      return;
    }
    body.textContent = "";
    const cases = this.appointments.filter((a) => this.results[a.id]?.priorAuth);
    for (const a of cases) {
      const info = this.results[a.id].priorAuth;
      const pa = this.priorAuth[a.id];
      const row = document.createElement("tr");
      App.cell(row, a.id);
      App.cell(row, a.date);
      App.cell(row, this.results[a.id].service);
      App.cell(row, PA_LABELS[info.status] + (info.authNumber ? ` (${info.authNumber})` : ""), `pa-${info.status}`);
      App.cell(row, info.status === "submitted" ? `Decision by ${info.expectedDecision}` : (["approved", "denied"].includes(info.status) ? "" : `Send by ${info.submitBy}`));
      App.cell(row, info.documents.join("; "), "wrap");
      const actions = App.cell(row, "");
      if (["not_started", "drafted"].includes(info.status) && !pa?.packet) {
        App.button(actions, "Draft request", () => this.preparePriorAuth({visitId: a.id}));
      }
      if (info.status === "drafted") {
        App.button(actions, "Submit to plan", () => {
          if (globalThis.confirm && !globalThis.confirm(`Submit the prior authorization request for ${a.id} to Maple Care (simulated)? It cannot be withdrawn here.`)) {
            return;
          }
          this.submitPriorAuth({visitId: a.id, expectedVersion: this.version});
        });
      }
      if (info.status === "submitted") {
        App.button(actions, "Approved", () => {
          const number = globalThis.prompt ? globalThis.prompt("Authorization number from the plan:") : null;
          if (number) {
            this.recordPriorAuthDecision({visitId: a.id, decision: "approved", authNumber: number});
          }
        });
        App.button(actions, "Denied", () => this.recordPriorAuthDecision({visitId: a.id, decision: "denied"}));
      }
      body.appendChild(row);
    }
    const empty = document.querySelector("#pa-empty");
    if (empty) {
      empty.textContent = cases.length ? "" : "Run clearance to see which visits need prior authorization.";
    }
  }

  renderRoi() {
    const out = document.querySelector("#roi-out");
    if (!out) {
      return;
    }
    const r = this.estimateRoi();
    out.textContent = "";
    const rows = [
      ["Visits a year", r.visitsPerYear.toLocaleString("en-US")],
      ["Cleared with no person", `${r.autoClearedPct}%`],
      ["Staff hours saved a year", r.staffHoursSaved.toLocaleString("en-US")],
      ["Staff cost saved", App.money(r.staffSavings)],
      ["Denials avoided a year", r.denialsAvoided.toLocaleString("en-US")],
      ["Denial rework saved", App.money(r.reworkSavings)],
      ["Total saved a year", App.money(r.totalSavings)],
      ["Return on platform cost", r.roiMultiple === null ? "n/a" : `${r.roiMultiple}×`],
      ["Payback", r.paybackMonths === null ? "n/a" : `${r.paybackMonths} months`],
    ];
    for (const [label, value] of rows) {
      const row = document.createElement("tr");
      App.cell(row, label);
      App.cell(row, value, "num");
      out.appendChild(row);
    }
    const note = document.querySelector("#roi-basis");
    if (note) {
      note.textContent = `Auto-cleared share: ${r.basis}. Every input is an assumption: change it to match the clinic.`;
    }
  }

  /**
   * Wire the page's own controls.
   */
  static start() {
    App.page = new App();
    const on = (selector, event, handler) => document.querySelector(selector)?.addEventListener(event, handler);
    on("#run-clearance", "click", () => App.page.runClearance());
    on("#threshold", "change", () => App.page.updateSettings({highCostThreshold: Number(document.querySelector("#threshold").value) || 0}));
    on("#outage", "change", () => App.page.updateSettings({simulateOutage: document.querySelector("#outage").checked}));
    for (const w of ClinicData.WINDOWS) {
      on(`#win-${w}`, "click", () => {
        App.page.window = w;
        App.page.render();
      });
    }
    for (const key of Object.keys(ClinicData.DEFAULT_ROI)) {
      const input = document.querySelector(`#roi-${key}`);
      if (input) {
        input.value = String(ClinicData.DEFAULT_ROI[key]);
        input.addEventListener("change", () => App.page.setRoiInputs({[key]: Number(input.value) || 0}));
      }
    }
    App.page.render();
  }
}

App.start();
