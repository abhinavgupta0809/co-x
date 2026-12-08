-- Question: Split Fees revenue, and payouts that aren't sales
-- Synthetic data. Split Fees orders are the ones with a buyer fee (Classic has none).
SELECT (SELECT COUNT(*) FROM orders WHERE buyer_fee > 0) AS split_orders,
       (SELECT ROUND(SUM(buyer_fee), 2) FROM orders WHERE buyer_fee > 0) AS buyer_fees,
       (SELECT ROUND(SUM(seller_fee), 2) FROM orders WHERE buyer_fee > 0) AS seller_fees,
       (SELECT COUNT(*) FROM payouts WHERE payout_type != 'sale') AS non_sale_payouts,
       (SELECT COALESCE(ROUND(SUM(net_amount), 2), 0) FROM payouts WHERE payout_type != 'sale') AS non_sale_paid;
