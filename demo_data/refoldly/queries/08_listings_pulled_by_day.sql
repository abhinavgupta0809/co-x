-- Question: Listings pulled each day, with average list price and count at $60 and up
-- Synthetic data.
SELECT date(delisted_at) AS day, COUNT(*) AS pulled, ROUND(AVG(list_price), 2) AS avg_list_price,
       SUM(list_price >= 60) AS pulled_60_and_up
FROM listings WHERE delisted_at IS NOT NULL GROUP BY 1 ORDER BY 1;
