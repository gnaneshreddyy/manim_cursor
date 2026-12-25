"""The lesson queue and web service, with a scripted model and rendering replaced by a stand-in."""

import json

import pytest
from cases import SPEC, scene_code
from fastapi.testclient import TestClient

from lessonkit import generate, studio
from lessonkit.check import Result
from lessonkit.llm import NoModel
from lessonkit.server import create_app
from lessonkit.studio import Studio

OUTLINE = json.dumps(
    {
        "title": "Lines",
        "subject": "coordinate_geometry",
        "prerequisites": [],
        "scenes": [{"title": f"Part {n}", "goal": "g", "example": "y = 2x"} for n in (1, 2)],
    }
)
TIMELINE = [
    {"beat": "one", "start": 0, "end": 5, "narration": "Here is a line.", "spoken_from": 0, "spoken_seconds": 4},
    {"beat": "two", "start": 5, "end": 9, "narration": "Its slope is two.", "spoken_from": 5, "spoken_seconds": 3},
]


class Model:
    model = "scripted"

    def __init__(self):
        self.requests = []
        self.broken = False
        self.pages = []

    def complete(self, messages, schema=None):
        self.requests.append(messages)
        if self.broken:
            raise ConnectionError("offline")
        if schema and "scenes" in schema["properties"]:
            outline = json.loads(OUTLINE)
            for scene in outline["scenes"]:
                scene["pages"] = self.pages
            return json.dumps(outline)
        return SPEC.model_dump_json() if schema else scene_code()


@pytest.fixture
def web(tmp_path, monkeypatch):
    def fake_check(spec, code, out, quality="check", voice=None):
        video = out / "media" / "videos" / "480p15" / "scene.mp4"
        video.parent.mkdir(parents=True)
        video.write_bytes(b"0123456789")
        video.with_suffix(".srt").write_text("1\n00:00:00,000 --> 00:00:04,000\nHere is a line.\n")
        (out / "spec.json").write_text(spec.model_dump_json())
        return Result([], out, video, 9.0, TIMELINE, [])

    monkeypatch.setattr(generate, "check_scene", fake_check)
    monkeypatch.setattr(studio, "check_scene", fake_check)
    model = Model()
    made = Studio(model, tmp_path / "lessons", tmp_path / "no samples")
    client = TestClient(create_app(made))
    client.studio, client.model = made, model
    return client


def new_lesson(web):
    lesson = web.post("/api/lessons", json={"topic": "Slope of a line"}).json()
    web.studio.run_all()
    return web.get(f"/api/lessons/{lesson['id']}").json()


def test_a_topic_becomes_a_lesson_of_several_scenes(web):
    lesson = new_lesson(web)
    assert lesson["title"] == "Lines"
    assert [c["status"] for c in lesson["clips"]] == ["ready", "ready"]
    assert "Plan scene 2 only" in web.model.requests[3][-1]["content"]


def test_videos_can_be_skipped_through_and_have_captions(web):
    lesson = new_lesson(web)
    part = web.get(f"/media/{lesson['id']}/s1.mp4", headers={"Range": "bytes=2-4"})
    assert part.status_code == 206 and part.content == b"234"
    assert "00:00:00.000 --> 00:00:04.000" in web.get(f"/media/{lesson['id']}/s1.vtt").text


def test_getting_lost_adds_a_scene_about_that_moment(web):
    lesson = new_lesson(web)
    body = {"clip": "s1", "at": 6.2, "reason": "why", "question": "why two?"}
    extra = web.post(f"/api/lessons/{lesson['id']}/explain", json=body).json()["clip"]
    web.model.requests.clear()
    web.studio.run_all()

    clips = web.get(f"/api/lessons/{lesson['id']}").json()["clips"]
    assert [c["id"] for c in clips] == ["s1", extra, "s2"]
    assert clips[1]["status"] == "ready", clips[1]["note"]
    assert clips[1]["about"]["beat"] == "two" and clips[1]["about"]["resume_at"] == 5
    asked = web.model.requests[0][-1]["content"]
    assert "why two?" in asked and "Its slope is two." in asked and "do not see why it is true" in asked


def test_a_learners_question_goes_before_unfinished_scenes(web):
    lesson = new_lesson(web)
    web.post("/api/lessons", json={"topic": "Another topic"})
    web.post(f"/api/lessons/{lesson['id']}/explain", json={"clip": "s1", "at": 0, "reason": "too_fast"})
    assert web.studio._jobs.get()[2:4] == ("clip", lesson["id"])


def test_a_failure_is_shown_and_can_be_retried(web):
    web.model.broken = True
    lesson = new_lesson(web)
    assert lesson["status"] == "failed" and "offline" in lesson["note"]
    web.model.broken = False
    web.post(f"/api/lessons/{lesson['id']}/retry", json={})
    web.studio.run_all()
    assert web.get(f"/api/lessons/{lesson['id']}").json()["status"] == "ready"


def test_unfinished_work_is_not_left_hanging_after_a_restart(web, tmp_path):
    lesson = web.post("/api/lessons", json={"topic": "Slope of a line"}).json()
    again = Studio(web.model, tmp_path / "lessons", tmp_path / "no samples")
    assert again.get(lesson["id"])["status"] == "failed"


@pytest.mark.parametrize("path", ["/api/lessons/nope", "/api/lessons/..%2F..%2Fx", "/media/nope/s1.mp4"])
def test_unknown_things_are_not_found(web, path):
    assert web.get(path).status_code == 404


def test_file_paths_and_other_hosts_are_kept_out(web):
    lesson = new_lesson(web)
    assert "video" not in lesson["clips"][0]
    assert web.get("/api/lessons", headers={"Host": "evil.example"}).status_code == 400


NOTES = "A line has a slope.\nThe slope is the rise over the run.\nFor y = 2x the slope is two.\n"


def upload(web, name="notes.md", data=NOTES.encode()):
    headers = {"Content-Type": "application/octet-stream"}
    return web.post("/api/documents", params={"name": name}, content=data, headers=headers)


def test_a_lesson_is_made_from_an_uploaded_document(web):
    document = upload(web).json()
    assert (document["name"], document["unit"], document["count"]) == ("notes.md", "part", 1)
    web.model.pages = [1]
    lesson = web.post("/api/lessons", json={"document": document["id"]}).json()
    web.studio.run_all()
    lesson = web.get(f"/api/lessons/{lesson['id']}").json()
    assert [c["status"] for c in lesson["clips"]] == ["ready", "ready"]
    assert lesson["document"]["name"] == "notes.md" and lesson["clips"][0]["pages"] == [1]
    outlining, planning = web.model.requests[0][-1]["content"], web.model.requests[1][-1]["content"]
    assert "rise over the run" in outlining and "rise over the run" in planning


def test_an_outline_must_name_real_pages_of_the_document(web):
    document = upload(web).json()
    web.model.pages = [7]
    lesson = web.post("/api/lessons", json={"document": document["id"]}).json()
    web.studio.run_all()
    assert web.get(f"/api/lessons/{lesson['id']}").json()["status"] == "failed"
    assert "chosen from [1]" in web.model.requests[1][-1]["content"]


def test_unusable_uploads_are_explained(web):
    assert "not supported" in upload(web, "a.exe").json()["detail"]
    assert "could not be read" in upload(web, "a.pdf", b"not a pdf").json()["detail"]
    assert web.post("/api/documents", params={"name": "a.md"}, content=NOTES).status_code == 415
    assert web.post("/api/lessons", json={"document": "../../x"}).status_code == 400
    assert web.post("/api/lessons", json={"topic": " "}).status_code == 422


def test_the_language_reaches_every_request(web):
    lesson = web.post("/api/lessons", json={"topic": "Slope of a line", "language": "es"}).json()
    web.studio.run_all()
    assert all("teach in Spanish" in r[0]["content"] for r in web.model.requests)
    assert web.get(f"/api/lessons/{lesson['id']}").json()["language"] == "es"
    assert web.post("/api/lessons", json={"topic": "Slope", "language": "xx"}).status_code == 422


def test_a_plan_in_the_wrong_language_is_sent_back(web):
    lesson = web.post("/api/lessons", json={"topic": "Slope of a line", "language": "hi"}).json()
    web.studio.run_all()
    clip = web.get(f"/api/lessons/{lesson['id']}").json()["clips"][0]
    assert clip["status"] == "failed"
    assert "must be in Hindi" in web.model.requests[2][-1]["content"]


def test_a_learner_is_told_when_the_free_limits_have_run_out(web, monkeypatch):
    def refuse(*_):
        raise NoModel("gemini: Error code 429")

    monkeypatch.setattr(web.model, "complete", refuse)
    lesson = web.post("/api/lessons", json={"topic": "Slope of a line"}).json()
    web.studio.run_all()
    note = web.get(f"/api/lessons/{lesson['id']}").json()["note"]
    assert note.startswith("The free AI models") and "429" not in note
