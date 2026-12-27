"""NorthStar API entry point.

Creates the FastAPI app, wires CORS for the web frontend, and mounts routers. Keep this file
thin: feature logic belongs in routers and services, not here.
"""

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import concepts
from app.config import get_settings
from app.request_guards import RefuseNulCharacters
from app.routers import (
    analysis,
    assistant,
    auth,
    gaps,
    club_home,
    insights,
    cases,
    comparison,
    explore,
    dev,
    events,
    health,
    integrity,
    opponents,
    oversight,
    players,
    release,
    results,
    scout,
    search,
    sports,
    submissions,
    video,
)
from app.services import assistant as assistant_service
from app.services import forecast, summary

settings = get_settings()


@asynccontextmanager
async def lifespan(_: FastAPI):
    # The profile's height forecast takes seconds to build, and the search's embedding model
    # a second or two to load; start both now, in the background, so the first request does
    # not wait. See app/services/forecast.py and app/concepts.py.
    forecast.warm_up()
    concepts.warm_up()
    # The two language models, one after the other: the Ask screen's first, so it reaches the
    # GPU first, then the summary's (services/assistant.py and services/summary.py).
    assistant_service.warm_up(then=summary.warm_model)
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)

# Refuses a NUL character anywhere in a request with 422, before it can reach the database and
# turn into a 500. Added first so CORS wraps it and the 422 carries the CORS headers the web app
# needs to read it. See app/request_guards.py.
app.add_middleware(RefuseNulCharacters)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health.router)
app.include_router(auth.router)
app.include_router(players.router)
app.include_router(search.router)
app.include_router(comparison.router)
app.include_router(explore.router)
app.include_router(assistant.router)
app.include_router(events.router)
app.include_router(analysis.router)
app.include_router(gaps.router)
app.include_router(club_home.router)
app.include_router(insights.router)
app.include_router(video.router)
app.include_router(opponents.router)
app.include_router(scout.router)
app.include_router(cases.router)
app.include_router(release.router)
app.include_router(results.router)
app.include_router(oversight.router)
app.include_router(integrity.router)
app.include_router(submissions.router)
app.include_router(sports.router)
# Development only, refused unless environment=development: the demo accounts the login
# screen offers. See app/routers/dev.py.
app.include_router(dev.router)


@app.get("/")
def root() -> dict[str, str]:
    """Tiny landing payload so hitting the API root is not a 404."""
    return {"name": settings.app_name, "docs": "/docs", "health": "/health"}

