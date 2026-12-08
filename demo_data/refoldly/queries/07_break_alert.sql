-- Question: How far is checkout completion from the Nov 3 to 9 baseline each day?
-- Synthetic data.
-- Available from story day: 9
WITH d AS (SELECT session_date, 1.0 * SUM(completed) / COUNT(*) AS rate FROM checkout_sessions GROUP BY session_date),
     b AS (SELECT AVG(rate) AS base FROM d WHERE session_date BETWEEN '2026-11-03' AND '2026-11-09')
SELECT session_date, ROUND(100 * rate, 1) AS completion_pct, ROUND(100 * (rate / base - 1), 1) AS change_vs_baseline_pct,
       rate <= 0.85 * base AS at_least_15_below, rate >= 0.90 * base AS within_10
FROM d, b ORDER BY session_date;
