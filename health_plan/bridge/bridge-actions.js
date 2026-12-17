// The reads Cedar Hollow Health Plan shares with other agent sites, such as clinics.
// They run in a hidden frame on this site's origin, with no page, so they use the rules in
// plan-data.js directly. Both reads return only the public policy, which the page shows to
// everyone, so they are shared with every site ("*"). The page's demo request is not shared.
import { PlanData } from "../plan-data.js";

/**
 * Shares the public coverage policy and the prior-authorization check.
 */
class BridgeActions {
  /**
   * Every site on the web: these reads return only the public policy.
   */
  static EVERY_SITE = ["*"];

  /**
   * Register the shared reads.
   *
   * :param actions: The runtime registry facade.
   */
  static registerActions(actions) {
    actions.register(BridgeActions.policiesAction());
    actions.register(BridgeActions.checkAction());
  }

  /**
   * The shared read of the public policy.
   *
   * :return: The action definition.
   */
  static policiesAction() {
    return {
      name: "get_plan_policies",
      description: "Read the plans (ids, names, copays and imaging coinsurance) and each procedure code with the plans that need prior authorization and the public criteria. Changes nothing. Call it before answering about plans, copays or prior authorization.",
      effect: "read",
      availability: "bridge",
      callerOrigins: BridgeActions.EVERY_SITE,
      inputSchema: {type: "object", properties: {}, additionalProperties: false},
      execute: BridgeActions.policies,
    };
  }

  /**
   * Return the public policy.
   *
   * :return: The policy.
   */
  static policies() {
    return PlanData.policies();
  }

  /**
   * The shared prior-authorization check.
   *
   * :return: The action definition.
   */
  static checkAction() {
    return {
      name: "check_prior_auth",
      description: "Check whether a procedure needs prior authorization on a plan and, from the facts given, whether the public criteria look met. Reads only and decides nothing.",
      effect: "read",
      availability: "bridge",
      callerOrigins: BridgeActions.EVERY_SITE,
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["planId", "cpt"],
        properties: {
          planId: {type: "string", enum: PlanData.planIds(), description: "Plan id from website_get_plan_policies."},
          cpt: {type: "string", enum: PlanData.procedureCodes(), description: "Procedure code from website_get_plan_policies."},
          conservativeWeeks: {type: "integer", minimum: 0, maximum: 104, description: "Weeks of conservative therapy already tried, if stated."},
          mechanicalSymptoms: {type: "boolean", description: "True only if mechanical symptoms (such as locking) or red-flag signs were stated."},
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
    return PlanData.checkPriorAuth(args);
  }
}

export const registerActions = BridgeActions.registerActions;
