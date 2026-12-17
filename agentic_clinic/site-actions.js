// Registers the clinic page's operations with the agent runtime.
// agent-manifest.json loads this module through "actions.module". Only the names in
// "actions.agentTools" become model tools, called website_<name>.
//
// Each action wraps a method on App.page, the page object script.js exports, so the
// assistant and the page's own buttons share one set of rules.
import { App } from "./script.js";

/**
 * Describes the clinic page's operations as actions the agents can call.
 */
class SiteActions {
  /**
   * Register every site action with the runtime.
   *
   * :param actions: The runtime registry facade with a register(definition) method.
   */
  static registerActions(actions) {
    actions.register(SiteActions.readStateAction());
    actions.register(SiteActions.transcriptAction());
    actions.register(SiteActions.coverageAction());
    actions.register(SiteActions.saveDraftAction());
    actions.register(SiteActions.signNoteAction());
  }

  /**
   * The read action for the page's visits, drafts, signed notes and facts.
   *
   * :return: The action definition.
   */
  static readStateAction() {
    return {
      name: "get_clinic_state",
      description: "Read the visits (id, synthetic patient, reason, plan, status), the saved drafts with their safety flags, the signed notes, the page version, the procedure codes the coverage check knows, and the page's facts. Call it before answering about any of these, and again in each turn that needs it: the clinician can also use the page.",
      effect: "read",
      inputSchema: {type: "object", properties: {}, additionalProperties: false},
      execute: SiteActions.readState,
    };
  }

  /**
   * Return a fresh copy of the page state.
   *
   * :return: The state.
   */
  static readState() {
    return App.page.getState();
  }

  /**
   * The read action for one visit's ambient transcript.
   *
   * :return: The action definition.
   */
  static transcriptAction() {
    return {
      name: "get_visit_transcript",
      description: "Read the speaker-labelled transcript of one visit, turn by turn, as the ambient listener captured it. Every fact in a note must come from these turns.",
      effect: "read",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["visitId"],
        properties: {
          visitId: {type: "string", enum: App.page.visitIds(), description: "Visit id from website_get_clinic_state."},
        },
      },
      execute: SiteActions.transcript,
    };
  }

  /**
   * Return one transcript.
   *
   * :param args: The validated arguments.
   * :return: The transcript, or a refusal.
   */
  static transcript(args) {
    return App.page.getTranscript(args.visitId);
  }

  /**
   * The read action for coverage and prior authorization.
   *
   * :return: The action definition.
   */
  static coverageAction() {
    return {
      name: "check_coverage",
      description: "Check a procedure code against the visit's synthetic health plan: member status, office-visit copay and whether prior authorization is required. Reads only; it does not submit a claim or a prior-authorization request.",
      effect: "read",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["visitId", "cpt"],
        properties: {
          visitId: {type: "string", enum: App.page.visitIds(), description: "Visit id from website_get_clinic_state."},
          cpt: {type: "string", enum: App.page.procedureCodes(), description: "Procedure code from website_get_clinic_state procedures."},
        },
      },
      execute: SiteActions.coverage,
    };
  }

  /**
   * Run the coverage check.
   *
   * :param args: The validated arguments.
   * :return: The coverage result, or a refusal.
   */
  static coverage(args) {
    return App.page.checkCoverage(args.visitId, args.cpt);
  }

  /**
   * The write action that saves a draft note. The clinician can edit or clear it.
   *
   * :return: The action definition.
   */
  static saveDraftAction() {
    const section = (label) => ({type: "string", maxLength: 2000, description: label});
    return {
      name: "save_note_draft",
      description: "Call it only when the visitor asks to draft or save a note. Saves a SOAP draft for one visit on the page, replacing any earlier draft; the clinician can edit or clear it. Write only what the transcript says, and give one evidence line per fact with the turn number it came from. The page checks each evidence line and medicine against the transcript and returns the draft with its safety flags and the new version, or ok false with a reason. It does not sign the note.",
      effect: "write",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["visitId", "subjective", "objective", "assessment", "plan", "evidence"],
        properties: {
          visitId: {type: "string", enum: App.page.visitIds(), description: "Visit id from website_get_clinic_state."},
          subjective: section("What the patient reported."),
          objective: section("Examination findings and measurements the clinician stated."),
          assessment: section("The clinician's stated assessment."),
          plan: section("Tests, medicines with dose, and follow-up the clinician stated."),
          evidence: {
            type: "array",
            minItems: 1,
            maxItems: 30,
            description: "One line per fact in the note, with the transcript turn it came from.",
            items: {
              type: "object",
              additionalProperties: false,
              required: ["statement", "turn"],
              properties: {
                statement: {type: "string", maxLength: 300, description: "The fact, as written in the note."},
                turn: {type: "integer", minimum: 1, maximum: 200, description: "The transcript turn number."},
              },
            },
          },
        },
      },
      execute: SiteActions.saveDraft,
    };
  }

  /**
   * Save the draft through the page's own operation.
   *
   * :param args: The validated arguments.
   * :return: The saved draft, or a refusal.
   */
  static saveDraft(args) {
    return App.page.saveDraft(args);
  }

  /**
   * The irreversible action that signs a note.
   *
   * :return: The action definition.
   */
  static signNoteAction() {
    return {
      name: "sign_note",
      description: "Sign the saved draft for one visit in the clinician's name. A signed note is final. Call it only when the clinician asks to sign and gives their name. In the turn you call it, first call website_get_clinic_state and wait for its result: this needs its current version, and results from earlier turns are not kept. The browser asks the clinician to confirm. The site refuses a stale expectedVersion and a missing draft. The confirmation shows the clinician any open safety flags.",
      effect: "irreversible",
      inputSchema: {
        type: "object",
        additionalProperties: false,
        required: ["visitId", "clinicianName", "expectedVersion"],
        properties: {
          visitId: {type: "string", enum: App.page.visitIds(), description: "Visit id from website_get_clinic_state."},
          clinicianName: {type: "string", minLength: 1, maxLength: 80, description: "The signing clinician's name, as they gave it."},
          expectedVersion: {type: "integer", minimum: 0, description: "The page version from website_get_clinic_state in this turn, or from a draft saved after that read."},
        },
      },
      execute: SiteActions.signNote,
    };
  }

  /**
   * Sign through the same operation the page's own form uses.
   *
   * :param args: The validated, confirmed arguments.
   * :return: The signed note, or a refusal.
   */
  static signNote(args) {
    return App.page.signNote(args);
  }
}

// The runtime calls the module's registerActions export.
export const registerActions = SiteActions.registerActions;
