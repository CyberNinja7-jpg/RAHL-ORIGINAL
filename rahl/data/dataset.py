from pathlib import Path
import torch
from torch.utils.data import Dataset


class RahlTextDataset(Dataset):

    def __init__(self, files, tokenizer, sequence_length=512):
        self.sequence_length = sequence_length
        self.tokens = []

        for file in files:
            text = Path(file).read_text(
                encoding="utf-8", errors="replace"
            )

            self.tokens.extend(tokenizer.encode(text))

        self.tokens = torch.tensor(
            self.tokens, dtype=torch.long
        )

        if len(self.tokens) <= sequence_length:
            raise ValueError(
                "Not enough tokens. Add more training text."
            )

    def __len__(self):
        return (len(self.tokens) - 1) // self.sequence_length

    def __getitem__(self, index):
        start = index * self.sequence_length

        chunk = self.tokens[
            start:start + self.sequence_length + 1
        ]

        x = chunk[:-1]
        y = chunk[1:]

        if len(x) < self.sequence_length:
            padding = self.sequence_length - len(x)
            x = torch.nn.functional.pad(x, (0, padding))
            y = torch.nn.functional.pad(y, (0, padding), value=-100)

        return x, y
