import json
from pathlib import Path

import torch
from torch.utils.data import Dataset

from transformers import (
    Trainer,
    TrainingArguments,
    DataCollatorForLanguageModeling
)

from rahl.model.native_engine import RahlNativeEngine
from rahl.tokenizer.native_tokenizer import RahlNativeTokenizer


class RahlDataset(Dataset):

    def __init__(self, documents, tokenizer, sequence_length):

        self.examples = []

        for document in documents:
            text = Path(document).read_text(
                encoding="utf-8",
                errors="replace"
            )

            tokens = tokenizer.encode(
                text,
                add_special_tokens=False
            )

            for start in range(
                0,
                len(tokens) - sequence_length + 1,
                sequence_length
            ):
                self.examples.append(
                    tokens[start:start + sequence_length]
                )

        if not self.examples:
            raise ValueError(
                "Training dataset is empty or too small."
            )

    def __len__(self):
        return len(self.examples)

    def __getitem__(self, index):
        return torch.tensor(
            self.examples[index],
            dtype=torch.long
        )


def main():

    config = json.loads(
        Path("configs/training.json").read_text()
    )

    documents = list(
        Path("datasets/processed").rglob("*.txt")
    )

    tokenizer = RahlNativeTokenizer.load(
        "rahl/tokenizer"
    )

    model = RahlNativeEngine(
        "configs/model.json"
    ).model

    dataset = RahlDataset(
        documents,
        tokenizer,
        config["sequence_length"]
    )

    collator = DataCollatorForLanguageModeling(
        tokenizer=tokenizer,
        mlm=False
    )

    arguments = TrainingArguments(
        output_dir="checkpoints/training",
        learning_rate=config["learning_rate"],
        per_device_train_batch_size=config["batch_size"],
        num_train_epochs=config["epochs"],
        weight_decay=config["weight_decay"],
        max_steps=config["max_steps"],
        save_steps=config["checkpoint_steps"],
        save_strategy="steps",
        logging_steps=10,
        report_to="none",
        seed=config["seed"],
        use_cpu=not torch.cuda.is_available()
    )

    trainer = Trainer(
        model=model,
        args=arguments,
        train_dataset=dataset,
        data_collator=collator
    )

    trainer.train()

    trainer.save_model("checkpoints/rahl-final")
    tokenizer.save_pretrained("checkpoints/rahl-final")

    print("RAHL training completed.")


if __name__ == "__main__":
    main()
