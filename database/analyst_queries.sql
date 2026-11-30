-- Starter queries for the analyst. Run against database/ilfa.duckdb.
-- Important: `total` is the exported document amount, not confirmed paid revenue.
-- Do not name SUM(total) as revenue until the clinic/analyst approves this business rule.

-- 1) Patient activity: visit frequency and observed date range.
SELECT
    patient_id,
    COUNT(DISTINCT visit_id) AS frequency,
    MIN(visit_date) AS first_visit_date,
    MAX(visit_date) AS last_visit_date
FROM visits
GROUP BY patient_id;

-- 2) Counts per visit, including visits without any service lines.
SELECT
    v.visit_id,
    v.patient_id,
    v.visit_date,
    COUNT(s.service_line_id) AS service_line_count
FROM visits v
LEFT JOIN service_lines s ON s.visit_id = v.visit_id
GROUP BY v.visit_id, v.patient_id, v.visit_date;

-- 3) Service occurrence (raw/normalized key only; semantic grouping is not curated yet).
SELECT
    service_key,
    MIN(service_raw) AS example_raw_name,
    COUNT(*) AS line_count,
    COUNT(DISTINCT visit_id) AS visit_count
FROM service_lines
WHERE service_key IS NOT NULL
GROUP BY service_key
ORDER BY line_count DESC;

-- 4) Quality issues by type.
SELECT issue_code, severity, COUNT(*) AS issue_count
FROM data_quality_issues
GROUP BY issue_code, severity
ORDER BY issue_code, severity;

-- 5) Cost-field discrepancy examples for manual business review.
-- Raw values remain stored separately; this query does not decide which field is revenue.
SELECT
    v.source_visit_number,
    s.source_row_number,
    s.service_raw,
    s.quantity_raw,
    s.price_raw,
    s.total_raw
FROM service_lines s
JOIN visits v ON v.visit_id = s.visit_id
WHERE s.quantity IS NOT NULL
  AND s.price IS NOT NULL
  AND s.total IS NOT NULL
  AND ABS(s.price * s.quantity - s.total) > 0.01
LIMIT 50;

-- 6) Service lines with no name: must be reviewed, not silently deleted.
SELECT
    v.source_visit_number,
    s.source_row_number,
    s.doctor_raw,
    s.quantity_raw,
    s.price_raw,
    s.total_raw
FROM service_lines s
JOIN visits v ON v.visit_id = s.visit_id
WHERE s.service_raw IS NULL;

-- 7) Candidate duplicate service rows. Results are candidates only; never auto-delete.
SELECT
    v.patient_id,
    v.visit_date,
    s.service_key,
    s.total,
    COUNT(*) AS row_count
FROM service_lines s
JOIN visits v ON v.visit_id = s.visit_id
WHERE s.service_key IS NOT NULL
GROUP BY v.patient_id, v.visit_date, s.service_key, s.total
HAVING COUNT(*) > 1
ORDER BY row_count DESC;
