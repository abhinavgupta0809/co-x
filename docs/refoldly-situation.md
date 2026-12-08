# Refoldly: the situation

As of 2026-11-30. The story behind the synthetic dataset in `demo_data/refoldly/`.

Everything about Refoldly is **Simulated**. The rivals eBay (with Depop), Etsy and ThredUp are real. Story day N is November N, 2026. Numbers are computed from `demo_data/refoldly/database/` (see `SCHEMA.md`). They're full-day totals for that story day.

## 1. The situation

Refoldly is a fictional phone app where people buy and sell second-hand clothes. About 60 people work there. On day 10 it cuts the seller fee and adds a fee buyers see at checkout. By day 13 fewer buyers finish checkout, and sellers take home less than before.

| | Before day 10 (Classic) | Split Fees, from day 10 |
|---|---|---|
| Buyer pays | item price, no buyer fee | item price + 5% + $1.50 |
| Seller pays | 15% of the item price | 10% of the item price |
| Where the buyer sees the fee | nothing to see | app 4.2: on the last screen only. App 4.1: earlier |

**What breaks:** checkout completion goes from a 62.0% baseline (days 3 to 9) to 48.1% on day 13, down 22.4%. Payout per order goes from $32.60 to $26.27, down 19.4%.

**Why no one can explain it alone.** Each person holds one piece:

| Who | Piece | Collection | Starts as | What it causes |
|---|---|---|---|---|
| Rina, CEO | A board promise set the launch date | `ceo-board` | private until day 13 | No time to fix what was open |
| Theo, Product | The PRD assumed sellers would cut prices | `prod-prd` | private until day 13 | Few did, so the fee came on top |
| Ishan, Tech | App 4.2 shows the fee only on the last screen. The fix was deferred | `tech-release-gap` | private until day 13 | Buyers are surprised at the final step |
| Dalia, Marketing | A "lower fees" campaign is live | `mkt-campaign` | private until day 13 | We keep promising the opposite |
| Peter, Data and Finance | The model held conversion flat | `fin-fee-model` | private until day 13 | Nobody planned for fewer orders |
| Dalia, Marketing | Memo: a rival switch like this went badly | `mkt-rival-memo` | private until day 30 | The warning goes unread |

**The decision:** keep Split Fees, fix it, or undo it. Then decide what has to be different when Fees 2.0 opens on day 30.

## 2. Five people, five jobs

"Has not seen" means they haven't read it. Every piece starts private, which means not yet shared with the team's Co-X. It doesn't mean colleagues never talked.

### Rina Castellan, CEO
> "The tenth holds. Bring me the plan that fits it."

- **Owns:** the company result, the board, and the final call when two VPs disagree.
- **Goal:** keep the board promise: lower seller fees live on day 10.
- **Pressure:** she set the launch date in front of the board. Every slip is hers to explain.
- **Knows:** the board promise that fixed the date. She hasn't told the team why. Headline orders and growth.
- **Has not seen:** that the model held conversion flat, that the buyer fee shows up late, and that a rival memo exists.
- **Keeps private:** the board note, until she shares it on day 13. Plus one private (`ceo-private`) and one switched off (`ceo-off`), not about the break.
- **Disagrees with:** Ishan (she puts the date before the fix) and Peter (she wants a call today, he wants one more cut of the data).
- **Can decide:** launch date, pause, rollback, the rebate, and who speaks to the press.

### Theo Marlowe, VP Product, also support
> "Sellers asked for this. One bad screen is not a bad idea."

- **Owns:** the Split Fees PRD, the roadmap, and the support queue.
- **Goal:** more listings at lower prices, because sellers keep more.
- **Pressure:** it's his idea, and the angry tickets land on his own team.
- **Knows:** the PRD assumed sellers would cut prices. Tickets by topic, every hour.
- **Has not seen:** that the fee screen fix was deferred, that the model held conversion flat, and the rival memo.
- **Keeps private:** the price assumption in the PRD, until day 13. Plus `prod-private` and `prod-off`, not about the break.
- **Disagrees with:** Ishan (a late screen is a bug, not a reason to kill it) and Peter (one bad guess, not a bad plan).
- **Can decide:** feature scope, PRD changes, support replies, and when Fees 2.0 opens.

### Ishan Veras, VP Tech, engineering
> "Nothing is crashing. The app is doing exactly what we shipped."

- **Owns:** the app, releases, the fee switch, and the dev docs.
- **Goal:** ship 4.2 without an incident, and get the fee onto an earlier screen.
- **Pressure:** he gave up the fix to hit the date. Now it looks like his bug.
- **Knows:** in app 4.2 the fee appears only on the last screen. The fix (RFD-2231) was deferred to 4.3.
- **Has not seen:** that the PRD counted on sellers cutting prices, that the model held conversion flat, and the rival memo.
- **Keeps private:** the deferred fix, until he shares it on day 13. Plus `tech-private` and `tech-off`, not about the break.
- **Disagrees with:** Rina (the date should have moved) and Theo (patching the screen won't fix prices).
- **Can decide:** the release, the switch for half or all buyers, the fix, and the rollback itself.

### Dalia Okafor, VP Marketing
> "Our ad still says lower fees. Our sellers are walking out."

- **Owns:** the brand, the app rating, campaigns, and seller and buyer sign-ups.
- **Goal:** a launch sellers talk about, and a rating that holds.
- **Pressure:** she's paying for an ad whose promise stops being true.
- **Knows:** the Keep More campaign promises lower fees, and the push goes to buyers too. A rival memo sits in her files.
- **Has not seen:** what her own memo says: nobody has read it. Also the deferred fix and the flat-conversion assumption.
- **Keeps private:** the campaign until day 13, the rival memo until day 30. Plus `mkt-private` and `mkt-off`, not about the break.
- **Disagrees with:** Theo (pause everyone, sellers come first) and Peter (a flat rebate leaves some sellers short).
- **Can decide:** the campaign, what sellers are told, and whether to share the memo.

### Peter Lindqvist, VP Data and Finance
> "Give me the split by group and I will tell you which story is true."

- **Owns:** the fee model, the database, data checks, refunds, and seller payouts.
- **Goal:** numbers people can trust, and fee revenue on plan.
- **Pressure:** his model approved the launch. If it was wrong, the plan was wrong.
- **Knows:** the model held conversion flat. Every number in the database.
- **Has not seen:** why buyers left: the late screen, the price assumption, the campaign, and the rival memo.
- **Keeps private:** the flat model, until he shares it on day 13. Plus `fin-private` and `fin-off`, not about the break.
- **Disagrees with:** Rina (one more cut before a call) and Dalia (one flat rebate he can compute, not a custom one).
- **Can decide:** which numbers count, the rebate math, and whether the model stays shared.

## 3. The 30 days

| Days | Phase | Completion |
|---|---|---|
| 1 to 9 | Build | steady near 62% |
| 10 to 13 | Live for all buyers | 59.8% on day 10, 48.1% on day 13 |
| 14 to 19 | Half paused: group B on Classic, group A on Split Fees | A 46.0%, B 56.1% |
| 20 to 29 | Rolled back, recovering | 53.9% on day 20, alert clears on day 23 |
| 30 | Fees 2.0 opens | 61.3% |

The alert is on for days 13 to 22. Key events: go / no-go 9, launch 10, the break 13, campaign off 15, rollback and rebate 20, alert clears 23, Fees 2.0 30.

| Moment | Rina | Theo | Ishan | Dalia | Peter |
|---|---|---|---|---|---|
| Days 1 to 9, build | Promised the board the tenth. Asks what falls out of the plan to fit it. | Writes the PRD. Assumes sellers will cut prices. | Moves the early fee line to 4.3 so 4.2 can ship on time. | Gets Keep More signed off. A research memo sits in her files, unread. | Finishes the model. Conversion and item price are held flat. |
| Day 10, launch | Sees the fees go live on her date. | Sees adoption at 100% of checkouts. Wants three full days before anyone touches it. | Starts the 4.2 release: 3% of checkouts. | Starts Keep More ads and the seller email. | Sees item price at $35.52, baseline $38.35. Says nothing yet. |
| Day 13, the break | What broke jumps to the top. Calls all five for 8:30 pm. | Funnel jumps up: 36% quit at payment, 13% is normal. | Sees 43.6% on app 4.2, 60.5% on 4.1. Errors look normal. | Sends the noon push to everyone. 88 listings pulled, 11 is normal. | Sees payout per order at $26.27, baseline $32.60. |
| Days 14 to 19, half paused | Owns up to the board on day 18. | Tells the team the PRD was wrong: few sellers repriced. | Runs the split: group B on Classic, group A on Split Fees. | Turns Keep More off on day 15. | Marks his model failed on day 16. Prices three rebates. |
| Day 20, rollback | Rolls back for all. Tells the whole company. | Moves the PRD lesson to the top of his page. | Classic fees for every buyer from midnight. | Tells sellers: $3.00 back on every Split Fees sale. | Runs 2,692 rebates, $8,076 in total. |
| Days 21 to 29, recovery | Orders back within 5% of baseline from day 27. | Completion back within 5% from day 24. | Builds 4.3 with the early fee line. | Delistings normal from day 22. Rating is slowest, 4.08 on day 29. | Payout per order back within 5% from day 27. |
| Day 30, Fees 2.0 | One rule: someone else says what would prove each number wrong. | Opens the draft. The finder shows past work, not the memo. | Brings the rollback notes. | Shares the memo. It lands on top, marked New. | Brings the model that failed, with the reason. |

## 4. The script: six decisions

**The data follows the fixed story.** If you vote differently, play out why, then move the story day forward. Your vote doesn't change a single number.

For each one: set the story day, let each person look at their own screen, argue, vote, then read the outcome.

### 1. Day 9: launch on the 10th, or delay?
Everyone says go, and each leaves something out. Challenge: use your own piece to talk the room into B or C.

Options: **A** launch on the 10th. **B** delay a week, to the 17th. **C** launch to a small share of buyers.

| Who | Wants | Argument |
|---|---|---|
| Rina | A | The tenth holds. A slip needs a number, not a worry. |
| Theo | A | Baseline is clean. Launches are noisy, so give it three full days. |
| Ishan | A | Green. There's a list of known gaps, and none of them block. |
| Dalia | A | Keep More is built and booked. Sellers love the line. |
| Peter | A | Green on the rates. But has anyone outside this company tried it? |

**Story outcome: A.** Launch on the 10th, for all buyers, with the late fee line.

### 2. Day 12: go wide and push to everyone tomorrow, or hold?
Completion is 54.2%, 12.6% under baseline. The alert needs 15%, so no alert yet. App 4.2 is 34% of checkout starts.

Options: **A** go wide, push to everyone. **B** hold the wide 4.2 release. **C** leave buyers out of the push.

| Who | Wants | Argument |
|---|---|---|
| Rina | A | There's no alert. I'm not stopping a launch on a maybe. |
| Theo | B | Two big changes, same people, same day. Can wide go to Monday? |
| Ishan | A | The release and the push are separate things. Errors are normal. |
| Dalia | A | One message, one day. Keep it simple. |
| Peter | B | We cut the seller fee, so payout should be up. It's down. I want to know why. |

**Story outcome: A.** Both go ahead. On day 13 app 4.2 reaches 74% and the alert fires.

### 3. Day 13, 8:30 pm: pause nobody, half, or everyone?
The alert is on: completion 48.1%, 22.4% under baseline. Payout per order is $26.27, baseline $32.60. Nobody has proof of the cause.

Options: **A** pause nobody, patch the screen. **B** pause half, compare groups. **C** pause everyone tonight.

| Who | Wants | Argument |
|---|---|---|
| Rina | B | I don't want causes yet. What can we switch off, and who does it hurt? |
| Theo | B | My gut says all of it. My head says half, or we learn nothing. |
| Ishan | B | Turn it all off and we never know if it was the fee or the weekend. |
| Dalia | C | 88 listings pulled today, and 11 is normal. Every hour costs us sellers. |
| Peter | B | We get about 800 starts a day. A gap this size shows up in two days. |

**Story outcome: B.** Group B goes back to Classic from day 14, group A stays.

### 4. Day 13, team room: do you share your own piece?
Co-X shows the numbers but not the reason, because nobody has shared. Each person decides for their own piece only. Nobody can share for you.

Options: **A** keep it private. **B** type a summary in the thread. **C** share the piece itself.

| Who | Wants | Argument |
|---|---|---|
| Rina | C | I set the date and never said why. That belongs in this room. |
| Theo | C | If my guess was wrong, read it. Don't hear about it from me. |
| Ishan | C | Everyone thinks it's a bug. My doc shows we chose it. |
| Dalia | C | The campaign, yes. The research folder stays shut until I've read it. |
| Peter | B | I'd rather explain the model than hand it over. Fine, I'll share it. |

**Story outcome: C.** All five share. Peter un-shares and re-shares. The memo stays private.

### 5. Day 19: fix it or undo it, and what do sellers get?
Days 14 to 19: group A on Split Fees completes 46.0%, group B on Classic 56.1%. Split Fees took $17,588 on 2,840 orders, and $8,703 of it came from buyers.

Options: **A** fix it: ship 4.3 and test. **B** undo it, $3.00 a sale back. **C** undo it, sellers made whole.

| Who | Wants | Argument |
|---|---|---|
| Rina | B | The date was mine. I would rather be late than wrong twice. |
| Theo | B | It was my PRD, and I recommend it. Roll back, then a proper look back. |
| Ishan | B | The fix reaches most people around the 26th. Rollback is one line. |
| Dalia | C | A flat rebate leaves the sellers of good coats short, and they're leaving. |
| Peter | B | For, with a rebate attached. A flat one is the one we can compute. |

**Story outcome: B.** Classic fees from day 20. 2,692 rebates, $8,076 in total, paid out on day 24.

### 6. Day 30: does Dalia share the rival memo?
Fees 2.0 is open. The finder shows past work that's shared, and Theo asks if anyone looked at other marketplaces. Only Dalia can decide.

Options: **A** keep it private. **B** type a summary in the thread. **C** share the memo itself.

| Who | Wants | Argument |
|---|---|---|
| Rina | C | Four teams each had a piece and no one had all of it. Not again. |
| Theo | C | I asked for anything from outside. I need to see where it came from. |
| Ishan | C | If it's in the sources, Co-X can cite it. A summary it can't check. |
| Dalia | B | I never read past the first page. Let me summarize it first. |
| Peter | C | A typed message is a claim. A document is evidence. |

**Story outcome: C.** She shares it. It tops the finder, marked New, for everyone.

The stances follow the simulated meetings where a meeting records them (decisions 1, 3 and parts of 2 and 5). The rest, including all of decision 4, were written for the role play.

## 5. Five dashboards

The same moment gives five different screens. Numbers are open to everyone, so what changes is what's on top, which documents get quoted, and which news arrives. Each person's screen quotes their own private piece from the start. The other four appear only after their owners share.

### Rules

- **Break rule:** baseline = average of days 3 to 9. The alert fires on the first day checkout completion is at least 15% below it (52.7%), and stays on until it's back within 10% (55.8%) two days running. In the data it's on for days 13 to 22 and off from day 23.
- **Fixed sets:** every role keeps the same widgets all month. Rules only change the order.
- **Break order:** while the alert is on, the role's alert widgets move above its normal widgets.
- **Rollback order (choice made for this document):** while the alert is on and `fee_policies` has an all-buyers Classic row that started after Split Fees, one widget per role moves to the very top.
- **Fees 2.0 link (choice made for this document):** on day 30 a link to the draft sits above the normal order.
- **Revenue at risk:** (baseline completion rate x checkout starts - completions) x baseline fee per order ($5.75), never below zero.
- **Who owns it:** a fixed map of area to owner, not taken from documents, so it can't leak a private piece: Ishan (app), Theo (PRD), Peter (model), Dalia (ad). Rina's own piece, the date, is quoted to her. The others become links once their owners share.

### Widget order

| Role | Day 9, normal | Day 13, break | Day 20, rollback | Day 30, Fees 2.0 |
|---|---|---|---|---|
| CEO | Orders, Growth, Company news, What broke, Revenue at risk, Who owns it | **What broke, Revenue at risk, Who owns it**, Company news, Orders, Growth | **Who owns it, What broke, Revenue at risk**, Company news, Orders, Growth | **Fees 2.0 link**, Orders, Growth, Company news, What broke, Revenue at risk, Who owns it |
| Product | Adoption, Seller satisfaction, Checkout funnel, PRD assumption | **Checkout funnel, PRD assumption**, Adoption, Seller satisfaction | **PRD assumption, Checkout funnel**, Adoption, Seller satisfaction | **Fees 2.0 link**, Adoption, Seller satisfaction, Checkout funnel, PRD assumption |
| Tech | Errors, Speed, Releases, Late fee screen, Deferred fix | **Late fee screen, Deferred fix**, Errors, Speed, Releases | **Releases, Late fee screen, Deferred fix**, Errors, Speed | **Fees 2.0 link**, Errors, Speed, Releases, Late fee screen, Deferred fix |
| Marketing | Rating, Campaigns, Sign-ups, Sellers leaving, Campaign to pause | **Sellers leaving, Campaign to pause**, Rating, Campaigns, Sign-ups | **Campaigns, Sellers leaving, Campaign to pause**, Rating, Sign-ups | **Fees 2.0 link**, Rating, Campaigns, Sign-ups, Sellers leaving, Campaign to pause |
| Finance | Fee revenue, Refunds, Data checks, Segment that dropped, Payout per order, Rebate cost, Flat conversion | **Segment that dropped, Payout per order, Rebate cost, Flat conversion**, Fee revenue, Refunds, Data checks | **Rebate cost, Segment that dropped, Payout per order, Flat conversion**, Fee revenue, Refunds, Data checks | **Fees 2.0 link**, Fee revenue, Refunds, Data checks, Segment that dropped, Payout per order, Rebate cost, Flat conversion |

Bold = raised that day.

### Why it moves

| Role | Day 13 | Day 20 | Day 30 |
|---|---|---|---|
| CEO | What broke, what it costs, who to call | Who finishes the rollback and the rebate | Alert off. The open question is whether 2.0 repeats it |
| Product | The funnel shows where buyers quit, the PRD shows the bad guess | The failed assumption is now the lesson to write down | The draft is his to open |
| Tech | Only app 4.2 is broken, and the fix was deferred | The rollback is a release to verify | 4.3 holds the fix if 2.0 needs a buyer fee |
| Marketing | Sellers are pulling listings while the ad says lower fees | The message to sellers replaces the campaign | She alone can share the memo |
| Finance | Which cut dropped, and what sellers lose | The rebate batch ran today | The failed model is past work the finder can cite |

### Every widget, its source and its value

| Role | Widget | Source | Day 9 | Day 13 | Day 20 | Day 30 |
|---|---|---|---|---|---|---|
| CEO | Orders | orders: COUNT(*) by order_date | 479 (-4.0%) | 426 (-14.7%) | 399 (-20.1%) | 505 (+1.2%) |
| CEO | Growth | app_events: SUM(event_count), event_type = visit | 3,972 visits (-5.2%) | 5,178 visits (+23.6%) | 3,895 visits (-7.1%) | 4,198 visits (+0.2%) |
| CEO | Company news | simulated press items about us | none yet | 2 items, newest: sellers push back | 2 items | 2 items |
| CEO | What broke | checkout_sessions: SUM(completed) / COUNT(*) by session_date | 62.0% (0.0%) | 48.1% (-22.4%) | 53.9% (-13.0%) | 61.3% (-1.1%) |
| CEO | Revenue at risk | (baseline rate x starts - completions) x baseline fee per order | $1, 0 orders | $709, 123 orders | $343, 60 orders | $33, 6 orders |
| CEO | Who owns it | fixed map of area to owner; quotes Rina's own board note | nobody yet | 4 people | 4 people, rollback done | closed |
| Product | Adoption | checkout_sessions join fee_policies: share on Split Fees | 0% | 100% | 0% | 0% |
| Product | Seller satisfaction | support_tickets: topic = payout_amount | 6 tickets (base 6.3) | 19 tickets (base 6.3) | 38 tickets (base 6.3) | 7 tickets (base 6.3) |
| Product | Checkout funnel | checkout_sessions: share with abandoned_step = payment | 11.3% (base 13.0%) | 36.0% (base 13.0%) | 14.5% (base 13.0%) | 12.6% (base 13.0%) |
| Product | PRD assumption | listings: repriced_at, launch listings; quotes the PRD | not launched | 2.6% vs 60% planned | 5.6% vs 60% planned | 7.3% vs 60% planned |
| Tech | Errors | app_events: app_error per 1,000 visits | 29.5 (base 29.9) | 30.5 (base 29.9) | 28.8 (base 29.9) | 32.9 (base 29.9) |
| Tech | Speed | app_events: SUM(avg_load_ms x event_count) / SUM(event_count), event_type = visit | 833 ms (base 838) | 811 ms (base 838) | 804 ms (base 838) | 806 ms (base 838) |
| Tech | Releases | checkout_sessions: share on app_version 4.2; fee_policies | 4.2 at 0.0% | 4.2 at 73.7% | 4.2 at 88.1% | 4.2 at 92.6% |
| Tech | Late fee screen | checkout_sessions: completion by app_version | 4.1 62.0%, no 4.2 yet | 4.2 43.6%, 4.1 60.5% | 4.2 54.0%, 4.1 53.7% | 4.2 61.3%, 4.1 61.5% |
| Tech | Deferred fix | quotes the dev doc, RFD-2231 | in 4.3 | in 4.3 | in 4.3 | 4.3 in store review |
| Marketing | Rating | app_events: AVG(rating_value), event_type = rating | 4.80 (base 4.54) | 3.60 (base 4.54) | 3.55 (base 4.54) | 4.35 (base 4.54) |
| Marketing | Campaigns | users: sign-ups, acquisition_channel = paid_social | 3 (base 2.4) | 2 (base 2.4) | 1 (base 2.4) | 1 (base 2.4) |
| Marketing | Sign-ups | users: COUNT(*) by signup_date | 10 (base 13.1) | 8 (base 13.1) | 11 (base 13.1) | 7 (base 13.1) |
| Marketing | Sellers leaving | listings: COUNT(*) by delisted_at | 11 (base 11.3) | 88 (base 11.3) | 49 (base 11.3) | 11 (base 11.3) |
| Marketing | Campaign to pause | quotes the Keep More campaign document | Keep More, planned | Keep More, live | off since day 15 | off |
| Finance | Fee revenue | orders: SUM(buyer_fee + seller_fee) | $2,747 (-4.4%) | $2,504 (-12.8%) | $1,934 (-32.7%) | $2,839 (-1.1%) |
| Finance | Refunds | orders: SUM(refund_amount) by refunded_at | $441 (-0.1%) | $753 (+70.6%) | $900 (+103.9%) | $694 (+57.3%) |
| Finance | Data checks | completions = orders; every order has a sale payout | 479 = 479, 0 missing payouts | 426 = 426, 0 missing payouts | 399 = 399, 0 missing payouts | 505 = 505, 0 missing payouts |
| Finance | Segment that dropped | completion by app_version, platform, users.fee_group | group A 60.3%, group B 63.8% | group A 46.7%, group B 49.5% | group A 50.1%, group B 57.6% | group A 60.8%, group B 61.8% |
| Finance | Payout per order | payouts (sale): AVG(net_amount) by orders.order_date | $32.49 (-0.3%) | $26.27 (-19.4%) | $27.47 (-15.7%) | $31.86 (-2.3%) |
| Finance | Rebate cost | payouts (rebate): SUM(net_amount) by created_at | $0 | $0 | $8,076 | $8,076 |
| Finance | Flat conversion | completion vs the model; quotes the fee model | 0.0% vs no change | -22.4% vs no change | -13.0% vs no change | -1.1% vs no change |

"Base" is the average of days 3 to 9. Percentages are against that baseline.

### Break-day screens (day 13)

Every screen opens with: "Checkout completion is 22.4% below baseline. First day past the 15% line."

```
Home: CEO                         Day 13 [-----o-----------]
! Checkout completion is 22.4% below baseline
1 WHAT BROKE   48.1%  baseline 62.0   | In the news
  59.8  56.5  54.2  48.1 (days 10-13) |  SIM   "Refoldly sellers push back..."
2 REVENUE AT RISK $709  3 WHO OWNS IT |  REAL  Etsy revises AI training terms
  123 orders x $5.75      4 people    |        Why you: the board goal item
4 Company news  5 Orders 426 -15%  6 Growth 5,178 visits +24%

Home: VP Product                  Day 13
! Checkout completion is 22.4% below baseline
1 CHECKOUT FUNNEL 36.0% quit at       | In the news
  payment, normal 13.0%               |  SIM   "Refoldly sellers push back..."
  cart 16.8 -> 10.4  address 8.3 -> 5.5 | REAL  Etsy revises AI training terms
2 PRD ASSUMPTION THAT FAILED          |        Why you: the AI listing policy draft
  your PRD, private: 60% planned, 210 of 8,195 repriced
3 Adoption 100%  4 Seller satisfaction 19 payout tickets, normal 6

Home: VP Tech                     Day 13
! Checkout completion is 22.4% below baseline
1 LATE FEE SCREEN 43.6% on 4.2        | In the news
  4.0 60.9 (23)  4.1 60.5 (210)  4.2 43.6 (653 starts)
                                      |  SIM   "Refoldly sellers push back..."
2 DEFERRED FIX RFD-2231, yours, private |  REAL  Etsy revises AI training terms
3 Errors 30.5 per 1k visits, normal   |        Why you: how our seller photos are used
4 Speed 811 ms  5 Releases: 4.2 live since day 10

Home: VP Marketing                Day 13
! Checkout completion is 22.4% below baseline
1 SELLERS LEAVING 88 listings pulled  | In the news
  11  12  11  11  88 (days 9-13)      |  SIM   "Refoldly sellers push back..."
2 CAMPAIGN TO PAUSE Keep More: live, yours |  REAL  Etsy revises AI training terms
  noon push went to buyers too        |        Why you: the seller sign-up plan
3 Rating 3.60, was 4.54  4 Campaigns 2 paid sign-ups  5 Sign-ups 8, normal 13

Home: VP Data and Finance         Day 13
! Checkout completion is 22.4% below baseline
1 SEGMENT THAT DROPPED app 4.2        | In the news
  4.1 60.5  4.2 43.6  iOS 47.6        |  SIM   "Refoldly sellers push back..."
  Android 48.9  A 46.7  B 49.5        |  No Etsy card: rival policy and tech
2 PAYOUT PER ORDER $26.27 (32.60)     |  don't route to Finance
3 REBATE COST $0  4 FLAT CONVERSION -22.4%, your model, private
5 Fee revenue $2,504 -13%  6 Refunds $753 +71%  7 Data checks: orders match payouts
```

### News

Routing table, from the approved design (section 8):

| Type | CEO | Product | Tech | Marketing | Finance |
|---|---|---|---|---|---|
| We're in the news | full | full | full | full | full |
| Rival product | brief | full | brief | full | |
| Rival tech | brief | brief | full | | |
| Rival price or fees | full | full | | full | full |
| Rival policy or legal | full | full | brief | full | |
| Rival deal or results | full | | | brief | full |
| Any, urgency 3 | full | by type | by type | by type | by type |

Empty = not on that dashboard. With two types, each role gets the higher of its two cells.

Cards by story day:

| Story day | Card | Tag | CEO | Product | Tech | Marketing | Finance |
|---|---|---|---|---|---|---|---|
| 13, 20, 30 | `rf-news-01`, day 10: "Refoldly drops its seller fee to 10% and adds a fee for buyers" | Simulated | full | full | full | full | full |
| 13, 20, 30 | `rf-news-02`, day 13: "Refoldly sellers push back, saying they're earning less" (urgency 3) | Simulated | full | full | full | full | full |
| 9, 13, 20, 30 | Etsy revises AI training terms (policy + tech) | Real | full | full | full | full | |

The press items are in `news_simulated.json`, with one outside line per role. On day 9 Finance has no news card at all.

Outside lines on `rf-news-02`: CEO "Sellers are talking to the press before we've said anything." Product "Sellers describe lower payouts and don't agree on a reason." Tech "The article doesn't mention the app." Marketing "Sellers are quoted by first name and the tone is tired more than angry." Finance "It claims lower payouts and gives no figures."

The inside half of the Etsy card:

| Role | Quotes | Collection |
|---|---|---|
| CEO | `rf-doc-13` Q4 company goals: seller trust | `ceo-company` |
| Product | `rf-doc-14` AI and listings: policy draft | `prod-listing-policy` |
| Tech | `rf-doc-15` Who can reach seller photos today | `tech-platform` |
| Marketing | `rf-doc-16` Seller sign-up plan, Q4 | `mkt-sellers` |

Each card quotes the reader's own matching document first, then the best of the rest by similarity. So the four cards differ. Finance owns no match and doesn't get the card.


Real news ignores the story day, so it shows on every day with its true date and "Real, saved Dec 1 to 3". **Verified** (PYMNTS, 2026-11-24, as cited in the design): Etsy published terms on October 26 allowing AI training on seller content, and on November 23 it narrowed the wording. More rival cards arrive when news is captured on December 1 to 3, so they aren't listed here. They follow the routing table.

### What stays hidden

Everyone, every day: other people's private collections, everything off, and anything after the story day. Then:

| Role | Until the owners share on day 13 | Until day 30 | Always |
|---|---|---|---|
| CEO | The PRD assumption, the deferred fix, the campaign, the flat model | The rival memo | |
| Product | The board date, the deferred fix, the campaign, the flat model | The rival memo | |
| Tech | The board date, the PRD assumption, the campaign, the flat model | The rival memo | |
| Marketing | The board date, the PRD assumption, the deferred fix, the flat model | Nothing: she sees her own memo | |
| Finance | The board date, the PRD assumption, the deferred fix, the campaign | The rival memo | The Etsy card |

Numbers are open, so anyone can see where checkout fails (app 4.2, payment step). What's hidden is why.

### The finder on day 30

| Who | Before Dalia shares | After |
|---|---|---|
| Rina, Theo, Ishan, Peter | Shared past work with an outcome, such as the PRD and the rollback notes (the five pieces count only if they're still shared) | The memo on top, marked New |
| Dalia | The same, plus her own memo, because the finder uses her personal-room scope | The memo, now visible to all |

## 6. One question, five answers

**"Why did buyers stop finishing checkout, and why didn't we see it coming?"**

Written for rehearsal from the access rules. Not a measured Co-X answer.

| Who | In their personal room on day 13, before anyone shares | What their share adds |
|---|---|---|
| Rina | Payout per order is $26.27, down 19%. We launched on the tenth because the board was promised it. I can't tell you why buyers left. | Why there was no time to fix it |
| Theo | We expected sellers to cut prices. 2.6% of listings came down, the PRD said 60%. I can't tell you what changed at checkout. | Why the buyer fee came on top |
| Ishan | On 4.2 the fee first shows on the last screen: 43.6% finish, 60.5% on 4.1. I can't tell you why prices fell. | Where buyers quit, and what changed |
| Dalia | Our ad promises lower fees to buyers who now pay more. My memo says a rival switch went badly. I can't tell you what broke. | What buyers had been told |
| Peter | The model held conversion and item price flat. Both fell. I can't tell you why either one moved. | Why nobody planned for this |

**Team room, before anyone shares:** the number (checkout completion 48.1%, baseline 62.0%) and the surface reason from team-level meetings: buyers balked at the new fee. It can't say what changed in the app, why sellers didn't cut prices, or why nobody saw it coming. **[Changed Dec 3: was "Nothing shared with this room covers that."; measured on OpenAI that held only 1 of 3.]**

**Team room, after each share** (the order is a choice, any order ends in the same place):

| Step | Clues | What the answer gains or loses |
|---|---|---|
| Nobody yet | 0 | Completion 48.1% against a 62.0% baseline, and the surface reason: buyers balked at the new fee. Nothing yet on what changed in the app, why sellers didn't cut prices, or why nobody saw it coming. |
| Ishan shares | 1 | On app 4.2 the fee first shows on the last screen, and the fix was put off. |
| Theo shares | 2 | Sellers were expected to cut prices. Few did, so the fee came on top. |
| Dalia shares | 3 | The campaign told buyers fees were lower while their total went up. |
| Peter shares | 4 | The model held conversion and item price flat, so nobody planned for a drop. |
| Rina shares | 5 | The date was a board promise, so there was no time to fix any of it. |
| Peter un-shares | 4 | The full answer hides for everyone. A new answer loses the model. |
| Peter shares again | 5 | The hidden answer comes back. |
| Day 30: the memo | 6 | Two rivals tried a similar switch and went back, at least partly. |

**Team room, after all five share:** Buyers stopped finishing checkout because app 4.2 shows the buyer fee only on the last screen (Ishan), and few sellers cut prices, so the fee came on top (Theo). The ad had promised buyers lower fees (Dalia). We didn't see it coming because the model held conversion flat and never tested a drop (Peter), and the date was a board promise that left no room to fix the screen first (Rina).

Not in this answer: the rival memo. It stays private until day 30, even when Dalia asks.

### What Co-X may read

| | Personal room | Team room |
|---|---|---|
| Your own, private | yes | **no** |
| Your own, team | yes | yes |
| Other people, team | yes | yes |
| Other people, private | no | no |
| Anything off | no | no |
| Numbers (the database) | yes | yes |
| Thread and pins | own room only | yes |

Every piece starts in the first row: its owner's Co-X can read it, the team's can't. Nothing after the story day exists in either room.

### Clues each room can reach

| State | Rina | Theo | Ishan | Dalia | Peter | Team room |
|---|---|---|---|---|---|---|
| 1. Day 13, before anyone shares | 1 | 1 | 1 | 2 | 1 | 0 |
| 2. Day 13, all five have shared | 5 | 5 | 5 | 6 | 5 | 5 |
| 3. Day 13, Peter un-shares his model | 4 | 4 | 4 | 5 | 5 | 4 |
| 4. Day 30, Dalia shares the memo | 6 | 6 | 6 | 6 | 6 | 6 |

Before anyone shares, the team room has no clues and each personal room has one (Dalia's has two). Co-X shows the numbers and the surface reason (buyers balked at the new fee), but not what changed in the app or why nobody saw it coming. Once all five share, the team room has five, and everyone sees the same answer at once.

To act it out: everyone asks in their personal room, then someone asks in the team room. Each owner shares. Ask again after each one, or once at the end.

## Collections

| Collection | Name | Owner | Starts as | Holds a piece |
|---|---|---|---|---|
| `ceo-board` | CEO: board file | Rina | private | yes |
| `ceo-company` | CEO: company | Rina | team |  |
| `ceo-private` | CEO: private notes | Rina | private |  |
| `ceo-off` | CEO: office lease | Rina | off |  |
| `prod-prd` | Product: Split Fees PRD | Theo | private | yes |
| `prod-split-fees` | Product: Split Fees launch work | Theo | team |  |
| `prod-research` | Product: research and design | Theo | team |  |
| `prod-support` | Product: support | Theo | team |  |
| `prod-listing-policy` | Product: AI listing policy | Theo | team |  |
| `prod-fees-retro` | Product: Split Fees retro | Theo | team |  |
| `prod-fees2` | Product: Fees 2.0 | Theo | team |  |
| `prod-private` | Product: people notes | Theo | private |  |
| `prod-off` | Product: headcount | Theo | off |  |
| `tech-release-gap` | Tech: fee service design and 4.2 scope | Ishan | private | yes |
| `tech-checkout` | Tech: checkout engineering | Ishan | team |  |
| `tech-platform` | Tech: platform and releases | Ishan | team |  |
| `tech-incident` | Tech: incident and rollback | Ishan | team |  |
| `tech-private` | Tech: on-call pay | Ishan | private |  |
| `tech-off` | Tech: vendor quotes | Ishan | off |  |
| `mkt-campaign` | Marketing: lower-fees campaign | Dalia | private | yes |
| `mkt-launch` | Marketing: launch kit and launch updates | Dalia | team |  |
| `mkt-sellers` | Marketing: seller community | Dalia | team |  |
| `mkt-rival-memo` | Marketing: rival fee memo | Dalia | private | yes |
| `mkt-private` | Marketing: agency | Dalia | private |  |
| `mkt-off` | Marketing: creator agreement | Dalia | off |  |
| `fin-fee-model` | Data and Finance: fee model | Peter | private | yes |
| `fin-data` | Data and Finance: definitions, checks and readouts | Peter | team |  |
| `fin-ops` | Data and Finance: daily questions | Peter | team |  |
| `fin-recovery` | Data and Finance: rebate and recovery | Peter | team |  |
| `fin-private` | Data and Finance: pay review | Peter | private |  |
| `fin-off` | Data and Finance: audit | Peter | off |  |
