from pathlib import Path

from rahl.tokenizer.native_tokenizer import RahlNativeTokenizer

documents = list(
    Path("datasets/raw").rglob("*.txt")
)

if not documents:
    raise SystemExit(
        "Add training documents to datasets/raw first."
    )

tokenizer = RahlNativeTokenizer.train(
    documents,
    "rahl/tokenizer",
    vocab_size=16000
)

print("RAHL tokenizer created.")
print("Vocabulary size:", len(tokenizer))
