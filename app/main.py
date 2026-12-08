from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from app.synthesis.llm import ask_llm, get_model

from app.ingestion.pipeline import initialize_sample_data
from app.ingestion.prebuilt import ensure_prebuilt

from app.access.session import Viewer, admin_only
from app.api import (
    access, breakdash, briefs, chunks, dashboard, datatab, finder, graph, news, rivals, session,
    status, team,
)
from app.chat.service import recover_pending
from app.config import provider_name

# Fail fast: an invalid COX_PROVIDER raises here, so uvicorn refuses to start
# with the config error instead of serving 500s from /status.
provider_name()

FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend"

@asynccontextmanager
async def lifespan(_app):
    # Shipped index: no model call, and a no-op when it's already loaded.
    ensure_prebuilt()
    # A reply left pending by a restart becomes an error card with Retry.
    recover_pending()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Co-X API",
    description="AI-powered knowledge synthesis backend",
    version="0.1.0",
    # Every route except /, /health, the static app and /join needs a session,
    # so the auto-generated schema pages stay off.
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

# The frontend is served from this app, but a dev server on another local port
# (or another backend port) must be able to call the API too.
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1)(:\d+)?",
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(status.router)
app.include_router(chunks.router)
app.include_router(graph.router)
app.include_router(briefs.router)
app.include_router(session.router)
app.include_router(access.router)
app.include_router(dashboard.router)
app.include_router(datatab.router)
app.include_router(breakdash.router)
app.include_router(team.router)
app.include_router(news.router)
app.include_router(rivals.router)
app.include_router(finder.router)


@app.get("/")
def home():
    return {
        "project": "Co-X",
        "status": "running",
        "message": "Welcome to the Co-X backend!",
        "app": "/app/",
    }


@app.get("/health")
def health_check():
    return {
        "status": "healthy"
    }


class AITestRequest(BaseModel):
    prompt: str


# Both spend the model key, so only the admin may call them.
@app.post("/ai/test")
def test_ai(request: AITestRequest, viewer: Viewer = Depends(admin_only)):
    answer = ask_llm(request.prompt)

    return {
        "model": get_model(),
        "answer": answer
    }


@app.post("/ingest/sample-data")
def ingest_sample_data(viewer: Viewer = Depends(admin_only)):
    result = initialize_sample_data()
    return result


# Mounted last so every API route above wins. The folder is created if it's
# missing, so the API still starts before the frontend has been built.
FRONTEND_DIR.mkdir(exist_ok=True)
app.mount("/app", StaticFiles(directory=FRONTEND_DIR, html=True), name="app")
