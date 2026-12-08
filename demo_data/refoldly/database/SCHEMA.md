# Refoldly database schema (Synthetic)

Eight tables, one workbook each. All times are America/New_York. Story day N is November N, 2026.

Each workbook has the data on the first sheet and a `schema` sheet with the same column notes.

## Joins

| From | To | Meaning |
|---|---|---|
| listings.seller_id | users.user_id | Who listed it |
| checkout_sessions.buyer_id | users.user_id | Who started it |
| checkout_sessions.listing_id | listings.listing_id | Item in the cart |
| checkout_sessions.policy_id | fee_policies.policy_id | Fee rules at that moment |
| orders.session_id | checkout_sessions.session_id | Checkout it came from |
| orders.buyer_id | users.user_id | Buyer |
| orders.seller_id | users.user_id | Seller |
| orders.listing_id | listings.listing_id | Item sold |
| orders.policy_id | fee_policies.policy_id | Fee rules charged |
| payouts.order_id | orders.order_id | Order it belongs to |
| payouts.seller_id | users.user_id | Who gets paid |
| support_tickets.user_id | users.user_id | Who wrote in |
| support_tickets.order_id | orders.order_id | Related order, if any |

Two joins aren't ids: `users.fee_group` matches `fee_policies.applies_to_group` when the group is A or B, and a date falls inside `starts_on` to `ends_on`.

## How the main numbers are defined

| Metric | Definition |
|---|---|
| Visits | SUM(event_count) in app_events where event_type = 'visit' |
| Checkout starts | Rows in checkout_sessions |
| Checkout completions | Rows with completed = 1, by session_date |
| Checkout completion rate | completions / starts, same session_date |
| Item price | AVG(orders.item_price) by order_date |
| Seller payout per order | AVG(payouts.net_amount) where payout_type = 'sale', by orders.order_date. Refunds and rebates don't change it. |
| Fee revenue | SUM(orders.buyer_fee + orders.seller_fee) by order_date, before refunds and rebates |
| Refunds | SUM(orders.refund_amount) by refunded_at date |
| Tickets by topic | Rows in support_tickets by opened_date and topic |
| App errors | SUM(event_count) where event_type = 'app_error' |
| Rating | AVG(rating_value) where event_type = 'rating' |
| Speed | SUM(avg_load_ms * event_count) / SUM(event_count) where event_type = 'visit' |
| Sign-ups | Rows in users by signup_date, split by is_buyer and is_seller |

Baseline is the mean of the seven daily values for November 3 to 9. Checkout completion is the only alert. It turns on the first day completion is at least 15% below baseline and off on the second day in a row it's within 10%. Seller payout per order is shown as an effect and triggers nothing.

`order_status`, payout `status` and listing `status` show the state at the end of November 30. For an earlier day, use the timestamps.

## fee_policies

Which fee rules applied, to whom, and when. One row per policy period. 5 rows.

| Column | Type | Key | Description | Allowed values |
|---|---|---|---|---|
| policy_id | integer | PK | Policy period id | 1 to 5 |
| policy_name | text |  | Fee structure in force | Classic, Split Fees |
| seller_fee_pct | real |  | Share of item price the seller pays | 0.15 or 0.10 |
| buyer_fee_pct | real |  | Share of item price the buyer pays on top | 0 or 0.05 |
| buyer_fee_flat | real |  | Flat dollars the buyer pays on top | 0 or 1.50 |
| applies_to_group | text |  | Buyers covered; joins to users.fee_group | all, A, B |
| starts_on | date |  | First day in force |  |
| ends_on | date |  | Last day in force, empty if still in force | nullable |
| note | text |  | Plain description |  |

## users

Buyers and sellers. One person can be both. 6,407 rows.

| Column | Type | Key | Description | Allowed values |
|---|---|---|---|---|
| user_id | text | PK | User id | U00001 style |
| signup_date | date |  | Date the account was made |  |
| state | text |  | US state | two letters |
| acquisition_channel | text |  | How they found us | organic, referral, paid_social, app_store, event |
| is_buyer | integer |  | 1 if they buy | 0, 1 |
| is_seller | integer |  | 1 if they sell | 0, 1 |
| seller_tier | text |  | Seller size, empty for non-sellers | casual, regular, top |
| fee_group | text |  | Half-pause group for buyers. B was paused Nov 14 to 19, A stayed live. | A, B, nullable |
| platform | text |  | Phone platform | ios, android |

## listings

One row per item for sale. Each item sells at most once. 22,595 rows.

| Column | Type | Key | Description | Allowed values |
|---|---|---|---|---|
| listing_id | text | PK | Listing id | L00001 style |
| seller_id | text | FK users.user_id | Who listed it |  |
| category | text |  | Item type | tops, dresses, denim, outerwear, shoes, bags, kids |
| item_condition | text |  | Condition | new_with_tags, excellent, good, fair |
| original_list_price | real |  | Asking price when listed, dollars |  |
| list_price | real |  | Current asking price, dollars |  |
| listed_at | datetime |  | When it was listed |  |
| repriced_at | datetime |  | When the asking price was lowered, empty if never | nullable |
| status | text |  | State at the end of Nov 30 | active, sold, delisted |
| sold_at | datetime |  | When it sold | nullable |
| delisted_at | datetime |  | When the seller pulled it | nullable |

## checkout_sessions

One row per checkout start. A row with completed = 1 has an order. 23,959 rows.

| Column | Type | Key | Description | Allowed values |
|---|---|---|---|---|
| session_id | text | PK | Checkout id | C00001 style |
| buyer_id | text | FK users.user_id | Who started it |  |
| listing_id | text | FK listings.listing_id | Item in the cart |  |
| policy_id | integer | FK fee_policies.policy_id | Fee rules at that moment |  |
| started_at | datetime |  | Start time, New York |  |
| session_date | date |  | Start date | 2026-11-01 to 2026-11-30 |
| app_version | text |  | App version | 4.0, 4.1, 4.2 |
| platform | text |  | Phone platform | ios, android |
| item_price | real |  | Agreed item price in the cart, dollars |  |
| buyer_fee | real |  | Buyer fee for this cart, dollars | 0 under Classic |
| completed | integer |  | 1 if paid | 0, 1 |
| completed_at | datetime |  | When paid | nullable |
| abandoned_step | text |  | Step where the buyer left, empty if paid | cart, address, payment, nullable |

## orders

One row per paid checkout. 13,831 rows.

| Column | Type | Key | Description | Allowed values |
|---|---|---|---|---|
| order_id | text | PK | Order id | O00001 style |
| session_id | text | FK checkout_sessions.session_id | Checkout it came from | unique |
| buyer_id | text | FK users.user_id | Buyer |  |
| seller_id | text | FK users.user_id | Seller |  |
| listing_id | text | FK listings.listing_id | Item sold | unique |
| policy_id | integer | FK fee_policies.policy_id | Fee rules charged |  |
| ordered_at | datetime |  | Paid time, New York |  |
| order_date | date |  | Paid date |  |
| item_price | real |  | Agreed item price, dollars |  |
| buyer_fee | real |  | Fee the buyer paid, dollars |  |
| seller_fee | real |  | Fee the seller paid, dollars |  |
| buyer_total | real |  | item_price plus buyer_fee, shipping not included |  |
| order_status | text |  | State at the end of Nov 30 | complete, refunded |
| refund_amount | real |  | Dollars refunded, 0 if none |  |
| refunded_at | datetime |  | When refunded | nullable |
| refund_reason | text |  | Why | not_as_described, never_arrived, buyer_cancelled, fee_complaint, damaged, nullable |

## payouts

Money owed to sellers. One sale row per order, plus one rebate row per Split Fees order not refunded by the Nov 20 batch. 16,523 rows.

| Column | Type | Key | Description | Allowed values |
|---|---|---|---|---|
| payout_id | text | PK | Payout id | P00001 style |
| order_id | text | FK orders.order_id | Order it belongs to |  |
| seller_id | text | FK users.user_id | Who gets paid |  |
| payout_type | text |  | Use sale for payout per order. Rebates are separate. | sale, rebate |
| gross_amount | real |  | Item price, or rebate amount |  |
| seller_fee | real |  | Fee taken out |  |
| net_amount | real |  | gross_amount minus seller_fee |  |
| created_at | datetime |  | When the payout was recorded |  |
| paid_at | datetime |  | When the money left | nullable |
| status | text |  | State at the end of Nov 30 | paid, scheduled, reversed |

## support_tickets

One row per support ticket. 2,472 rows.

| Column | Type | Key | Description | Allowed values |
|---|---|---|---|---|
| ticket_id | text | PK | Ticket id | T0001 style |
| user_id | text | FK users.user_id | Who wrote in |  |
| order_id | text | FK orders.order_id | Related order, if any | nullable |
| topic | text |  | Topic tag | fees_and_charges, payout_amount, item_not_received, item_not_as_described, account_access, app_bug, listing_help, shipping_label |
| channel | text |  | How it came in | in_app, email, social |
| opened_at | datetime |  | Open time, New York |  |
| opened_date | date |  | Open date |  |
| first_response_at | datetime |  | First human reply | nullable |
| solved_at | datetime |  | When solved | nullable |
| status | text |  | State at the end of Nov 30 | open, solved |
| csat | integer |  | Score from 1 to 5 | nullable |

## app_events

App telemetry. Visits and errors are hourly counts, ratings are single rows. 6,941 rows.

| Column | Type | Key | Description | Allowed values |
|---|---|---|---|---|
| event_id | text | PK | Event row id | E00001 style |
| event_at | datetime |  | Hour start for counts, exact time for ratings |  |
| event_date | date |  | Date |  |
| event_type | text |  | What was counted | visit, app_error, rating |
| app_version | text |  | App version | 4.0, 4.1, 4.2 |
| platform | text |  | Phone platform | ios, android |
| error_code | text |  | Error type, none for visits and ratings | network_timeout, image_upload_failed, search_failed, cart_refresh_failed, none |
| event_count | integer |  | How many. Always SUM this, don't count rows. |  |
| rating_value | integer |  | Stars, only for ratings | 1 to 5, nullable |
| avg_load_ms | integer |  | Average screen load in that hour, milliseconds, only for visits. Weight by event_count. | nullable |
