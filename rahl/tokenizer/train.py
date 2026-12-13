from pathlib import Path
from rahl.tokenizer.native import RahlTokenizer

files = list(Path("datasets/raw").rglob("*.txt"))

if not files:
    raise SystemExit(
        "Add UTF-8 .txt training documents to datasets/raw first."
    )

tokenizer = RahlTokenizer.train(
    files,
    "rahl/tokenizer/rahl_tokenizer.json",
    vocab_size=16000
)

print("RAHL tokenizer trained.")
print("Vocabulary:", len(tokenizer))
