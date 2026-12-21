// Registers the clinic page's operations with the agent runtime.
// agent-manifest.json loads this module through "actions.module". Only the names in
// "actions.agentTools" become model tools, called website_<name>.
//
// Each action wraps a method on App.page, so the assistant and the page's own buttons
// share one set of rules.
import { App } from "./script.js";

/**
 * Describes the clinic page's operations as actions the agent can call.
 */
class SiteActions {
  /**
   * Register every site action with the runtime.
   *
   * :param actions: The runtime registry facade with a register(definition) method.
   */
  static registerActions(actions) {
    actions.register(SiteActions.scheduleAction());
    actions.register(SiteActions.visitCheckAction());
    actions.register(SiteActions.settingsAction());
    actions.register(SiteActions.clearanceAction());
    actions.register(SiteActions.estimateAction());
  }

  static scheduleAction() {
    return {
      name: "get_schedule",
      description: "Read tomorrow's appointments (id, synthetic patient, time, procedure code, plan id, auth on file), each visit's latest clearance check and sent estimate, the clearance settings, the rule codes, the page version, the page's facts and the link to the health plan's page. Call it before answering about any of these, and again in each turn that needs it: staff can also use the page.",
      effect: "read",
      inputSchema: {type: "object", properties: {}, additionalProperties: false},
      execute: () => App.page.getState(),
    };
  }

  static visitCheckAction() {
    return {
      name: "get_visit_check",
      description: "Read one visit's latest clearance check: status, rule codes with the action a person should take, patient cost and how it was worked out.",
      effect: "read",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["visitId"],
        properties: {visitId: {type: "string", enum: App.page.visitIds(), description: "Visit id from website_get_schedule."}},
      },
      execute: (args) => App.page.getVisitCheck(args.visitId),
    };
  }

  static settingsAction() {
    return {
      name: "update_clearance_settings",
      description: "Call it only when the visitor asks to change a clearance setting. Sets the patient-cost threshold above which a cost estimate is needed (rule COV5), and turns the simulated health plan outage (rule COV0) on or off. Staff can change it back on the page. Run clearance again afterwards to apply it.",
      effect: "write",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        properties: {
          highCostThreshold: {type: "integer", minimum: 0, maximum: 5000, description: "Dollars."},
          simulateOutage: {type: "boolean", description: "true makes the health plan API unreachable, to show rule COV0."},
        },
      },
      execute: (args) => App.page.updateSettings(args),
    };
  }

  static clearanceAction() {
    return {
      name: "run_clearance",
      description: "Call it only when the visitor asks to run or rerun clearance. Reads the health plan's public benefit API and checks every appointment: active coverage, plan recognized, service covered, prior authorization on file and patient cost. Returns the summary and every visit's check with rule codes, and the new page version. Running it again replaces the earlier checks.",
      effect: "write",
      inputSchema: {type: "object", properties: {}, additionalProperties: false},
      execute: () => App.page.runClearance(),
    };
  }

  static estimateAction() {
    return {
      name: "send_cost_estimate",
      description: "Send the patient of one visit a cost estimate from its latest clearance check, through the patient portal (simulated in this demo). It cannot be unsent. Call it only when the visitor asks. In the turn you call it, first call website_get_schedule and wait for its result: this needs its current version. The browser asks the visitor to confirm. The site refuses a stale expectedVersion, a visit with no cost, and a second estimate for the same visit.",
      effect: "irreversible",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["visitId", "expectedVersion"],
        properties: {
          visitId: {type: "string", enum: App.page.visitIds(), description: "Visit id from website_get_schedule."},
          expectedVersion: {type: "integer", minimum: 0, description: "The page version from website_get_schedule in this turn."},
        },
      },
      execute: (args) => App.page.sendCostEstimate(args),
    };
  }
}

// The runtime calls the module's registerActions export.
export const registerActions = SiteActions.registerActions;
