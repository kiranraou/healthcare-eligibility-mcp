-- Ambient listening queries for Databricks Free Edition.
-- Run `python -m src.ambient.pipeline --backend databricks` first, then paste each query into
-- the SQL Editor, or add them as datasets to an AI/BI Dashboard (Dashboards -> Create dashboard -> Data).
-- Tables live in workspace.eligibility unless you changed DATABRICKS_CATALOG / DATABRICKS_SCHEMA.

-- 1. KPI tiles: notes drafted, average grounding, notes that need a close review
SELECT COUNT(*)                                          AS notes_drafted,
       ROUND(AVG(grounded_pct), 1)                       AS avg_grounded_pct,
       SUM(CASE WHEN high_flags > 0 THEN 1 ELSE 0 END)   AS notes_needing_close_review,
       SUM(orders)                                       AS orders_captured
FROM workspace.eligibility.silver_ambient_notes;

-- 2. Note quality by specialty (bar chart: specialty vs avg_grounded_pct / high_flags)
SELECT * FROM workspace.eligibility.gold_ambient_quality ORDER BY high_flags DESC;

-- 3. Safety flags by type (bar chart, colored by severity)
SELECT * FROM workspace.eligibility.gold_ambient_flag_summary ORDER BY occurrences DESC;

-- 4. Languages spoken in visits (multilingual coverage)
SELECT TRIM(lang) AS language, COUNT(*) AS visits
FROM workspace.eligibility.silver_ambient_notes
LATERAL VIEW EXPLODE(SPLIT(spoken_languages, ',')) AS lang
GROUP BY TRIM(lang)
ORDER BY visits DESC;

-- 5. Payer worklist: orders that need prior auth, a referral, or an eligibility fix (table)
SELECT * FROM workspace.eligibility.gold_ambient_payer_worklist ORDER BY visit_date, encounter_id;

-- 6. Every high-severity flag with its detail, for the clinical review queue (table)
SELECT n.encounter_id, n.specialty, f.flag_type, f.detail
FROM workspace.eligibility.silver_ambient_flags f
JOIN workspace.eligibility.silver_ambient_notes n ON f.encounter_id = n.encounter_id
WHERE f.severity = 'high'
ORDER BY n.encounter_id;

-- 7. Drill into one drafted note (the full JSON the doctor reviews)
SELECT encounter_id, specialty, spoken_languages,
       note_json:patient_summary.language AS summary_language,
       note_json:patient_summary.text     AS patient_summary,
       note_json
FROM workspace.eligibility.silver_ambient_notes
WHERE encounter_id = 'E001';
