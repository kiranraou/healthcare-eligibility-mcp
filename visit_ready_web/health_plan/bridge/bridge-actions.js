// The reads Maple Care Health Plan shares with other agent sites, such as clinics.
// They run in a hidden frame on this site's origin, with no page, so they use the rules in
// plan-data.js directly. Both return only the public benefit rules, which the page shows to
// everyone, and take no patient identifiers, so they are shared with every site ("*").
import { PlanData } from "../plan-data.js";

/**
 * Shares the public benefit table and the per-service check.
 */
class BridgeActions {
  /**
   * Every site on the web: these reads return only the public benefit rules.
   */
  static EVERY_SITE = ["*"];

  /**
   * Register the shared reads.
   *
   * :param actions: The runtime registry facade.
   */
  static registerActions(actions) {
    actions.register(BridgeActions.benefitsAction());
    actions.register(BridgeActions.checkAction());
  }

  /**
   * The shared read of the benefit table.
   *
   * :return: The action definition.
   */
  static benefitsAction() {
    return {
      name: "get_plan_benefits",
      description: "Read Maple Care's demo plans (deductible, office copay, coinsurance) and, for each plan and service code, whether it is covered, needs prior authorization, its allowed amount and whether a copay applies. Changes nothing.",
      effect: "read",
      availability: "bridge",
      callerOrigins: BridgeActions.EVERY_SITE,
      inputSchema: {type: "object", properties: {}, additionalProperties: false},
      execute: BridgeActions.benefits,
    };
  }

  /**
   * Return the public benefit table.
   *
   * :return: The table.
   */
  static benefits() {
    return PlanData.benefits();
  }

  /**
   * The shared per-service check.
   *
   * :return: The action definition.
   */
  static checkAction() {
    return {
      name: "check_service",
      description: "Check one service code on one plan: covered or not, prior authorization required or not, and the patient's estimated cost given the deductible they still owe. Reads only and decides nothing.",
      effect: "read",
      availability: "bridge",
      callerOrigins: BridgeActions.EVERY_SITE,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["planId", "cpt"],
        properties: {
          planId: {type: "string", enum: PlanData.planIds(), description: "Plan id, such as HMO_SILVER."},
          cpt: {type: "string", enum: PlanData.serviceCodes(), description: "Service code, such as 73721."},
          deductibleRemaining: {type: "number", minimum: 0, maximum: 1500, description: "USD the patient still owes toward the deductible, if known."},
        },
      },
      execute: BridgeActions.check,
    };
  }

  /**
   * Run the check with the plan's own rules.
   *
   * :param args: The validated arguments.
   * :return: The result, or a refusal.
   */
  static check(args) {
    return PlanData.checkService(args);
  }
}

export const registerActions = BridgeActions.registerActions;
