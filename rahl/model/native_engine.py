import json
from pathlib import Path

import torch
from transformers import GPT2Config, GPT2LMHeadModel


class RahlNativeEngine:

    def __init__(self, config_path):
        config_data = json.loads(
            Path(config_path).read_text(encoding="utf-8")
        )

        config = GPT2Config(**config_data)

        # Fresh initialization: no pretrained weights.
        self.model = GPT2LMHeadModel(config)

    def parameters(self):
        return self.model.parameters()

    def forward(self, input_ids, labels=None):
        return self.model(
            input_ids=input_ids,
            labels=labels
        )

    def save(self, destination):
        self.model.save_pretrained(
            destination,
            safe_serialization=True
        )

    @property
    def parameter_count(self):
        return sum(
            p.numel() for p in self.model.parameters()
        )
