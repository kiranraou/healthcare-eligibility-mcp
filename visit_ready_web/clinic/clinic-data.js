// Synthetic schedule for the Visit Ready Clinic demo. No real patients.
//
// The clinic keeps what is on the patient's insurance card and in its own records:
// plan id, coverage dates, deductible still owed and any prior authorization on file.
// The health plan's public benefit API supplies coverage rules and allowed amounts.

/**
 * The demo clinic's data and its clearance rules.
 */
export class ClinicData {
  static CLINIC = "Visit Ready Clinic";

  /**
   * The health plan site, relative to this page. Both sites are published side by side.
   */
  static PLAN_SITE = "../health_plan/";

  /**
   * Rule codes and what each one asks a person to do.
   */
  static RULES = {
    COV0: "Health plan API unreachable: check eligibility by phone or portal.",
    COV1: "Plan not recognized by the health plan: ask the patient for a current card.",
    COV2: "Coverage not active on the visit date: ask for new insurance or offer self-pay.",
    COV3: "Service not covered on this plan: discuss self-pay or an alternative before the visit.",
    COV4: "Prior authorization required and none on file: request it before the visit.",
    COV5: "Patient cost is above the estimate threshold: send a cost estimate before the visit.",
  };

  static DEFAULT_SETTINGS = {highCostThreshold: 300, simulateOutage: false};

  /**
   * Tomorrow's synthetic appointments.
   */
  static APPOINTMENTS = [
    {id: "A-101", patient: "Patient A", date: "2027-01-12", time: "09:00", cpt: "99213", planId: "PPO_GOLD", coverageStart: "2026-01-01", coverageEnd: "2027-12-31", deductibleRemaining: 0, authOnFile: null},
    {id: "A-102", patient: "Patient B", date: "2027-01-12", time: "09:30", cpt: "73721", planId: "HMO_SILVER", coverageStart: "2026-07-01", coverageEnd: "2027-06-30", deductibleRemaining: 1300, authOnFile: null},
    {id: "A-103", patient: "Patient C", date: "2027-01-12", time: "10:00", cpt: "71046", planId: "PPO_GOLD", coverageStart: "2026-01-01", coverageEnd: "2026-12-31", deductibleRemaining: 200, authOnFile: null},
    {id: "A-104", patient: "Patient D", date: "2027-01-12", time: "10:30", cpt: "97110", planId: "HMO_SILVER", coverageStart: "2026-01-01", coverageEnd: "2027-12-31", deductibleRemaining: 0, authOnFile: null},
    {id: "A-105", patient: "Patient E", date: "2027-01-12", time: "11:00", cpt: "71046", planId: "HMO_SILVER", coverageStart: "2026-01-01", coverageEnd: "2027-12-31", deductibleRemaining: 1300, authOnFile: null},
    {id: "A-106", patient: "Patient F", date: "2027-01-12", time: "13:00", cpt: "99213", planId: "PPO_PLATINUM", coverageStart: "2026-01-01", coverageEnd: "2027-12-31", deductibleRemaining: 0, authOnFile: null},
    {id: "A-107", patient: "Patient G", date: "2027-01-12", time: "13:30", cpt: "73721", planId: "PPO_GOLD", coverageStart: "2026-01-01", coverageEnd: "2027-12-31", deductibleRemaining: 500, authOnFile: "AUTH-55012"},
    {id: "A-108", patient: "Patient H", date: "2027-01-12", time: "14:00", cpt: "99213", planId: "HMO_SILVER", coverageStart: "2026-01-01", coverageEnd: "2027-12-31", deductibleRemaining: 900, authOnFile: null},
  ];

  /**
   * Estimate what the patient pays, from the plan's published rules.
   *
   * :param plan: The plan from the benefit API.
   * :param service: The service row from the benefit API.
   * :param deductibleRemaining: What the patient still owes toward the deductible.
   * :return: {cost, basis}.
   */
  static patientCost(plan, service, deductibleRemaining) {
    if (service.copayApplies) {
      const cost = Math.min(plan.officeCopay, service.allowedAmount);
      return {cost, basis: `Office copay of $${plan.officeCopay}.`};
    }
    const ded = Math.min(deductibleRemaining, service.allowedAmount);
    const cost = Math.round((ded + (service.allowedAmount - ded) * plan.coinsurancePct / 100) * 100) / 100;
    return {cost, basis: `$${ded} toward the deductible, then ${plan.coinsurancePct}% coinsurance on $${service.allowedAmount - ded}.`};
  }

  /**
   * Apply the clearance rules to one appointment.
   *
   * :param appt: The appointment.
   * :param benefits: The benefit API's JSON, or null when it could not be read.
   * :param settings: The clearance settings.
   * :return: The visit's check: status, codes with actions, cost and basis.
   */
  static clear(appt, benefits, settings) {
    const result = {visitId: appt.id, status: "ready", codes: [], patientCost: null, basis: "", service: appt.cpt, priorAuthRequired: null};
    const flag = (code) => result.codes.push({code, action: ClinicData.RULES[code]});
    if (!benefits) {
      flag("COV0");
    } else {
      const plan = benefits.plans.find((p) => p.planId === appt.planId);
      const service = benefits.services.find((s) => s.planId === appt.planId && s.cpt === appt.cpt);
      if (!plan || !service) {
        flag("COV1");
      } else {
        result.service = service.service;
        result.priorAuthRequired = service.priorAuthRequired;
        if (appt.date < appt.coverageStart || appt.date > appt.coverageEnd) {
          flag("COV2");
        } else if (!service.covered) {
          flag("COV3");
        } else {
          if (service.priorAuthRequired && !appt.authOnFile) {
            flag("COV4");
          }
          const estimate = ClinicData.patientCost(plan, service, appt.deductibleRemaining);
          result.patientCost = estimate.cost;
          result.basis = estimate.basis;
          if (estimate.cost > settings.highCostThreshold) {
            flag("COV5");
          }
        }
      }
    }
    if (result.codes.length) {
      result.status = "needs_person";
    }
    return result;
  }
}
