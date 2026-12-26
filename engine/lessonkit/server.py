"""The local web service behind the player. It listens on this computer only."""

from __future__ import annotations

from typing import Literal

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, model_validator
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .documents import MAX_BYTES, DocumentError
from .languages import LANGUAGES
from .paths import ROOT
from .studio import NotFound, Studio

FRONTEND = ROOT.parent / "frontend" / "dist"


class NewLesson(BaseModel):
    topic: str = Field(default="", max_length=300)
    language: Literal[tuple(LANGUAGES)] = "en"
    document: str | None = None
    pages: str = Field(default="", max_length=100)
    fresh: bool = False  # Make a new lesson even if this was asked before.

    @model_validator(mode="after")
    def _something_to_teach(self) -> NewLesson:
        if len(self.topic.strip()) < 3 and not self.document:
            raise ValueError("give a topic or a document")
        return self


class Confusion(BaseModel):
    clip: str
    at: float = Field(ge=0)
    reason: Literal["too_fast", "missing_background", "want_example", "why"]
    question: str = Field(default="", max_length=500)


class Retry(BaseModel):
    clip: str | None = None


def public(state: dict) -> dict:
    """The state without file paths, which the browser has no use for."""
    clips = [{k: v for k, v in c.items() if k != "video"} | {"has_video": bool(c["video"])} for c in state["clips"]]
    return {k: v for k, v in state.items() if k != "outline"} | {"clips": clips}


def create_app(studio: Studio) -> FastAPI:
    app = FastAPI(title="lessonkit")
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])

    @app.exception_handler(NotFound)
    def _missing(_: Request, error: NotFound) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=404)

    @app.exception_handler(DocumentError)
    def _unusable(_: Request, error: DocumentError) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=400)

    @app.get("/api/languages")
    def languages() -> list[dict]:
        return [{"code": code, "label": language.label} for code, language in LANGUAGES.items()]

    @app.post("/api/documents", status_code=201)
    async def add_document(request: Request, name: str = Query(max_length=300)) -> dict:
        # This type makes browsers ask first, so another website cannot send files here.
        if request.headers.get("content-type") != "application/octet-stream":
            raise HTTPException(415, "send the file as application/octet-stream")
        data = bytearray()
        async for piece in request.stream():
            data += piece
            if len(data) > MAX_BYTES:
                raise DocumentError(f"This file is over {MAX_BYTES >> 20} MB.")
        return await run_in_threadpool(studio.add_document, name, bytes(data))

    @app.get("/api/lessons")
    def library() -> list[dict]:
        return studio.library()

    @app.post("/api/lessons", status_code=201)
    def create(body: NewLesson, response: Response) -> dict:
        lesson = studio.create(body.topic.strip(), body.language, body.document, body.pages, body.fresh)
        if lesson.get("reused"):
            response.status_code = 200
        return public(lesson)

    @app.get("/api/lessons/{lesson_id}")
    def lesson(lesson_id: str) -> dict:
        return public(studio.get(lesson_id))

    @app.post("/api/lessons/{lesson_id}/explain", status_code=201)
    def explain(lesson_id: str, body: Confusion) -> dict:
        extra = studio.explain(lesson_id, body.clip, body.at, body.reason, body.question)
        return {"clip": extra["id"], "lesson": public(studio.get(lesson_id))}

    @app.post("/api/lessons/{lesson_id}/retry")
    def retry(lesson_id: str, body: Retry) -> dict:
        return public(studio.retry(lesson_id, body.clip))

    @app.get("/media/{lesson_id}.mp4")
    def whole_video(lesson_id: str) -> FileResponse:
        return FileResponse(studio.whole_video(lesson_id), media_type="video/mp4", filename=f"{lesson_id}.mp4")

    @app.get("/media/{lesson_id}/{clip_id}.mp4")
    def video(lesson_id: str, clip_id: str) -> FileResponse:
        path = studio.video(lesson_id, clip_id)
        if not path.exists():
            raise HTTPException(404, "the video file is missing")
        return FileResponse(path, media_type="video/mp4")

    @app.get("/media/{lesson_id}/{clip_id}.vtt")
    def subtitles(lesson_id: str, clip_id: str) -> PlainTextResponse:
        srt = studio.video(lesson_id, clip_id).with_suffix(".srt").read_text(encoding="utf-8")
        times = [line.replace(",", ".") if " --> " in line else line for line in srt.splitlines()]
        return PlainTextResponse("WEBVTT\n\n" + "\n".join(times), media_type="text/vtt")

    if FRONTEND.exists():
        app.mount("/", StaticFiles(directory=FRONTEND, html=True))
    return app


def serve(port: int = 8000, model: str = "") -> None:
    import uvicorn

    from .llm import connect

    studio = Studio(connect(model))
    studio.start()
    uvicorn.run(create_app(studio), host="127.0.0.1", port=port, log_level="warning")
