import json
from dataclasses import dataclass

@dataclass
class ModelConfig:
    vocab_size: int = 16000
    d_model: int = 256
    n_heads: int = 8
    n_layers: int = 6
    max_seq_len: int = 512
    dropout: float = 0.1
    rope_theta: float = 10000.0

    @classmethod
    def load(cls, path):
        with open(path, encoding="utf-8") as f:
            return cls(**json.load(f))

    def save(self, path):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(self.__dict__, f, indent=2)
