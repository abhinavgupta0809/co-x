-- Question: What are people writing to Support about each day?
-- Synthetic data.
SELECT opened_date, topic, COUNT(*) AS tickets, ROUND(AVG(csat), 1) AS avg_csat
FROM support_tickets GROUP BY opened_date, topic ORDER BY opened_date, tickets DESC;
