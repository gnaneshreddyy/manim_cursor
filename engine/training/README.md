# Training your own model

The goal is a small model that runs on your own computer, with no daily limit, and is good at one job: planning and
animating lessons. The checker decides what it learns from, so it only ever studies scenes that passed.

**Status: written, not yet run.** The data code is tested. Collecting and training need the graphics card, and the
training step and the conversion in step 5 have not been tried.

Run everything from the `engine` folder.

## 1. Collect

```powershell
.venv\Scripts\python -m training.collect --limit 20
```

Qwen3.5-9B on this computer makes scenes for the topics in `topics.json`, up to 3 tries each. Stop it whenever you
like; it carries on where it left off. Aim for at least 200 examples; 1,000 or more is better.

## 2. Build the training set

```powershell
.venv\Scripts\python -m training.dataset
```

- The 30 benchmark topics are never trained on.
- A topic is used for training or for validation, never both.
- **Only Qwen's answers are used.** Its licence (Apache 2.0) allows it. Google's terms forbid using Gemini to develop
  models that compete with its services. If you decide that yours does not, add `--include gemini`. That is your call.
- The five sample lessons are not training answers, though the prompts show them as examples.

## 3. Set up

A separate environment keeps these large packages away from the app:

```powershell
python -m venv .venv-train
.venv-train\Scripts\python -m pip install torch --index-url https://download.pytorch.org/whl/cu128
.venv-train\Scripts\python -m pip install -r training\requirements.txt -e .
.venv-train\Scripts\python -m training.train --dry-run
```

The dry run counts tokens and shows an example. It does not train.

## 4. Train

```powershell
.venv-train\Scripts\python -m training.train
```

| Graphics card | Model |
|---|---|
| 8 GB | `Qwen/Qwen3.5-2B` (the default) |
| 16 GB | `--model Qwen/Qwen3.5-4B` |

Qwen3.5 is not suited to 4-bit training, which is why larger models do not fit. If memory runs out, lower `--longest`.

## 5. Use it

Turn the adapter into llama.cpp's format, from a copy of the [llama.cpp](https://github.com/ggml-org/llama.cpp) code:

```powershell
python convert_lora_to_gguf.py --base-model-id Qwen/Qwen3.5-2B --outtype f16 --outfile lessons.gguf path\to\adapter
```

Then set these in `engine/.env`, with a GGUF file of the same base model:

```
LOCAL_MODEL_FILE=C:\models\Qwen3.5-2B-Q8_0.gguf
LOCAL_LORA_FILE=C:\models\lessons.gguf
```

## 6. Measure

Run the benchmark before and after, and keep the new model only if more topics pass:

```powershell
.venv\Scripts\python -m lessonkit bench --model local
```
