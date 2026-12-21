// Maple Care Health Plan's public benefit rules. Every plan, price and rule here is a
// synthetic demo. The page, the site's actions, the bridge and api/benefits.json all use
// this one module, so there is a single source of truth.

/**
 * The demo plans and the services they cover.
 */
export class PlanData {
  static PAYER = "Maple Care Health Plan";

  static PLANS = {
    PPO_GOLD: {name: "Maple PPO Gold", deductible: 500, officeCopay: 25, coinsurancePct: 20},
    HMO_SILVER: {name: "Maple HMO Silver", deductible: 1500, officeCopay: 40, coinsurancePct: 30},
  };

  static SERVICES = {
    "99213": "Office visit",
    "71046": "Chest X-ray",
    "73721": "Knee MRI",
    "97110": "Physical therapy",
    "29881": "Knee arthroscopy (surgery)",
  };

  // Prior authorization rules for services that need it: how many calendar days the plan
  // takes to decide, and what the clinic must send.
  static PRIOR_AUTH = {
    "73721": {documents: ["Clinical notes from the last 60 days", "6 weeks of physiotherapy or medication documented", "Knee X-ray report", "ICD-10 diagnosis code"]},
    "29881": {documents: ["Clinical notes from the last 60 days", "Knee MRI report", "Failed conservative treatment documented", "Surgeon's operative plan", "ICD-10 diagnosis code"]},
  };

  static PA_TURNAROUND_DAYS = {PPO_GOLD: 3, HMO_SILVER: 5};

  // plan|cpt -> covered, prior authorization required, allowed amount (USD), copay applies.
  static BENEFITS = {
    "PPO_GOLD|99213": {covered: true, priorAuth: false, allowed: 110, copay: true},
    "PPO_GOLD|71046": {covered: true, priorAuth: false, allowed: 90, copay: false},
    "PPO_GOLD|73721": {covered: true, priorAuth: true, allowed: 950, copay: false},
    "PPO_GOLD|97110": {covered: true, priorAuth: false, allowed: 60, copay: false},
    "HMO_SILVER|99213": {covered: true, priorAuth: false, allowed: 95, copay: true},
    "HMO_SILVER|71046": {covered: true, priorAuth: false, allowed: 80, copay: false},
    "HMO_SILVER|73721": {covered: true, priorAuth: true, allowed: 820, copay: false},
    "HMO_SILVER|97110": {covered: false, priorAuth: false, allowed: 0, copay: false},
    "PPO_GOLD|29881": {covered: true, priorAuth: true, allowed: 2400, copay: false},
    "HMO_SILVER|29881": {covered: true, priorAuth: true, allowed: 2100, copay: false},
  };

  /**
   * The plan ids, for input schemas.
   *
   * :return: The ids.
   */
  static planIds() {
    return Object.keys(PlanData.PLANS);
  }

  /**
   * The service codes, for input schemas.
   *
   * :return: The CPT codes.
   */
  static serviceCodes() {
    return Object.keys(PlanData.SERVICES);
  }

  /**
   * The whole public benefit table, as the page and api/benefits.json show it.
   *
   * :return: Payer, plans and one row per plan and service.
   */
  static benefits() {
    const rows = [];
    for (const planId of PlanData.planIds()) {
      for (const cpt of PlanData.serviceCodes()) {
        const b = PlanData.BENEFITS[`${planId}|${cpt}`];
        rows.push({planId, cpt, service: PlanData.SERVICES[cpt], covered: b.covered,
          priorAuthRequired: b.priorAuth, allowedAmount: b.allowed, copayApplies: b.copay,
          ...PlanData.priorAuthRules(planId, cpt, b)});
      }
    }
    return {
      payer: PlanData.PAYER,
      demo: true,
      currency: "USD",
      plans: PlanData.planIds().map((id) => ({planId: id, ...PlanData.PLANS[id]})),
      services: rows,
    };
  }

  /**
   * The prior authorization rules for one covered service that needs it.
   *
   * :return: {priorAuthTurnaroundDays, priorAuthDocuments}, or {} when none is needed.
   */
  static priorAuthRules(planId, cpt, b) {
    if (!b.priorAuth || !b.covered) {
      return {};
    }
    return {priorAuthTurnaroundDays: PlanData.PA_TURNAROUND_DAYS[planId], priorAuthDocuments: [...PlanData.PRIOR_AUTH[cpt].documents]};
  }

  /**
   * Check one service on one plan and estimate what the patient pays.
   *
   * :param args: planId, cpt and deductibleRemaining (USD the patient still owes toward
   *   the deductible; the plan's full deductible when not given).
   * :return: ok with coverage, prior authorization and the estimate, or ok false with a reason.
   */
  static checkService(args) {
    const planId = String(args?.planId ?? "");
    const cpt = String(args?.cpt ?? "");
    const plan = PlanData.PLANS[planId];
    if (!plan) {
      return {ok: false, reason: `Maple Care has no plan "${planId}". Plans: ${PlanData.planIds().join(", ")}.`};
    }
    const b = PlanData.BENEFITS[`${planId}|${cpt}`];
    if (!b) {
      return {ok: false, reason: `Unknown service code "${cpt}". Codes: ${PlanData.serviceCodes().join(", ")}.`};
    }
    let remaining = args?.deductibleRemaining;
    remaining = remaining === undefined || remaining === null ? plan.deductible : Number(remaining);
    if (!Number.isFinite(remaining) || remaining < 0 || remaining > plan.deductible) {
      return {ok: false, reason: `deductibleRemaining must be between 0 and ${plan.deductible} for ${plan.name}.`};
    }
    const result = {ok: true, payer: PlanData.PAYER, planId, planName: plan.name, cpt,
      service: PlanData.SERVICES[cpt], covered: b.covered, priorAuthRequired: b.priorAuth,
      allowedAmount: b.covered ? b.allowed : 0, patientCost: null,
      basis: "Not covered: the patient pays the clinic's self-pay price.", ...PlanData.priorAuthRules(planId, cpt, b)};
    if (b.covered) {
      let cost;
      if (b.copay) {
        cost = Math.min(plan.officeCopay, b.allowed);
        result.basis = `Office copay of $${plan.officeCopay}.`;
      } else {
        const ded = Math.min(remaining, b.allowed);
        cost = ded + (b.allowed - ded) * plan.coinsurancePct / 100;
        result.basis = `$${ded} toward the deductible, then ${plan.coinsurancePct}% coinsurance on $${b.allowed - ded}.`;
      }
      result.patientCost = Math.round(cost * 100) / 100;
    }
    return result;
  }
}
