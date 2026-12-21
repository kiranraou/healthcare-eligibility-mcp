// The Visit Ready Clinic page. The page's buttons and the assistant share these methods.
import { ClinicData } from "./clinic-data.js";

/**
 * The page object: schedule, clearance results, settings and sent estimates.
 */
export class App {
  static page = null;

  constructor() {
    this.settings = {...ClinicData.DEFAULT_SETTINGS};
    this.results = {};
    this.estimates = {};
    this.lastRun = null;
    this.version = 0;
  }

  /**
   * The appointment ids, for action schemas.
   *
   * :return: The ids.
   */
  visitIds() {
    return ClinicData.APPOINTMENTS.map((a) => a.id);
  }

  /**
   * The health plan site's address, resolved against this page.
   *
   * :return: The absolute URL, ending with a slash.
   */
  planSite() {
    return new URL(ClinicData.PLAN_SITE, document.baseURI || globalThis.location?.href).href;
  }

  /**
   * A fresh copy of what the page shows.
   *
   * :return: The state.
   */
  getState() {
    return JSON.parse(JSON.stringify({
      clinic: ClinicData.CLINIC,
      version: this.version,
      settings: this.settings,
      lastRun: this.lastRun,
      appointments: ClinicData.APPOINTMENTS.map((a) => ({
        id: a.id, patient: a.patient, date: a.date, time: a.time, cpt: a.cpt, planId: a.planId,
        authOnFile: a.authOnFile, check: this.results[a.id] || null, estimateSent: this.estimates[a.id] || null,
      })),
      rules: ClinicData.RULES,
      healthPlanPage: this.planSite(),
      facts: [
        "All patients are synthetic. The clinic keeps patient details; only the plan id and procedure code go to the health plan.",
        "Clearance reads the health plan's public benefit API and applies rules COV0 to COV5.",
        "Sending a cost estimate is simulated in this demo: nothing leaves the browser.",
      ],
    }));
  }

  /**
   * Read the health plan's public benefit API.
   *
   * :return: The JSON, or null when it cannot be read or the outage is simulated.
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

  /**
   * Change the clearance settings.
   *
   * :param args: {highCostThreshold?, simulateOutage?}.
   * :return: The new settings.
   */
  updateSettings(args) {
    if (args.highCostThreshold !== undefined) {
      this.settings.highCostThreshold = args.highCostThreshold;
    }
    if (args.simulateOutage !== undefined) {
      this.settings.simulateOutage = args.simulateOutage;
    }
    this.version += 1;
    this.render();
    return {ok: true, settings: {...this.settings}, version: this.version};
  }

  /**
   * Check every appointment against the health plan's rules.
   *
   * :return: The summary and every visit's check.
   */
  async runClearance() {
    const benefits = await this.readBenefits();
    for (const appt of ClinicData.APPOINTMENTS) {
      this.results[appt.id] = ClinicData.clear(appt, benefits, this.settings);
    }
    const checks = Object.values(this.results);
    this.lastRun = {
      planApi: benefits ? "reachable" : "unreachable",
      ready: checks.filter((c) => c.status === "ready").length,
      needsPerson: checks.filter((c) => c.status === "needs_person").length,
    };
    this.version += 1;
    this.render();
    return {ok: true, version: this.version, summary: this.lastRun, checks: JSON.parse(JSON.stringify(checks))};
  }

  /**
   * One visit's latest check.
   *
   * :param visitId: The visit id.
   * :return: The check, or a refusal.
   */
  getVisitCheck(visitId) {
    const appt = ClinicData.APPOINTMENTS.find((a) => a.id === visitId);
    if (!appt) {
      return {ok: false, reason: `No visit ${visitId}.`};
    }
    if (!this.results[visitId]) {
      return {ok: false, reason: "Clearance has not run yet. Run clearance first."};
    }
    return {ok: true, visit: {id: appt.id, date: appt.date, time: appt.time, cpt: appt.cpt, planId: appt.planId, authOnFile: appt.authOnFile},
      check: JSON.parse(JSON.stringify(this.results[visitId])), estimateSent: this.estimates[visitId] || null};
  }

  /**
   * Whether an estimate can be sent, without sending it.
   *
   * :param args: {visitId, expectedVersion}.
   * :return: {ok, appt, check} or {ok: false, reason}.
   */
  checkEstimate(args) {
    const appt = ClinicData.APPOINTMENTS.find((a) => a.id === args.visitId);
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
   *
   * :param args: {visitId, expectedVersion}.
   * :return: The sent estimate, or a refusal.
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
   * Redraw the schedule and summary.
   */
  render() {
    const body = document.querySelector("#schedule-body");
    const summary = document.querySelector("#summary");
    if (summary) {
      summary.textContent = this.lastRun
        ? `Health plan API ${this.lastRun.planApi}. ${this.lastRun.ready} ready, ${this.lastRun.needsPerson} need a person.`
        : "Clearance has not run yet.";
    }
    if (!body) {
      return;
    }
    body.textContent = "";
    for (const appt of ClinicData.APPOINTMENTS) {
      const check = this.results[appt.id];
      const row = document.createElement("tr");
      const cells = [
        appt.time, appt.id, appt.patient, appt.planId, check?.service || appt.cpt,
        check ? (check.status === "ready" ? "Ready" : "Needs a person") : "Not checked",
        check?.codes.map((c) => `${c.code}: ${c.action}`).join(" ") || (check ? "None" : ""),
        check?.patientCost === null || !check ? "" : `$${check.patientCost.toFixed(2)}`,
        this.estimates[appt.id] ? "Estimate sent" : "",
      ];
      for (const text of cells) {
        const cell = document.createElement("td");
        cell.textContent = text;
        row.appendChild(cell);
      }
      if (check) {
        row.setAttribute("class", check.status === "ready" ? "ok" : "flag");
      }
      body.appendChild(row);
    }
  }

  /**
   * Wire the page's own controls.
   */
  static start() {
    App.page = new App();
    const run = document.querySelector("#run-clearance");
    const threshold = document.querySelector("#threshold");
    const outage = document.querySelector("#outage");
    const estimateForm = document.querySelector("#estimate-form");
    if (run) {
      run.addEventListener("click", () => App.page.runClearance());
    }
    if (threshold) {
      threshold.addEventListener("change", () => App.page.updateSettings({highCostThreshold: Number(threshold.value) || 0}));
    }
    if (outage) {
      outage.addEventListener("change", () => App.page.updateSettings({simulateOutage: outage.checked}));
    }
    if (estimateForm) {
      estimateForm.addEventListener("submit", (event) => {
        event.preventDefault();
        const id = document.querySelector("#estimate-visit").value.trim().toUpperCase();
        const result = App.page.sendCostEstimate({visitId: id, expectedVersion: App.page.version});
        document.querySelector("#estimate-result").textContent = result.ok
          ? `Estimate of $${result.estimate.toFixed(2)} sent for ${id} (simulated).`
          : result.reason;
      });
    }
    App.page.render();
  }
}

App.start();
