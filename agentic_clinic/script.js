// Cedar Hollow Family Clinic: an ambient-listening scribe demo page.
// The page's own buttons and forms, and the assistant (site-actions.js and site.js), call
// the same methods on App.page, so both follow one set of rules.
//
// Every visit, patient and plan on this page is synthetic. Nothing here is real patient data.

/**
 * Runs the clinic page and keeps its state in page memory.
 *
 * One instance, App.page, exists per page. Its operations check their whole input first,
 * refuse by returning {ok: false, reason, field} and change nothing then.
 */
export class App {
  /**
   * Synthetic visits. Each transcript is what the ambient listener captured, turn by turn,
   * with the speaker label from diarization.
   */
  static VISITS = [
    {
      id: "V001",
      patient: "Synthetic patient A, 46-year-old",
      reason: "Cough for 10 days",
      planId: "PPO_GOLD",
      transcript: [
        {turn: 1, speaker: "DOCTOR", text: "Good morning. What brings you in today?"},
        {turn: 2, speaker: "PATIENT", text: "I've had a cough for about ten days, and since yesterday I have a fever."},
        {turn: 3, speaker: "DOCTOR", text: "Are you bringing up any phlegm?"},
        {turn: 4, speaker: "PATIENT", text: "Yes, it's yellowish, and I get a bit short of breath on the stairs."},
        {turn: 5, speaker: "DOCTOR", text: "Any allergies to medicines?"},
        {turn: 6, speaker: "PATIENT", text: "Penicillin gives me a rash."},
        {turn: 7, speaker: "DOCTOR", text: "Your temperature is 38.4 and I can hear crackles at the right lung base."},
        {turn: 8, speaker: "DOCTOR", text: "I'd like a chest X-ray to rule out pneumonia."},
        {turn: 9, speaker: "DOCTOR", text: "Because of the penicillin allergy, I'll start you on azithromycin 500 milligrams today, then 250 milligrams daily for four days."},
        {turn: 10, speaker: "PATIENT", text: "Okay. Should I take anything for the fever?"},
        {turn: 11, speaker: "DOCTOR", text: "Paracetamol is fine. Come back in three days, or sooner if your breathing gets worse."},
      ],
    },
    {
      id: "V002",
      patient: "Synthetic patient B, 58-year-old",
      reason: "Right knee pain for 3 months",
      planId: "HMO_SILVER",
      transcript: [
        {turn: 1, speaker: "DOCTOR", text: "How's the knee been?"},
        {turn: 2, speaker: "PATIENT", text: "Still painful, about three months now, worse on stairs, and it locks sometimes."},
        {turn: 3, speaker: "DOCTOR", text: "Did the physiotherapy help?"},
        {turn: 4, speaker: "PATIENT", text: "I did six weeks. It helped a little, but the locking is still there."},
        {turn: 5, speaker: "DOCTOR", text: "There's tenderness along the inner joint line and a positive McMurray test."},
        {turn: 6, speaker: "DOCTOR", text: "That points to a possible meniscus tear. I'd like an MRI of the right knee."},
        {turn: 7, speaker: "DOCTOR", text: "Keep taking ibuprofen 400 milligrams with food, up to three times a day, while we wait."},
        {turn: 8, speaker: "PATIENT", text: "Will my insurance cover the MRI?"},
        {turn: 9, speaker: "DOCTOR", text: "We'll check your plan and request approval if it's needed."},
      ],
    },
  ];

  /**
   * Synthetic health plans: what the demo payer covers and what needs prior authorization.
   */
  static PLANS = {
    PPO_GOLD: {
      name: "Demo PPO Gold",
      memberStatus: "active",
      officeVisitCopay: "$25",
      priorAuthCpt: ["73721", "72148"],
    },
    HMO_SILVER: {
      name: "Demo HMO Silver",
      memberStatus: "active",
      officeVisitCopay: "$15",
      priorAuthCpt: ["73721", "72148", "71250"],
    },
  };

  /**
   * The procedure codes the coverage check knows.
   */
  static PROCEDURES = {
    "99213": "Office visit, established patient, low complexity",
    "71046": "Chest X-ray, 2 views",
    "71250": "CT chest without contrast",
    "73721": "MRI knee (lower extremity joint) without contrast",
    "72148": "MRI lumbar spine without contrast",
  };

  /**
   * Medicines the drug check knows. A medicine named in a note must also be named in the
   * transcript, or the note gets a flag.
   */
  static KNOWN_DRUGS = [
    "amoxicillin", "azithromycin", "penicillin", "paracetamol", "ibuprofen",
    "metformin", "lisinopril", "prednisone", "doxycycline", "naproxen",
  ];

  /**
   * The note sections, in the order the page shows them.
   */
  static SECTIONS = ["subjective", "objective", "assessment", "plan"];

  /**
   * Facts that only the page's HTML holds, by topic, with the id of the element holding each.
   */
  static FACTS = {
    demo: "demo-note",
    howItWorks: "how-note",
    signOff: "sign-note-help",
    coverage: "coverage-help",
  };

  /**
   * The page object that the page, site-actions.js and site.js share. Set once below.
   */
  static page = null;

  /**
   * Find the page's elements and start with no drafts.
   */
  constructor() {
    // visit id -> {sections, evidence, flags, savedAt}
    this.drafts = new Map();
    // visit id -> signed note
    this.signed = new Map();
    // Goes up on every draft change, so a sign-off never uses a draft the clinician did not see.
    this.version = 0;
    this.selected = App.VISITS[0].id;
  }

  /**
   * Find a visit by id.
   *
   * :param id: The visit id.
   * :return: The visit, or null.
   */
  static findVisit(id) {
    for (const visit of App.VISITS) {
      if (visit.id === id) {
        return visit;
      }
    }
    return null;
  }

  /**
   * Build a refusal: nothing changed, and the reason says what to fix.
   *
   * :param reason: The message.
   * :param field: The input the message is about.
   * :return: The refusal.
   */
  static refusal(reason, field) {
    return {ok: false, reason: reason, field: field};
  }

  /**
   * Collapse white space, as a reader sees it.
   *
   * :param text: The text.
   * :return: The text on one line, trimmed.
   */
  static plain(text) {
    return String(text ?? "").replace(/\s+/g, " ").trim();
  }

  /**
   * Lower-case words of a text, for matching.
   *
   * :param text: The text.
   * :return: The list of words.
   */
  static words(text) {
    return String(text ?? "").toLowerCase().match(/[a-z0-9.]+/g) || [];
  }

  /**
   * The visit ids, for action schemas.
   *
   * :return: The ids.
   */
  visitIds() {
    return App.VISITS.map((visit) => visit.id);
  }

  /**
   * The procedure codes, for action schemas.
   *
   * :return: The codes.
   */
  procedureCodes() {
    return Object.keys(App.PROCEDURES);
  }

  /**
   * Return the page's data and state as plain JSON: visits without transcripts, drafts,
   * signed notes, the version and the page's facts.
   *
   * :return: The state.
   */
  getState() {
    const visits = App.VISITS.map((visit) => ({
      id: visit.id,
      patient: visit.patient,
      reason: visit.reason,
      plan: App.PLANS[visit.planId].name,
      turns: visit.transcript.length,
      status: this.signed.has(visit.id) ? "signed" : (this.drafts.has(visit.id) ? "draft saved" : "no draft"),
    }));
    const drafts = {};
    for (const [id, draft] of this.drafts) {
      drafts[id] = structuredClone(draft);
    }
    const signed = {};
    for (const [id, note] of this.signed) {
      signed[id] = structuredClone(note);
    }
    const facts = {};
    for (const [topic, id] of Object.entries(App.FACTS)) {
      const node = document.querySelector(`#${id}`);
      facts[topic] = node ? App.plain(node.textContent) : "";
    }
    return {
      visits: visits,
      selectedVisit: this.selected,
      drafts: drafts,
      signedNotes: signed,
      version: this.version,
      procedures: structuredClone(App.PROCEDURES),
      facts: facts,
    };
  }

  /**
   * Return one visit's transcript.
   *
   * :param visitId: The visit id.
   * :return: The visit with its transcript, or a refusal.
   */
  getTranscript(visitId) {
    const visit = App.findVisit(visitId);
    if (!visit) {
      return App.refusal(`There is no visit ${visitId}.`, "visitId");
    }
    return {
      ok: true,
      visitId: visit.id,
      patient: visit.patient,
      reason: visit.reason,
      transcript: structuredClone(visit.transcript),
    };
  }

  /**
   * Check a procedure against the visit's synthetic plan: member status, copay and
   * whether prior authorization is needed. Reads only.
   *
   * :param visitId: The visit id.
   * :param cpt: The procedure code.
   * :return: The coverage result, or a refusal.
   */
  checkCoverage(visitId, cpt) {
    const visit = App.findVisit(visitId);
    if (!visit) {
      return App.refusal(`There is no visit ${visitId}.`, "visitId");
    }
    if (!Object.hasOwn(App.PROCEDURES, cpt)) {
      return App.refusal(`The demo coverage check does not know procedure code ${cpt}.`, "cpt");
    }
    const plan = App.PLANS[visit.planId];
    return {
      ok: true,
      visitId: visit.id,
      plan: plan.name,
      memberStatus: plan.memberStatus,
      officeVisitCopay: plan.officeVisitCopay,
      cpt: cpt,
      procedure: App.PROCEDURES[cpt],
      priorAuthRequired: plan.priorAuthCpt.includes(cpt),
      note: "Synthetic demo plan rules, not a real payer decision.",
    };
  }

  /**
   * Check a draft against its visit's transcript, without saving it. Each evidence line
   * must cite a turn that exists and share words with it, and each known medicine in the
   * note must also be in the transcript.
   *
   * :param args: visitId, the four sections and evidence [{statement, turn}].
   * :return: {ok: true, sections, evidence, flags} or a refusal.
   */
  checkDraft(args) {
    const visit = App.findVisit(args.visitId);
    if (!visit) {
      return App.refusal(`There is no visit ${args.visitId}.`, "visitId");
    }
    if (this.signed.has(visit.id)) {
      return App.refusal(`The note for ${visit.id} is already signed and cannot be changed.`, "visitId");
    }
    const sections = {};
    for (const name of App.SECTIONS) {
      sections[name] = App.plain(args[name]);
    }
    if (!sections.assessment || !sections.plan) {
      return App.refusal("A draft needs at least an assessment and a plan.", sections.assessment ? "plan" : "assessment");
    }
    const flags = [];
    const evidence = [];
    for (const item of args.evidence || []) {
      const statement = App.plain(item.statement);
      const turn = visit.transcript.find((entry) => entry.turn === item.turn);
      evidence.push({statement: statement, turn: item.turn});
      if (!turn) {
        flags.push(`"${statement}" cites turn ${item.turn}, which is not in the transcript.`);
        continue;
      }
      const spoken = new Set(App.words(turn.text));
      const shared = App.words(statement).filter((word) => word.length > 3 && spoken.has(word));
      if (shared.length === 0) {
        flags.push(`"${statement}" shares no words with turn ${item.turn}: check that it was said.`);
      }
    }
    if (evidence.length === 0) {
      flags.push("The draft cites no transcript turns as evidence.");
    }
    const spokenAll = new Set(App.words(visit.transcript.map((entry) => entry.text).join(" ")));
    const noteWords = App.words(App.SECTIONS.map((name) => sections[name]).join(" "));
    for (const drug of App.KNOWN_DRUGS) {
      if (noteWords.includes(drug) && !spokenAll.has(drug)) {
        flags.push(`The note names ${drug}, which nobody said in the visit.`);
      }
    }
    return {ok: true, visitId: visit.id, sections: sections, evidence: evidence, flags: flags};
  }

  /**
   * Save a draft note for a visit, replacing any earlier draft. The clinician can edit or
   * clear it on the page, so this can be undone.
   *
   * :param args: visitId, the four sections and evidence [{statement, turn}].
   * :return: The saved draft with its flags and the new version, or a refusal.
   */
  saveDraft(args) {
    const check = this.checkDraft(args);
    if (!check.ok) {
      return check;
    }
    const draft = {
      sections: check.sections,
      evidence: check.evidence,
      flags: check.flags,
    };
    this.drafts.set(check.visitId, draft);
    this.version += 1;
    this.selected = check.visitId;
    this.render();
    return {ok: true, visitId: check.visitId, draft: structuredClone(draft), version: this.version};
  }

  /**
   * Remove a visit's unsigned draft.
   *
   * :param visitId: The visit id.
   * :return: The new version, or a refusal.
   */
  clearDraft(visitId) {
    if (this.signed.has(visitId)) {
      return App.refusal(`The note for ${visitId} is already signed.`, "visitId");
    }
    if (!this.drafts.delete(visitId)) {
      return App.refusal(`There is no draft for ${visitId}.`, "visitId");
    }
    this.version += 1;
    this.render();
    return {ok: true, visitId: visitId, version: this.version};
  }

  /**
   * The read-only check that signing runs first: the draft exists, matches the version
   * the clinician saw, and a clinician name is given. Open safety flags do not block
   * signing: the confirmation dialog lists them, and the clinician decides.
   *
   * :param args: visitId, clinicianName and expectedVersion.
   * :return: {ok: true, ...details} or a refusal.
   */
  checkSign(args) {
    const visit = App.findVisit(args.visitId);
    if (!visit) {
      return App.refusal(`There is no visit ${args.visitId}.`, "visitId");
    }
    const name = App.plain(args.clinicianName);
    if (!name) {
      return App.refusal("Give the signing clinician's name.", "clinicianName");
    }
    if (this.signed.has(visit.id)) {
      return App.refusal(`The note for ${visit.id} is already signed.`, "visitId");
    }
    const draft = this.drafts.get(visit.id);
    if (!draft) {
      return App.refusal(`There is no saved draft for ${visit.id}. Save a draft first.`, "visitId");
    }
    if (args.expectedVersion !== this.version) {
      return App.refusal("The drafts changed since you last read them. Read the page again and check the draft before signing.", "expectedVersion");
    }
    return {ok: true, visitId: visit.id, patient: visit.patient, clinicianName: name, draft: draft, openFlags: draft.flags.length};
  }

  /**
   * Sign a visit's note. A signed note is final and cannot be changed on this page.
   *
   * :param args: visitId, clinicianName and expectedVersion.
   * :return: The signed note, or a refusal.
   */
  signNote(args) {
    const check = this.checkSign(args);
    if (!check.ok) {
      return check;
    }
    const note = {
      ...structuredClone(check.draft),
      signedBy: check.clinicianName,
      signedAt: new Date().toISOString(),
      signedWithOpenFlags: check.openFlags,
    };
    this.signed.set(check.visitId, note);
    this.drafts.delete(check.visitId);
    this.version += 1;
    this.render();
    return {ok: true, visitId: check.visitId, signedBy: note.signedBy, signedAt: note.signedAt, version: this.version};
  }

  /**
   * Make a text element.
   *
   * :param tag: The tag name.
   * :param text: The text.
   * :param className: An optional class.
   * :return: The element.
   */
  static element(tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) {
      node.textContent = text;
    }
    if (className) {
      node.className = className;
    }
    return node;
  }

  /**
   * Connect the page's controls and show the first visit.
   */
  start() {
    document.querySelector("#visit-select").addEventListener("change", this.onSelect.bind(this));
    document.querySelector("#draft-form").addEventListener("submit", this.onSaveDraft.bind(this));
    document.querySelector("#clear-draft").addEventListener("click", this.onClearDraft.bind(this));
    document.querySelector("#sign-form").addEventListener("submit", this.onSign.bind(this));
    document.querySelector("#coverage-form").addEventListener("submit", this.onCoverage.bind(this));
    this.render();
  }

  /**
   * Redraw the visit list, transcript, draft, flags and signed notes.
   */
  render() {
    const select = document.querySelector("#visit-select");
    const options = App.VISITS.map((visit) => {
      const option = App.element("option", `${visit.id} · ${visit.reason}`);
      option.value = visit.id;
      return option;
    });
    select.replaceChildren(...options);
    select.value = this.selected;
    const visit = App.findVisit(this.selected);
    document.querySelector("#visit-meta").textContent =
      `${visit.patient} · ${App.PLANS[visit.planId].name}`;
    const rows = visit.transcript.map((entry) => {
      const row = App.element("li", "", `turn ${entry.speaker.toLowerCase()}`);
      row.append(App.element("span", `${entry.turn} · ${entry.speaker}`, "speaker"), App.element("span", entry.text, "said"));
      return row;
    });
    document.querySelector("#transcript").replaceChildren(...rows);
    const draft = this.drafts.get(visit.id);
    const signed = this.signed.get(visit.id);
    const shown = signed || draft;
    for (const name of App.SECTIONS) {
      const field = document.querySelector(`#note-${name}`);
      field.value = shown ? shown.sections[name] : "";
      field.disabled = Boolean(signed);
    }
    document.querySelector("#note-evidence").value = shown
      ? shown.evidence.map((item) => `${item.turn}: ${item.statement}`).join("\n")
      : "";
    document.querySelector("#note-evidence").disabled = Boolean(signed);
    const flags = (draft ? draft.flags : []).map((flag) => App.element("li", flag));
    document.querySelector("#flags").replaceChildren(...flags);
    document.querySelector("#no-flags").hidden = !draft || draft.flags.length > 0;
    document.querySelector("#note-status").textContent = signed
      ? `Signed by ${signed.signedBy} at ${signed.signedAt}. A signed note cannot be changed.`
      : (draft ? `Draft saved (page version ${this.version}).` : "No draft yet.");
    const signedRows = [...this.signed.entries()].map(([id, note]) =>
      App.element("li", `${id}: signed by ${note.signedBy} at ${note.signedAt}`));
    document.querySelector("#signed-list").replaceChildren(...signedRows);
  }

  /**
   * Show another visit.
   *
   * :param event: The change event.
   */
  onSelect(event) {
    if (App.findVisit(event.target.value)) {
      this.selected = event.target.value;
      this.render();
    }
  }

  /**
   * Read the evidence box: one "turn: statement" per line.
   *
   * :return: The evidence list.
   */
  static parseEvidence(text) {
    const evidence = [];
    for (const line of String(text ?? "").split("\n")) {
      const match = line.match(/^\s*(\d+)\s*[:.-]\s*(.+)$/);
      if (match) {
        evidence.push({turn: Number(match[1]), statement: match[2]});
      }
    }
    return evidence;
  }

  /**
   * Save the draft from the page's own form.
   *
   * :param event: The submit event.
   */
  onSaveDraft(event) {
    event.preventDefault?.();
    const args = {visitId: this.selected, evidence: App.parseEvidence(document.querySelector("#note-evidence").value)};
    for (const name of App.SECTIONS) {
      args[name] = document.querySelector(`#note-${name}`).value;
    }
    const result = this.saveDraft(args);
    if (!result.ok) {
      document.querySelector("#note-status").textContent = result.reason;
    }
  }

  /**
   * Clear the draft from the page's own button.
   */
  onClearDraft() {
    const result = this.clearDraft(this.selected);
    if (!result.ok) {
      document.querySelector("#note-status").textContent = result.reason;
    }
  }

  /**
   * Sign from the page's own form, after the browser's own confirmation.
   *
   * :param event: The submit event.
   */
  onSign(event) {
    event.preventDefault?.();
    const args = {
      visitId: this.selected,
      clinicianName: document.querySelector("#clinician-name").value,
      expectedVersion: this.version,
    };
    const check = this.checkSign(args);
    if (!check.ok) {
      document.querySelector("#note-status").textContent = check.reason;
      return;
    }
    const warning = check.openFlags ? ` It has ${check.openFlags} open safety flag(s).` : "";
    if (typeof window !== "undefined" && !window.confirm(`Sign the note for ${check.visitId} as ${check.clinicianName}?${warning} A signed note cannot be changed.`)) {
      return;
    }
    this.signNote(args);
  }

  /**
   * Run the coverage check from the page's own form.
   *
   * :param event: The submit event.
   */
  onCoverage(event) {
    event.preventDefault?.();
    const result = this.checkCoverage(this.selected, document.querySelector("#coverage-cpt").value);
    document.querySelector("#coverage-result").textContent = result.ok
      ? `${result.procedure} (${result.cpt}) on ${result.plan}: member ${result.memberStatus}; prior authorization ${result.priorAuthRequired ? "REQUIRED" : "not required"}.`
      : result.reason;
  }
}

// Start only on the clinic page, not in the action bridge's frame.
if (typeof document !== "undefined" && document.querySelector("#visit-select")) {
  App.page = new App();
  App.page.start();
}
