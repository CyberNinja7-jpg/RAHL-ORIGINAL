import argparse
import json
import math
import random
from pathlib import Path

import torch
from torch.utils.data import Dataset
from transformers import AutoTokenizer, Trainer, TrainingArguments

from rahl.architecture.configuration_rahl import RAHLTextConfig
from rahl.architecture.modeling_rahl import RAHLForCausalLM


ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "configs" / "rahl_training_v2.json"


class PackedTextDataset(Dataset):
    def __init__(self, path, tokenizer, sequence_length, limit_records=None):
        self.blocks = []
        token_buffer = []
        eos_id = tokenizer.eos_token_id

        if eos_id is None:
            raise ValueError("Tokenizer has no EOS token ID.")

        count = 0
        with path.open("r", encoding="utf-8") as f:
            for line in f:
                text = line.strip()
                if not text:
                    continue

                ids = tokenizer.encode(text, add_special_tokens=False)
                if not ids:
                    continue

                token_buffer.extend(ids)
                token_buffer.append(eos_id)
                count += 1

                while len(token_buffer) >= sequence_length:
                    block = token_buffer[:sequence_length]
                    del token_buffer[:sequence_length]
                    self.blocks.append(torch.tensor(block, dtype=torch.long))

                if limit_records and count >= limit_records:
                    break

        print(
            f"DATASET {path.name}: records={count}, "
            f"blocks={len(self.blocks)}, sequence_length={sequence_length}"
        )

        if not self.blocks:
            raise ValueError(f"No usable training blocks found in {path}")

    def __len__(self):
        return len(self.blocks)

    def __getitem__(self, index):
        ids = self.blocks[index]
        return {
            "input_ids": ids,
            "labels": ids.clone()
        }


def load_components(config):
    checkpoint = ROOT / config["model_config_source"]
    tokenizer_path = ROOT / config["tokenizer_source"]

    if not checkpoint.is_dir():
        raise FileNotFoundError(f"Model configuration source not found: {checkpoint}")
    if not tokenizer_path.is_dir():
        raise FileNotFoundError(f"Tokenizer source not found: {tokenizer_path}")

    print("[1] Loading RAHL architecture configuration...")
    model_config = RAHLTextConfig.from_pretrained(
        str(checkpoint),
        local_files_only=True
    )
    model_config.use_cache = False

    print("[2] Initializing NEW independent RAHL weights...")
    model = RAHLForCausalLM(model_config)

    print("[3] Loading tokenizer...")
    tokenizer = AutoTokenizer.from_pretrained(
        str(tokenizer_path),
        use_fast=False,
        local_files_only=True
    )

    if len(tokenizer) != model_config.vocab_size:
        raise ValueError(
            f"Tokenizer/model vocabulary mismatch: "
            f"{len(tokenizer)} != {model_config.vocab_size}"
        )

    if tokenizer.eos_token_id is None:
        raise ValueError("EOS token is not configured.")

    print("[4] Verifying independent initialization...")
    print("Model:", type(model).__name__)
    print("Parameters:", f"{sum(p.numel() for p in model.parameters()):,}")
    print("Vocabulary:", model_config.vocab_size)
    print("EOS ID:", tokenizer.eos_token_id)
    print("Initialization: fresh random weights")
    print("Pretrained Qwen weights loaded: NO")

    return model, tokenizer


def smoke_test(model, tokenizer, config):
    print("\n========== RAHL SMOKE TEST ==========")

    dataset_path = ROOT / config["train_file"]
    dataset = PackedTextDataset(
        dataset_path,
        tokenizer,
        config["sequence_length"],
        limit_records=64
    )

    model.train()
    model.zero_grad(set_to_none=True)

    batch = {
        "input_ids": dataset[0]["input_ids"].unsqueeze(0),
        "labels": dataset[0]["labels"].unsqueeze(0)
    }

    output = model(**batch)
    loss = output.loss

    if loss is None or not torch.isfinite(loss):
        raise RuntimeError(f"Invalid smoke-test loss: {loss}")

    loss.backward()

    gradients = [
        p.grad for p in model.parameters()
        if p.grad is not None
    ]

    if not gradients:
        raise RuntimeError("No gradients were produced.")

    if not all(torch.isfinite(g).all().item() for g in gradients):
        raise RuntimeError("Non-finite gradients detected.")

    print("Forward pass: PASS")
    print("Loss:", float(loss.detach()))
    print("Backward pass: PASS")
    print("Gradient tensors:", len(gradients))
    print("Finite gradients: PASS")
    print("\nSMOKE TEST: PASS")


def train(config, model, tokenizer):
    train_path = ROOT / config["train_file"]
    validation_path = ROOT / config["validation_file"]
    output_path = ROOT / config["output_dir"]

    if not train_path.is_file():
        raise FileNotFoundError(train_path)
    if not validation_path.is_file():
        raise FileNotFoundError(validation_path)

    print("\n[5] Preparing explicit training and validation datasets...")
    train_dataset = PackedTextDataset(
        train_path, tokenizer, config["sequence_length"]
    )
    validation_dataset = PackedTextDataset(
        validation_path, tokenizer, config["sequence_length"]
    )

    output_path.mkdir(parents=True, exist_ok=True)

    # Record provenance without copying the source checkpoint weights.
    provenance = {
        "stage": config["stage"],
        "initialization": "independent_random_initialization",
        "pretrained_qwen_weights_used": False,
        "architecture_config_source": config["model_config_source"],
        "tokenizer_source": config["tokenizer_source"],
        "train_file": config["train_file"],
        "validation_file": config["validation_file"],
        "test_file_used_during_training": False
    }
    (output_path / "provenance.json").write_text(
        json.dumps(provenance, indent=2) + "\n",
        encoding="utf-8"
    )

    args = TrainingArguments(
        output_dir=str(output_path),
        num_train_epochs=config["epochs"],
        per_device_train_batch_size=config["batch_size"],
        per_device_eval_batch_size=1,
        gradient_accumulation_steps=config["gradient_accumulation_steps"],
        learning_rate=config["learning_rate"],
        weight_decay=config["weight_decay"],
        warmup_steps=config["warmup_steps"],
        max_grad_norm=config["max_grad_norm"],
        lr_scheduler_type=config["lr_scheduler_type"],
        logging_steps=config["logging_steps"],
        eval_strategy="steps",
        eval_steps=config["evaluation_steps"],
        save_strategy="steps",
        save_steps=config["checkpoint_steps"],
        save_total_limit=config["save_total_limit"],
        use_cpu=True,
        fp16=False,
        bf16=False,
        gradient_checkpointing=config["gradient_checkpointing"],
        dataloader_num_workers=0,
        report_to="none",
        seed=config["seed"],
        data_seed=config["seed"],
        remove_unused_columns=False
    )

    trainer = Trainer(
        model=model,
        args=args,
        train_dataset=train_dataset,
        eval_dataset=validation_dataset,
        processing_class=tokenizer
    )

    print("\n[6] Starting RAHL training...")
    result = trainer.train(resume_from_checkpoint=str(output_path / "checkpoint-6200"))

    print("\n[7] Saving final RAHL checkpoint...")
    trainer.save_model(str(output_path / "final"))
    tokenizer.save_pretrained(str(output_path / "final"))

    metrics = dict(result.metrics)
    metrics["training_status"] = "COMPLETE"
    metrics["test_dataset_used"] = False

    (output_path / "training_results.json").write_text(
        json.dumps(metrics, indent=2, default=str) + "\n",
        encoding="utf-8"
    )

    print("\nTRAINING COMPLETE")
    print("Final checkpoint:", output_path / "final")
    print("Results:", output_path / "training_results.json")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--smoke-test", action="store_true")
    args = parser.parse_args()

    if not CONFIG_PATH.is_file():
        raise FileNotFoundError(CONFIG_PATH)

    config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))

    random.seed(config["seed"])
    torch.manual_seed(config["seed"])
    torch.set_num_threads(2)

    model, tokenizer = load_components(config)

    if args.smoke_test:
        smoke_test(model, tokenizer, config)
    else:
        train(config, model, tokenizer)


if __name__ == "__main__":
    main()
