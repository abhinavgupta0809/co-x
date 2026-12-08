-- Question: Did traffic, app errors or ratings move?
-- Synthetic data.
SELECT event_date, SUM(CASE WHEN event_type = 'visit' THEN event_count END) AS visits,
       SUM(CASE WHEN event_type = 'app_error' THEN event_count END) AS app_errors,
       ROUND(AVG(rating_value), 2) AS avg_rating, COUNT(rating_value) AS ratings
FROM app_events GROUP BY event_date ORDER BY event_date;
