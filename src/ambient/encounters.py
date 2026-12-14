"""Synthetic ambient visit transcripts (already speech-to-text and diarized).

Each encounter belongs to a seeded patient and exercises one real-world
ambient listening challenge: another language, an interpreter, code-switching,
sound-alike drugs, negation, family history. All data is fictional.
"""

ENCOUNTERS = [
    {
        "encounter_id": "E001",
        "patient_id": "P002",
        "specialty": "Orthopedics",
        "visit_date": "2026-10-02",
        "scenario": "Spanish-speaking patient, bilingual doctor; knee MRI needs prior auth",
        "turns": [
            ("DOCTOR", "Buenos días, señora Garcia. ¿Qué le trae hoy?"),
            ("PATIENT", "Me duele la rodilla derecha desde hace tres semanas, sobre todo al subir escaleras."),
            ("DOCTOR", "¿Se cayó o se golpeó la rodilla?"),
            ("PATIENT", "No, no me caí. Empezó después de caminar mucho."),
            ("DOCTOR", "¿Tiene hinchazón o la rodilla se traba?"),
            ("PATIENT", "Se hincha por la noche y a veces se traba."),
            ("DOCTOR", "Veo hinchazón en la rodilla derecha y dolor en la parte interna. La prueba de McMurray es positiva."),
            ("DOCTOR", "Puede ser una lesión del menisco. Vamos a pedir una resonancia magnética de la rodilla derecha."),
            ("DOCTOR", "Mientras tanto, tome ibuprofeno 400 miligramos cada ocho horas con comida, por diez días."),
            ("PATIENT", "Está bien, doctor. ¿Puedo seguir caminando?"),
            ("DOCTOR", "Sí, pero evite las escaleras y correr hasta tener el resultado."),
        ],
    },
    {
        "encounter_id": "E002",
        "patient_id": "P005",
        "specialty": "Primary Care",
        "visit_date": "2026-10-02",
        "scenario": "Negation and family history must not become the patient's diagnoses",
        "turns": [
            ("DOCTOR", "Hi David, what brings you in today?"),
            ("PATIENT", "I've had a cough for about a week, and a low fever the last two nights."),
            ("DOCTOR", "Any chest pain or shortness of breath?"),
            ("PATIENT", "No chest pain. No trouble breathing, just tired."),
            ("DOCTOR", "Any history of heart problems?"),
            ("PATIENT", "Not me, but my father had a heart attack at fifty-five."),
            ("DOCTOR", "Do you smoke?"),
            ("PATIENT", "I used to, I quit about five years ago."),
            ("DOCTOR", "Temperature is 100.8. I hear crackles at the right lower lung."),
            ("DOCTOR", "This looks like community-acquired pneumonia. I'd like a chest X-ray to confirm."),
            ("DOCTOR", "I'll start amoxicillin 1000 milligrams three times a day for seven days."),
            ("DOCTOR", "If you get short of breath or the fever goes above 103, go to urgent care. Follow up in one week."),
        ],
    },
    {
        "encounter_id": "E003",
        "patient_id": "P001",
        "specialty": "Internal Medicine",
        "visit_date": "2026-10-02",
        "scenario": "Sound-alike drug (hydralazine vs hydroxyzine), dose change, diabetes with CKD (HCC)",
        "turns": [
            ("DOCTOR", "John, your blood pressure today is 162 over 98, still high."),
            ("PATIENT", "I've been taking the lisinopril every morning like you said."),
            ("DOCTOR", "Good. Keep the lisinopril 20 milligrams daily. I'm adding hydralazine 25 milligrams three times a day."),
            ("PATIENT", "Hydralazine. Is that the same as the itch pill my wife takes?"),
            ("DOCTOR", "No, that one is hydroxyzine. Hydralazine is for blood pressure."),
            ("DOCTOR", "Your A1c came back at 8.4, up from 7.6, and your kidney function shows stage 3 chronic kidney disease."),
            ("DOCTOR", "So your type 2 diabetes is affecting the kidneys. I'm increasing metformin from 500 to 1000 milligrams twice a day."),
            ("PATIENT", "Okay. Should I still check my sugar at home?"),
            ("DOCTOR", "Yes, every morning. We'll repeat the A1c and a kidney panel in three months."),
        ],
    },
    {
        "encounter_id": "E004",
        "patient_id": "P004",
        "specialty": "Physical Medicine",
        "visit_date": "2026-10-02",
        "scenario": "French-speaking patient through an interpreter; lumbar MRI; Medicare is primary (COB)",
        "turns": [
            ("DOCTOR", "Please ask her where the pain is and how long she has had it."),
            ("INTERPRETER", "Où avez-vous mal et depuis combien de temps ?"),
            ("PATIENT", "J'ai mal au bas du dos depuis deux mois, et la douleur descend dans la jambe gauche."),
            ("INTERPRETER", "She has had low back pain for two months, and it goes down her left leg."),
            ("DOCTOR", "Any weakness, numbness, or trouble controlling her bladder?"),
            ("INTERPRETER", "Avez-vous une faiblesse, un engourdissement ou des problèmes pour contrôler la vessie ?"),
            ("PATIENT", "Un peu d'engourdissement dans le pied gauche. Pas de problème de vessie."),
            ("INTERPRETER", "Some numbness in the left foot. No bladder problems."),
            ("DOCTOR", "Straight leg raise is positive on the left. Reflexes are reduced at the left ankle."),
            ("DOCTOR", "This is likely lumbar radiculopathy. Six weeks of therapy has not helped, so I'm ordering an MRI of the lumbar spine."),
            ("DOCTOR", "Continue physical therapy twice a week, and start gabapentin 300 milligrams at bedtime."),
        ],
    },
    {
        "encounter_id": "E005",
        "patient_id": "P007",
        "specialty": "Endocrinology",
        "visit_date": "2026-10-02",
        "scenario": "Hindi-English code-switching in the same sentence",
        "turns": [
            ("DOCTOR", "Mr. Davis, how have your sugars been?"),
            ("PATIENT", "Doctor, subah ka sugar 180 aa raha hai, and evening mein bhi high rehta hai."),
            ("DOCTOR", "Are you taking the insulin glargine every night?"),
            ("PATIENT", "Haan, 20 units roz raat ko leta hoon. Lekin kabhi kabhi bhool jaata hoon."),
            ("DOCTOR", "Any low sugars, sweating or shakiness?"),
            ("PATIENT", "Nahi, koi low sugar nahi hua."),
            ("DOCTOR", "Your A1c is 9.1. Feet look fine, monofilament sensation is normal."),
            ("DOCTOR", "Let's increase glargine to 24 units at night and set a phone reminder so you don't miss doses."),
            ("DOCTOR", "I'm also referring you to a diabetes educator. Recheck A1c in three months."),
        ],
    },
    {
        "encounter_id": "E006",
        "patient_id": "P003",
        "specialty": "Cardiology",
        "visit_date": "2026-10-02",
        "scenario": "Echo ordered for a patient whose plan has terminated at the payer",
        "turns": [
            ("DOCTOR", "Robert, you mentioned chest tightness when walking uphill. How long has that been going on?"),
            ("PATIENT", "About a month. It goes away when I stop and rest, maybe two or three minutes."),
            ("DOCTOR", "Does it happen at rest or wake you up at night?"),
            ("PATIENT", "Never at rest."),
            ("DOCTOR", "There is a soft systolic murmur at the right upper sternal border. EKG today shows no acute changes."),
            ("DOCTOR", "This could be stable angina, and I want to check the heart valves. I'm ordering an echocardiogram and a stress test."),
            ("DOCTOR", "Start aspirin 81 milligrams daily and atorvastatin 40 milligrams at night."),
            ("DOCTOR", "If the pain comes at rest or lasts more than 15 minutes, call 911."),
        ],
    },
]


def list_encounters() -> list[dict]:
    """Summary of each encounter (no transcript text)."""
    return [{k: e[k] for k in ("encounter_id", "patient_id", "specialty", "visit_date", "scenario")}
            for e in ENCOUNTERS]


def get_encounter(encounter_id: str) -> dict:
    for e in ENCOUNTERS:
        if e["encounter_id"] == encounter_id:
            return {**e, "turns": [{"turn": i, "speaker": s, "text": t}
                                   for i, (s, t) in enumerate(e["turns"], start=1)]}
    raise ValueError(f"Unknown encounter {encounter_id!r}. Known: {', '.join(x['encounter_id'] for x in ENCOUNTERS)}")
