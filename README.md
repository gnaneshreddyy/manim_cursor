# Video Cursor

Ask a question about maths or physics and get a short narrated video that draws the answer. If you get lost,
press **"I'm lost here"**: that exact moment gets its own extra scene, and then the lesson picks up where you
left it. You can also teach from your own notes or textbook, and in six languages.

![A scene from a generated lesson: a skater pulls their arms in, inertia falls and spin speed rises while momentum stays at 10](docs/lesson.png)

*From "Why does a spinning skater speed up when they pull their arms in?", made from that one question.*

## Why it is more than a prompt

A model that writes animation code gets a lot wrong: false maths, overlapping text, drawings that do not match
the numbers. Here nothing is shown until it has been checked.

1. **Plan.** The question becomes 1 to 4 scenes. Each scene is a list of beats: one thing said, one thing shown.
2. **Prove.** Every fact in the plan is checked with computer algebra.
3. **Speak.** A voice records the narration, and the animation is timed to it.
4. **Draw.** The model writes [Manim](https://www.manim.community/) code using a small, safe library.
5. **Check.** The scene is rendered and inspected. Slopes, lengths, areas and angles are measured from the
   drawing itself and compared with the maths. Linked numbers must agree on every frame. Text must be readable.
6. **Repair.** Simple faults are fixed by rule, such as moving a label off a line. A light model gets the rest,
   with the reason for each, and the main model is only asked again if that does not help.

Because every second of a video belongs to one beat, "I'm lost here" knows what was being said, what was on
screen and what came before.

![The extra scene made for a learner who asked why it is r squared and not just r](docs/looking-closer.png)

*The extra scene for a learner who asked "Why is it r squared and not just r?"*

## Run it

You need Python 3.11 or newer and Node.js. It has been built and tested on Windows. LaTeX and FFmpeg are not needed.

```powershell
cd engine
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m lessonkit setup voice
copy .env.example .env
```

Put a free [Gemini key](https://aistudio.google.com/apikey) in `engine/.env`, then:

```powershell
npm --prefix ..\frontend install
npm --prefix ..\frontend run build
.venv\Scripts\python -m lessonkit render
.venv\Scripts\python -m lessonkit serve
```

Open http://localhost:8000. The `render` step puts five sample lessons in the library, and works without a key.

Everything runs on free models. The free limits allow a few new lessons a day, so they are used with care: a
question that was asked before opens the saved lesson and uses no requests, and "Make a new one" is there if you
want a fresh one. The first scene of a lesson takes
about 4 minutes and a whole lesson about 20. See [engine/README.md](engine/README.md) for the models, the
commands and how the checks work.

## Your own notes, your own language

- **From a document:** upload a PDF, PowerPoint, Word or text file, and say which pages to use if you like. The
  lesson follows them and shows which page each scene came from. Scanned pages and photos cannot be read yet. The
  text you choose goes to the AI model's provider, and on the free tier Google may use it, so do not upload
  private files.
- **Languages:** English, Hindi, Spanish, French, Italian and Portuguese, for the voice, the words on screen and
  the captions. The voice model has no Telugu, Tamil or other Indian languages.

## Where it stands

- Works: typed question to full lesson, narration, "I'm lost here", download as one video.
- Focus: calculus, trigonometry, coordinate geometry, rotational physics and kinematics, with one verified
  sample lesson each.
- New, with little proof so far: lessons from documents and in other languages. One Hindi lesson of three scenes has
  been made from a PDF. The other four languages have working voices, but no complete lesson yet.
- Not measured yet: how often a new topic succeeds. The 30-topic benchmark is written but has not been run in full.
- Known limit: the checks cannot tell whether an explanation is *clear*. A person still has to judge that.

## What is where

| Folder | What it is |
|---|---|
| [`engine/`](engine/README.md) | Planning, checking, rendering, voice and the web service |
| `frontend/` | The web app (React) |
| `backend/` | The first prototype, no longer used by the web app |

## Next

- Run the full benchmark and fix the most common faults
- Compare paid models on the same benchmark
- [Train a small model](engine/training/README.md) on scenes that passed. The code is written but has not been run
