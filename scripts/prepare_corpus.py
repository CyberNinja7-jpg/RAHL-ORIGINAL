import json
import re
import hashlib
import random
from pathlib import Path
from collections import Counter

SOURCE = Path(
    "C:/Users/LENAH GESARE/Downloads/RAHL-TRAINING/"
    "datasets/processed/physics/university_physics_v1_chunks.jsonl"
)

RAW = Path("datasets/raw/rahl_training.txt")
TRAIN = Path("datasets/processed/rahl_train.txt")
VALIDATION = Path("datasets/validation/rahl_validation.txt")
REPORT = Path("docs/RAHL_CORPUS_REPORT.md")

random.seed(42)

if not SOURCE.exists():
    raise SystemExit(f"Source dataset not found: {SOURCE}")

TEXT_KEYS = {
    "text", "content", "chunk", "chunk_text",
    "body", "paragraph", "section_text"
}

def extract_text(obj):
    candidates = []

    def walk(value, key=""):
        if isinstance(value, dict):
            for k, v in value.items():
                walk(v, str(k).lower())
        elif isinstance(value, list):
            for item in value:
                walk(item, key)
        elif isinstance(value, str):
            if key in TEXT_KEYS and len(value.strip()) >= 80:
                candidates.append(value)
    walk(obj)

    if candidates:
        return max(candidates, key=len)

    # Fallback: use the longest substantial string, excluding metadata.
    strings = []

    def fallback(value, key=""):
        if isinstance(value, dict):
            for k, v in value.items():
                fallback(v, str(k).lower())
        elif isinstance(value, list):
            for item in value:
                fallback(item, key)
        elif isinstance(value, str):
            if key not in {
                "id", "source", "filename", "file",
                "chapter_id", "page", "url"
            } and len(value.strip()) >= 200:
                strings.append(value)

    fallback(obj)
    return max(strings, key=len) if strings else ""

def clean_text(text):
    text = text.replace("\x00", " ")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()

print("========== RAHL CORPUS PREPARATION ==========")
print("Source:", SOURCE)

records = 0
rejected = 0
texts = []
seen = set()

with SOURCE.open("r", encoding="utf-8") as source:
    for line_number, line in enumerate(source, 1):
        if not line.strip():
            continue

        records += 1

        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            rejected += 1
            continue

        text = clean_text(extract_text(item))

        if len(text) < 100:
            rejected += 1
            continue

        fingerprint = hashlib.sha256(
            re.sub(r"\s+", " ", text.lower()).encode("utf-8")
        ).hexdigest()

        if fingerprint in seen:
            continue

        seen.add(fingerprint)
        texts.append(text)

if len(texts) < 2:
    raise SystemExit(
        "Not enough usable unique text records. "
        "Inspect the source JSONL structure before proceeding."
    )

random.shuffle(texts)

split_index = max(1, int(len(texts) * 0.95))
split_index = min(split_index, len(texts) - 1)

training_texts = texts[:split_index]
validation_texts = texts[split_index:]

def save_text(path, items):
    content = "\n\n".join(items).strip() + "\n"
    path.write_text(content, encoding="utf-8")
    return len(content), len(content.split())

raw_chars, raw_words = save_text(RAW, training_texts)
train_chars, train_words = save_text(TRAIN, training_texts)
val_chars, val_words = save_text(VALIDATION, validation_texts)

report = f"""# RAHL Native AI — Corpus Preparation Report

## Source
- File: university_physics_v1_chunks.jsonl
- Source records: {records}
- Rejected records: {rejected}
- Unique usable text records: {len(texts)}

## Dataset split
- Training records: {len(training_texts)}
- Validation records: {len(validation_texts)}
- Training proportion: approximately 95%
- Validation proportion: approximately 5%

## Training corpus
- Characters: {train_chars:,}
- Words: {train_words:,}
- Tokenizer input: datasets/raw/rahl_training.txt
- Model training input: datasets/processed/rahl_train.txt
- Validation input: datasets/validation/rahl_validation.txt

## Scope
This initial corpus contains physics educational material.
It is not yet a comprehensive general-purpose language corpus.
Additional properly licensed language, mathematics, science,
programming and general knowledge sources must be added later.

The original source file was not modified.
"""

REPORT.write_text(report, encoding="utf-8")

print("\n========== RESULTS ==========")
print("Source records:", records)
print("Rejected records:", rejected)
print("Unique usable records:", len(texts))
print("Training records:", len(training_texts))
print("Validation records:", len(validation_texts))
print("Training words:", f"{train_words:,}")
print("Validation words:", f"{val_words:,}")
print("\nCreated:")
for path in [RAW, TRAIN, VALIDATION, REPORT]:
    print(f"{path} ({path.stat().st_size:,} bytes)")

print("\nRAHL CORPUS PREPARATION COMPLETE")
