# Agentic Clinic: business case (draft for investors)

> Status: draft. Every market figure below is an approximate public estimate or an
> assumption to validate with customers and cited sources before it goes in front of an
> investor. The demo uses synthetic data only.

## 1. The problem

| Pain | Who feels it | Why it matters |
| --- | --- | --- |
| Clinical documentation | Physicians, nurses, therapists | Clinicians spend a large share of their day on notes and EHR work (studies have reported roughly 1–2 hours of desk/EHR work per hour of patient time). It drives burnout and limits how many patients they can see. |
| AI scribe trust | Clinicians, compliance, malpractice insurers | Current AI scribes can add facts nobody said (hallucinations) or change doses. Notes are hard to verify, so clinicians re-read everything, which erases part of the time saved. |
| Prior authorization | Clinic staff, payers, patients | Practices report handling dozens of prior-auth requests per physician per week, mostly by phone, fax and portals; care is delayed while they wait. |
| Closed ecosystems | Clinics, smaller payers | Each EHR, scribe and payer portal is its own silo. Agents cannot talk across vendors. |

**Regulatory tailwind (verify dates):** the US CMS Interoperability and Prior Authorization
Final Rule (CMS-0057-F) requires many payers to offer electronic prior-authorization
APIs, with most API requirements starting in January 2027. Payers will need ways to make
their rules machine-readable, which is what the health plan site does.

## 2. The solution

Two open agentic websites that work together:

1. **Clinic (provider side):** an ambient scribe whose notes are *evidence-linked*: every
   fact cites the transcript turn it came from. The page itself flags any citation of a
   missing turn, any statement that matches nothing in that turn, and any medicine nobody
   said. A second agent reviews the draft. Only the clinician can sign.
2. **Health plan (payer side):** publishes its coverage and prior-auth rules as an agent.
   The clinic's agent asks it directly, after the clinician agrees on a consent card,
   sending only the plan, procedure code and clinical facts. No patient identifiers cross.

**What's different:**
- **Verifiable notes:** evidence links instead of "trust the black box".
- **Open standard:** any clinic agent can talk to any payer agent by URL, with no point-to-point integration.
- **User-controlled AI:** the clinic chooses its model and pays for it; it can pick a private or on-premises model.

## 3. Who pays (business model)

The agent definitions and runtime are open source (a challenge requirement, and a
distribution advantage). Revenue comes from what hospitals and payers need around them:

| Product | Customer | Pricing model (assumption) |
| --- | --- | --- |
| **Clinic Pro**: hosted scribe with EHR integration (FHIR), real speech-to-text, audit trail, SSO, HIPAA BAA | Clinics, hospital groups | Per clinician per month |
| **Payer Policy Agent**: turns a payer's medical policies into a maintained, versioned agent and prior-auth API aligned with the regulation | Health plans, utilization-management vendors | Annual license plus per-transaction fee |
| **Evaluation and safety service**: hallucination and omission testing for any scribe, using evidence-linked gold sets | Scribe vendors, health systems' AI governance teams | Per evaluation or subscription |
| **Implementation services** | Larger systems | Fixed-fee projects |

## 4. ROI model (illustrative, every input is an assumption)

### For a clinic, per clinician per year
| Input | Assumption |
| --- | --- |
| Documentation time today | 1.5 h per clinic day |
| Share saved with a verifiable scribe | 40% |
| Clinic days per year | 220 |
| Value of a clinician hour (extra visits or less overtime) | $150 |
| Prior-auth staff time saved | 2 h per week at $35/h |
| Price of Clinic Pro | $250 per month |

- Documentation: 1.5 × 40% × 220 = **132 hours** → 132 × $150 = **$19,800**
- Prior-auth staff time: 2 × 48 weeks × $35 = **$3,360**
- Annual value ≈ **$23,160** against a cost of **$3,000** → about **7.7×** return, payback in about **7 weeks**

Halve every benefit assumption and the return is still about **3.9×**. Validate all of it in a pilot by
measuring note time, edit rates and prior-auth turnaround before and after.

### For a payer
- Fewer phone and fax prior-auth contacts, and a compliant API for the regulation.
- Fewer requests submitted without the needed criteria, because clinics' agents check
  the public criteria before they submit.
- Measure: cost per prior-auth transaction, first-pass approval rate, turnaround time.

## 5. Why now and why us
- Ambient scribes are already being adopted, and the next question buyers ask is *"how do we verify it?"*
- The prior-auth API deadline creates budget on the payer side.
- An open agent standard is forming now; early, reference-quality healthcare agents can become the default.
- Founder insight: business analysis and product work on real ambient-listening and payer workflows (keep employer-confidential details out of all materials).

## 6. Risks and how we handle them

| Risk | Mitigation |
| --- | --- |
| Patient privacy (HIPAA, GDPR) | No identifiers cross sites; BAA-covered hosting and models for production; on-premises model option; audit log |
| Clinical safety and liability | Evidence links, automatic flags, second-agent review, clinician sign-off; never autonomous orders or diagnoses |
| Regulation of clinical software | Position as documentation support with the clinician in control; get regulatory advice before any diagnostic features |
| Model errors with accents and languages | Evaluation sets across specialties, accents and languages; publish accuracy, omission and hallucination rates |
| Large incumbents (EHR and scribe vendors) | Open standard and payer network effects; partner rather than compete (sell the payer agent and the evaluation service to incumbents) |
| Adoption by payers | Start with one regional payer or a utilization-management vendor; regulatory deadline helps |

## 7. Roadmap and use of funds (example)

| Phase | Months | Milestones |
| --- | --- | --- |
| 0. Challenge prototype | Now | Two linked open agentic websites, conformance-checked, synthetic data |
| 1. Pilot | 1–6 | Real speech-to-text, FHIR export, one clinic and one payer pilot, evaluation set of 200+ visits, security review |
| 2. Product | 6–18 | HIPAA-ready hosting, EHR integrations, payer policy authoring tool, SOC 2 |
| 3. Scale | 18+ | Multi-payer network, more specialties and languages, international markets |

A seed round would mainly fund: clinical and compliance expertise, two or three engineers,
security certification, and pilot implementation costs. Size it from the pilot plan, not
from this draft.

## 8. What an investor will ask, and the evidence to collect
1. **Pilot data:** minutes saved per note, edit rate, flags caught, prior-auth turnaround.
2. **Letters of intent** from a clinic group and a payer.
3. **Unit economics:** model cost per visit (tokens) versus price per clinician.
4. **Compliance plan:** BAA-covered vendors, data flow diagram, security roadmap.
5. **IP and ownership:** confirm your employer's policy on side projects and inventions before raising money.
