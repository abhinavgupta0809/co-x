-- Question: Checkout completion and payout per order, by fee group
-- Synthetic data. Only the group-only fee policies are counted.
-- Available from story day: 14
SELECT u.fee_group, f.policy_name, COUNT(*) AS starts, SUM(c.completed) AS completions,
       ROUND(100.0 * SUM(c.completed) / COUNT(*), 1) AS completion_pct, ROUND(AVG(p.net_amount), 2) AS payout_per_order
FROM checkout_sessions c JOIN users u ON u.user_id = c.buyer_id JOIN fee_policies f ON f.policy_id = c.policy_id
LEFT JOIN orders o ON o.session_id = c.session_id
LEFT JOIN payouts p ON p.order_id = o.order_id AND p.payout_type = 'sale'
WHERE f.applies_to_group != 'all'
GROUP BY u.fee_group, f.policy_name ORDER BY u.fee_group;
