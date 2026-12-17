// Registers Cedar Hollow Health Plan's page operations with the agent runtime.
// Each action wraps a method on App.page, which uses the rules in plan-data.js.
import { App } from "./script.js";
import { PlanData } from "./plan-data.js";

/**
 * Describes the health plan page's operations as actions the agents can call.
 */
class SiteActions {
  /**
   * Register every site action.
   *
   * :param actions: The runtime registry facade.
   */
  static registerActions(actions) {
    actions.register(SiteActions.policiesAction());
    actions.register(SiteActions.checkAction());
    actions.register(SiteActions.submitAction());
  }

  /**
   * The shared input for a case: plan, procedure and the clinical facts the criteria use.
   *
   * :return: The JSON Schema properties.
   */
  static caseProperties() {
    return {
      planId: {type: "string", enum: PlanData.planIds(), description: "Plan id from website_get_plan_policies."},
      cpt: {type: "string", enum: PlanData.procedureCodes(), description: "Procedure code from website_get_plan_policies."},
      conservativeWeeks: {type: "integer", minimum: 0, maximum: 104, description: "Weeks of conservative therapy already tried, if stated."},
      mechanicalSymptoms: {type: "boolean", description: "True only if mechanical symptoms (such as locking) or red-flag signs were stated."},
    };
  }

  /**
   * The read of the public policy.
   *
   * :return: The action definition.
   */
  static policiesAction() {
    return {
      name: "get_plan_policies",
      description: "Read the plans (ids, names, copays and imaging coinsurance), each procedure code with the plans that need prior authorization and the public criteria, the demo requests submitted in this tab, and the page's facts. Call it before answering about plans, copays or prior authorization.",
      effect: "read",
      inputSchema: {type: "object", properties: {}, additionalProperties: false},
      execute: SiteActions.policies,
    };
  }

  /**
   * Return the policy and page state.
   *
   * :return: The state.
   */
  static policies() {
    return App.page.getState();
  }

  /**
   * The read that checks one case.
   *
   * :return: The action definition.
   */
  static checkAction() {
    return {
      name: "check_prior_auth",
      description: "Check whether a procedure needs prior authorization on a plan and, from the facts given, whether the public criteria look met. Reads only and decides nothing.",
      effect: "read",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["planId", "cpt"],
        properties: SiteActions.caseProperties(),
      },
      execute: SiteActions.check,
    };
  }

  /**
   * Run the check.
   *
   * :param args: The validated arguments.
   * :return: The result, or a refusal.
   */
  static check(args) {
    return App.page.checkPriorAuth(args);
  }

  /**
   * The irreversible demo request.
   *
   * :return: The action definition.
   */
  static submitAction() {
    return {
      name: "submit_prior_auth_request",
      description: "Submit a demo prior-authorization request for a procedure that needs one. Call it only when the visitor asks to submit. The clinical summary must contain no names, dates or ID numbers. The browser asks the visitor to confirm. Returns a reference and status, or ok false with a reason. A submitted request cannot be withdrawn.",
      effect: "irreversible",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["planId", "cpt", "clinicalSummary"],
        properties: {
          ...SiteActions.caseProperties(),
          clinicalSummary: {type: "string", minLength: 1, maxLength: 600, description: "Why the procedure is needed, with no names, dates or ID numbers."},
        },
      },
      execute: SiteActions.submit,
    };
  }

  /**
   * Submit through the page's own operation.
   *
   * :param args: The validated, confirmed arguments.
   * :return: The reference, or a refusal.
   */
  static submit(args) {
    return App.page.submitRequest(args);
  }
}

export const registerActions = SiteActions.registerActions;
