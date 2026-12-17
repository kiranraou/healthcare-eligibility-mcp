// Cedar Hollow Health Plan's page: the public coverage policy, a prior-authorization check
// and a demo prior-authorization request. The page's own forms and the assistant
// (site-actions.js and site.js) call the same methods on App.page.
import { PlanData } from "./plan-data.js";

/**
 * Runs the health plan page and keeps submitted demo requests in page memory.
 */
export class App {
  /**
   * Facts that only the page's HTML holds, by topic, with the element id.
   */
  static FACTS = {
    demo: "demo-note",
    about: "about-note",
    requests: "request-help",
    privacy: "privacy-note",
  };

  /**
   * Text that looks like a patient identifier: a date, an ID-like number or an email.
   */
  static IDENTIFIER = /\b\d{1,2}[/-]\d{1,2}[/-]\d{2,4}\b|\b\d{6,}\b|@|\bMRN\b|\bSSN\b|\bDOB\b/i;

  /**
   * The page object, set once below.
   */
  static page = null;

  /**
   * Start with no submitted requests.
   */
  constructor() {
    this.requests = [];
  }

  /**
   * Collapse white space.
   *
   * :param text: The text.
   * :return: The trimmed text.
   */
  static plain(text) {
    return String(text ?? "").replace(/\s+/g, " ").trim();
  }

  /**
   * The page's data and state as plain JSON.
   *
   * :return: The state.
   */
  getState() {
    const facts = {};
    for (const [topic, id] of Object.entries(App.FACTS)) {
      const node = document.querySelector(`#${id}`);
      facts[topic] = node ? App.plain(node.textContent) : "";
    }
    return {
      ...PlanData.policies(),
      submittedRequests: structuredClone(this.requests),
      facts: facts,
    };
  }

  /**
   * Check prior authorization with the plan's public rules.
   *
   * :param args: planId, cpt and optional criteria facts.
   * :return: The result, or a refusal.
   */
  checkPriorAuth(args) {
    return PlanData.checkPriorAuth(args);
  }

  /**
   * The read-only check a request runs first.
   *
   * :param args: planId, cpt, conservativeWeeks, mechanicalSymptoms and clinicalSummary.
   * :return: {ok: true, ...details} or a refusal.
   */
  checkRequest(args) {
    const result = PlanData.checkPriorAuth(args);
    if (!result.ok) {
      return result;
    }
    if (!result.priorAuthRequired) {
      return PlanData.refusal(`${result.procedure} does not need prior authorization on ${result.plan}, so there is nothing to request.`, "cpt");
    }
    const summary = App.plain(args.clinicalSummary);
    if (summary.length < 20) {
      return PlanData.refusal("Give a short clinical summary (at least 20 characters) of why the procedure is needed.", "clinicalSummary");
    }
    if (App.IDENTIFIER.test(summary)) {
      return PlanData.refusal("Remove dates, ID numbers and emails from the summary: this demo takes no patient identifiers.", "clinicalSummary");
    }
    return {...result, clinicalSummary: summary};
  }

  /**
   * Submit a demo prior-authorization request. It cannot be withdrawn on this page.
   *
   * :param args: planId, cpt, conservativeWeeks, mechanicalSymptoms and clinicalSummary.
   * :return: The reference and status, or a refusal.
   */
  submitRequest(args) {
    const check = this.checkRequest(args);
    if (!check.ok) {
      return check;
    }
    const request = {
      reference: `PA-${String(this.requests.length + 1).padStart(4, "0")}`,
      plan: check.plan,
      cpt: check.cpt,
      procedure: check.procedure,
      status: check.criteriaLookMet === true ? "pended for clinical review (criteria look met)" : "pended for clinical review",
      submittedAt: new Date().toISOString(),
    };
    this.requests.push(request);
    this.render();
    return {ok: true, ...request};
  }

  /**
   * Make an element with text.
   *
   * :param tag: The tag.
   * :param text: The text.
   * :return: The element.
   */
  static element(tag, text) {
    const node = document.createElement(tag);
    node.textContent = text;
    return node;
  }

  /**
   * Read the shared form fields.
   *
   * :param prefix: "check" or "request".
   * :return: The arguments.
   */
  static formArgs(prefix) {
    const weeks = document.querySelector(`#${prefix}-weeks`).value;
    return {
      planId: document.querySelector(`#${prefix}-plan`).value,
      cpt: document.querySelector(`#${prefix}-cpt`).value,
      conservativeWeeks: weeks === "" ? undefined : Number.parseInt(weeks, 10),
      mechanicalSymptoms: Boolean(document.querySelector(`#${prefix}-mechanical`).checked),
    };
  }

  /**
   * Connect the forms and draw the policy table.
   */
  start() {
    document.querySelector("#check-form").addEventListener("submit", this.onCheck.bind(this));
    document.querySelector("#request-form").addEventListener("submit", this.onRequest.bind(this));
    const rows = [];
    for (const [cpt, procedure] of Object.entries(PlanData.PROCEDURES)) {
      const row = document.createElement("tr");
      const plans = procedure.priorAuthPlans.map((id) => PlanData.PLANS[id].name).join(", ") || "None";
      row.append(App.element("td", cpt), App.element("td", procedure.name), App.element("td", plans), App.element("td", procedure.criteria.join(" ") || "—"));
      rows.push(row);
    }
    document.querySelector("#policy-rows").replaceChildren(...rows);
    this.render();
  }

  /**
   * Redraw the submitted requests.
   */
  render() {
    const items = this.requests.map((request) =>
      App.element("li", `${request.reference}: ${request.procedure} (${request.cpt}) on ${request.plan}, ${request.status}`));
    document.querySelector("#request-list").replaceChildren(...items);
    document.querySelector("#no-requests").hidden = this.requests.length > 0;
  }

  /**
   * Run the check from the page's form.
   *
   * :param event: The submit event.
   */
  onCheck(event) {
    event.preventDefault?.();
    const result = this.checkPriorAuth(App.formArgs("check"));
    const met = result.criteriaLookMet === null ? "" : (result.criteriaLookMet ? " The public criteria look met." : " The public criteria do not look met yet.");
    document.querySelector("#check-result").textContent = result.ok
      ? `${result.procedure} on ${result.plan}: prior authorization ${result.priorAuthRequired ? "required" : "not required"}.${met}`
      : result.reason;
  }

  /**
   * Submit from the page's form, after the browser's own confirmation.
   *
   * :param event: The submit event.
   */
  onRequest(event) {
    event.preventDefault?.();
    const args = {...App.formArgs("request"), clinicalSummary: document.querySelector("#request-summary").value};
    const check = this.checkRequest(args);
    if (!check.ok) {
      document.querySelector("#request-status").textContent = check.reason;
      return;
    }
    if (typeof window !== "undefined" && !window.confirm(`Submit a demo prior-authorization request for ${check.procedure} on ${check.plan}?`)) {
      return;
    }
    const result = this.submitRequest(args);
    document.querySelector("#request-status").textContent = `Submitted ${result.reference}: ${result.status}.`;
  }
}

// Start only on the page, not in the action bridge's frame.
if (typeof document !== "undefined" && document.querySelector("#policy-rows")) {
  App.page = new App();
  App.page.start();
}
