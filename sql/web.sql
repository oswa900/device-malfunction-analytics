-- Summaries for the web dashboard. They never include individual reports.
--
-- Each report has one month and one specialty, so the website can add up these
-- counts for any filter. Medians cannot be added up or averaged, so they are
-- calculated for each month, both for all specialties and for each one.

-- name: report_counts
SELECT strftime(date_received, '%Y-%m') AS month,
       COALESCE(specialty, 'Sin especialidad') AS specialty,
       COUNT(*) AS reports,
       COUNT(*) FILTER (product_code IS NULL) AS no_product_code,
       COUNT(*) FILTER (problem_count = 0) AS no_problem,
       COUNT(*) FILTER (date_of_event IS NULL AND NOT event_date_invalid) AS no_event_date,
       COUNT(*) FILTER (event_date_invalid) AS invalid_event_date,
       COUNT(*) FILTER (date_of_event > date_received) AS event_after_report,
       COUNT(*) FILTER (device_count > 1) AS several_devices,
       COUNT(*) FILTER (repeated_problem_count > 0) AS repeated_problems
FROM reports
GROUP BY ALL
ORDER BY ALL;

-- name: product_names
SELECT product_code, COALESCE(MODE(product_name), 'Sin nombre') AS product_name
FROM reports
WHERE product_code IS NOT NULL
GROUP BY product_code
ORDER BY product_code;

-- name: product_counts
SELECT strftime(date_received, '%Y-%m') AS month,
       COALESCE(specialty, 'Sin especialidad') AS specialty,
       product_code,
       COUNT(*) AS reports
FROM reports
WHERE product_code IS NOT NULL
GROUP BY ALL
ORDER BY ALL;

-- name: problem_counts
-- Each problem appears only once per report, so COUNT(*) counts reports.
SELECT strftime(r.date_received, '%Y-%m') AS month,
       COALESCE(r.specialty, 'Sin especialidad') AS specialty,
       p.problem,
       COUNT(*) AS reports
FROM problems p
JOIN reports r USING (report_key)
GROUP BY ALL
ORDER BY ALL;

-- name: delays
-- A NULL specialty means "all specialties".
SELECT strftime(date_received, '%Y-%m') AS month,
       specialty_name AS specialty,
       COUNT(*) AS covered_reports,
       MEDIAN(date_received - date_of_event) AS median_days,
       QUANTILE_CONT(date_received - date_of_event, 0.9) AS p90_days
FROM (
    SELECT *, COALESCE(specialty, 'Sin especialidad') AS specialty_name
    FROM reports
    WHERE date_of_event <= date_received
)
GROUP BY GROUPING SETS ((month, specialty_name), (month))
ORDER BY month, specialty NULLS FIRST;
