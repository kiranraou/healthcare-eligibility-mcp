// Registers Maple Care Health Plan's page operations with the agent runtime.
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
    actions.register(SiteActions.benefitsAction());
    actions.register(SiteActions.checkAction());
  }

  /**
   * The read of the public benefit table.
   *
   * :return: The action definition.
   */
  static benefitsAction() {
    return {
      name: "get_plan_benefits",
      description: "Read Maple Care's demo plans (deductible, office copay, coinsurance) and, for each plan and service code, whether it is covered, needs prior authorization, its allowed amount and whether a copay applies. Changes nothing.",
      effect: "read",
      inputSchema: {type: "object", properties: {}, additionalProperties: false},
      execute: SiteActions.benefits,
    };
  }

  /**
   * Return the page state.
   *
   * :return: The state.
   */
  static benefits() {
    return App.page.getState();
  }

  /**
   * The read that checks a service and estimates the patient's cost.
   *
   * :return: The action definition.
   */
  static checkAction() {
    return {
      name: "check_service",
      description: "Check one service code on one plan: covered or not, prior authorization required or not, and the patient's estimated cost given the deductible they still owe. Reads only and decides nothing.",
      effect: "read",
      inputSchema: SiteActions.checkSchema(),
      execute: SiteActions.check,
    };
  }

  /**
   * The input schema shared by the page action and the bridge.
   *
   * :return: The JSON Schema.
   */
  static checkSchema() {
    return {
      type: "object",
      additionalProperties: false,
      required: ["planId", "cpt"],
      properties: {
        planId: {type: "string", enum: PlanData.planIds(), description: "Plan id, such as HMO_SILVER."},
        cpt: {type: "string", enum: PlanData.serviceCodes(), description: "Service code, such as 73721."},
        deductibleRemaining: {type: "number", minimum: 0, maximum: 1500, description: "USD the patient still owes toward the deductible, if known."},
      },
    };
  }

  /**
   * Run the check.
   *
   * :param args: The validated arguments.
   * :return: The result, or a refusal.
   */
  static check(args) {
    return App.page.checkService(args);
  }
}

export const registerActions = SiteActions.registerActions;
export const checkSchema = SiteActions.checkSchema;
