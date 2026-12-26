"""Whole lessons: makes scenes one after another, and extra scenes where a learner got lost.

Each lesson is a folder with a state.json that the web app reads. Scenes can be watched as
soon as they are done. A learner's question jumps the queue, because someone is waiting for it.
"""

from __future__ import annotations

import hashlib
import json
import queue
import re
import secrets
import sys
import threading
import time
from pathlib import Path

from pydantic import ValidationError

from . import prompts, voice
from .check import check_scene
from .documents import Shelf, choose, excerpt
from .generate import block, explain_errors, make_scene, slug, with_repair
from .issues import Issue
from .join import join
from .llm import Client, NoModel
from .paths import LESSONS, RUNS
from .questions import same_as
from .spec import Outline, SceneSpec, load_lesson

URGENT, NORMAL = 0, 1
# The web app looks for the first four words.
BUSY = "The free AI models are not answering. Their daily limits have probably run out, so try again later."
_ID = re.compile(r"^[a-z0-9_]{1,80}$")


class NotFound(Exception):
    pass


class Studio:
    def __init__(self, client: Client, root: Path = RUNS / "lessons", samples: Path = RUNS / "final") -> None:
        self._client = client
        self._root = root
        self._shelf = Shelf(root.parent / "documents")
        self._lock = threading.RLock()
        self._joining = threading.Lock()
        self._jobs: queue.PriorityQueue = queue.PriorityQueue()
        self._order = 0
        root.mkdir(parents=True, exist_ok=True)
        self._import_samples(samples)
        self._recover()

    def start(self) -> None:
        threading.Thread(target=self._work, daemon=True).start()

    # ---- what the web app asks for -----------------------------------------

    def library(self) -> list[dict]:
        lessons = [self._load(p.parent.name) for p in self._root.glob("*/state.json")]
        lessons.sort(key=lambda s: s["created"], reverse=True)
        keys = ("id", "title", "topic", "subject", "status", "sample", "created", "language", "document")
        return [{k: s[k] for k in keys} | {"clips": len(s["clips"])} for s in lessons]

    def get(self, lesson_id: str) -> dict:
        return self._load(lesson_id)

    def add_document(self, name: str, data: bytes) -> dict:
        document = self._shelf.add(name, data)
        return {"id": document["id"], "name": document["name"], "unit": document["unit"], "count": len(document["pages"])}

    def create(
        self, topic: str, language: str = "en", document_id: str | None = None, pages: str = "", fresh: bool = False
    ) -> dict:
        """Start a lesson, or give back the saved one if this was asked before. `fresh` always starts a new one."""
        source = None
        if document_id:
            document = self._shelf.get(document_id)
            source = {k: document[k] for k in ("id", "name", "unit")} | {"pages": choose(document, topic, pages)}
        lesson_id = f"{slug(topic or Path(source['name']).stem)[:40]}_{secrets.token_hex(3)}"
        state = _blank(lesson_id, topic or source["name"])
        state.update(asked=topic, language=language, document=source)
        with self._lock:  # Held from looking to saving, so two people asking at once share one lesson.
            if not fresh and (saved := self._asked_before(state)):
                return saved | {"reused": True}
            self._save(state)
        self._add(NORMAL, "outline", lesson_id, None)
        return state

    def _asked_before(self, new: dict) -> dict | None:
        """A lesson for the same question, language and pages that is finished or on its way."""
        found = [s for p in self._root.glob("*/state.json") if _question(s := self._load(p.parent.name)) == _question(new)]
        usable = [s for s in found if _usable(s)]
        return max(usable, key=lambda s: (all(c["status"] == "ready" for c in _scenes(s)), s["created"]), default=None)

    def explain(self, lesson_id: str, clip_id: str, at: float, reason: str, question: str) -> dict:
        """Queue an extra scene about the beat playing at `at` seconds into a clip."""
        with self._lock:
            state = self._load(lesson_id)
            clip = _find(state, clip_id)
            if clip["status"] != "ready":
                raise NotFound(f"clip {clip_id!r} has not finished")
            beat = next((b for b in clip["timeline"] if at < b["end"]), clip["timeline"][-1])
            for old in state["clips"]:  # Someone got lost here before, for the same reason.
                about = old["about"] or {}
                if (about.get("clip"), about.get("beat"), about.get("reason")) == (clip_id, beat["beat"], reason):
                    if same_as(about["question"]) == same_as(question) and _coming(old):
                        return old
            extra = _clip(f"x{secrets.token_hex(3)}", "Looking closer", beat["narration"], kind="detail")
            extra["pages"] = clip.get("pages", [])
            extra["about"] = {
                "clip": clip_id, "beat": beat["beat"], "resume_at": beat["start"],
                "reason": reason, "question": question,
            }  # fmt: skip
            position = state["clips"].index(clip) + 1
            while position < len(state["clips"]) and state["clips"][position]["kind"] == "detail":
                position += 1
            state["clips"].insert(position, extra)
            self._save(state)
        self._add(URGENT, "clip", lesson_id, extra["id"])
        return extra

    def retry(self, lesson_id: str, clip_id: str | None) -> dict:
        with self._lock:
            state = self._load(lesson_id)
            if clip_id:
                clip = _find(state, clip_id)
                if clip["status"] != "failed":
                    return state
                clip.update(status="waiting", note="")
            elif state["status"] == "failed":
                state.update(status="making", note="")
            else:
                return state
            self._save(state)
        self._add(NORMAL, "clip" if clip_id else "outline", lesson_id, clip_id)
        return self._load(lesson_id)

    def video(self, lesson_id: str, clip_id: str) -> Path:
        clip = _find(self._load(lesson_id), clip_id)
        if not clip["video"]:
            raise NotFound("this clip has no video yet")
        return Path(clip["video"])

    def whole_video(self, lesson_id: str) -> Path:
        """Every finished clip in watching order, as one file. Joined again only when a clip has changed."""
        videos = [Path(c["video"]) for c in self._load(lesson_id)["clips"] if c["video"]]
        if not videos:
            raise NotFound("no scene has been finished yet")
        name = hashlib.sha256("\n".join(f"{v}{v.stat().st_mtime_ns}" for v in videos).encode()).hexdigest()[:12]
        target = self._root / lesson_id / f"whole_{name}.mp4"
        with self._joining:
            return target if target.exists() else join(videos, target)

    # ---- making things -----------------------------------------------------

    def _add(self, priority: int, kind: str, lesson_id: str, clip_id: str | None) -> None:
        with self._lock:
            self._order += 1
            self._jobs.put((priority, self._order, kind, lesson_id, clip_id))

    def _work(self) -> None:
        while True:
            *_, kind, lesson_id, clip_id = self._jobs.get()
            self.run_job(kind, lesson_id, clip_id)

    def run_all(self) -> None:
        """Do every queued job now, in order. The web app uses start() instead."""
        while not self._jobs.empty():
            *_, kind, lesson_id, clip_id = self._jobs.get()
            self.run_job(kind, lesson_id, clip_id)

    def run_job(self, kind: str, lesson_id: str, clip_id: str | None) -> None:
        try:
            if kind == "outline":
                self._outline(lesson_id)
            else:
                self._make(lesson_id, clip_id)
        except Exception as error:  # A failed job is shown to the learner; it must not stop the queue.
            print(f"{lesson_id} {clip_id or kind}: {type(error).__name__}: {error}", file=sys.stderr)
            note = BUSY if isinstance(error, NoModel) else f"{type(error).__name__}: {str(error)[:300]}"
            with self._lock:
                state = self._load(lesson_id)
                if clip_id:
                    _find(state, clip_id).update(status="failed", note=note)
                else:
                    state.update(status="failed", note=note)
                self._save(state)

    def _outline(self, lesson_id: str) -> None:
        self._change(lesson_id, note="choosing the scenes")
        state = self._load(lesson_id)
        source, allowed = state["document"], (state["document"] or {}).get("pages", [])
        asked = state["topic"] if state["asked"] is None else state["asked"]
        request = messages = prompts.outlining(asked, state["language"], self._pages(state, allowed))
        for _ in range(3):
            reply = block(self._client.complete(messages, Outline.model_json_schema()))
            try:
                outline = Outline.model_validate_json(reply)
            except ValidationError as error:
                messages = with_repair(request, reply, explain_errors(error))
                continue
            if not source or all(s.pages and set(s.pages) <= set(allowed) for s in outline.scenes):
                break
            fault = f"every scene must list the {source['unit']}s it teaches, chosen from {allowed}"
            messages = with_repair(request, reply, [Issue("plan", "wrong_pages", fault)])
        else:
            raise RuntimeError("the model could not outline this topic")
        clips = [_clip(f"s{i + 1}", s.title, s.goal) | {"pages": s.pages if source else []}
                 for i, s in enumerate(outline.scenes)]  # fmt: skip
        self._change(
            lesson_id, title=outline.title, subject=outline.subject, prerequisites=outline.prerequisites,
            outline=outline.model_dump(), clips=clips, note="", status="ready",
        )  # fmt: skip
        for clip in clips:
            self._add(NORMAL, "clip", lesson_id, clip["id"])

    def _make(self, lesson_id: str, clip_id: str) -> None:
        state = self._load(lesson_id)
        clip = _find(state, clip_id)
        folder = self._root / lesson_id / clip_id / time.strftime("%H%M%S")

        def progress(note: str) -> None:
            self._change_clip(lesson_id, clip_id, status="making", note=note)

        language, material = state["language"], self._pages(state, clip.get("pages", []))
        if about := clip["about"]:
            source = Path(_find(state, about["clip"])["video"]).parents[3] / "spec.json"
            spec = SceneSpec.model_validate_json(source.read_text(encoding="utf-8"))
            request = prompts.explaining(spec, about["beat"], about["reason"], about["question"], language, material)
        else:
            outline = Outline.model_validate(state["outline"])
            request = prompts.planning(
                state["topic"], state["subject"], outline, int(clip_id[1:]) - 1, language, material
            )

        outcome = make_scene(request, state["subject"], self._client, folder, progress=progress, language=language)
        if not outcome.passed:
            left = outcome.result.issues if outcome.result else []
            reason = left[0].message if left else "no plan passed the checks"
            self._change_clip(lesson_id, clip_id, status="failed", note=f"could not make a scene that passes: {reason}")
            return
        progress("rendering the final video")
        final = check_scene(outcome.spec, outcome.code, folder / "final", "final", voice.narrate(outcome.spec, language))
        if final.video is None:
            raise RuntimeError(final.issues[0].message if final.issues else "the final render failed")
        self._change_clip(
            lesson_id, clip_id, status="ready", note="", title=outcome.spec.title, goal=outcome.spec.goal,
            video=str(final.video), duration=final.duration, timeline=final.timeline, model=self._client.model,
        )  # fmt: skip

    def _pages(self, state: dict, numbers: list[int]) -> str:
        source = state["document"]
        return excerpt(self._shelf.get(source["id"]), numbers) if source and numbers else ""

    # ---- state on disk -----------------------------------------------------

    def _path(self, lesson_id: str) -> Path:
        if not _ID.match(lesson_id):
            raise NotFound("no such lesson")
        return self._root / lesson_id / "state.json"

    def _load(self, lesson_id: str) -> dict:
        path = self._path(lesson_id)
        with self._lock:
            if not path.exists():
                raise NotFound("no such lesson")
            state = json.loads(path.read_text(encoding="utf-8"))
            return _blank(state["id"], state["topic"]) | state  # Older lessons lack the newer fields.

    def _save(self, state: dict) -> None:
        path = self._path(state["id"])
        with self._lock:
            path.parent.mkdir(parents=True, exist_ok=True)
            partial = path.with_suffix(".part")
            partial.write_text(json.dumps(state, indent=1), encoding="utf-8")
            partial.replace(path)

    def _change(self, lesson_id: str, **values) -> None:
        with self._lock:
            state = self._load(lesson_id)
            state.update(values)
            self._save(state)

    def _change_clip(self, lesson_id: str, clip_id: str, **values) -> None:
        with self._lock:
            state = self._load(lesson_id)
            _find(state, clip_id).update(values)
            self._save(state)

    def _import_samples(self, samples: Path) -> None:
        """Offer the rendered baseline lessons in the library, so there is something to watch at once."""
        for folder in sorted(p.parent for p in LESSONS.glob("*/lesson.json")):
            lesson = load_lesson(folder)
            clips = []
            for i, scene in enumerate(lesson.scenes):
                result = samples / lesson.id / scene.id / "result.json"
                if not result.exists():
                    break
                data = json.loads(result.read_text(encoding="utf-8"))
                clip = _clip(f"s{i + 1}", scene.title, scene.goal)
                clip.update(
                    status="ready", video=str(result.parent / data["video"]),
                    duration=data["duration"], timeline=data["timeline"],
                )  # fmt: skip
                clips.append(clip)
            if len(clips) < len(lesson.scenes):
                continue
            exists = self._path(lesson.id).exists()
            state = self._load(lesson.id) if exists else _blank(lesson.id, lesson.topic)
            fresh = {c["id"]: c for c in clips}
            kept = [fresh.pop(c["id"], c) for c in state["clips"]]
            state.update(
                title=lesson.topic, subject=lesson.subject, prerequisites=lesson.prerequisites,
                status="ready", note="", sample=True, clips=kept + list(fresh.values()),
            )  # fmt: skip
            self._save(state)

    def _recover(self) -> None:
        """Work that was under way when the program last closed can be retried, not waited for."""
        note = "stopped when the program closed"
        for path in self._root.glob("*/state.json"):
            state = self._load(path.parent.name)
            if state["status"] == "making":
                state.update(status="failed", note=note)
            for clip in state["clips"]:
                if clip["status"] in ("waiting", "making"):
                    clip.update(status="failed", note=note)
            self._save(state)


def _blank(lesson_id: str, topic: str) -> dict:
    return {
        "id": lesson_id, "topic": topic, "title": topic, "subject": None, "prerequisites": [],
        "status": "making", "note": "waiting to start", "sample": False, "created": time.time(),
        "outline": None, "clips": [], "language": "en", "document": None, "asked": None,
    }  # fmt: skip


def _clip(clip_id: str, title: str, goal: str, kind: str = "scene") -> dict:
    return {
        "id": clip_id, "kind": kind, "title": title, "goal": goal, "status": "waiting", "note": "",
        "video": None, "duration": 0, "timeline": [], "about": None, "model": None,
    }  # fmt: skip


def _question(state: dict) -> tuple:
    """What was asked. Equal for two lessons that would teach the same thing."""
    source = state["document"]
    asked = state["topic"] if state["asked"] is None else state["asked"]
    return same_as(asked), state["language"], source and (source["id"], source["pages"])


def _scenes(state: dict) -> list[dict]:
    return [c for c in state["clips"] if c["kind"] == "scene"]


def _coming(clip: dict) -> bool:
    """True if the clip can be watched, or is about to be made."""
    return clip["status"] in ("waiting", "making") or (clip["status"] == "ready" and Path(clip["video"]).exists())


def _usable(state: dict) -> bool:
    return state["status"] != "failed" and all(map(_coming, _scenes(state)))


def _find(state: dict, clip_id: str) -> dict:
    for clip in state["clips"]:
        if clip["id"] == clip_id:
            return clip
    raise NotFound("no such clip")
