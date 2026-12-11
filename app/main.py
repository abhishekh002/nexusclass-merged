"""FastAPI entry point for Nexusclass AI."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles

from app.core.security import attach_session_cookie
from app.routers import auth, pages, student, studio, teacher, telegram

STATIC_DIR = Path(__file__).resolve().parent / "static"

app = FastAPI(
    title="Nexusclass AI — Connected Classrooms",
    version="2.0.0",
)


@app.middleware("http")
async def session_cookie_middleware(request: Request, call_next):
    response = await call_next(request)
    return attach_session_cookie(request, response)


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

app.include_router(pages.router)
app.include_router(auth.router)
app.include_router(teacher.router)
app.include_router(student.router)
app.include_router(studio.router)
app.include_router(telegram.router)


@app.get("/health")
async def health_check():
    return {"status": "ok", "app": "Nexusclass AI"}
