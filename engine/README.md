# lessonkit

Turns a topic into a narrated, checked Manim lesson, using only free models.

```
topic -> asked before? -> outline -> for each scene: plan -> prove the maths -> voice -> write code -> check -> repair -> video
```

A scene only counts as finished when every check passes. The timeline maps each second of the
video to one beat, with its narration and the objects on screen, so "I got lost at 0:30" points at
something specific.

## Set up

Needs Python 3.11 or newer. LaTeX and FFmpeg are not needed: formulas are set with Typst.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m lessonkit setup voice          # 190 MB, speaks the narration
.venv\Scripts\python -m lessonkit setup local-model    # 5.7 GB, optional, see below
```

## Which model it uses

All free. It tries these in order and moves down when one is missing or out of requests:

1. **Gemini**, on Google's free tier. Put `GEMINI_API_KEY` in `.env` (copy `.env.example`). It starts with
   Gemini 4 Hydrogen and moves through 3.8 Flash, 3.7 Flash, 4 Helium, 3.5 Flash, 3.6 Flash and 3 Flash Preview, because each
   has its own small daily allowance. Hydrogen's was 20 requests a day on 2026-12-24, and it resets at
   midnight Pacific time. A scene takes about 3 to 5 requests, so expect a few lessons a day. Google may use
   free-tier prompts to improve its products.
2. **GLM 5.3** on OpenRouter, 50 free requests a day. Put `OPENROUTER_API_KEY` in `.env`.
3. **Qwen3.5-9B** on this computer, with no key and no limit. Needs a graphics card with 8 GB, and the
   download above is for Windows. It is much weaker than the other two.

To use a different or paid provider later, set `LLM_API_KEY`, `LLM_MODEL` and `LLM_BASE_URL`.

### Spending fewer requests

- **Reuse.** The web app opens the saved lesson when the same question comes again, in the same language and for
  the same pages of the same document. The same goes for "I'm lost here" at the same moment for the same reason.
  Only wording that cannot change the meaning is ignored, so "what is g" and "what is G" stay apart.
- **Rules.** `autofix.py` corrects slips with one sensible meaning (`gap=` for `buff=`, common LaTeX, Manim's colour
  names) and moves labels up to 0.6 units to space that stays clear for the whole scene.
- **A light model.** Faults that are left go to Gemini 3.5 Flash-Lite, which has its own allowance. The main model
  is asked again only if that does not help, and always for a scene that has to be rethought.
- **Ready-made parts.** `turning_arrow`, `labelled_vector`, `angle_arc`, `right_triangle` and `wheel` avoid faults
  that models often make by hand.

Tried on 28 failed attempts saved from earlier runs: the rules finished 1 and put right part of 13 more. Two passed
because the library had improved since. Of the other 25, one try by the light model finished 16, and 8 of the 9 left
over came from two weak first drafts. Set `LIGHT_MODEL=none` to turn the light model off.

## Use

Run the web app, then open http://localhost:8000:

```powershell
npm --prefix ..\frontend install
npm --prefix ..\frontend run build
.venv\Scripts\python -m lessonkit render    # once, to put the five sample lessons in the library
.venv\Scripts\python -m lessonkit serve
```

Or work from the command line:

```powershell
.venv\Scripts\python -m lessonkit check                  # small render plus every check, all lessons
.venv\Scripts\python -m lessonkit render rim_speed       # one lesson at 1080p
.venv\Scripts\python -m lessonkit locate runs\final\rim_speed\two_coins\result.json 0:30
```

```powershell
.venv\Scripts\python -m lessonkit generate "Why perpendicular slopes multiply to -1" --subject coordinate_geometry
.venv\Scripts\python -m lessonkit bench --limit 5        # the fixed topic set, to compare models
```

`generate` also takes `--language hi` (or `es`, `fr`, `it`, `pt`). `generate`, `bench` and `serve` take
`--model gemini` or `--model local` to use only that kind of model.

## What is checked

| Stage | Catches |
|---|---|
| Plan | Missing or repeated beats, long narration, unknown references, Hindi lessons not written in Hindi, scenes that name no page of the learner's document |
| Maths | Claims whose two sides are not equal |
| Code | Names that do not exist, imports and calls outside the library |
| Run | Crashes, with the line in the scene |
| Layout | Text overlapping text, lines through text, hidden or tiny text, objects off the frame |
| Picture | Slopes, lengths, areas and angles that do not match the maths, measured from the drawn shapes. Zero shown for a value that is not zero |
| Laws | Linked numbers that stop agreeing at any moment, such as inertia times speed no longer giving momentum |
| Teaching | Skipped beats, planned objects that never appear, animation running on in silence |

It cannot tell whether an explanation is clear, or whether the narration matches the picture.
A person still has to watch for that.

## Layout

- `lessonkit/spec.py`: the lesson format
- `lessonkit/stage.py`, `components.py`, `parts.py`: the library scene code is written with
- `lessonkit/audit.py`, `static_check.py`, `mathcheck.py`, `check.py`: the checks
- `lessonkit/autofix.py`, `room.py`: repairs by rule, and the search for clear space
- `lessonkit/generate.py`, `prompts.py`, `llm.py`: the model loop
- `lessonkit/questions.py`: tells when two questions are the same
- `lessonkit/studio.py`, `server.py`: whole lessons, "I'm lost here", and the web service
- `lessonkit/documents.py`, `languages.py`: reading uploads and choosing pages, and the languages offered
- `lessonkit/voice.py`, `join.py`, `assets.py`: speech, joining clips, model downloads
- `lessons/`: one verified lesson per subject, also shown to the model as worked examples
- `training/`: collecting data and fine-tuning a small model, see [its README](training/README.md)
- `topics.json`: 30 topics for `bench`, six per subject

Each `generate` run saves every attempt and its faults to `attempts.jsonl`.

## Safety

Scene code runs in a separate process with no API keys, a time limit and an allowed list of names.
That is enough for your own use. It is not a sandbox: before generating scenes for other people,
run the worker in a container with no network. Uploaded text is given to the model as reference only, and only
its text is kept, in `runs/documents`. The web service only listens on this computer.

## Tests

```powershell
.venv\Scripts\python -m pytest
```
