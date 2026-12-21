// Synthetic schedule and front-desk rules for the Visit Ready Clinic demo. No real patients.
//
// The clinic keeps what is on the patient's insurance card and in its own records: plan id,
// coverage dates, deductible still owed and the prior authorization (PA) history. The health
// plan's public benefit API supplies coverage rules, allowed amounts, PA decision times and
// the documents a PA request needs. Dates are relative to today, so the demo never goes stale.

/**
 * The demo clinic's data, its clearance rules and its ROI model.
 */
export class ClinicData {
  static CLINIC = "Visit Ready Clinic";

  /** The health plan site, relative to this page. Both sites are published side by side. */
  static PLAN_SITE = "../health_plan/";

  /** How far ahead the schedule reaches, in days. */
  static HORIZON_DAYS = 14;

  /** Rule codes and the next step a person takes. {date} is filled in per visit. */
  static RULES = {
    COV0: "Health plan API unreachable: check eligibility by phone or portal.",
    COV1: "Plan not recognized by the health plan: ask the patient for a current card.",
    COV2: "Coverage ends before the visit: ask for new insurance or offer self-pay.",
    COV3: "Service not covered on this plan: discuss self-pay or an alternative before the visit.",
    PA1: "Prior authorization needed: send the request by {date}.",
    PA2: "Prior authorization can't be decided before the visit ({date}): ask the plan for an urgent review, or reschedule.",
    PA3: "Prior authorization submitted: decision expected by {date}. Follow up if no answer by then.",
    PA4: "Prior authorization denied: request a peer-to-peer review or appeal, or reschedule.",
    EST1: "Patient cost is above the estimate threshold: send a cost estimate before the visit.",
  };

  static WINDOWS = ["today", "tomorrow", "this_week", "next_week", "all"];

  static DEFAULT_SETTINGS = {highCostThreshold: 300, simulateOutage: false};

  /** ROI assumptions. Every one is a parameter the user can change on the page. */
  static DEFAULT_ROI = {
    visitsPerDay: 120, workingDaysPerYear: 250, minutesPerManualCheck: 12, staffCostPerHour: 32,
    denialRatePct: 8, denialsPreventedPct: 40, reworkCostPerDenial: 118, annualPlatformCost: 60000,
  };

  /**
   * The synthetic appointments. day = days from today. PA history, when there is one, is
   * relative to today too.
   */
  static APPOINTMENT_SEEDS = [
    {id: "A-101", patient: "Patient A", day: 0, time: "09:00", cpt: "99213", planId: "PPO_GOLD", deductibleRemaining: 0},
    {id: "A-102", patient: "Patient B", day: 1, time: "09:30", cpt: "73721", planId: "HMO_SILVER", deductibleRemaining: 1300},
    {id: "A-112", patient: "Patient L", day: 1, time: "16:00", cpt: "99213", planId: "PPO_GOLD", deductibleRemaining: 300},
    {id: "A-103", patient: "Patient C", day: 2, time: "10:00", cpt: "71046", planId: "PPO_GOLD", deductibleRemaining: 200, coverageEndsDay: 1},
    {id: "A-104", patient: "Patient D", day: 3, time: "10:30", cpt: "97110", planId: "HMO_SILVER", deductibleRemaining: 0},
    {id: "A-105", patient: "Patient E", day: 4, time: "11:00", cpt: "71046", planId: "HMO_SILVER", deductibleRemaining: 1300},
    {id: "A-106", patient: "Patient F", day: 5, time: "13:00", cpt: "99213", planId: "PPO_PLATINUM", deductibleRemaining: 0},
    {id: "A-107", patient: "Patient G", day: 7, time: "13:30", cpt: "73721", planId: "PPO_GOLD", deductibleRemaining: 500, pa: {status: "approved", authNumber: "AUTH-55012", submittedDay: -6}},
    {id: "A-108", patient: "Patient H", day: 8, time: "14:00", cpt: "99213", planId: "HMO_SILVER", deductibleRemaining: 900},
    {id: "A-109", patient: "Patient I", day: 10, time: "08:30", cpt: "29881", planId: "PPO_GOLD", deductibleRemaining: 200},
    {id: "A-110", patient: "Patient J", day: 12, time: "15:00", cpt: "73721", planId: "HMO_SILVER", deductibleRemaining: 0, pa: {status: "submitted", submittedDay: -2}},
    {id: "A-111", patient: "Patient K", day: 14, time: "09:00", cpt: "29881", planId: "HMO_SILVER", deductibleRemaining: 1500, pa: {status: "denied", submittedDay: -9}},
  ];

  /**
   * A date plus some days, as YYYY-MM-DD.
   */
  static addDays(iso, days) {
    const d = new Date(`${iso}T12:00:00Z`);
    d.setUTCDate(d.getUTCDate() + days);
    return d.toISOString().slice(0, 10);
  }

  /**
   * Whole days from one date to another.
   */
  static daysBetween(fromIso, toIso) {
    return Math.round((new Date(`${toIso}T12:00:00Z`) - new Date(`${fromIso}T12:00:00Z`)) / 86400000);
  }

  /**
   * Today in the visitor's time zone, as YYYY-MM-DD.
   */
  static todayIso() {
    const d = new Date();
    return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  }

  /**
   * The appointments with real dates, counted from today.
   *
   * :param today: YYYY-MM-DD.
   * :return: {appointments, priorAuth} where priorAuth maps visit id to its PA record.
   */
  static build(today) {
    const appointments = [];
    const priorAuth = {};
    for (const seed of ClinicData.APPOINTMENT_SEEDS) {
      appointments.push({
        id: seed.id, patient: seed.patient, date: ClinicData.addDays(today, seed.day), time: seed.time,
        cpt: seed.cpt, planId: seed.planId, deductibleRemaining: seed.deductibleRemaining,
        coverageStart: ClinicData.addDays(today, -365),
        coverageEnd: ClinicData.addDays(today, seed.coverageEndsDay ?? 365),
      });
      if (seed.pa) {
        priorAuth[seed.id] = {status: seed.pa.status, authNumber: seed.pa.authNumber || null,
          submittedOn: ClinicData.addDays(today, seed.pa.submittedDay), packet: null};
      }
    }
    return {appointments, priorAuth};
  }

  /**
   * Which visits fall in a window.
   */
  static inWindow(appt, window, today) {
    const day = ClinicData.daysBetween(today, appt.date);
    switch (window) {
      case "today": return day === 0;
      case "tomorrow": return day === 1;
      case "this_week": return day >= 0 && day <= 6;
      case "next_week": return day >= 7 && day <= 13;
      default: return day >= 0 && day <= ClinicData.HORIZON_DAYS;
    }
  }

  /**
   * Estimate what the patient pays, from the plan's published rules.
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
   * :param pa: The visit's prior authorization record, or undefined.
   * :param today: YYYY-MM-DD.
   * :return: The visit's check: status (ready, waiting or needs_person), codes with next
   *   steps, cost, and prior authorization details.
   */
  static clear(appt, benefits, settings, pa, today) {
    const result = {visitId: appt.id, date: appt.date, status: "ready", codes: [], patientCost: null, basis: "",
      service: appt.cpt, priorAuth: null};
    const flag = (code, date = "") => result.codes.push({code, nextStep: ClinicData.RULES[code].replace("{date}", date)});
    if (!benefits) {
      flag("COV0");
      result.status = "needs_person";
      return result;
    }
    const plan = benefits.plans.find((p) => p.planId === appt.planId);
    const service = benefits.services.find((s) => s.planId === appt.planId && s.cpt === appt.cpt);
    if (!plan || !service) {
      flag("COV1");
      result.status = "needs_person";
      return result;
    }
    result.service = service.service;
    if (appt.date < appt.coverageStart || appt.date > appt.coverageEnd) {
      flag("COV2");
    } else if (!service.covered) {
      flag("COV3");
    } else {
      if (service.priorAuthRequired) {
        const turnaround = service.priorAuthTurnaroundDays;
        const status = pa?.status || "not_started";
        const info = {status, turnaroundDays: turnaround, documents: service.priorAuthDocuments,
          authNumber: pa?.authNumber || null, submitBy: ClinicData.addDays(appt.date, -turnaround), expectedDecision: null};
        if (status === "submitted") {
          info.expectedDecision = ClinicData.addDays(pa.submittedOn, turnaround);
          if (info.expectedDecision > appt.date) {
            flag("PA2", appt.date);
          } else {
            flag("PA3", info.expectedDecision);
          }
        } else if (status === "denied") {
          flag("PA4");
        } else if (status !== "approved") {
          flag(info.submitBy < today ? "PA2" : "PA1", info.submitBy < today ? appt.date : info.submitBy);
        }
        result.priorAuth = info;
      }
      const estimate = ClinicData.patientCost(plan, service, appt.deductibleRemaining);
      result.patientCost = estimate.cost;
      result.basis = estimate.basis;
      if (estimate.cost > settings.highCostThreshold) {
        flag("EST1");
      }
    }
    if (result.codes.length) {
      result.status = result.codes.every((c) => c.code === "PA3") ? "waiting" : "needs_person";
    }
    return result;
  }

  /**
   * The ROI of automated clearance for a clinic, from the assumptions given.
   *
   * :param roi: The assumptions (DEFAULT_ROI's keys).
   * :param autoClearedShare: The share of visits that needed no person, 0 to 1.
   * :return: Yearly hours and dollars saved, ROI multiple and payback months.
   */
  static roi(roi, autoClearedShare) {
    const visits = roi.visitsPerDay * roi.workingDaysPerYear;
    const hoursSaved = visits * autoClearedShare * roi.minutesPerManualCheck / 60;
    const staffSavings = hoursSaved * roi.staffCostPerHour;
    const denialsAvoided = visits * roi.denialRatePct / 100 * roi.denialsPreventedPct / 100;
    const reworkSavings = denialsAvoided * roi.reworkCostPerDenial;
    const totalSavings = staffSavings + reworkSavings;
    const round = (n) => Math.round(n);
    return {
      visitsPerYear: visits,
      autoClearedPct: Math.round(autoClearedShare * 100),
      staffHoursSaved: round(hoursSaved),
      staffSavings: round(staffSavings),
      denialsAvoided: round(denialsAvoided),
      reworkSavings: round(reworkSavings),
      totalSavings: round(totalSavings),
      roiMultiple: roi.annualPlatformCost > 0 ? Math.round(totalSavings / roi.annualPlatformCost * 10) / 10 : null,
      paybackMonths: totalSavings > 0 ? Math.round(roi.annualPlatformCost / totalSavings * 12 * 10) / 10 : null,
    };
  }
}
