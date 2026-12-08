-- Question: What are refunds for, by day refunded?
-- Synthetic data.
SELECT date(refunded_at) AS day, refund_reason, COUNT(*) AS refunds, ROUND(SUM(refund_amount), 2) AS dollars
FROM orders WHERE refunded_at IS NOT NULL GROUP BY 1, 2 ORDER BY 1, dollars DESC;
