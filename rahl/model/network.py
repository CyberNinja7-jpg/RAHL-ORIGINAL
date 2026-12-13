import torch
import torch.nn as nn
import torch.nn.functional as F

from .layers import RahlBlock, RahlRMSNorm
from .config import ModelConfig


class RahlNativeTransformer(nn.Module):

    def __init__(self, config):
        super().__init__()

        self.config = config

        self.embedding = nn.Embedding(
            config.vocab_size, config.d_model
        )

        self.blocks = nn.ModuleList([
            RahlBlock(config)
            for _ in range(config.n_layers)
        ])

        self.final_norm = RahlRMSNorm(config.d_model)

        self.output = nn.Linear(
            config.d_model,
            config.vocab_size,
            bias=False
        )

        # Tie input and output embeddings.
        self.output.weight = self.embedding.weight

        self.apply(self._initialize)

    @staticmethod
    def _initialize(module):
        if isinstance(module, nn.Linear):
            nn.init.normal_(module.weight, mean=0.0, std=0.02)

            if module.bias is not None:
                nn.init.zeros_(module.bias)

        elif isinstance(module, nn.Embedding):
            nn.init.normal_(module.weight, mean=0.0, std=0.02)

    def forward(self, input_ids, targets=None):
        if input_ids.shape[1] > self.config.max_seq_len:
            raise ValueError("Sequence exceeds maximum context length.")

        x = self.embedding(input_ids)

        for block in self.blocks:
            x = block(x)

        logits = self.output(self.final_norm(x))

        loss = None

        if targets is not None:
            loss = F.cross_entropy(
                logits.reshape(-1, logits.size(-1)),
                targets.reshape(-1),
                ignore_index=-100
            )

        return logits, loss

    @torch.no_grad()
    def generate(self, input_ids, max_new_tokens=100, temperature=0.8):
        self.eval()

        for _ in range(max_new_tokens):
            context = input_ids[:, -self.config.max_seq_len:]

            logits, _ = self(context)

            logits = logits[:, -1, :]

            if temperature <= 0:
                next_token = logits.argmax(dim=-1, keepdim=True)
            else:
                probabilities = torch.softmax(
                    logits / temperature, dim=-1
                )

                next_token = torch.multinomial(
                    probabilities, num_samples=1
                )

            input_ids = torch.cat(
                [input_ids, next_token], dim=1
            )

        return input_ids
