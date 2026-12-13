from pathlib import Path

from tokenizers import Tokenizer
from tokenizers.models import BPE
from tokenizers.trainers import BpeTrainer
from tokenizers.pre_tokenizers import ByteLevel
from tokenizers.decoders import ByteLevel as ByteLevelDecoder
from transformers import PreTrainedTokenizerFast


class RahlNativeTokenizer:

    SPECIAL_TOKENS = [
        "<|pad|>",
        "<|unk|>",
        "<|bos|>",
        "<|eos|>"
    ]

    @classmethod
    def train(cls, documents, destination, vocab_size=16000):

        tokenizer = Tokenizer(
            BPE(unk_token="<|unk|>")
        )

        tokenizer.pre_tokenizer = ByteLevel(
            add_prefix_space=False
        )

        tokenizer.decoder = ByteLevelDecoder()

        trainer = BpeTrainer(
            vocab_size=vocab_size,
            min_frequency=2,
            special_tokens=cls.SPECIAL_TOKENS
        )

        tokenizer.train(
            [str(Path(p)) for p in documents],
            trainer
        )

        destination = Path(destination)
        destination.mkdir(parents=True, exist_ok=True)

        tokenizer.save(
            str(destination / "tokenizer.json")
        )

        return cls.load(destination)

    @staticmethod
    def load(directory):

        directory = Path(directory)

        return PreTrainedTokenizerFast(
            tokenizer_file=str(
                directory / "tokenizer.json"
            ),
            pad_token="<|pad|>",
            unk_token="<|unk|>",
            bos_token="<|bos|>",
            eos_token="<|eos|>"
        )
