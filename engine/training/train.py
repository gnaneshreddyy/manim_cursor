"""Fine-tunes a small open model on the checked examples, with LoRA.

    python -m training.train --dry-run    count tokens and show one example; no training, no graphics card
    python -m training.train              train; needs the graphics card to itself

Needs its own packages: see training/README.md.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .dataset import OUT

# Qwen3.5 loses too much when trained in 4 bits, so the size is set by what fits in 16 bits:
# about 5 GB for the 2B model and 10 GB for the 4B model, plus room for long examples.
MODEL = "Qwen/Qwen3.5-2B"
LONGEST = 8192


def as_text(row: dict, tokenizer) -> dict[str, str]:
    """The exact text the model sees when lessonkit uses it, with thinking off, and the reply to learn."""
    prompt = tokenizer.apply_chat_template(
        row["messages"], tokenize=False, add_generation_prompt=True, enable_thinking=False
    )
    return {"prompt": prompt, "completion": row["answer"] + tokenizer.eos_token}


def load(name: str, tokenizer, longest: int) -> tuple[list[dict[str, str]], list[int]]:
    """Examples that fit. One that is too long is left out: cut code would teach the model to stop early."""
    path = OUT / f"{name}.jsonl"
    if not path.exists():
        raise SystemExit("There is no training set yet. Run: python -m training.dataset")
    rows = [as_text(json.loads(line), tokenizer) for line in path.read_text(encoding="utf-8").splitlines()]
    sizes = [len(tokenizer(r["prompt"] + r["completion"], add_special_tokens=False)["input_ids"]) for r in rows]
    return [r for r, size in zip(rows, sizes, strict=True) if size <= longest], sizes


def main() -> int:
    parser = argparse.ArgumentParser(prog="training.train", description=__doc__.splitlines()[0])
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--out", type=Path, default=OUT / "adapter")
    parser.add_argument("--epochs", type=float, default=3)
    parser.add_argument("--rank", type=int, default=16)
    parser.add_argument("--rate", type=float, default=1e-4)
    parser.add_argument("--longest", type=int, default=LONGEST, help="leave out examples with more tokens than this")
    parser.add_argument("--fewest", type=int, default=200, help="refuse to train on fewer examples")
    parser.add_argument("--resume", action="store_true", help="carry on from the last saved step")
    parser.add_argument("--dry-run", action="store_true", help="check everything up to the training itself")
    args = parser.parse_args()

    from transformers import AutoTokenizer

    tokenizer = AutoTokenizer.from_pretrained(args.model)
    train, sizes = load("train", tokenizer, args.longest)
    valid, _ = load("valid", tokenizer, args.longest)
    print(f"{len(train)} of {len(sizes)} training examples fit in {args.longest} tokens; {len(valid)} to validate with")
    if sizes:
        ordered = sorted(sizes)
        print(f"tokens: middle {ordered[len(ordered) // 2]}, longest {ordered[-1]}")
    if args.dry_run:
        if train:
            print(f"\n--- end of a prompt ---\n{train[0]['prompt'][-400:]}\n--- start of its reply ---\n{train[0]['completion'][:400]}")
        return 0
    if len(train) < args.fewest:
        raise SystemExit(f"{len(train)} examples are too few to learn from. Collect more, or lower --fewest.")

    import torch
    from datasets import Dataset
    from peft import LoraConfig
    from trl import SFTConfig, SFTTrainer

    if not torch.cuda.is_available():
        raise SystemExit("PyTorch cannot see the graphics card. See training/README.md.")
    trainer = SFTTrainer(
        model=args.model,
        args=SFTConfig(
            output_dir=str(args.out.with_name(args.out.name + "_steps")),
            model_init_kwargs={"dtype": "bfloat16"},
            max_length=args.longest,
            completion_only_loss=True,
            per_device_train_batch_size=1,
            per_device_eval_batch_size=1,
            gradient_accumulation_steps=8,
            gradient_checkpointing=True,
            num_train_epochs=args.epochs,
            learning_rate=args.rate,
            warmup_steps=20,
            lr_scheduler_type="cosine",
            bf16=True,
            logging_steps=5,
            eval_strategy="epoch" if valid else "no",
            save_strategy="epoch",
            load_best_model_at_end=bool(valid),
            metric_for_best_model="eval_loss" if valid else None,
            save_total_limit=2,
            report_to="none",
            seed=7,
        ),
        train_dataset=Dataset.from_list(train),
        eval_dataset=Dataset.from_list(valid) if valid else None,
        processing_class=tokenizer,
        peft_config=LoraConfig(
            r=args.rank, lora_alpha=args.rank * 2, lora_dropout=0.05, target_modules="all-linear", task_type="CAUSAL_LM"
        ),
    )
    trainer.train(resume_from_checkpoint=args.resume or None)
    trainer.save_model(str(args.out))
    print(f"saved in {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
