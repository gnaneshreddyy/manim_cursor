"""The free models that run on this computer: where they come from, and how to fetch them safely."""

from __future__ import annotations

import hashlib
import sys
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .paths import ROOT

LOCAL = ROOT / "local"


@dataclass(frozen=True)
class Asset:
    path: Path
    url: str
    sha256: str
    megabytes: int


VOICE_MODEL = Asset(
    LOCAL / "voice" / "kokoro-v1.0.fp16.onnx",
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/kokoro-v1.0.fp16.onnx",
    "f3a290d384fbb27966d462905c71a46cef9e5fd00516b40df32a0b4afe77ac96",
    164,
)
VOICE_STYLES = Asset(
    LOCAL / "voice" / "voices-v1.0.bin",
    "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.1/voices-v1.0.bin",
    "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
    28,
)
RUNNER = Asset(
    LOCAL / "download" / "llama-b13683-bin-win-vulkan-x64.zip",
    "https://github.com/ggml-org/llama.cpp/releases/download/b13683/llama-b13683-bin-win-vulkan-x64.zip",
    "1ead5466700663b7229ec90b5634e68352a88eb206726462352778610ce95f3a",
    31,
)
LOCAL_MODEL = Asset(
    LOCAL / "models" / "Qwen3.5-9B-Q4_K_M.gguf",
    "https://huggingface.co/unsloth/Qwen3.5-9B-GGUF/resolve/main/Qwen3.5-9B-Q4_K_M.gguf",
    "03b74727a860a56338e042c4420bb3f04b2fec5734175f4cb9fa853daf52b7e8",
    5680,
)
SETS = {"voice": (VOICE_MODEL, VOICE_STYLES), "local-model": (RUNNER, LOCAL_MODEL)}
RUNNER_FOLDER = LOCAL / "runner"


def ready(name: str) -> bool:
    return all(a.path.exists() for a in SETS[name])


def fetch(name: str) -> None:
    for asset in SETS[name]:
        if not asset.path.exists():
            _download(asset)
    if name == "local-model" and not any(RUNNER_FOLDER.rglob("llama-server.exe")):
        with zipfile.ZipFile(RUNNER.path) as archive:
            archive.extractall(RUNNER_FOLDER)


def _download(asset: Asset) -> None:
    """Save under a temporary name until the checksum matches, so a broken file is never used."""
    asset.path.parent.mkdir(parents=True, exist_ok=True)
    partial = asset.path.with_suffix(asset.path.suffix + ".part")
    digest, done = hashlib.sha256(), 0
    with urllib.request.urlopen(asset.url, timeout=60) as source, partial.open("wb") as target:
        while block := source.read(1 << 20):
            target.write(block)
            digest.update(block)
            done += len(block)
            print(f"\r{asset.path.name}: {done >> 20} of about {asset.megabytes} MB", end="", file=sys.stderr)
    print(file=sys.stderr)
    if digest.hexdigest() != asset.sha256:
        partial.unlink()
        raise RuntimeError(f"{asset.path.name} did not match its checksum, so it was deleted. Try again.")
    partial.replace(asset.path)
