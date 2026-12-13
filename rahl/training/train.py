import argparse
import json
import random
from pathlib import Path

import torch
from torch.utils.data import DataLoader

from rahl.model import ModelConfig, RahlNativeTransformer
from rahl.tokenizer import RahlTokenizer
from rahl.data.dataset import RahlTextDataset
from rahl.training.checkpoint import save_checkpoint


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--steps", type=int, default=None)
    args = parser.parse_args()

    with open("configs/training.json", encoding="utf-8") as f:
        training = json.load(f)

    random.seed(training["seed"])
    torch.manual_seed(training["seed"])

    device = "cuda" if torch.cuda.is_available() else "cpu"

    config = ModelConfig.load("configs/model.json")

    tokenizer_path = Path("rahl/tokenizer/rahl_tokenizer.json")

    if not tokenizer_path.exists():
        raise SystemExit(
            "Train the RAHL tokenizer first."
        )

    tokenizer = RahlTokenizer(tokenizer_path)

    config.vocab_size = len(tokenizer)

    model = RahlNativeTransformer(config).to(device)

    files = list(Path("datasets/tokenized").glob("*.txt"))

    if not files:
        files = list(Path("datasets/processed").rglob("*.txt"))

    if not files:
        raise SystemExit(
            "No training text found in datasets/processed or datasets/tokenized."
        )

    dataset = RahlTextDataset(
        files, tokenizer, config.max_seq_len
    )

    loader = DataLoader(
        dataset,
        batch_size=training["batch_size"],
        shuffle=True,
        drop_last=True
    )

    optimizer = torch.optim.AdamW(
        model.parameters(),
        lr=training["learning_rate"],
        weight_decay=training["weight_decay"]
    )

    max_steps = args.steps or training["max_steps"]
    step = 0

    model.train()

    while step < max_steps:
        for x, y in loader:
            x, y = x.to(device), y.to(device)

            optimizer.zero_grad(set_to_none=True)

            _, loss = model(x, y)

            loss.backward()

            torch.nn.utils.clip_grad_norm_(
                model.parameters(),
                training["gradient_clip"]
            )

            optimizer.step()

            step += 1

            if step % 10 == 0:
                print(
                    f"Step {step}/{max_steps} | "
                    f"Loss: {loss.item():.4f} | "
                    f"Device: {device}",
                    flush=True
                )

            if step % training["checkpoint_every"] == 0:
                save_checkpoint(
                    f"checkpoints/step_{step}.pt",
                    model, optimizer, step, config
                )

            if step >= max_steps:
                break

    save_checkpoint(
        "checkpoints/rahl_final.pt",
        model, optimizer, step, config
    )

    print("RAHL training completed.")


if __name__ == "__main__":
    main()
