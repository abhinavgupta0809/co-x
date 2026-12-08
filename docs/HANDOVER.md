# Co-X handover

This is for the client receiving the code.

## What it is

Co-X is a small web app for a product team. Five members join with personal codes, share collections of documents, and ask questions in a team room or a private one. Answers cite the sources the room is allowed to see. It also has dashboards, a Data tab of charts over the made-up company database, a news feed, a Competition page (Android ratings and saved news for six competitors) and a document finder. All the story data is made up and tagged "Simulated"; the real news items are links only.

It runs with none of our accounts. There's nothing to sign up for and no key to borrow. Out of the box it uses SQLite and an offline mode that needs no model.

## Install from scratch

You need Python 3.11. Node is only needed for the optional browser tests.

```sh
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Versions are pinned in `requirements.txt`.

## Make the join codes

Five members and one admin each get a code. Run:

```sh
.venv/bin/python tools/make_codes.py .env
```

It prints the six codes once. Save them now, because only their hashes are stored. It writes one line, `COX_CODE_HASHES=...`, to a new `.env`. If that file already exists it prints "No codes were made" and stops, so it never overwrites a `.env`. Pick a new path, or run it with no argument to print the codes and the hash line, then paste the line in yourself. Run it with no argument to just print everything.

## Run offline (no key)

```sh
.venv/bin/uvicorn app.main:app --port 8000 --workers 1
```

Open `http://127.0.0.1:8000/app/` and join with a code. With no key the app runs on hashed word embeddings and rule-based extraction, and answers only quote sentences from the sources. That's good for a walkthrough and tests, not for answer quality. The first start loads the shipped index (about 220 chunks) with no model call.

To check it from a terminal, join with one of your codes (`200` means it worked) and ask who you are:

```sh
curl -s -c jar.txt -X POST localhost:8000/join -H 'content-type: application/json' -d '{"code":"YOUR-CODE"}'
curl -s -b jar.txt localhost:8000/me
```

If `OPENAI_API_KEY` is set in your shell or `.env`, the app uses it. To stay offline regardless, start with `COX_PROVIDER=offline`.

The names of the five members are rina, theo, ishan, dalia and peter, plus `admin`, in the order `make_codes.py` prints them.

## Run with your own OpenAI key

Add your key to `.env`:

```
OPENAI_API_KEY=your-key-here
```

Restart. With a key present the app switches to the OpenAI path (model `gpt-6-luna`, embeddings `text-embedding-3-small`). Set `COX_PROVIDER=offline` to force offline mode, or `COX_PROVIDER=openai` to force OpenAI. Each mode keeps its own index under `storage/<mode>/`. With `COX_DATABASE_URL` unset, the state database (members' sessions, levels, messages) lives there too, so switching modes starts with fresh state: everyone joins again and the story day is back at 9. Set `COX_DATABASE_URL` to keep one database across modes. Chat writes with the model, and so does the break dashboard on the Data tab: one gpt-6-luna call per break, cached per break start, rebuilt after an admin reset, counted toward the 300 a day, with a 45 s timeout. It falls back to the saved queries offline or on failure. Dashboards, cards, the rest of the Data tab and the finder never call it. Model-written titles and SQL are shown as written. Split data is gated by role, but a title could mention a breakdown value. Usage limits: 40 answers per member per day, 300 answers a day overall, and each answer times out at 45 seconds.

`.env.example` lists every setting the app reads.

## Host it on Render

`render.yaml` describes the service: Python 3.11, `pip install -r requirements.txt`, and uvicorn with one worker. In Render, create a Blueprint from your copy of this repo, then fill in the settings it asks for:

- `COX_CODE_HASHES`: the line's value from `make_codes.py`.
- `OPENAI_API_KEY`: optional. Leave it empty to host in offline mode.
- `COX_DATABASE_URL`: optional. Empty means SQLite on the instance.
- `COX_HTTPS` is already set to `1`.
- `COX_PROVIDER`: not in the blueprint. With a key the app picks OpenAI by itself; add `COX_PROVIDER=offline` in Render to force offline.

SQLite on Render's free plan lives on a disk that's wiped on every deploy and restart, so sign-ins, messages and sharing levels reset. For anything you want to keep, set `COX_DATABASE_URL` to your own Postgres, like `postgresql://user:password@host:5432/dbname`. The app adds the driver name itself and creates its tables on first start. The free plan also sleeps after 15 idle minutes and takes about a minute to wake. A paid plan avoids that.

### One worker, always

Keep `--workers 1`. The chat queue, the post lock, start-up recovery and the schema upgrade all assume a single process. Two workers would run the queue twice and could race on the upgrade. To scale, make the app bigger, not wider.

## The prebuilt index and rebuilding it

The dataset's chunks, embeddings and graph extractions ship under `prebuilt/` (`offline/`, `openai/` and `refoldly.sqlite`), so a boot makes no model call. You only need to rebuild if you change the data in `demo_data/refoldly/`.

```sh
.venv/bin/python tools/build_prebuilt.py offline            # free, deterministic
.venv/bin/python tools/build_prebuilt.py openai             # needs your key
.venv/bin/python tools/build_prebuilt.py openai --sqlite    # also rewrites the database
```

The OpenAI build makes embedding calls only (about 52k tokens, around a tenth of a cent at current embedding prices). It still has a cost guard: it prints the token totals first, stops if the projected cost passes $3, and stops launching calls once real spend reaches it. The rates for the chat model are placeholders chosen to be high, so the guard errs toward stopping.

## Run the tests

```sh
.venv/bin/python -m pytest -q
```

They use the offline provider, make no network calls and don't touch `storage/`. For the browser pieces (optional):

```sh
npm install
npm run test:frontend
npx playwright install chromium && npm run test:e2e
```

## Laptop backup server

`./run_backup.sh` starts the app on port 8010 (change it with `PORT=`) with its own SQLite file under `storage/backup/`. It refuses to start if the port is busy. `--tunnel` additionally runs a Cloudflare Quick Tunnel, which publishes that machine to the internet, so only add it on purpose.

## Known limits

- The scripts in `legacy/` (`demo_backend.py` and the `test_*.py` files) come from the original backend. They predate sign-in and won't work against the running app. `pytest` doesn't run them.
- Competition ships Google Play data: rating, count and the few reviews Google shows on each public app page (`prebuilt/play.json`, saved by `tools/capture_play.py`; robots.txt checked, redirects refused). Apple's review feed is blocked by its `robots.txt` (checked 2026-12-02), so no Apple data ships. `tools/capture_reviews.py` is kept only to document why Apple isn't used; it refuses to run. No review charts.
- Postgres was tested against a hosted Neon database on Dec 3 (the browser suites passed on it). The unit tests run on SQLite only.
- Offline answers are quotes, not writing. Real answer quality needs a key. With the key, the saved answer-key check passed 9 of 15 questions on Dec 3 (10 of 15 on Dec 2; target 12; details in `docs/DEMO.md`).
- `/docs`, `/redoc` and `/openapi.json` are switched off on purpose.
- Data tab: fee group is a breakdown (Tech and Data only), but the fee amounts still tell Split Fees from Classic (`buyer_fee > 0`, `buyer_total - item_price`, `seller_fee / item_price`), so on days 14 to 19 a headline query can stand in for group A versus B. Accepted.
