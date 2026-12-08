-- Question: Checkout completion by app version, from Nov 8
-- Synthetic data. From Nov 8 to the story day.
-- Available from story day: 8
SELECT session_date, app_version, COUNT(*) AS starts, SUM(completed) AS completions,
       ROUND(100.0 * SUM(completed) / COUNT(*), 1) AS completion_pct
FROM checkout_sessions WHERE session_date >= '2026-11-08'
GROUP BY session_date, app_version ORDER BY session_date, app_version;
