import json
import sys
import hashlib
import torch
from pathlib import Path
from safetensors.torch import load_file
from transformers import AutoTokenizer

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "training_runs/rahl_general_language_v2/final"
OUTPUT = ROOT / "experiments/rahl_micro_training/sunrise_experiment"

sys.path.insert(0, str(ROOT))

from rahl.architecture import RAHLTextConfig, RAHLForCausalLM

torch.manual_seed(42)
torch.set_num_threads(4)

PROMPT = "The sun rises in the east and"
ANSWER = " sets in the west."

def checkpoint_hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()

def load_rahl(directory):
    tokenizer = AutoTokenizer.from_pretrained(
        str(directory), local_files_only=True
    )

    raw = json.loads((directory / "config.json").read_text())
    for key in ("architectures", "model_type", "transformers_version", "dtype"):
        raw.pop(key, None)

    config = RAHLTextConfig(**raw)
    model = RAHLForCausalLM(config)

    weights = load_file(
        str(directory / "model.safetensors"), device="cpu"
    )
    result = model.load_state_dict(weights, strict=False)

    if set(result.missing_keys) != {"lm_head.weight"}:
        raise RuntimeError(f"Unexpected missing keys: {result.missing_keys}")
    if result.unexpected_keys:
        raise RuntimeError(f"Unexpected keys: {result.unexpected_keys}")

    model.tie_weights()
    model.eval()
    return model, tokenizer

def generate(model, tokenizer):
    inputs = tokenizer(PROMPT, return_tensors="pt")
    with torch.inference_mode():
        output = model.generate(
            **inputs,
            max_new_tokens=25,
            do_sample=False,
            use_cache=False,
            eos_token_id=tokenizer.eos_token_id,
            pad_token_id=tokenizer.pad_token_id
        )
    return tokenizer.decode(
        output[0, inputs.input_ids.shape[1]:],
        skip_special_tokens=True
    )

print("=" * 65)
print("RAHL CONTROLLED MICRO-TRAINING")
print("=" * 65)

original_hash = checkpoint_hash(SOURCE / "model.safetensors")

print("\n[1] Loading original RAHL...")
model, tokenizer = load_rahl(SOURCE)

print("\n[2] Testing before training...")
before = generate(model, tokenizer)
print("PROMPT:", PROMPT)
print("BEFORE:", repr(before))

print("\n[3] Preparing supervised example...")
prompt_ids = tokenizer.encode(PROMPT, add_special_tokens=False)
answer_ids = tokenizer.encode(ANSWER, add_special_tokens=False)

ids = prompt_ids + answer_ids + [tokenizer.eos_token_id]
input_ids = torch.tensor([ids], dtype=torch.long)

labels = input_ids.clone()
labels[:, :len(prompt_ids)] = -100

optimizer = torch.optim.AdamW(
    model.parameters(),
    lr=1e-5,
    weight_decay=0.0
)

model.train()

print("\n[4] Training for 20 steps...")

for step in range(1, 21):
    optimizer.zero_grad(set_to_none=True)

    output = model(input_ids=input_ids, use_cache=False)
    logits = output.logits

    loss = torch.nn.functional.cross_entropy(
        logits[:, :-1, :].contiguous().view(-1, logits.shape[-1]),
        labels[:, 1:].contiguous().view(-1),
        ignore_index=-100
    )

    if not torch.isfinite(loss):
        raise RuntimeError("Training loss became non-finite.")

    loss.backward()
    torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
    optimizer.step()

    if step == 1 or step % 5 == 0:
        print(f"Step {step:02d}/20 | Loss: {loss.item():.6f}", flush=True)

del optimizer
model.eval()

print("\n[5] Saving separate experimental checkpoint...")
OUTPUT.mkdir(parents=True, exist_ok=True)

model.save_pretrained(str(OUTPUT), safe_serialization=True)
tokenizer.save_pretrained(str(OUTPUT))

print("Saved:", OUTPUT)

print("\n[6] Reloading experimental checkpoint...")
del model

model, tokenizer = load_rahl(OUTPUT)

print("\n[7] Testing after training...")
after = generate(model, tokenizer)

print("\n" + "=" * 65)
print("RAHL BEFORE AND AFTER")
print("=" * 65)
print("PROMPT:", PROMPT)
print("EXPECTED:", ANSWER)
print("BEFORE:", repr(before))
print("AFTER:", repr(after))

final_hash = checkpoint_hash(SOURCE / "model.safetensors")

if original_hash != final_hash:
    raise RuntimeError("Original checkpoint changed!")

print("\nORIGINAL CHECKPOINT: VERIFIED UNCHANGED")
print("EXPERIMENTAL CHECKPOINT: SAVED AND RELOADED")

report = {
    "prompt": PROMPT,
    "expected_continuation": ANSWER,
    "before_training": before,
    "after_training": after,
    "training_steps": 20,
    "original_checkpoint_unchanged": True
}

(OUTPUT / "experiment_results.json").write_text(
    json.dumps(report, indent=2),
    encoding="utf-8"
)

print("\nEXPERIMENT COMPLETE")
print("=" * 65)
