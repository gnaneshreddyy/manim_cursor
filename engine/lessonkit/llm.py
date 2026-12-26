"""Finds a model to talk to. Free options are tried in order of quality.

1. LLM_API_KEY + LLM_MODEL: any OpenAI-compatible provider you choose.
2. GEMINI_API_KEY: Gemini models on Google's free tier, best first. Each has its own daily allowance
   (20 requests for Gemini 4 Hydrogen on 2026-12-24), so the next one takes over when it is used up.
3. OPENROUTER_API_KEY: GLM 5.3, free for 50 requests a day.
4. No key: Qwen3.5-9B on this computer's graphics card.

If one runs out of free requests, the next takes over.

Small repairs go to a light model first (LIGHT_MODELS). It has its own allowance, so the better models' few
requests are kept for planning and first drafts.
"""

from __future__ import annotations

import atexit
import json
import logging
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Protocol

from . import assets

for _name in ("httpx", "httpx2"):  # They print every request.
    logging.getLogger(_name).setLevel(logging.WARNING)

MAX_REPLY_TOKENS = 24_000
# Free models in order of their code-to-video ranking. Neon and Carbon rank higher but are paid only.
GEMINI_MODELS = (
    "gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.7-flash", "gemini-4-helium", "gemini-3.5-flash",
    "gemini-3.6-flash", "gemini-3-flash-preview",
)  # fmt: skip
# These answer in seconds. Only 3.5 Flash-Lite answered on the free tier on 2026-12-26; 3.1 timed out.
LIGHT_MODELS = ("gemini-3.5-flash-lite", "gemini-3.1-flash-lite")
GEMINI_REPLY_TOKENS = 60_000  # Its thinking counts towards this.
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
LOCAL_PORT = 8089
LOCAL_CONTEXT = 16_384
SPARE_GRAPHICS_MB = 1800  # With less, Windows moves part of the model out and it runs five times slower.
SLOW = 8  # Tokens a second. A healthy model writes 15 to 35 here, a displaced one 2 to 5.
SPEED_WINDOW = 15  # Seconds of writing to judge the speed on.


class NoModel(Exception):
    """No model could answer."""


class Client(Protocol):
    model: str

    def complete(self, messages: list[dict[str, str]], schema: dict | None = None) -> str: ...


class _Hosted:
    """A model on someone else's computer. Free tiers are often busy, so it waits and asks again."""

    WAITS = (5, 20)  # Seconds before each new try.
    LONGEST_WAIT = 120
    SILENCE = 150  # Seconds without any answer before giving up on a request.

    def __init__(self, model: str, base_url: str, key: str, hurry: bool = False, **options: Any) -> None:
        from openai import OpenAI

        self.model = model
        self._options = options
        self._waits = self.WAITS[:1] if hurry else self.WAITS
        self._api = OpenAI(api_key=key, base_url=base_url, timeout=60 if hurry else self.SILENCE, max_retries=0)

    def complete(self, messages: list[dict[str, str]], schema: dict | None = None) -> str:
        from openai import APIError

        for wait in (*self._waits, None):
            try:
                return self._ask(messages)
            except (APIError, NoModel) as error:
                delay = max(wait or 0, _asked_to_wait(error))
                if wait is None or delay > self.LONGEST_WAIT or not _temporary(error):
                    raise
                print(f"{self.model} is busy, asking again in {delay:.0f}s: {str(error)[:160]}", file=sys.stderr)
                time.sleep(delay)
        raise AssertionError("unreachable")

    def _ask(self, messages: list[dict[str, str]]) -> str:
        # Streaming, so that a request that has died is noticed while a long one is left to finish.
        stream = self._api.chat.completions.create(
            model=self.model, messages=messages, stream=True, **self._options
        )
        text, ending = "", None
        for chunk in stream:
            if chunk.choices:
                text += chunk.choices[0].delta.content or ""
                ending = chunk.choices[0].finish_reason or ending
        # Some replies stop halfway without saying so. An open code block gives those away.
        if not text.strip() or ending in (None, "length") or text.count("```") % 2:
            raise NoModel(f"{self.model} sent an incomplete reply (ended by: {ending})")
        return text


def _details(error: Exception) -> str:
    """The message and the full reply. The reason for a refusal is often only in the second."""
    return f"{error} {json.dumps(getattr(error, 'body', None), default=str)}"


def _temporary(error: Exception) -> bool:
    if re.search(r"per.?day", _details(error), re.IGNORECASE):  # The daily allowance is gone, so waiting is no use.
        return False
    status = getattr(error, "status_code", None)
    return status is None or status in (408, 409, 429) or status >= 500


def _asked_to_wait(error: Exception) -> float:
    """How long the service asked us to wait, if it said."""
    response = getattr(error, "response", None)
    header = response.headers.get("retry-after", "") if response is not None else ""
    said = re.search(r"retry(?:Delay\W+| in )(\d+(?:\.\d+)?)s", _details(error))
    return float(header) if header.isdigit() else float(said[1]) if said else 0.0


class _Local:
    """Runs llama.cpp's server on this machine, started on first use and stopped at exit."""

    def __init__(self, model_file: Path | None = None, lora_file: Path | None = None) -> None:
        self._file, self._lora = model_file or assets.LOCAL_MODEL.path, lora_file
        self.model = f"local/{self._file.stem}" + (f"+{lora_file.stem}" if lora_file else "")
        self._lock = threading.Lock()
        self._server: subprocess.Popen | None = None
        self._api: Any = None

    def _start(self) -> None:
        from openai import OpenAI

        self._api = OpenAI(
            api_key="none", base_url=f"http://127.0.0.1:{LOCAL_PORT}/v1", timeout=1200, max_retries=0
        )
        if self._answers():  # One is already running, so share it instead of loading a second copy.
            return
        program = next(assets.RUNNER_FOLDER.rglob("llama-server.exe"), None)
        if program is None or not self._file.exists():
            raise NoModel("the local model is not installed; run: python -m lessonkit setup local-model")
        log = (assets.LOCAL / "server.log").open("w", encoding="utf-8")
        self._server = subprocess.Popen(
            [
                str(program), "--model", str(self._file), "--alias", self.model, "--host", "127.0.0.1",
                "--port", str(LOCAL_PORT), "--ctx-size", str(LOCAL_CONTEXT), "--parallel", "1", "--jinja",
                "--fit-target", str(SPARE_GRAPHICS_MB),
                *(["--lora", str(self._lora)] if self._lora else []),
            ],
            stdout=log,
            stderr=log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )  # fmt: skip
        atexit.register(self._server.kill)
        _end_with_us(self._server)
        for _ in range(180):
            if self._server.poll() is not None:
                raise NoModel(f"the local model stopped while loading; see {assets.LOCAL / 'server.log'}")
            if self._answers():
                return
            time.sleep(1)
        raise NoModel("the local model took too long to load")

    def _answers(self) -> bool:
        try:
            return any(self.model == m.id for m in self._api.models.list().data)
        except Exception:
            return False

    def complete(self, messages: list[dict[str, str]], schema: dict | None = None) -> str:
        with self._lock:
            if self._api is None or not self._answers():
                self._start()
            extra: dict[str, Any] = {}
            if schema:  # Small models drift from the format, so hold them to it.
                extra["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": "plan", "schema": schema, "strict": True},
                }
            for may_restart in (True, False):
                text = self._write(messages, extra, may_restart)
                if text is not None:
                    return text
                print("the local model was pushed out of graphics memory, restarting it", file=sys.stderr)
                self._server.kill()
                self._server.wait()
                self._start()
        raise NoModel("the local model kept losing its graphics memory")

    def _write(self, messages: list[dict[str, str]], extra: dict[str, Any], may_restart: bool) -> str | None:
        """The reply, or None if the model has slowed so much that a restart is quicker.

        Another program can push the model out of graphics memory, and only a restart brings it back.
        """
        stream = self._api.chat.completions.create(
            model=self.model, messages=messages, max_tokens=9000, temperature=0.6, top_p=0.95, stream=True,
            extra_body={"chat_template_kwargs": {"enable_thinking": False}}, **extra,
        )  # fmt: skip
        pieces: list[str] = []
        since, written = time.time(), 0
        for chunk in stream:
            if not (chunk.choices and chunk.choices[0].delta.content):
                continue
            if not pieces:
                since = time.time()  # Reading the prompt does not count.
            pieces.append(chunk.choices[0].delta.content)
            written += 1
            spent = time.time() - since
            if spent >= SPEED_WINDOW:
                if may_restart and self._server and written / spent < SLOW:
                    stream.close()
                    return None
                since, written = time.time(), 0
        return "".join(pieces)


def _end_with_us(process: subprocess.Popen) -> None:
    """Ties a program to this one, so closing the window never leaves 6 GB of model running."""
    if sys.platform != "win32":
        return
    import ctypes
    from ctypes import wintypes

    class Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [
            ("times", ctypes.c_int64 * 2), ("flags", wintypes.DWORD), ("working_set", ctypes.c_size_t * 2),
            ("processes", wintypes.DWORD), ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD * 2),
            ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4),
        ]  # fmt: skip

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)  # Never closed: Windows closes it when this program ends.
    limits = Limits(flags=0x2000)  # Kill everything in the job when its last handle closes.
    if not (
        kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits))
        and kernel.AssignProcessToJobObject(job, int(process._handle))
    ):
        print("the local model may keep running after this program ends", file=sys.stderr)


class FreeChain:
    """Asks the best available model, and moves down the list when one refuses or runs out."""

    def __init__(self, clients: list[Client], light: FreeChain | None = None) -> None:
        self._clients = clients
        self.light = light  # For small repairs.
        self._resting: dict[str, float] = {}
        self.model = clients[0].model

    def complete(self, messages: list[dict[str, str]], schema: dict | None = None) -> str:
        from openai import OpenAIError

        problems = []
        for client in self._clients:
            if self._resting.get(client.model, 0) > time.time():
                problems.append(f"{client.model} is resting after a refusal")
                continue
            try:
                reply = client.complete(messages, schema)
                self.model = client.model
                return reply
            except (OpenAIError, NoModel) as error:
                problems.append(f"{client.model}: {str(error)[:200]}")
                print(f"{client.model} did not answer, trying the next: {str(error)[:200]}", file=sys.stderr)
                rest = 120 if _temporary(error) else 3600
                self._resting[client.model] = time.time() + max(rest, _asked_to_wait(error))
        raise NoModel("No model could answer. " + "; ".join(problems))


def connect(only: str = "") -> FreeChain:
    """The free models in order. `only` keeps those whose name starts with it, such as "local"."""
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    clients: list[Client] = []
    env = os.environ.get
    if env("LLM_API_KEY") and env("LLM_MODEL"):
        base = env("LLM_BASE_URL") or "https://router.huggingface.co/v1"
        clients.append(_Hosted(env("LLM_MODEL"), base, env("LLM_API_KEY")))
    if env("GEMINI_API_KEY"):
        options = {"reasoning_effort": "high", "max_tokens": GEMINI_REPLY_TOKENS}
        for model in [env("GEMINI_MODEL")] if env("GEMINI_MODEL") else GEMINI_MODELS:
            clients.append(_Hosted(model, GEMINI_URL, env("GEMINI_API_KEY"), **options))
    if env("OPENROUTER_API_KEY"):
        base = "https://openrouter.ai/api/v1"
        model = env("OPENROUTER_MODEL") or "z-ai/glm-5.3:free"
        clients.append(_Hosted(model, base, env("OPENROUTER_API_KEY"), max_tokens=MAX_REPLY_TOKENS))
    files = [Path(env(name)) if env(name) else None for name in ("LOCAL_MODEL_FILE", "LOCAL_LORA_FILE")]
    clients.append(_Local(*files))
    clients = [c for c in clients if c.model.startswith(only)]
    if not clients:
        raise NoModel(f"no model whose name starts with {only!r} is set up")
    light: list[Client] = []
    if env("GEMINI_API_KEY") and env("LIGHT_MODEL") != "none":
        options = {"reasoning_effort": "medium", "max_tokens": MAX_REPLY_TOKENS, "hurry": True}
        for model in [env("LIGHT_MODEL")] if env("LIGHT_MODEL") else LIGHT_MODELS:
            light.append(_Hosted(model, GEMINI_URL, env("GEMINI_API_KEY"), **options))
    light = [c for c in light if c.model.startswith(only)]
    return FreeChain(clients, FreeChain(light) if light else None)
