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
                "Dataset is empty or too small for the configured sequence length."
            )

    def __len__(self):
        return len(self.examples)

    def __getitem__(self, index):
        return {
            "input_ids": torch.tensor(
                self.examples[index],
                dtype=torch.long
            )
        }


def main():

    config = json.loads(
        Path("configs/training.json").read_text(encoding="utf-8")
    )

    tokenizer = RahlNativeTokenizer.load("rahl/tokenizer")

    model = RahlNativeEngine(
        "configs/model.json"
    ).model

    if model.get_input_embeddings().weight.shape[0] != len(tokenizer):
        raise ValueError("Model and tokenizer vocabulary sizes do not match.")

    train_documents = list(
        Path("datasets/processed").rglob("*.txt")
    )

    validation_documents = list(
        Path("datasets/validation").rglob("*.txt")
    )

    if not train_documents:
        raise FileNotFoundError("No training documents found.")

    if not validation_documents:
        raise FileNotFoundError("No validation documents found.")

    train_dataset = RahlDataset(
        train_documents,
        tokenizer,
        config["sequence_length"]
    )

    eval_dataset = RahlDataset(
        validation_documents,
        tokenizer,
        config["sequence_length"]
    )

    collator = DataCollatorForLanguageModeling(
        tokenizer=tokenizer,
        mlm=False
    )

    checkpoint_steps = config["checkpoint_steps"]

    arguments = TrainingArguments(
        output_dir="checkpoints/training",
        learning_rate=config["learning_rate"],
        per_device_train_batch_size=config["batch_size"],
        per_device_eval_batch_size=config["batch_size"],
        num_train_epochs=config["epochs"],
        weight_decay=config["weight_decay"],
        max_steps=config["max_steps"],
        eval_strategy="steps",
        eval_steps=checkpoint_steps,
        save_strategy="steps",
        save_steps=checkpoint_steps,
        save_total_limit=3,
        load_best_model_at_end=True,
        metric_for_best_model="eval_loss",
        greater_is_better=False,
        logging_strategy="steps",
        logging_steps=10,
        report_to="none",
        seed=config["seed"],
        use_cpu=not torch.cuda.is_available(),
        dataloader_num_workers=0
    )

    trainer = Trainer(
        model=model,
        args=arguments,
        train_dataset=train_dataset,
        eval_dataset=eval_dataset,
        data_collator=collator
    )

    from transformers.trainer_utils import get_last_checkpoint

    last_checkpoint = get_last_checkpoint("checkpoints/training")

    if last_checkpoint:
        print(f"Resuming RAHL from: {last_checkpoint}")
    else:
        print("Starting fresh RAHL training.")

    trainer.train(resume_from_checkpoint=last_checkpoint)

    trainer.save_model("checkpoints/rahl-final")
    tokenizer.save_pretrained("checkpoints/rahl-final")

    trainer.save_state()

    print("RAHL training completed.")
    print("Final model: checkpoints/rahl-final")


if __name__ == "__main__":
    main()
