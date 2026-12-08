-- Question: What did a seller take home per order each day, next to the fee they paid?
-- Synthetic data.
SELECT o.order_date, COUNT(*) AS orders, ROUND(AVG(o.item_price), 2) AS avg_item_price,
       ROUND(AVG(p.seller_fee), 2) AS avg_seller_fee, ROUND(AVG(p.net_amount), 2) AS payout_per_order
FROM orders o JOIN payouts p ON p.order_id = o.order_id AND p.payout_type = 'sale'
GROUP BY o.order_date ORDER BY o.order_date;
