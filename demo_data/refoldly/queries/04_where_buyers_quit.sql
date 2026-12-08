-- Question: At which step do buyers leave, before launch and on the story day?
-- Synthetic data. The story day is the last day in the table.
-- Available from story day: 13
WITH story AS (SELECT MAX(session_date) AS day FROM checkout_sessions)
SELECT CASE WHEN c.session_date = s.day THEN 'Nov ' || CAST(strftime('%d', s.day) AS INTEGER)
            ELSE 'Baseline Nov 3-9' END AS period, c.app_version, c.abandoned_step,
       COUNT(*) AS abandoned
FROM checkout_sessions c JOIN story s ON 1 = 1
WHERE c.completed = 0 AND (c.session_date BETWEEN '2026-11-03' AND '2026-11-09' OR c.session_date = s.day)
GROUP BY 1, 2, 3 ORDER BY 1, 2, 4 DESC;
