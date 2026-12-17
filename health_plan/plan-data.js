// Cedar Hollow Health Plan's public coverage rules. Synthetic demo data, not a real payer.
// No DOM here: the page (script.js) and the action bridge (bridge/bridge-actions.js) both
// use these rules, so a partner site gets the same answer as this site's own page.

/**
 * The plans, procedures and prior-authorization rules, and the checks that use them.
 */
export class PlanData {
  /**
   * The demo plans.
   */
  static PLANS = {
    PPO_GOLD: {name: "Demo PPO Gold", officeVisitCopay: "$25", specialistCopay: "$40", imagingCoinsurance: "10% after deductible"},
    HMO_SILVER: {name: "Demo HMO Silver", officeVisitCopay: "$15", specialistCopay: "$35 with referral", imagingCoinsurance: "20% after deductible"},
  };

  /**
   * Procedures, with the plans that need prior authorization for each and the public
   * criteria a request must meet.
   */
  static PROCEDURES = {
    "99213": {name: "Office visit, established patient", priorAuthPlans: [], criteria: []},
    "71046": {name: "Chest X-ray, 2 views", priorAuthPlans: [], criteria: []},
    "71250": {
      name: "CT chest without contrast",
      priorAuthPlans: ["HMO_SILVER"],
      criteria: ["Abnormal chest X-ray or a documented clinical reason a chest X-ray is not enough."],
    },
    "73721": {
      name: "MRI knee (lower extremity joint) without contrast",
      priorAuthPlans: ["PPO_GOLD", "HMO_SILVER"],
      minConservativeWeeks: 6,
      criteria: [
        "At least 6 weeks of conservative therapy (physiotherapy, medicines or activity changes), or",
        "Mechanical symptoms such as locking, or a suspected fracture or infection.",
      ],
    },
    "72148": {
      name: "MRI lumbar spine without contrast",
      priorAuthPlans: ["PPO_GOLD", "HMO_SILVER"],
      minConservativeWeeks: 6,
      criteria: [
        "At least 6 weeks of conservative therapy, or",
        "Red-flag signs such as new weakness, loss of bladder control, or suspected cancer or infection.",
      ],
    },
  };

  /**
   * Build a refusal.
   *
   * :param reason: What to fix.
   * :param field: The input it is about.
   * :return: The refusal.
   */
  static refusal(reason, field) {
    return {ok: false, reason: reason, field: field};
  }

  /**
   * The plan ids, for schemas.
   *
   * :return: The ids.
   */
  static planIds() {
    return Object.keys(PlanData.PLANS);
  }

  /**
   * The procedure codes, for schemas.
   *
   * :return: The codes.
   */
  static procedureCodes() {
    return Object.keys(PlanData.PROCEDURES);
  }

  /**
   * The public policy table: every plan and procedure, with copays and prior-auth rules.
   *
   * :return: Plain JSON data.
   */
  static policies() {
    return {
      plans: structuredClone(PlanData.PLANS),
      procedures: structuredClone(PlanData.PROCEDURES),
      note: "Synthetic demo rules. Not a real payer and not a coverage decision.",
    };
  }

  /**
   * Check whether a procedure needs prior authorization on a plan and, when the request
   * gives them, whether the public criteria look met. Reads only; decides nothing.
   *
   * :param args: planId, cpt, and optional conservativeWeeks and mechanicalSymptoms.
   * :return: The result, or a refusal.
   */
  static checkPriorAuth(args) {
    const plan = PlanData.PLANS[args.planId];
    if (!plan) {
      return PlanData.refusal(`Cedar Hollow Health Plan has no plan ${args.planId}.`, "planId");
    }
    const procedure = PlanData.PROCEDURES[args.cpt];
    if (!procedure) {
      return PlanData.refusal(`The demo policy does not list procedure code ${args.cpt}.`, "cpt");
    }
    const required = procedure.priorAuthPlans.includes(args.planId);
    let criteriaLookMet = null;
    if (required && procedure.minConservativeWeeks !== undefined) {
      const weeks = Number.isInteger(args.conservativeWeeks) ? args.conservativeWeeks : null;
      const mechanical = args.mechanicalSymptoms === true;
      if (mechanical || (weeks !== null && weeks >= procedure.minConservativeWeeks)) {
        criteriaLookMet = true;
      } else if (weeks !== null) {
        criteriaLookMet = false;
      }
    }
    return {
      ok: true,
      plan: plan.name,
      cpt: args.cpt,
      procedure: procedure.name,
      priorAuthRequired: required,
      criteria: required ? [...procedure.criteria] : [],
      criteriaLookMet: criteriaLookMet,
      note: "Synthetic demo rules. Only a submitted request gets a decision.",
    };
  }
}
