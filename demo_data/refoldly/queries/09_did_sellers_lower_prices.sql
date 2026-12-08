-- Question: Of the listings live at launch, how many lowered their price since launch?
-- Synthetic data. Launch is Nov 10; reprices count up to the story day.
-- Available from story day: 10
SELECT COUNT(*) AS live_at_launch,
       SUM(repriced_at >= '2026-11-10') AS repriced_since_launch,
       ROUND(100.0 * SUM(repriced_at >= '2026-11-10') / COUNT(*), 1) AS repriced_pct
FROM listings WHERE listed_at < '2026-11-10' AND (sold_at IS NULL OR sold_at >= '2026-11-10')
  AND (delisted_at IS NULL OR delisted_at >= '2026-11-10');
