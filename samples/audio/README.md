# Synthetic ambient visit recording

`A001_cough_visit_synthetic.mp3` is an 87-second role-play of a primary care visit, generated with
offline text-to-speech (espeak-ng with MBROLA voices): a male voice for the doctor, a female voice for
the patient. No real person or patient is involved.

`A001_cough_visit_script.json` is what was actually said, turn by turn, so you can compare it with what
speech-to-text produces (word errors, drug names, numbers).

What the visit contains, for testing the later stages:

| In the conversation | What the note should do |
|---|---|
| "No chest pain" | Document as a negative, not as chest pain |
| "My mother has asthma" | Family history, not the patient's diagnosis |
| "Never smoked" | Never smoker |
| Lisinopril 10 mg (continue), amoxicillin 1000 mg TID x 7 days (start) | Medications with exact doses |
| Crackles in the left lower lung, temp 101.2, O2 95% | Exam findings, left side |
| Chest X-ray | Order (CPT 71046) |
| Pneumonia | Suspected diagnosis |

Upload the MP3 to a Databricks volume (Catalog → workspace → ambient → recordings → Upload to this
volume) and transcribe it with the notebook cells in the project guide.
