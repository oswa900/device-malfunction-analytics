-- Analysis queries for DuckDB. Python runs each one by its name.
--
-- Available data (complete months only):
--   reports  = one row per report
--   problems = one row for each different problem in a report
--   months   = one row per complete month, including months with no reports
--
-- A report is not a confirmed failure. There is no data on how many devices are
-- in use, so these queries DO NOT calculate failure rates.

-- name: overview
SELECT COUNT(*) AS reports,
       MIN(date_received) AS first_date,
       MAX(date_received) AS last_date,
       COUNT(DISTINCT product_code) AS product_types,
       (SELECT COUNT(DISTINCT problem) FROM problems) AS problem_types,
       (SELECT COUNT(*) FROM problems) AS report_problem_pairs
FROM reports;

-- name: monthly_trend
-- Months have different lengths, so compare reports per day.
SELECT strftime(m.month_start, '%Y-%m') AS month,
       COUNT(r.report_key) AS reports,
       COUNT(r.report_key) / day(last_day(m.month_start)) AS reports_per_day
FROM months m
LEFT JOIN reports r ON date_trunc('month', r.date_received) = m.month_start
GROUP BY m.month_start
ORDER BY m.month_start;

-- name: top_problems
-- One report can have several problems, so the percentages can add up to over 100%.
SELECT problem,
       COUNT(*) AS reports,
       100.0 * COUNT(*) / (SELECT COUNT(*) FROM reports) AS pct_of_reports
FROM problems
GROUP BY problem
ORDER BY reports DESC, problem
LIMIT 20;

-- name: top_products
-- Pareto analysis. It includes reports with no product code, so 100% means all reports.
WITH totals AS (
    SELECT COALESCE(product_code, '(no code)') AS product_code,
           MODE(product_name) AS product_name,  -- the most common name
           COUNT(*) AS reports
    FROM reports
    GROUP BY ALL
)
SELECT product_code, product_name, reports,
       100.0 * reports / SUM(reports) OVER () AS pct_of_reports,
       100.0 * SUM(reports) OVER (
           ORDER BY reports DESC, product_code ROWS UNBOUNDED PRECEDING
       ) / SUM(reports) OVER () AS cumulative_pct
FROM totals
ORDER BY reports DESC, product_code
LIMIT 20;

-- name: product_increases
-- Compares each month with the median of the 3 months before it. An increase is
-- a reason to review the data. It does not prove that there is a quality problem.
WITH codes AS (
    SELECT product_code, MODE(product_name) AS product_name
    FROM reports
    WHERE product_code IS NOT NULL
    GROUP BY product_code
),
counts AS (
    SELECT product_code, date_trunc('month', date_received) AS month_start,
           COUNT(*) AS reports
    FROM reports
    WHERE product_code IS NOT NULL
    GROUP BY ALL
),
monthly AS (  -- includes zeros; otherwise, months without reports would be skipped
    SELECT c.product_code, c.product_name, m.month_start,
           COALESCE(n.reports, 0) AS reports,
           COALESCE(n.reports, 0) / day(last_day(m.month_start)) AS per_day
    FROM codes c
    CROSS JOIN months m
    LEFT JOIN counts n
        ON n.product_code = c.product_code AND n.month_start = m.month_start
),
compared AS (
    SELECT *,
           MEDIAN(per_day) OVER previous_3 AS usual_per_day,
           SUM(reports) OVER previous_3 AS previous_reports,
           LAG(month_start, 3) OVER (
               PARTITION BY product_code ORDER BY month_start
           ) AS third_previous_month
    FROM monthly
    WINDOW previous_3 AS (
        PARTITION BY product_code ORDER BY month_start
        ROWS BETWEEN 3 PRECEDING AND 1 PRECEDING
    )
)
SELECT strftime(month_start, '%Y-%m') AS month, product_code, product_name, reports,
       per_day, usual_per_day, per_day / usual_per_day AS times_usual
FROM compared
WHERE third_previous_month = month_start - INTERVAL 3 MONTH  -- no missing months
  AND reports >= 100          -- small totals change too much by chance
  AND previous_reports >= 100
  AND usual_per_day > 0
  AND per_day >= 2 * usual_per_day
ORDER BY times_usual DESC, month, product_code
LIMIT 20;

-- name: reporting_delay
-- Days between the event and its report, by month received. Only valid dates count.
-- coverage_pct shows the percentage of reports included.
SELECT strftime(date_received, '%Y-%m') AS month,
       COUNT(*) AS reports,
       100.0 * COUNT(*) FILTER (date_of_event <= date_received) / COUNT(*) AS coverage_pct,
       MEDIAN(date_received - date_of_event)
           FILTER (date_of_event <= date_received) AS median_days,
       QUANTILE_CONT(date_received - date_of_event, 0.9)
           FILTER (date_of_event <= date_received) AS p90_days
FROM reports
GROUP BY ALL
ORDER BY month;

-- name: data_quality
SELECT COUNT(*) AS reports,
       COUNT(*) FILTER (product_code IS NULL) AS no_product_code,
       COUNT(*) FILTER (problem_count = 0) AS no_problem,
       COUNT(*) FILTER (date_of_event IS NULL AND NOT event_date_invalid) AS no_event_date,
       COUNT(*) FILTER (event_date_invalid) AS invalid_event_date,
       COUNT(*) FILTER (date_of_event > date_received) AS event_after_report,
       COUNT(*) FILTER (device_count > 1) AS several_devices,
       COUNT(*) FILTER (repeated_problem_count > 0) AS repeated_problems,
       COALESCE(SUM(repeated_problem_count), 0)::BIGINT AS repeated_values_removed
FROM reports;

-- name: join_warning
-- Wrong: after the JOIN, each report is counted once for each problem. Reports
-- without problems disappear.
SELECT (SELECT COUNT(*) FROM reports JOIN problems USING (report_key)) AS wrong_after_join,
       (SELECT COUNT(*) FROM reports) AS correct_reports;
