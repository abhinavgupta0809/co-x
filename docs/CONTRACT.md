# Co-X frontend skeleton: build contract

This is the agreement every builder works to. If you need to change a shape here, message the lead first. Don't change it on your own.

Python venv: `.venv/bin/python`. Run every command from the repo root.

## Glossary

- **Document**: one loaded item (a Slack message, an email, a transcript, a PDF, a DOCX). `app/ingestion/models.py`.
- **Chunk**: an indexed piece of a document. Its id looks like `meeting_2026-11-02.txt_chunk_0` or `slack-006_chunk_0`. Vector DB, keyword DB, graph edges and brief evidence all point at chunk ids.
- **Entity**: a graph node (Person, Project, Supplier, Date, Risk...). Its id is its name.
- **Relationship**: a graph edge with `evidence` (a quote) and `source_chunk_id`.
- **Brief**: the structured answer to a question (answer, key points, risks, actions, sources, evidence).
- **Provider**: what turns text into embeddings, graph extractions and briefs. `openai` or `offline`.
- **Label**: a readable name for a chunk: the email subject, `#channel · author` for Slack, or the filename.

## 1. Provider seam (owner: backend-provider)

`app/providers/__init__.py`:

```python
class Provider(Protocol):
    name: str    # "openai" | "offline"
    model: str   # display label: e.g. "gpt-6-luna" or "offline-rules-v1"
    def embed(self, texts: list[str]) -> list[list[float]]: ...
    def complete(self, prompt: str) -> str: ...
    def extract_graph(self, chunk: Document) -> GraphExtraction: ...
    def synthesize(self, question: str, evidence: list[dict], context: dict | None = None) -> dict: ...

@functools.cache
def get_provider() -> Provider: ...   # picks by app.config.provider_name(); tests call get_provider.cache_clear()
```

- `evidence` passed to `synthesize` is a list of `{"chunk_id", "source", "label", "text", "graph_context"}`.
- `synthesize` returns `{"answer": str, "key_points": [str], "risks": [str], "action_items": [str], "sources": [str], "cited_chunk_ids": [str]}`. Every key is always present. `cited_chunk_ids` is a subset of the evidence chunk ids.
- `context` (chat only) is `{"pins": [{"id": "pin-<n>", "kind", "author", "text"}], "messages": [{"id", "author", "text"}]}`: background, never evidence. With it, the result also has `"covered": bool` (true only if the evidence or a pin answers the question; thread messages alone never count), and `cited_chunk_ids` may also hold pin ids. With `context=None` the result, and the OpenAI prompt byte for byte, are what they were before chat. The offline adapter's `covered` is word overlap: one evidence item or pin holds at least 60% of the question's content words; for a why question, metric (`data`) items don't count.
- **OpenAI adapter**: the current prompts and calls, moved, not rewritten. The synthesis prompt also asks for `cited_chunk_ids`. If the model drops a key, default it to `[]`.
- **Offline adapter**: deterministic and stdlib only, with no network.
  - `embed`: hashed bag of words, fixed size (384), L2-normalized. The same text always gives the same vector. Related texts score higher than unrelated ones.
  - `extract_graph`: rule-based. People, the project, the supplier, dates and components, plus relationships whose `evidence` is an exact sentence from the chunk. Use confidence of 0.6 or less, so nobody mistakes rules output for LLM output.
  - `synthesize`: extractive only. Every key point, risk and action is a sentence taken word for word from the evidence. `answer` is the fixed offline line followed by the top two of those sentences. `sources` are evidence labels (or the chunk id when a chunk has no label), never a made-up name. It never invents a decision. Risks are sentences with risk wording (`at risk`, lowercase `may`, `delay`, `not guaranteed`, `estimate`). Actions are owned commitments (`I will`, `<Person> owns` or `<Person> will`, or an action line like `Leo Martinez: obtain ...`). A bare `by <date>` doesn't count, because supplier estimates use it too.
  - `complete`: returns a fixed line saying no language model is connected.
- Old entry points stay and delegate: `app.synthesis.llm.ask_llm/get_model/get_client`, `app.retrieval.embeddings.generate_embeddings`, `app.graph.extractor.extract_graph_from_chunk`, `app.synthesis.answer_generator.generate_answer`. `demo_backend.py` and the root `test_*.py` scripts are legacy from the original backend. They predate sign-in, so they don't work against the running app and aren't part of the test suite (`pytest` runs `tests/` only).

Storage is already split per provider: `app/config.py` `storage_root()` gives `storage/<provider>/` (overridable with `COX_STORAGE`). The lead has done this, so don't redo it.

## 2. HTTP API (owner: backend-api)

### Sessions

Every route needs a session except `GET /`, `GET /health`, the static app under `/app/` and `POST /join`. Without one the answer is 401 `{"detail": "Join with your code first."}`.

- `POST /join` with `{"code": str}` sets the HttpOnly `cox_session` cookie. `POST /leave` ends it. `GET /me` returns the member (or the admin) and the story `day`. `POST /day` with `{"day": 1..30}` sets the shared story day.
- `POST /ai/test`, `POST /ingest/sample-data` and `POST /admin/reset` are admin only: 403 `{"detail": "Admin only."}` for a member. They spend the model key or wipe state.

### Rooms and what a request may read

`app/access/scope.py` `visible_scope(member_key, room, day) -> Scope(collection_ids, day)` is the only place that decides. Every content read goes through `app/retrieval/scoped.py` with that Scope: the collection and day filters run inside the Chroma and FTS5 queries, never on a top k afterwards. The graph is built per request from the visible chunks' extractions. There is no saved global graph.

| Level | Personal room (owner) | Personal room (anyone else's) | Team room |
|---|---|---|---|
| `team` | yes | yes | yes |
| `private` | owner only | no | no |
| `off` | no | no | no |

- Rooms are `team` and `personal:<member key>`. Every content route takes `?room=`; the default is the caller's personal room (the admin's is `team`, and the admin has no personal room).
- Another member's personal room is 403 `{"detail": "That's someone else's room."}`. A room that doesn't exist is 404 `{"detail": "Room not found: <room>"}`.
- Nothing dated after the story day (`GET /me` `day`) is ever returned.
- Content routes: `GET /status`, `GET /chunks`, `GET /chunks/{id}`, `GET /graph`, `POST /briefs/generate`.

| Route | Response |
|---|---|
| `GET /status` | `{"status": "healthy", "provider": "offline", "model": "offline-rules-v1", "indexed": bool, "last_ingest": <ingest record> or null}`. `indexed` says an index exists at all. The admin gets the full ingest record; a member gets only `status`, `provider` and `ingested_at`, because the counts cover collections they can't read. |
| `POST /ingest/sample-data` | Admin only. Indexes the Project Orion sample data as collection `orion`, day 1. Returns `status`, `documents_loaded`, `chunks_created`, `unique_chunks`, `vector_records`, `keyword_records`, `graph_nodes`, `graph_relationships`, `provider` and `ingested_at` (ISO 8601). The pipeline also writes this to `storage_root()/ingest.json`. No collection row is created, so in the app nobody can read Orion; tests add one (see `tests/conftest.py`). |
| `GET /chunks` | `{"indexed": bool, "chunks": [{"id", "source", "source_type", "label", "author", "timestamp", "preview", "chars"}]}`, for the room only. `preview` is the first 220 chars. Sorted by timestamp, then id. Chunks with no timestamp go last. |
| `GET /chunks/{id}` | `{"id", "source", "source_type", "label", "author", "timestamp", "text", "metadata"}`, or 404 `{"detail": "Chunk not found: <id>"}`. A chunk the room can't read gets exactly the same 404 as one that doesn't exist. |
| `GET /graph` | `{"indexed": bool, "nodes": [{"id", "entity_type", "description", "degree"}], "relationships": [{"id": int, "source", "target", "relationship", "evidence", "source_chunk_id", "confidence"}]}`, built from the room's visible chunks only. Nodes sort by degree (high first), then id. |
| `POST /briefs/generate` | Admin only (a member gets 403). No screen calls it; the route stays for the original brief flow, and chat is where the model writes. Body `{"question": str}`. A blank question returns 422. An empty knowledge base returns 409 `{"detail": "Knowledge base is empty. Run POST /ingest/sample-data first."}`. Success returns the synthesize fields plus `"evidence": [{"chunk_id", "source", "source_type", "label", "text", "author", "timestamp", "retrieval_methods", "graph_context"}]`, `"provider"`, `"model"` and `"elapsed_ms"`. Only the room's visible chunks reach the provider. Quotes, punctuation and FTS operators in a question are matched as plain words. |
| `GET /competition` | Signed-in only. `{"source", "fetched", "companies": [{"company", "android": {"rating", "review_count_text", "link", "fetched", "reviews": [{"stars", "date", "text"}]} or null, "news": [saved real news items]}]}` for eBay, Etsy, Poshmark, Depop, ThredUp, Mercari, from `prebuilt/play.json` (`COX_PLAY`) and the saved news. `android.rating` is null when the page couldn't be read. `GET /rivals` is an alias. No percentages, no charts. |
| `GET /data/catalog` | Signed-in only. `{"day", "can_see_splits", "tables", "queries": [{"id", "title", "sql", "split", "chart_hint"}]}`, cut to the story day. Tech and finance (`can_see_splits`) see breakdown queries and columns; every other role, and the admin, sees headline queries only. A saved query that isn't available yet on the story day is left out. No model call. |
| `GET /data/query/{id}` | Signed-in only. Runs one saved query on the story day through the day views and returns its columns, rows and chart hint. 404 `{"detail": "There's no saved query with that id."}` for an unknown id, 404 for one not available yet on this day, 403 `{"detail": "Breakdowns are for Tech and Data only."}` for a breakdown query and any role but tech or finance. No model call. |
| `GET /data/layout` | The member's widgets: `{"widgets": [{"query_id", "chart", "hidden"}], ...}`, starting from the role's defaults for the story day. Members only: the admin gets 403 `{"detail": "The admin has no Data layout. Join as a member to have one."}`. |
| `PUT /data/layout` | Body `{"widgets": [{"query_id", "chart": "line" \| "bar" \| "table", "hidden": bool}]}`, at most 30 widgets. 400 for an unknown or repeated query or a bad chart, 403 for a breakdown query when the role is not tech or finance, 403 for the admin. Returns the saved layout. |
| `GET /data/break` | Signed-in only. `{"on": false, "day"}` when no break alert is on. When it is, `{"on": true, "day", "start_day", "banner", "status": "building" \| "ready", ...}`; `ready` adds `written_by` (`"cox"` or `"saved"`, per viewer), `built_at`, `note` and `items`. The first request on a break day starts one gpt-6-luna call (cached per break start, rebuilt after an admin reset, counted toward the 300 a day, 45 s timeout). Offline, or if the call fails, saved queries stand in. Items re-run on the story day. Items that read a breakdown column go to tech and finance only; everyone else sees headline items. |

### Access screen (`app/api/access.py`)

| Route | Response |
|---|---|
| `GET /collections` | `{"collections": [{"id", "name", "owner", "level", "starting_level"}]}`, the caller's own collections only. Empty for the admin. |
| `PUT /collections/{id}/level` | Body `{"level": "off" \| "private" \| "team"}` (anything else is 422). Owner only: anyone else, the admin, and an id that doesn't exist all get 403 `{"detail": "Only the owner can change this collection."}`. Returns `{"id", "level"}`. A real change writes an activity entry. |
| `GET /access/{room}` | `{"room", "day", "collections": [{"id", "name", "owner", "level", "starting_level"}]}`: what Co-X can read in that room. 403 for another member's personal room, 404 for an unknown room. |
| `GET /activity` | `{"activity": [{"id", "member_key", "action", "detail", "created_at"}]}`, newest first, at most 200. `detail.room` decides who sees an entry: `team` entries go to everyone, `personal:<key>` entries to that member only. A level change is a `team` entry when it moves to or from `team`, otherwise a personal one. Level changes are `action: "level_change"` with `detail` `{"room", "collection_id", "name", "from", "to"}`. |

### Chat (`app/api/team.py`, `app/chat/`)

Rooms are `team` and `personal:<member key>`. Another member's personal room is 403 on the room routes, and its messages are 404 on the message routes (same as missing). Co-X replies in a personal room always, and in the team room only to `@Co-X`. One worker answers in posting order. A why question (why, cause, reason, explain) is never covered by numbers alone: it needs a cited document or pin, and otherwise shows the numbers above the Nothing line. Saved answers have no em dashes. Exact strings: `"Co-X is thinking"` (pending body), `"Nothing shared with this room covers that."`, `"Hidden: a source was un-shared"`.

| Route | Response |
|---|---|
| `GET /rooms/{room}/messages?after=<cursor>` | `{"room", "day", "scope_key", "cursor", "messages", "pins"}`. `after=0` (default) gives every visible message. `after=<cursor>` gives only messages written since that cursor, including status changes and `{"id", "room", "status": "deleted"}` stubs. When `scope_key` changes (a level or the story day moved), refetch from 0, since hidden and restored text doesn't bump the cursor. `pins` is always the full list, newest first. |
| `POST /rooms/{room}/messages` | Body `{"text"}` (1 to 4000 chars). Returns `{"message", "reply"}`; `reply` is the pending Co-X message or `null`. 429 past 40 answers per member or 300 overall in a calendar day (UTC); nothing is posted then. |
| `POST /messages/{id}/pin` | Body `{"kind": "decision" \| "fact" \| "open"}`. One pin per message; pinning again changes the kind. 409 for a hidden, pending, error or deleted message. Returns `{"pin"}`. |
| `POST /messages/{id}/share` | Your own personal room's finished Co-X answer, posted to `team` as your message (`kind: "share"`, `shared_from`), with no citations. 409 otherwise. Returns `{"message"}`. |
| `DELETE /messages/{id}` | Author, the room's owner, the asker of a Co-X answer, or the admin in `team`. Otherwise 403. Pins on it go too. |
| `POST /messages/{id}/retry` | An `error` or `discarded` Co-X card goes back to pending, on today's story day. 409 otherwise. Counts toward the limit. Returns `{"message"}`. |

A message is `{"id", "room", "author", "author_name", "kind": "person" | "cox" | "share" | "system", "status": "done" | "pending" | "error" | "discarded", "day", "body", "hidden", "reply_to", "shared_from", "created_at", "can_retry"}`. A finished, visible Co-X message adds `"covered"`, `"key_points"`, `"risks"`, `"action_items"`, `"citations": [{"id", "label", "owner", "owner_name"}]` (documents name their owner; cited metrics `data:<name>` and pins `pin-<n>` have `owner: null`) and `"context_used": {"sources": [{"owner", "name", "count"}], "pins": int, "messages": int, "data": ["Data: payout per order, days 3 to 13", ...]}`. `sources` counts every document Co-X was given, by owner. A pin is `{"id", "message_id", "kind", "pinned_by", "pinned_by_name", "author", "author_name", "text", "day"}`.

Hidden: a Co-X answer (and a share of one) remembers the collections of everything it was given. If any isn't readable in the room now, `body` is `"Hidden: a source was un-shared"`, `hidden` is true, the extra fields are gone, its pins drop out of `pins`, and it can't be pinned, shared or fed to a later answer. Re-sharing restores it. Nothing posted, pinned or answered after the story day is returned. A level or day change while Co-X is writing gives a `discarded` card; a 45 second timeout (`COX_ANSWER_TIMEOUT`) or a failure gives an `error` card; a reply left pending by a restart becomes an `error` card at startup. All three have `can_retry: true`.

- `source_type` values: `slack_message`, `email`, `meeting_transcript`, `project_document` (PDF), `supplier_document` (DOCX).
- Static: `app.mount("/app", StaticFiles(directory="frontend", html=True))`. `GET /` stays JSON (`legacy/demo_backend.py` checks it) and gets an `"app": "/app/"` hint.
- CORS: allow `http://127.0.0.1:*` and `http://localhost:*`.
- `app/ingestion/pipeline.py` reads the data folder from `app.config.sample_data_dir()`.

## 3. Frontend (owners: frontend-shell, frontend-ask, frontend-graph)

These are no-build ES modules served at `/app/`. No framework and no bundler. The visual language comes from the Co-X Vaults artifact: frosted glass shell, rail plus topbar, cards, chips, source badges and a right-hand drawer. The CSS references are in the lead's scratchpad (paths are in each brief).

### Files

```
frontend/index.html             shell markup; links css/tokens.css, css/app.css, css/views/{sources,access,topics,chat}.css
frontend/css/tokens.css         artifact :root tokens, light + dark
frontend/css/app.css            shell + shared components (card, chip, btn, sb, srcbtn, drawer, toast, ph, eyebrow, empty)
frontend/js/api.js              HTTP client
frontend/js/ui.js               shared render helpers
frontend/js/app.js              router, rail, topbar, global click handlers
frontend/js/views/sources.js    Sources view        (frontend-shell)
frontend/js/views/topics.js     Topics view         (frontend-graph)
frontend/js/views/data.js       Data tab: saved queries on the story day, per-member layout (GET /data/catalog, /data/query/{id}, GET and PUT /data/layout)
frontend/js/views/{team,personal}.js  Team and Personal rooms; both mount frontend/js/chat.js
frontend/js/chat.js             a room: 2 s polling while visible, keyed thread, composer, pins, share, retry
frontend/js/brief.js            a finished Co-X answer (adapted from the old Ask view's brief card)
frontend/css/views/chat.css     Team and Personal styles
frontend/css/views/<id>.css     each view's own styles, owned by that view's builder
```

### `api.js`

```js
export class ApiError extends Error { status; detail }        // thrown on a non-2xx response or a network failure (status 0)
export function createApi({ baseUrl = '', fetchImpl = globalThis.fetch } = {}) {
  return { health, join(code), leave, me, setDay(day), reset, collections, setLevel(id, level), access(room), activity,
           status(room?), chunks(room?), chunk(id, room?), graph(room?),
           messages(room, after = 0), post(room, text), pin(id, kind), share(id), deleteMessage(id), retry(id) }   // each returns parsed JSON
// createApi({ onUnauthorized }) calls the callback on any 401 except a wrong join code. api.js also exports setUnauthorizedHandler(fn).
}
export const api = createApi();
```

### `ui.js` (pure string builders, plus a few DOM helpers)

```js
esc(s)                                   // HTML-escape
icon(name)                               // inline SVG string. names: ask, topics, sources, doc, spark, send, warn, check, refresh, plug, x, search
sourceBadge(source_type)                 // <span class="sb s-..."> letter badge. slack S, email E, meeting M, pdf P, docx W
sourceName(source_type)                  // "Slack", "Email", "Meeting", "PDF", "Word doc"
chip(text, tone = 'plain')               // tone: good | warn | bad | info | plain
chunkButton(chunkId, label, { sourceType, quote, cited, room })  // <button class="srcbtn" data-chunk=.. data-room=.. data-quote=..>; data-room picks the drawer's room
emptyState({ title, body })              // plain card, no button
segmented(options, current, attr, label) // Off/Private/Team style switch; comingSoon(title); memberName(key); roomFor(scope, me); storyDate(day)
toast(message)
openDrawer(html) / closeDrawer()
openChunk(chunkId, { highlight, room })  // GET /chunks/{id}?room=, then show label, meta and full text in the drawer, with `highlight` marked

// Added during the build (shell-owned):
errorCard({ title, body, retry = true }) // card whose button is data-act="retry"; the shell re-mounts the view
timeLabel(ts)                            // readable date, or the raw string if it doesn't parse; "YYYY-MM-DD" is a local date
safeUrl(url)                             // the URL if it's http(s), otherwise null. Only these become links.
richText(text)                           // escaped text with http(s) links and @Co-X marked
MEMBERS, initials(name)                  // the five people (key, name, title), and avatar letters
isDrawerOpen()
providerInfo(status)                     // { name, model, tone, label, blurb } for the offline/openai display
SOURCE_ORDER                             // ordered source_type list for grouping
```

### View module

```js
export default {
  id: 'ask', label: 'Ask', icon: 'ask',
  async mount(el, ctx) { /* render into el; may return a cleanup fn */ }
}
// ctx = { api, ui, params, status, navigate(id, params?), refreshStatus(), me, room, scope, refreshMe() }
//   room: 'team' or 'personal:<key>' from the Team/Personal switch (topics and sources only); me: GET /me
//   params: parsed from the hash query, e.g. #topics?entity=Northstar gives { entity: 'Northstar' }
//   status: the last GET /status (null if the backend is unreachable)
```

The shell handles these globally, so views just emit the markup:
- `[data-chunk]` click: `ui.openChunk(id, { highlight: el.dataset.quote })`
- `[data-entity]` click: `navigate('topics', { entity })`
- `[data-act="ingest"]` click: `api.ingestSample()`, then a toast, `refreshStatus()`, and a re-mount of the current view
- `Escape` closes the drawer

Routes: `#ask` (default), `#topics`, `#sources`. When the backend is unreachable, the topbar shows a red "Backend offline" chip and views show an error card. They never show a blank screen.

Before the knowledge base is ingested (`status.indexed === false`), every view shows `ui.emptyState(...)` with the ingest button.

## 4. Tests

| Seam | File | Command |
|---|---|---|
| Provider (offline adapter) | `tests/test_provider_offline.py` | `.venv/bin/python -m pytest tests/test_provider_offline.py` |
| HTTP API | `tests/test_http_api.py` | `.venv/bin/python -m pytest tests/test_http_api.py` |
| Access matrix and access screen | `tests/test_access_matrix.py` | `.venv/bin/python -m pytest tests/test_access_matrix.py` |
| Scoped retrieval, sessions on every route | `tests/test_scoped_retrieval.py` | `.venv/bin/python -m pytest tests/test_scoped_retrieval.py` |
| Frontend API client | `tests/frontend/api.test.mjs` | `npm run test:frontend` (`node --test 'tests/frontend/**/*.test.mjs'`) |
| Chat and derived text | `tests/test_chat.py`, `tests/test_derived_text.py` | `.venv/bin/python -m pytest tests/test_chat.py tests/test_derived_text.py` |
| Cold-start concurrency | `tests/test_concurrency.py` | `.venv/bin/python -m pytest tests/test_concurrency.py` (fresh subprocesses, parallel first requests) |
| Browser smoke | `tests/e2e/smoke.mjs` | `npm run test:e2e` (boots the server offline, signs in, walks every view, saves screenshots to `test-results/e2e/`). |
| Two browsers | `tests/e2e/two_browsers.mjs` | `npm run test:two-browsers` (port 8198: two signed-in contexts; a message reaches the other within 4 s; un-share hides an answer in both and re-share restores it; HTML shows as text; Team and Personal screenshots). |

Fixtures are in `tests/conftest.py`: `offline_env`, `ingested_env`, `client`, `empty_client`, `anon_client`. `client` and `empty_client` are signed in as the Orion test member (`tester`), who owns one team-level collection, `orion`, dated day 1. `sign_in(client, who)` switches identity. Tests check behavior through the seam, never internals. Expected values come from `docs/ground_truth.md` or literal sample data, not from recomputing what the code does.

## 5. Running a dev server (frontend builders)

Use your own port and your own storage, so builders don't share a Chroma folder:

```sh
COX_PROVIDER=offline COX_STORAGE=<your scratch dir>/storage .venv/bin/uvicorn app.main:app --port <your port>
curl -c jar -X POST localhost:<port>/join -H 'content-type: application/json' -d '{"code": "<admin code>"}'
curl -b jar -X POST localhost:<port>/ingest/sample-data
open http://127.0.0.1:<port>/app/
```

Ports: frontend-shell 8101, frontend-ask 8102, frontend-graph 8103. Stop your server when you're done.

## 6. File ownership

Only edit files you own. If you need a change in someone else's file, message its owner.

| Owner | Files |
|---|---|
| lead | `app/config.py`, storage paths, `app/retrieval/vector_store.py`, `tests/conftest.py`, `tests/test_concurrency.py`, `pytest.ini`, `docs/`, `tests/e2e/`, `package.json`, `README.md` |
| backend-provider | `app/providers/**`, `app/synthesis/llm.py`, `app/synthesis/answer_generator.py`, `app/retrieval/embeddings.py`, `app/graph/extractor.py`, `tests/test_provider_offline.py` |
| backend-api | `app/main.py`, `app/api/**`, `app/ingestion/pipeline.py`, `tests/test_http_api.py` |
| frontend-shell | `frontend/index.html`, `frontend/css/tokens.css`, `frontend/css/app.css`, `frontend/js/{app,api,ui}.js`, `frontend/js/views/sources.js`, `frontend/css/views/sources.css`, `tests/frontend/**` |
| frontend-ask | `frontend/js/views/ask.js`, `frontend/css/views/ask.css` |
| frontend-graph | `frontend/js/views/topics.js`, `frontend/css/views/topics.css` |

Don't commit. The lead commits at integration.

## 7. Known gaps (from code review)

- **FR-07, partial.** Briefs have no "previously established decisions" or "unresolved questions" sections, and offline mode skips sentences ending in "?". Adding them changes the brief shape for both providers. The original backend's brief didn't have them either.
- **Offline risks are keyword hits.** A sentence that only mentions an estimate can land under Risks. The Ask view says so on every offline brief.
- **Per-claim citations match on text.** A finding gets a source chip only when its sentence appears in an evidence chunk. Offline lines always match. OpenAI lines may paraphrase and then show no chip, rather than a guessed one.
