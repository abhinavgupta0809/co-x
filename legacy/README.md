# Legacy scripts

These come from the first backend phase, before sign-in and the web app existed. They call the backend modules directly and most of them need an OpenAI key. `pytest` doesn't run them. Run one from the repo root, for example:

```sh
.venv/bin/python -m legacy.test_graph
```

`demo_backend.py` talks to a server on port 8000 and expects the old, open API, so it fails now that every route needs a sign-in.
