# Co-X

Co-X is a shared AI assistant for a product team. The whole team talks to the same assistant in a team chat, and it answers only from what people have chosen to share with the room. When someone shares a private document, the next answer can use it. When they take it back, any answer that relied on it is hidden on every screen.

This repo holds the whole prototype: the Python backend, the web app, and a month of made-up company data to run it on. It was built as a Carnegie Mellon University capstone project with 99P Labs at Honda.

The company in the demo is fictional. Refoldly is an invented second-hand clothing marketplace, and its people, emails, meetings and numbers were all written for this project.

## Watch the demo

[![Co-X demo video: four of Refoldly's leaders use one shared Co-X through the November 13 checkout break](docs/media/co-x-demo-poster.jpg)](docs/media/co-x-demo.mp4)

A 1:45 walkthrough of the demo story, built from screenshots of the running app. Four of Refoldly's leaders each see their own Home. Checkout breaks on November 13, and from team files alone Co-X can only guess why. Once each person shares a private piece, the answer names the screen and who decided to ship it that way. When one person un-shares, the answer hides on every screen. The sharing, un-sharing and CEO decision scenes are drawn cards, not app screenshots. [Download the video](docs/media/co-x-demo.mp4) (27 MB).

## What you can do with it

Five people from Refoldly's leadership team sign in with their own codes: the CEO and the heads of product, tech, marketing, and data and finance. From there:

- Ask Co-X in the Team tab by typing `@Co-X` and a question. Each answer cites its sources and shows whose material it used.
- Ask privately in the Personal tab, a one-on-one chat that can also read your own private files.
- Choose what Co-X can read on the Access tab. Each of your collections can be private, shared with the team, or off.
- Start from your own Home. Each role sees different numbers and news, and when something breaks in the business, Home reorders itself around the problem.
- Open the Data tab for charts over the company database. When a metric breaks, Co-X writes the SQL for a dashboard about it. Tech and data roles get breakdowns by app version, platform and checkout step, and everyone else sees company totals.
- Check the Competition tab for Google Play ratings and reviews of six real marketplaces, plus saved news about them.
- Browse Topics for the knowledge graph pulled from the documents, with the quote behind every link, and Sources for every indexed file.

The story runs from November 1 to 30, 2026. Anyone can move the story day with the slider in the top bar, and the app only shows what existed up to that day. Refoldly launches a new buyer fee on November 10. On November 13, checkout completion falls from 62% to 48%, which makes that day a good place to start a walkthrough.

## Run it on your computer

You need Python 3.11. Node.js is only needed for the browser tests.

```sh
git clone <your-copy-of-this-repo> co-x
cd co-x
python3.11 -m venv .venv
.venv/bin/pip install -r requirements.txt
```

Make the sign-in codes. This prints six codes (five people plus an admin) and writes their hashes to a new `.env` file:

```sh
.venv/bin/python tools/make_codes.py .env
```

Save the codes when they print, because the app keeps only the hashes. If `.env` already exists, the script leaves it alone and makes no codes.

Start the server:

```sh
.venv/bin/uvicorn app.main:app --port 8000 --workers 1
```

Open http://127.0.0.1:8000/app/ and sign in with a code. To be several people at once, give each one a private window or a separate browser profile.

### With or without an OpenAI key

Without a key, Co-X runs offline. Search and the knowledge graph still work, but answers are stitched together from quoted sentences. Offline mode is good for clicking around and for the tests. Use a key to judge answer quality.

For real answers, add your key to `.env` and restart:

```sh
OPENAI_API_KEY=your-key-here
```

The chat model defaults to `gpt-6-luna`, and `OPENAI_MODEL` changes it. Embeddings use `text-embedding-3-small`. The search index for the Refoldly data ships prebuilt in `prebuilt/`, so starting the app costs nothing. The model is called when someone asks Co-X a question, and once per break when the Data tab builds a dashboard for it. Usage is capped at 40 answers per person and 300 in total each day.

`.env.example` lists every setting the app reads.

## Host it on your own website

Co-X is one Python web service, so any host that runs Python 3.11 can run it. A few rules apply wherever you host it.

Run exactly one worker. The chat queue and the start-up checks assume a single process, so to handle more load, give the machine more CPU instead of adding workers.

Use Postgres if you want data to last. By default the app keeps sign-ins, messages and sharing settings in SQLite on local disk, and many hosts wipe local disk on every deploy. Set `COX_DATABASE_URL` to any Postgres database, such as `postgresql://user:password@host:5432/dbname`, and the app creates its tables on first start. Pooled connection strings, like the ones Neon and Supabase hand out, work too.

Set `COX_HTTPS=1` when you serve over HTTPS so the sign-in cookie is marked secure.

These are the settings to enter on any host:

| Setting | Required | Value |
|---|---|---|
| `COX_CODE_HASHES` | Yes | The part after `COX_CODE_HASHES=` in the `.env` that `make_codes.py` wrote |
| `COX_HTTPS` | On HTTPS | `1` |
| `OPENAI_API_KEY` | No | Your key. Leave it out to host in offline mode. |
| `COX_DATABASE_URL` | No | A Postgres connection string. Leave it out to use SQLite. |

Put them in your host's settings or secrets screen, never in the repo.

### Option 1: Render

The repo includes a `render.yaml` blueprint.

1. Push your copy of this repo to GitHub.
2. In Render, choose New > Blueprint and pick the repo.
3. Enter the settings from the table when Render asks for them.
4. For your own domain, open the service's Settings > Custom Domains and follow the DNS steps there.

The blueprint uses Render's free plan, which sleeps after 15 idle minutes and takes about a minute to wake. Change `plan: free` to `plan: starter` in `render.yaml` to pay for a plan that stays awake.

### Option 2: Your own server

On a Linux server with Python 3.11, follow the local steps above, then put the app behind a web server that handles HTTPS. Here is a sample setup with systemd and Caddy. Change the paths and the domain to yours.

`/etc/systemd/system/co-x.service`:

```ini
[Unit]
Description=Co-X
After=network.target

[Service]
WorkingDirectory=/opt/co-x
EnvironmentFile=/opt/co-x/.env
ExecStart=/opt/co-x/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 1 --proxy-headers
Restart=on-failure

[Install]
WantedBy=multi-user.target
```

`/etc/caddy/Caddyfile`:

```
co-x.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

Add `COX_HTTPS=1` to `.env`, run `sudo systemctl enable --now co-x`, and reload Caddy. Caddy fetches the HTTPS certificate for your domain by itself. The app is at `/app/` on your domain, and `/health` answers `{"status": "healthy", ...}` while it's up.

We've run the prototype locally and on Render with a hosted Postgres database. We haven't run these exact systemd and Caddy files.

### Option 3: Another Python host

Railway, Fly.io, Heroku-style platforms and cloud VMs all work the same way. The build command is `pip install -r requirements.txt` and the start command is:

```sh
uvicorn app.main:app --host 0.0.0.0 --port $PORT --proxy-headers --forwarded-allow-ips='*' --workers 1
```

## Reset the demo

Sign in with the admin code, open the Access tab and press Reset demo. It clears the chats, puts every sharing switch back where it started and sets the story day to November 9. The admin can reset the demo but can't read anyone's private files.

## How it's built

The backend is FastAPI, in `app/`. Every file is split into chunks and indexed twice: as vectors in ChromaDB and as keywords in SQLite full-text search. A NetworkX graph links the people, projects and decisions the documents mention. One function, `visible_scope` in `app/access/scope.py`, decides what each person and room may see, and every search applies it before anything reaches the model.

App state (members, sessions, messages, sharing levels and the story day) goes through SQLAlchemy to SQLite or Postgres.

The frontend is plain HTML and JavaScript modules in `frontend/`, with no build step. The backend serves it at `/app/`.

The Refoldly dataset lives in `demo_data/refoldly/`: 50 emails, 100 Slack messages, 20 meeting transcripts, 20 documents, an eight-table database, 11 saved SQL queries and a 15-question answer key. `docs/refoldly-situation.md` tells the story behind it.

```
app/          backend
frontend/     web app
demo_data/    the Refoldly dataset and the scripts that generated it
prebuilt/     prebuilt search index, metrics database, saved news and Play data
sample_data/  the smaller starter dataset from the first phase
tools/        sign-in codes, index rebuilds, data capture and evaluation scripts
tests/        pytest suite, plus frontend and browser tests
docs/         handover notes, API contract, demo notes
legacy/       scripts from the first backend phase, written before sign-in existed
```

## Tests

```sh
.venv/bin/python -m pytest -q
```

The Python tests run offline and make no network calls. For the frontend and browser tests:

```sh
npm install
npm run test:frontend
npx playwright install chromium
npm run test:e2e
```

`tools/run_answer_key.py` checks answers against the 15 questions with known right answers. With OpenAI it passed 9 of 15 on December 3, 2026, and `docs/DEMO.md` lists which ones missed and why.

## More documentation

- `docs/HANDOVER.md` covers setup, hosting, rebuilding the index and known limits.
- `docs/CONTRACT.md` lists the API routes and how the pieces connect.
- `docs/DEMO.md` has demo notes and measured results.
- `docs/MVP-REQUIREMENTS.md` is the original product brief.

## Credits

Co-X was built by Abhinav Gupta, Manish Krishna Kandrakota, Vijay Raghavan, Urmi Dutta, Shruti Sharma and Helen Cheng as their capstone project at Carnegie Mellon University. Professor David Lamont and Ryan Lingo of 99P Labs at Honda advised the team.

Released under the MIT License. See `LICENSE`.
