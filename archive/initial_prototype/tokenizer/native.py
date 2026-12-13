from pathlib import Path
from tokenizers import Tokenizer
from tokenizers.models import BPE
from tokenizers.trainers import BpeTrainer
from tokenizers.pre_tokenizers import ByteLevel
from tokenizers.decoders import ByteLevel as ByteLevelDecoder

SPECIAL_TOKENS = [
    "<|pad|>",
    "<|unk|>",
    "<|bos|>",
    "<|eos|>",
]

class RahlTokenizer:

    def __init__(self, path):
        self.path = Path(path)
        self.tokenizer = Tokenizer.from_file(str(self.path))

    @classmethod
    def train(cls, files, output, vocab_size=16000):
        output = Path(output)
        output.parent.mkdir(parents=True, exist_ok=True)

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
            special_tokens=SPECIAL_TOKENS,
            initial_alphabet=ByteLevel.alphabet()
        )

        tokenizer.train(
            [str(Path(f)) for f in files],
            trainer
        )

        tokenizer.save(str(output))

        return cls(output)

    def encode(self, text):
        return self.tokenizer.encode(text).ids

    def decode(self, ids):
        return self.tokenizer.decode(ids)

    def save(self, path):
        self.tokenizer.save(str(path))

    def __len__(self):
        return self.tokenizer.get_vocab_size()
