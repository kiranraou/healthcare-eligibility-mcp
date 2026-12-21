// Maple Care Health Plan page. The page object below is what the page's own form and the
// assistant's actions both call, so the rules live in one place (plan-data.js).
import { PlanData } from "./plan-data.js";

/**
 * The page: a benefit table and a coverage check with a cost estimate.
 */
export class App {
  static page = null;

  constructor() {
    this.checks = [];
  }

  /**
   * Everything the page shows: plans, benefits and the checks made in this tab.
   *
   * :return: The page state.
   */
  getState() {
    return {...PlanData.benefits(), checksThisTab: this.checks.slice(-10),
      facts: [
        "All plans, prices and rules on this site are synthetic demo data.",
        "This site answers plan-level questions only: it never needs or stores a patient's name or member ID.",
        "The public benefit API is api/benefits.json on this site.",
      ]};
  }

  /**
   * Check a service on a plan and estimate the patient's cost.
   *
   * :param args: planId, cpt and optional deductibleRemaining.
   * :return: The result from PlanData.checkService.
   */
  checkService(args) {
    const result = PlanData.checkService(args);
    if (result.ok) {
      this.checks.push({planId: result.planId, cpt: result.cpt, patientCost: result.patientCost});
    }
    this.render(result);
    return result;
  }

  /**
   * Draw the benefit table and the latest check result.
   *
   * :param result: The latest check, if any.
   */
  render(result) {
    const table = document.querySelector("#benefits-body");
    if (table && !table.dataset.drawn) {
      for (const row of PlanData.benefits().services) {
        const tr = document.createElement("tr");
        const cells = [PlanData.PLANS[row.planId].name, `${row.service} (${row.cpt})`,
          row.covered ? "Yes" : "No", row.priorAuthRequired ? "Yes" : "No",
          row.covered ? `$${row.allowedAmount}` : "–", row.copayApplies ? "Copay" : "Deductible + coinsurance"];
        for (const text of cells) {
          const td = document.createElement("td");
          td.textContent = text;
          tr.append(td);
        }
        table.append(tr);
      }
      table.dataset.drawn = "1";
    }
    const out = document.querySelector("#check-result");
    if (out && result) {
      out.textContent = result.ok
        ? `${result.planName} · ${result.service}: ${result.covered ? "covered" : "not covered"}`
          + `${result.priorAuthRequired ? ` · prior authorization required (decision in ${result.priorAuthTurnaroundDays} days; send: ${result.priorAuthDocuments.join("; ")})` : ""}`
          + `${result.patientCost === null ? "" : ` · patient pays about $${result.patientCost.toFixed(2)} (${result.basis})`}`
        : result.reason;
    }
  }

  /**
   * Wire the page's own form to the same operation the assistant uses.
   */
  static start() {
    App.page = new App();
    const form = document.querySelector("#check-form");
    const plan = document.querySelector("#check-plan");
    const service = document.querySelector("#check-service");
    if (plan && service && !plan.querySelector("option")) {
      for (const id of PlanData.planIds()) {
        plan.append(new Option(PlanData.PLANS[id].name, id));
      }
      for (const cpt of PlanData.serviceCodes()) {
        service.append(new Option(`${PlanData.SERVICES[cpt]} (${cpt})`, cpt));
      }
    }
    if (form) {
      form.addEventListener("submit", (event) => {
        event.preventDefault();
        const remaining = document.querySelector("#check-deductible").value;
        App.page.checkService({planId: plan.value, cpt: service.value,
          deductibleRemaining: remaining === "" ? undefined : Number(remaining)});
      });
    }
    App.page.render(null);
  }
}

App.start();
