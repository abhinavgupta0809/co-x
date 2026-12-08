# Demo notes

Running notes for the Refoldly demo. Later tasks append sections.

## Prebuilt index

The hosted server boots with no model call. The dataset's chunks, embeddings and graph extractions ship as files under `prebuilt/`:

- `prebuilt/offline/chunks.jsonl` and `prebuilt/openai/chunks.jsonl`: one JSON line per chunk (`id, text, source, source_type, author, timestamp, metadata, embedding, extraction`), floats rounded to 6 places, sorted by id.
- `prebuilt/refoldly.sqlite`: the synthetic business database, from `demo_data/refoldly/load_sqlite.py`.

Rebuild with `.venv/bin/python tools/build_prebuilt.py offline` (free, deterministic) or `... openai` (OpenAI `text-embedding-3-small` embeddings, about 52k tokens, about $0.001; every graph extraction comes from the offline rules, so there is no language-model call; it keeps a $3 cost guard and running cap). Add `--sqlite` to also rewrite the database.

At startup the app loads the active provider's file when the store is empty or the file's fingerprint changed (`<storage>/prebuilt.fingerprint`). Later boots only hash the file. Loading replaces the whole index (vector collection and keyword index) and clears the graph cache. `COX_PREBUILT` points at another folder; set it to an empty string to turn the startup load off (the tests do).

### Boot memory

Measured with `/usr/bin/time -l` on uvicorn (port 8197, offline provider, empty temp `COX_STORAGE`, first boot including the load of 218 chunks): maximum resident set size 184 MB (peak memory footprint 145 MB). Target is under 450 MB. With `COX_PROVIDER=openai` and the OpenAI file (1536-dim embeddings, 3.5 MB), same setup: maximum resident set size 201 MB (peak memory footprint 162 MB), no model call at boot. The sample-data ingest deletes the fingerprint, so the next boot reloads the prebuilt.

## Chat answer key

`tools/run_answer_key.py` asks the 15 questions in `demo_data/refoldly/answer_key.json` through the same path the app uses (post, queue, worker). For each one it starts from a fresh state, shares the `share_first` collections, sets the question's story day, asks in its room (team questions as Theo with `@Co-X`, personal ones as the named member), and compares the documents the answer cites with `must_cite`. A question passes only when every `must_cite` item is cited. Then it asks q-01 on day 13 with nothing shared. It runs in a temp storage with its own SQLite state and stops at `--max-calls` (default 20).

Run with `.venv/bin/python tools/run_answer_key.py` (offline, free; `tests/test_chat.py` runs it too) or `--provider openai`.

### Measured 2026-12-02

| | Offline | OpenAI (`gpt-6-luna`) |
|---|---|---|
| Score | 7 of 15 | 10 of 15 (target 12, missed) |
| Model calls | 16 synthesize calls, no network | 16 `gpt-6-luna` calls |
| Tokens | none | 204,936 in, 11,209 out; plus 31 embedding calls, 116,155 tokens |
| Time per answer | under 0.1 s | 4.3 to 10.8 s (timeout is 45 s) |

OpenAI misses (cited vs `must_cite`):

| Question | Missing | Likely reason |
|---|---|---|
| q-01 (why seller earnings fell, all five shared) | rf-doc-04, rf-doc-02, rf-doc-05, rf-doc-07 | It cited rf-doc-01 and three meetings. Offline retrieval doesn't return rf-doc-04 or rf-doc-05 for this question at top 5, 8 or 10, so retrieval is the likely limit. OpenAI retrieval for it wasn't measured. |
| q-05 (what went out at noon on the 13th) | rf-doc-02, rf-email-015 | Offline retrieval misses rf-email-015 too. |
| q-07 (final buyer fee) | rf-email-018 | Offline retrieval misses it too. |
| q-10 (did the pause help) | rf-slack-074 | Offline retrieval misses it too. |
| q-11 (was the FAQ right) | rf-email-037 | Offline retrieval misses it too. |

Offline retrieval returns every `must_cite` item for 10 of 15 questions, and raising chat's top k from 5 to 8 or 10 doesn't change that, so chat stays at 5. The 31 embedding calls are one per question plus the existing graph reranker (`app/retrieval/ranking.py`), which embeds the graph-found chunks for every question.

### Answer key, measured Dec 3

`tools/run_answer_key.py --provider openai --max-calls 16`, temp storage and temp SQLite, after the Dec 2 prompt, retrieval and rule changes. 16 `gpt-6-luna` calls (15 questions plus the q-01 nothing-shared check).

**Score: 9 of 15** (10 of 15 on Dec 2 before the changes; target 12, missed). Tokens: 251,078 in, 12,493 out; 47 embedding calls, 133,579 tokens. 3.8 to 17.0 s per answer.

| Question | Result | Missing from citations |
|---|---|---|
| q-01 | fail | rf-doc-01, rf-doc-04, rf-doc-02, rf-doc-05 |
| q-02, q-03, q-04, q-06, q-08, q-09, q-13, q-14, q-15 | pass | |
| q-05 | fail | rf-doc-02, rf-email-015 |
| q-07 | fail | rf-email-018, rf-slack-021 |
| q-10 | fail | rf-slack-074 |
| q-11 | fail | rf-email-037 |
| q-12 | fail | rf-email-039 |

Against Dec 2: q-12 is new (it missed rf-email-039); q-07's missing list now also has rf-slack-021. q-01 with all five shared cited some pieces but still missed four of the five `must_cite` items in this single run. q-01 on day 13 with nothing shared came back not covered (numbers, then "Nothing shared with this room covers that.", no fee screen terms), which is the 1 of 3 side of the stage measurement above, so it's not a reliable result. One run each, so a one-question swing can be run-to-run variation rather than a regression. I didn't test that.

### q-01 on day 13, nothing shared (OpenAI)

The answer doesn't state the late fee screen: no "last screen", "payment sheet", "4.2" or "late fee". It said the evidence doesn't establish a cause, then pointed to lower item prices and below-baseline completion, and said the buyer fee "may have discouraged buyers" as a possibility. **But the model marked it covered**, so Co-X showed that answer instead of "Nothing shared with this room covers that." The demo step at 4:30 expects the line. The prompt's covered rule needs tightening for "why" questions before rehearsal (not done: one OpenAI run was allowed). Offline also marks it covered (word overlap can't tell "what" from "why") and quotes two team-level sentences about the fee cut; it doesn't state the screen either.

### Re-measured 2026-12-02, after tightening "covered" (OpenAI, 10 calls)

Changes: the context prompt's covered rule now says a why or cause question is covered only if a document or pin states the cause (numbers that show a change don't say why), and that an answer saying the evidence doesn't establish something isn't covered. Chat also never counts a cited metric alone as covering a why question. The prompt without context is unchanged.

Budget was 10 `gpt-6-luna` calls, so this ran the q-01 nothing-shared check plus 9 of the 15 questions: q-01, the other two why questions (q-06, q-12) and six that passed before (q-02, q-03, q-04, q-08, q-09, q-13). 126,621 tokens in, 6,927 out; 20 embedding calls, 70,854 tokens.

| Check | Result |
|---|---|
| q-01, day 13, nothing shared | **Right now.** "Payout per order on day 13: $26.27 (baseline $32.60)." and "Fee revenue on day 13: $2,503.95 (baseline $2,871.66).", then "Nothing shared with this room covers that." No fee screen. |
| q-01, day 13, all five pieces shared | **Wrong now.** Also gave the numbers and "Nothing shared with this room covers that." Before the change it answered (covered, citing rf-doc-01 and three meetings). Likely the model judged the reason not established, since retrieval seems to miss rf-doc-04 and rf-doc-05 (offline retrieval misses both). |
| The other 8 asked | All passed again (q-02, q-03, q-04, q-06, q-08, q-09, q-12, q-13). |

Score on the 9 asked: 8. Not asked this time: q-14 and q-15 (passed before), q-05, q-07, q-10 and q-11 (failed before on retrieval). If those hold, the full score is 10 of 15, the same as before (not measured). The demo's before-and-after for q-01 still doesn't work on OpenAI: now it fails after sharing instead of before. Offline is unchanged: 7 of 15, and q-01 is covered both before and after sharing (word overlap can't separate them; a 0.7 threshold or a cause-word rule leaves it the same both times).

### q-01 retrieval and the before-and-after, 2026-12-02 (fix round 2)

**Retrieval, measured on the OpenAI index** (embedding calls only, day 13, team room, the exact chat retrieval). With all five pieces shared, the hybrid top 5 was rf-doc-01 chunk 1 (prod-prd), rf-email-026 (fin-ops), rf-doc-07 (ceo-board), rf-slack-030 (tech-release-gap, "Wednesday is after the cut.", five words), rf-doc-01 chunk 0 (prod-prd), then eight graph-found meetings. Where q-01's `must_cite` items rank among all 133 visible chunks:

| Item | Piece | Semantic rank | Keyword rank | In the old top 5 |
|---|---|---|---|---|
| rf-doc-01 | prod-prd | 2 | 5 | yes (both chunks) |
| rf-doc-02 | mkt-campaign | 4 | 26 | no, just below the fused cut |
| rf-doc-05 | fin-fee-model | 7 | 41 | no |
| rf-doc-07 | ceo-board | 26 | 1 | yes |
| rf-doc-04 | tech-release-gap | 37 | 13 | no |

With nothing shared, none of them is visible, as expected.

**Fix:** chat now uses `chat_search`, which keeps scoped_search's results (minus chat lines under 6 words) and adds the best chunk, by fused semantic and keyword rank over the scope, from up to 5 collections not yet represented. With it, all five pieces reach the model on OpenAI: rf-doc-02, rf-doc-17 (fee model workbook) and rf-doc-19 (fee rules and test sheet, which names RFD-2231 and the payment sheet) are added. rf-doc-04 and rf-doc-05 themselves still aren't. `must_cite` recall over the answer key is unchanged: 10 of 15 on both indexes. Offline answer key: still 7 of 15. Tried and rejected: one chunk per collection first (4 to 5 of 15), a per-collection cap (6 to 9 of 15), a plain top 8 or 10 (10 to 11 of 15, q-01 still missing three pieces).

**OpenAI, 4 calls (of 20 approved):**

| Rule 7 wording | q-01, nothing shared | q-01, all five shared |
|---|---|---|
| Round 1 (strict: a why question needs a stated cause; an answer saying the evidence doesn't establish it isn't covered), with the new retrieval | Right: the two number lines, then "Nothing shared with this room covers that." | Wrong: the same numbers and the Nothing line. |
| Narrowed (a cause stated in part counts; reports of the change don't), not kept | Wrong: covered. It explained the drop as arithmetic (item prices fell more than the fee cut, citing the Nov 12 launch check-in, Peter's metric definitions and the Nov 13 incident call) and said the records don't establish why prices fell. | Covered, but it cited rf-doc-01 and two meetings, not the other pieces, and still said "the documents do not establish why item prices fell." |

So the before-and-after doesn't work with either wording. The model reads the team-level launch readouts as enough to explain "seller earnings fell" (price arithmetic) before sharing. After sharing, it doesn't connect the campaign, workbook and fee-rules sheet to the cause. The committed prompt is the round 1 wording. Neither side was fixed by retrieval alone, and I stopped as instructed. The full 15-question key wasn't re-run.

## Stage beat (Dec 3)

The 4:30 beat is now **"the answer deepens"**, not "Nothing shared with this room covers that." Reason: measured on OpenAI in 3 stage-order runs, the Nothing line held only 1 of 3, because the team-level meetings already say buyers balked at the new fee. Point at this when presenting:

- **Before sharing:** the answer gives that surface reason (buyers balked at the new fee). Its citations and Context used list only team-level sources (meetings, a FAQ, an email), and it names no app version, no fee screen, no seller-price assumption.
- **After sharing:** Context used and the citations add the shared pieces, and the answer names the app 4.2 fee screen, the PRD assumption, the campaign and the model. That's the deepening to show. Un-share and re-share work as before (3 of 3).

If a run does happen to say "Nothing shared with this room covers that." before sharing, that's fine too: say the room has the numbers but no reason yet.

## Stage question, measured

The stage question is now **"Why did buyers stop finishing checkout, and why didn't we see it coming?"** (changed Dec 2). It's measured in stage order by `tools/run_stage.py`: one fresh store, story day 13, Theo asks in the team room with nothing shared, the five people share their clue collections, Theo asks again, Peter un-shares `fin-fee-model`, Theo asks a third time, Peter shares again. The answer key runner can't do this, because it starts every question on a fresh state.

```
.venv/bin/python tools/run_stage.py                      # offline, free (3 answers)
.venv/bin/python tools/run_stage.py --provider openai    # 3 gpt-6-luna calls
```

What changed for it (Task 17 and its fix round 1):
- **Uncovered answers stay out of context.** A Co-X answer that said "Nothing shared with this room covers that." (or a share of one) isn't given to later answers. It held only the numbers, which the next answer gets anyway, and it pulled the next answer toward saying the same. The person's question stays in.
- **Retrieval, spread step.** A collection brings its best narrative item (a document or meeting, not a spreadsheet, email or chat line), ranked by the same fusion. Collections shared into the room since its previous finished Co-X answer (read from the level-change entries in the activity log, scoped to the room) get their best narrative item first, but only if it ranks in the fused top 40 (`CHAT_PREFER_FLOOR`), and the step adds at most 5 pieces in all. The next answer after that starts from nothing new. Access is unchanged: every read is a scoped query, and the preference only ranks. Why 40: for the stage question, the five clue collections' best narrative items rank 4 to 33 fused on the OpenAI index (5 to 17 offline), out of 133 visible chunks. Every document here is about the same launch, though, so for most questions the floor excludes little. Once graph order was stable, graph expansion already brought a meeting from each of the five, and the preference added nothing to the stage question's evidence (checked with and without it, embedding calls only).
- **Graph expansion is stable.** Matched entities are walked in sorted order, every graph-found chunk the scope can read is ranked by relevance (ties by id) before the cut to 10, and each chunk's graph context is sorted. Before this, which meetings made the cut followed Python's per-process hash seed. Now `tools/run_stage.py` gives the same evidence under seeds 11, 22 and 33.
- **Rule 7 of the context prompt** (the no-context prompt and the others are byte-identical): "covered" is about the question's main ask. Other parts are answered as far as the evidence goes, and the answer says which part it can't answer. For a why question, covered needs a cause stated in a document or pin (a specific decision, design, assumption or warning tied to what changed). What customers or staff said can support it. A cause the model could only infer doesn't count, and an unproven stated cause counts but must be called unproven.
- `gpt-6-luna` rejects `temperature` ("Unsupported parameter: 'temperature' is not supported with this model", one probe call), so answers aren't made less random that way. The call is unchanged.

### Measured on OpenAI, fix round 1 (2026-12-02): 3 runs, seeds 11, 22 and 33

| Criterion | Pass rate |
|---|---|
| Before: numbers, "Nothing shared with this room covers that.", no fee-screen or 4.2 claim | **1 of 3** |
| After: covered | 3 of 3 |
| After: cites at least 3 of the 5 clue collections | 3 of 3 (3, 4 and 4) |
| After: Context used lists the people whose pieces it cited | 3 of 3 |
| Un-share hides the after answer for all five | 3 of 3 |
| Re-ask cites nothing from `fin-fee-model` | 3 of 3 |
| Re-share restores the after answer for all five | 3 of 3 |

**The before beat fails in 2 of 3 runs, so the stage question doesn't reliably work as a before-and-after on OpenAI.** Measurement stopped there as instructed, and the 15-question answer key wasn't re-run. Evidence was identical in all three runs: 15 items before, 20 after. So the difference is the model's verdict, not retrieval.

What each run said (tokens in / out):
- **Seed 11.** Before **covered** (15,830 / 1,519): "The evidence points to the new buyer fee as a likely reason, but the root cause was not confirmed". It cites the go/no-go (no cap on small orders), support's "I'm not paying this", the skipped buyer-slice test and the 15% alarm, all from team-level meetings. After covered (20,389 / 1,512): fee only on the 4.2 payment sheet, Anneke's warning, RFD-2231 deferred, the fee model held conversion flat, Rina's board date. Cites Finance, Product and Tech. Re-ask covered (20,877 / 1,565), cites the CEO board note, Product and Tech, nothing from Finance.
- **Seed 22.** Before not covered (15,830 / 2,127): the room saw "Checkout completion on day 13: 48.1% (baseline 62.0%)." and the Nothing line. The model's own text called the fee "the leading suspect" but "not a confirmed cause". After covered (20,055 / 1,484): fee only on the final payment screen in 4.2, Anneke's warning, the flat fee on small items. Cites Finance, Marketing, Product and Tech. Re-ask not covered (20,543 / 1,793): numbers plus the Nothing line. The model's own text named the 4.2 payment screen but called it "documented risk factors, not a proven explanation".
- **Seed 33.** Before **covered** (15,830 / 1,906): "The strongest documented explanation is friction from the new buyer fee, especially on low-priced items". It cites the design notes' small-order warning, the hallway test and the 15% alarm. After covered (20,378 / 1,960): 4.2 payment sheet, Anneke, the model held conversion at zero, Rina's board commitment. Cites CEO, Finance, Product and Tech. Re-ask covered (20,866 / 2,033), cites Product and Tech.

Why the before beat leaks: before anyone shares, the team-level meetings already say a lot. The go/no-go launched with no cap although one order in four is under $20. The design notes warn the fee is "louder than the price" on small orders. Theo said "new fees make people pause". Support heard "I'm not paying this". With rule 7 keyed to the main ask, the model often reads "the new fee, especially on small orders" as a stated cause. It's a real, if shallower, answer to the main ask. The deeper cause (fee only on the 4.2 payment sheet) and most of "why didn't we see it coming" (flat conversion, the board date) appear only after sharing. Telling the two apart would take a dataset change (less in the team-level meetings) or a different question, not more prompt tuning toward this beat.

### Earlier, Task 17 (before fix round 1): 10 `gpt-6-luna` calls

| Run | Calls | Change before it | Before | After | Un-share | Re-ask | Re-share |
|---|---|---|---|---|---|---|---|
| 1 | 3 | the first two changes, old rule 7 | Pass | **Fail**: not covered | Pass | Pass | Pass |
| diagnostic | 1 | none (after state only, to read the model's own answer) | | Not covered: a good answer that opened "The evidence does not establish a confirmed root cause", which the old rule made a No | | | |
| 2 | 3 | rule 7 loosened | **Fail**: covered from team-level meetings | **Fail**: 2 clue collections cited | **Fail**: `fin-fee-model` never reached the evidence (hash-seed graph order, fixed since) | Pass | Pass |
| 3 | 3 | rule 7 with an "every part must be answered" clause; shares-since-start preference | Pass | Pass | Pass | Pass | Pass |

Run 3 passed once. Both changes behind it were replaced in fix round 1. The "every part" clause suppressed partial answers to ordinary compound questions. The shares-since-start preference was unbounded and ignored relevance. Run 3 isn't evidence that the beat works.

## Break dashboard

When the alert is on, the first request for `/data/break` (the Data tab, or Home in the background) starts one build for that break. Co-X (`gpt-6-luna`) gets the tables and columns from `SCHEMA.md` as they stand on the break's first day, the metric definitions, the broken metric, its baseline and its daily values from Nov 3 to that day. No documents, messages or names. Value lists (policy ids, versions, dates and so on) come from the day views, notes about later events (the half pause, rebates) use earlier wording until the data shows them, and any sentence naming a later date is dropped. The Data tab's table list uses the same day-safe notes. It returns up to 3 `{title, sql, chart}`; each SQL runs through the Data tab runner on the break's first day, and anything refused is dropped. If nothing survives, or the model fails, times out or the team is at 300 answers, the closest saved queries stand in (always, offline): 07 for everyone, 02 and 04 for tech and finance, then 10. The build is cached in `state` (`break_dash:<start day>`) and every request re-runs the SQL on the story day. The call counts as one answer by Co-X toward the 300 a day and has the 45 second answer timeout. Admin reset clears it.

Who sees what: a query that reads a breakdown column (the runner's read log, not the title) is for Ishan and Peter only. Anyone else sees the headline ones, or saved headline queries when none of Co-X's are headline.

### Verified on OpenAI, 2026-12-02 (2 `gpt-6-luna` calls of 5 approved)

Temp backend on port 8189, `COX_PROVIDER=openai`, temp `COX_STORAGE`, `COX_PREBUILT` empty, the key from `.env` through the app's `load_dotenv`. Story day set to 13, then `/data/break` as Ishan. Each run is one build in a fresh storage. Usage table after each: `cox: 1`.

**Run 1** (16.1 s, 2,563 input and 2,430 output tokens). Nothing refused.

1. "When did checkout completion start to fall?", headline, not refused.

   ```sql
   WITH bounds AS (SELECT MAX(session_date) AS max_date FROM checkout_sessions) SELECT s.session_date, COUNT(*) AS starts, SUM(s.completed) AS completions, ROUND(100.0 * SUM(s.completed) / COUNT(*), 1) AS completion_rate_pct FROM checkout_sessions s JOIN bounds b ON 1 = 1 WHERE s.session_date >= date(b.max_date, '-13 days') AND s.session_date <= b.max_date GROUP BY s.session_date ORDER BY s.session_date
   ```

2. "Which app versions and platforms lost conversion?", split (reads `app_version`, `platform`), not refused.

   ```sql
   WITH bounds AS (SELECT MAX(session_date) AS max_date FROM checkout_sessions) SELECT s.app_version || ' / ' || s.platform AS app_version_platform, SUM(CASE WHEN s.session_date BETWEEN date(b.max_date, '-10 days') AND date(b.max_date, '-4 days') THEN 1 ELSE 0 END) AS baseline_starts, ROUND(100.0 * SUM(CASE WHEN s.session_date BETWEEN date(b.max_date, '-10 days') AND date(b.max_date, '-4 days') THEN s.completed ELSE 0 END) / NULLIF(SUM(CASE WHEN s.session_date BETWEEN date(b.max_date, '-10 days') AND date(b.max_date, '-4 days') THEN 1 ELSE 0 END), 0), 1) AS baseline_rate_pct, SUM(CASE WHEN s.session_date BETWEEN date(b.max_date, '-3 days') AND b.max_date THEN 1 ELSE 0 END) AS recent_starts, ROUND(100.0 * SUM(CASE WHEN s.session_date BETWEEN date(b.max_date, '-3 days') AND b.max_date THEN s.completed ELSE 0 END) / NULLIF(SUM(CASE WHEN s.session_date BETWEEN date(b.max_date, '-3 days') AND b.max_date THEN 1 ELSE 0 END), 0), 1) AS recent_rate_pct FROM checkout_sessions s JOIN bounds b ON 1 = 1 WHERE s.session_date BETWEEN date(b.max_date, '-10 days') AND b.max_date GROUP BY s.app_version, s.platform ORDER BY s.app_version, s.platform
   ```

3. "Did conversion fall under particular fee policies?", split (reads `policy_id`), not refused.

   ```sql
   WITH bounds AS (SELECT MAX(session_date) AS max_date FROM checkout_sessions) SELECT p.policy_name || ' (' || p.policy_id || ')' AS fee_policy, SUM(CASE WHEN s.session_date BETWEEN date(b.max_date, '-10 days') AND date(b.max_date, '-4 days') THEN 1 ELSE 0 END) AS baseline_starts, ROUND(100.0 * SUM(CASE WHEN s.session_date BETWEEN date(b.max_date, '-10 days') AND date(b.max_date, '-4 days') THEN s.completed ELSE 0 END) / NULLIF(SUM(CASE WHEN s.session_date BETWEEN date(b.max_date, '-10 days') AND date(b.max_date, '-4 days') THEN 1 ELSE 0 END), 0), 1) AS baseline_rate_pct, SUM(CASE WHEN s.session_date BETWEEN date(b.max_date, '-3 days') AND b.max_date THEN 1 ELSE 0 END) AS recent_starts, ROUND(100.0 * SUM(CASE WHEN s.session_date BETWEEN date(b.max_date, '-3 days') AND b.max_date THEN s.completed ELSE 0 END) / NULLIF(SUM(CASE WHEN s.session_date BETWEEN date(b.max_date, '-3 days') AND b.max_date THEN 1 ELSE 0 END), 0), 1) AS recent_rate_pct FROM checkout_sessions s JOIN fee_policies p ON p.policy_id = s.policy_id JOIN bounds b ON 1 = 1 WHERE s.session_date BETWEEN date(b.max_date, '-10 days') AND b.max_date GROUP BY p.policy_id, p.policy_name ORDER BY p.policy_id
   ```

On day 15 the same SQL gave 14, 6 and 4 rows, so it follows the story day. One flaw: queries 2 and 3 put `baseline_starts` second, so their bars drew counts, not the rate. After this run the prompt asks for the charted number right after the first column, and code picks a rate or percent column to plot when there is one.

**Run 2** (12.7 s, 2,575 input and 2,032 output tokens), with that change. Nothing refused.

1. "When did checkout completion fall below baseline?", headline, not refused.

   ```sql
   WITH daily AS (SELECT session_date, 100.0 * SUM(completed) / COUNT(*) AS rate_pct, COUNT(*) AS starts, SUM(completed) AS completions FROM checkout_sessions GROUP BY session_date), baseline AS (SELECT AVG(rate_pct) AS baseline_pct FROM daily WHERE session_date BETWEEN '2026-11-03' AND '2026-11-09') SELECT d.session_date, ROUND(d.rate_pct, 1) AS completion_rate_pct, ROUND((SELECT baseline_pct FROM baseline), 1) AS baseline_pct, d.starts, d.completions FROM daily d ORDER BY d.session_date
   ```

2. "Which app versions and platforms saw the decline?", split (reads `app_version`, `platform`), not refused.

   ```sql
   SELECT session_date, ROUND(100.0 * SUM(completed) / COUNT(*), 1) AS completion_rate_pct, app_version, platform, COUNT(*) AS starts, SUM(completed) AS completions FROM checkout_sessions GROUP BY session_date, app_version, platform ORDER BY session_date, app_version, platform
   ```

3. "Which fee groups had the lowest completion rate today?", split (reads `policy_id`, `users.fee_group`), not refused.

   ```sql
   WITH latest AS (SELECT MAX(session_date) AS latest_date FROM checkout_sessions) SELECT printf('%s / group %s', p.policy_name, COALESCE(u.fee_group, 'unknown')) AS policy_and_group, ROUND(100.0 * SUM(cs.completed) / COUNT(*), 1) AS completion_rate_pct, COUNT(*) AS starts, SUM(cs.completed) AS completions FROM checkout_sessions cs JOIN fee_policies p ON cs.policy_id = p.policy_id JOIN users u ON cs.buyer_id = u.user_id WHERE cs.session_date = (SELECT latest_date FROM latest) GROUP BY p.policy_name, COALESCE(u.fee_group, 'unknown') ORDER BY completion_rate_pct
   ```

Charts: query 1 is a line of `completion_rate_pct` from Nov 1 to 13 (62.4 down to 48.1), query 2 a line per app version and platform (4.2 on iOS and Android appears Nov 10 at 35 to 56%, while 4.0 and 4.1 stay at 54 to 63% through Nov 13), query 3 bars for Split Fees group A (46.7%) and group B (49.5%) on the story day. Ishan sees all three. Theo sees query 1 only, tagged "Written by Co-X". (Both runs used the earlier prompt schema, which still named rebates, the whole-month policy ids and session dates; a review caught it and the schema is now cut to the break's first day. Not re-run on OpenAI.) Day 12 returns `{"on": false}`; back on 13 the same build shows.

Neither run tried a write, `ATTACH`, a NATURAL or USING join, or an unknown table, so the refusal path was only exercised offline (`tests/test_breakdash.py`). Query 1 of run 2 hard-codes the baseline dates (Nov 3 to 9), which is fine. Run 1 used `MAX(session_date)` to find the last day, so it never needs the story day spelled out.

## Running the demo

**Before.**
- Wake the hosted app 10 minutes early. The free Render plan sleeps after 15 idle minutes and takes about a minute to wake, so open the link, join, and ask one question to warm the chat path.
- Then reset with the admin code (after the warm-up, so the warm-up question is wiped): join as `admin`, then `POST /admin/reset` (it restores sharing levels, messages and the story day to the start; day 9, and it clears the join tries counter). Browsers that are already open read their rooms again on their own. Do it after every rehearsal and again just before the session.
- If join says too many tries: an admin reset clears it (or restart the server).
- Have the backup ready: `./run_backup.sh` (its own SQLite file under `storage/backup/`, port 8010 by default; stop whatever else is on that port first). Test it locally before the session.

**If something fails.**
- Hosting is down or slow: start `./run_backup.sh --tunnel` on the laptop and share the `trycloudflare.com` link it prints. The link changes every run, so the members need the new one, and the laptop has to stay awake and online. Running with `--tunnel` publishes the laptop to the internet, so only do it when needed and stop it after.
- OpenAI fails or times out: set `COX_PROVIDER=offline` (or remove the key) and restart. With `COX_DATABASE_URL` unset the state database sits under `storage/<provider>/`, so offline starts with fresh state: everyone joins again and it's day 9 with starting levels. News cards, dashboards and the finder keep working because they never call the model. Chat falls back to offline answers: a fixed opening line ("Offline mode: no language model is connected...") followed by sentences quoted word for word from the sources, so they read as excerpts, not written answers.
- Wi-Fi fails: play the recorded rehearsal (recorded in the Thursday rehearsal).
