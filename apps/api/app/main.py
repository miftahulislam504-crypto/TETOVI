from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.database import connect, init_db
from app.repositories import batches as batches_repo
from app.repositories import renders as renders_repo
from app.routers import batches, codespace, github, health, projects, render, storyboard, templates, visual, voice


@asynccontextmanager
async def lifespan(_: FastAPI):
    settings = get_settings()
    init_db(settings.database_path)
    conn = connect(settings.database_path)
    try:
        # A local render cannot survive a restart. One that is running on GitHub can: it is followed again.
        renders_repo.interrupt_active(conn, keep_remote=True)
        # No batch is being driven after a restart: what had not started is cancelled.
        batches_repo.interrupt_unstarted(conn)
    finally:
        conn.close()
    render.resume_github_jobs(settings)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(title="Story-to-Video API", version="0.1.0", lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.include_router(health.router, prefix="/api")
    app.include_router(projects.router, prefix="/api")
    app.include_router(storyboard.router, prefix="/api")
    app.include_router(voice.router, prefix="/api")
    app.include_router(visual.router, prefix="/api")
    app.include_router(render.router, prefix="/api")
    app.include_router(batches.router, prefix="/api")
    app.include_router(templates.router, prefix="/api")
    app.include_router(github.router, prefix="/api")
    app.include_router(codespace.router, prefix="/api")
    return app


app = create_app()
