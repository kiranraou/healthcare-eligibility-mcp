// Registers the clinic page's operations with the agent runtime.
// agent-manifest.json loads this module through "actions.module". Only the names in
// "actions.agentTools" become model tools, called website_<name>.
//
// Each action wraps a method on App.page, so the agents and the page's own buttons share
// one set of rules.
import { App } from "./script.js";
import { ClinicData } from "./clinic-data.js";

const visitId = () => ({type: "string", enum: App.page.visitIds(), description: "Visit id from website_get_schedule."});
const version = {type: "integer", minimum: 0, description: "The page version from a read in this turn."};
const windowArg = {type: "string", enum: ClinicData.WINDOWS, description: "today, tomorrow, this_week (next 7 days), next_week (days 7 to 13) or all (next 14 days). Default all."};

/**
 * Describes the clinic page's operations as actions the agents can call.
 */
class SiteActions {
  static registerActions(actions) {
    for (const definition of SiteActions.definitions()) {
      actions.register(definition);
    }
  }

  static definitions() {
    const roiProps = {};
    for (const key of Object.keys(ClinicData.DEFAULT_ROI)) {
      roiProps[key] = {type: "number", minimum: 0, maximum: 10000000};
    }
    return [
      {
        name: "get_schedule",
        description: "Read the appointments for today and the next 14 days, or one window of them: id, synthetic patient, date, time, procedure code, plan id, each visit's latest clearance check with rule codes and next steps, prior authorization status, and sent estimates. Also today's date, the settings, the rule codes, the page version, the page's facts and the health plan's link. Call it before answering about any of these, and again in each turn that needs it: staff can also use the page.",
        effect: "read",
        inputSchema: {type: "object", additionalProperties: false, properties: {window: windowArg}},
        execute: (args) => App.page.getState(args.window || "all"),
      },
      {
        name: "get_visit_check",
        description: "Read one visit's latest clearance check: status, rule codes with the next step a person takes, patient cost and how it was worked out, and its prior authorization: status, decision time, documents to send and the send-by date.",
        effect: "read",
        inputSchema: {type: "object", additionalProperties: false, required: ["visitId"], properties: {visitId: visitId()}},
        execute: (args) => App.page.getVisitCheck(args.visitId),
      },
      {
        name: "estimate_roi",
        description: "Work out the yearly return of automated clearance for a clinic: staff hours and cost saved, denials avoided, rework saved, return on platform cost and payback. Uses the page's assumptions; pass any the visitor gives to override them for this answer only.",
        effect: "read",
        inputSchema: {type: "object", additionalProperties: false, properties: roiProps},
        execute: (args) => App.page.estimateRoi(args),
      },
      {
        name: "update_clearance_settings",
        description: "Call it only when the visitor asks to change a clearance setting. Sets the patient-cost threshold above which a cost estimate is needed (rule EST1), and turns the simulated health plan outage (rule COV0) on or off. Run clearance again afterwards to apply it.",
        effect: "write",
        inputSchema: {type: "object", additionalProperties: false, properties: {
          highCostThreshold: {type: "integer", minimum: 0, maximum: 5000, description: "Dollars."},
          simulateOutage: {type: "boolean", description: "true makes the health plan API unreachable, to show rule COV0."},
        }},
        execute: (args) => App.page.updateSettings(args),
      },
      {
        name: "run_clearance",
        description: "Call it only when the visitor asks to run or rerun clearance. Reads the health plan's public benefit API and checks every appointment in the next 14 days: plan recognized, coverage active on the visit date, service covered, prior authorization status against the plan's decision time, and patient cost. Returns the counts and checks for the window asked (default all) and the new page version.",
        effect: "write",
        inputSchema: {type: "object", additionalProperties: false, properties: {window: windowArg}},
        execute: (args) => App.page.runClearance(args.window || "all"),
      },
      {
        name: "prepare_prior_auth",
        description: "Call it only when the visitor asks to start or draft a prior authorization request for a visit. Drafts the request packet on the page: plan, procedure, visit date, the send-by date, the plan's decision time and the documents the plan requires, each unattached. Staff attach the documents. It does not submit anything.",
        effect: "write",
        inputSchema: {type: "object", additionalProperties: false, required: ["visitId"], properties: {visitId: visitId()}},
        execute: (args) => App.page.preparePriorAuth(args),
      },
      {
        name: "submit_prior_auth",
        description: "Submit a drafted prior authorization request to the health plan's provider portal (simulated in this demo). It cannot be withdrawn here. Call it only when the visitor asks. In the turn you call it, first read the visit with website_get_visit_check and use its version. The browser asks the visitor to confirm. The site refuses an undrafted request and a stale expectedVersion.",
        effect: "irreversible",
        inputSchema: {type: "object", additionalProperties: false, required: ["visitId", "expectedVersion"], properties: {visitId: visitId(), expectedVersion: version}},
        execute: (args) => App.page.submitPriorAuth(args),
      },
      {
        name: "record_prior_auth_decision",
        description: "Call it only when the visitor reports the health plan's decision on a submitted prior authorization. Records approved, with the plan's authorization number, or denied, then rechecks the visit. Staff can correct it on the page.",
        effect: "write",
        inputSchema: {type: "object", additionalProperties: false, required: ["visitId", "decision"], properties: {
          visitId: visitId(),
          decision: {type: "string", enum: ["approved", "denied"]},
          authNumber: {type: "string", minLength: 1, maxLength: 40, description: "The plan's authorization number, as the visitor gave it. Required for approved."},
        }},
        execute: (args) => App.page.recordPriorAuthDecision(args),
      },
      {
        name: "send_cost_estimate",
        description: "Send the patient of one visit a cost estimate from its latest clearance check, through the patient portal (simulated in this demo). It cannot be unsent. Call it only when the visitor asks. In the turn you call it, first call website_get_schedule and wait for its result: this needs its current version. The browser asks the visitor to confirm. The site refuses a stale expectedVersion, a visit with no cost, and a second estimate for the same visit.",
        effect: "irreversible",
        inputSchema: {type: "object", additionalProperties: false, required: ["visitId", "expectedVersion"], properties: {visitId: visitId(), expectedVersion: version}},
        execute: (args) => App.page.sendCostEstimate(args),
      },
    ];
  }
}

// The runtime calls the module's registerActions export.
export const registerActions = SiteActions.registerActions;
