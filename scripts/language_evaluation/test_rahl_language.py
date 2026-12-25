import json
import sys
import time
import traceback
from pathlib import Path

import torch
from safetensors.torch import load_file
from transformers import AutoTokenizer

ROOT = Path(__file__).resolve().parents[2]

MODEL_DIR = ROOT / "training_runs/rahl_general_language_v2/final"

RESULT_DIR = ROOT / "evaluation_results"
RESULT_DIR.mkdir(parents=True, exist_ok=True)

RESULT_FILE = RESULT_DIR / "rahl_language_evaluation.json"

sys.path.insert(0, str(ROOT))

from rahl.architecture import RAHLTextConfig, RAHLForCausalLM


def main():

    print("=" * 65)
    print("RAHL NATIVE INTELLIGENCE")
    print("FIRST LANGUAGE GENERATION EVALUATION")
    print("=" * 65)

    if not MODEL_DIR.exists():
        raise FileNotFoundError(MODEL_DIR)

    print("\n[1] Loading tokenizer...")

    tokenizer = AutoTokenizer.from_pretrained(
        str(MODEL_DIR),
        local_files_only=True
    )

    print("Vocabulary:", len(tokenizer))
    print("EOS:", tokenizer.eos_token_id)
    print("PAD:", tokenizer.pad_token_id)

    print("\n[2] Loading independent RAHL configuration...")

    with open(MODEL_DIR / "config.json", encoding="utf-8") as f:
        raw_config = json.load(f)

    raw_config.pop("architectures", None)
    raw_config.pop("model_type", None)
    raw_config.pop("transformers_version", None)
    raw_config.pop("dtype", None)

    config = RAHLTextConfig(**raw_config)

    print("Architecture:", config.model_type)
    print("Hidden size:", config.hidden_size)
    print("Layers:", config.num_hidden_layers)
    print("Vocabulary:", config.vocab_size)

    print("\n[3] Initializing RAHL architecture...")

    model = RAHLForCausalLM(config)

    print("\n[4] Loading trained RAHL weights...")

    weights = load_file(
        str(MODEL_DIR / "model.safetensors"),
        device="cpu"
    )

    incompatible = model.load_state_dict(weights, strict=False)

    expected_missing = {"lm_head.weight"}
    actual_missing = set(incompatible.missing_keys)
    unexpected = list(incompatible.unexpected_keys)

    print("Missing keys:", incompatible.missing_keys)
    print("Unexpected keys:", unexpected)

    if actual_missing != expected_missing:
        raise RuntimeError(
            f"Unexpected missing model weights: {sorted(actual_missing)}"
        )

    if unexpected:
        raise RuntimeError(
            f"Unexpected checkpoint weights: {unexpected}"
        )

    model.tie_weights()

    input_embeddings = model.get_input_embeddings().weight
    output_embeddings = model.get_output_embeddings().weight

    if input_embeddings.data_ptr() != output_embeddings.data_ptr():
        raise RuntimeError("RAHL input/output embeddings are not tied.")

    print("TIED EMBEDDINGS: VERIFIED")

    del weights

    model.eval()
    model.to("cpu")

    print("\nRAHL MODEL LOADED SUCCESSFULLY.")

    tests = [
        {
            "category": "Sentence construction",
            "prompt": "The sun rises in the east and"
        },
        {
            "category": "Paragraph coherence",
            "prompt": "Explain why education is important for society."
        },
        {
            "category": "Question answering",
            "prompt": "What is the difference between a computer and a human?"
        },
        {
            "category": "Explanation",
            "prompt": "Explain how rain forms."
        },
        {
            "category": "Conversation",
            "prompt": "Hello RAHL. How are you today?"
        },
        {
            "category": "Logical reasoning",
            "prompt": "If all birds have wings and an eagle is a bird, what can we conclude?"
        },
    ]

    results = []

    print("\n" + "=" * 65)
    print("BEGINNING LANGUAGE GENERATION")
    print("=" * 65)

    for index, test in enumerate(tests, 1):

        print(f"\nTEST {index}: {test['category']}")
        print("PROMPT:", test["prompt"])

        try:
            inputs = tokenizer(
                test["prompt"],
                return_tensors="pt"
            )

            start = time.time()

            with torch.inference_mode():
                generated = model.generate(
                    **inputs,
                    max_new_tokens=60,
                    do_sample=False,
                    use_cache=False,
                    pad_token_id=tokenizer.pad_token_id,
                    eos_token_id=tokenizer.eos_token_id
                )

            new_tokens = generated[0, inputs.input_ids.shape[1]:]

            response = tokenizer.decode(
                new_tokens,
                skip_special_tokens=True
            )

            elapsed = round(time.time() - start, 2)

            print("RAHL:", response)
            print("Generation time:", elapsed, "seconds")

            results.append({
                "category": test["category"],
                "prompt": test["prompt"],
                "response": response,
                "generation_seconds": elapsed,
                "status": "success"
            })

        except Exception as error:

            print("GENERATION ERROR:", str(error))

            results.append({
                "category": test["category"],
                "prompt": test["prompt"],
                "error": str(error),
                "status": "failed"
            })

            traceback.print_exc()

    output = {
        "model": "RAHL Native Intelligence",
        "checkpoint": str(MODEL_DIR.relative_to(ROOT)),
        "parameter_count": sum(p.numel() for p in model.parameters()),
        "device": "CPU",
        "test_count": len(tests),
        "successful_tests": sum(
            r["status"] == "success" for r in results
        ),
        "results": results
    }

    RESULT_FILE.write_text(
        json.dumps(output, indent=2, ensure_ascii=False),
        encoding="utf-8"
    )

    print("\n" + "=" * 65)
    print("RAHL LANGUAGE EVALUATION FINISHED")
    print("=" * 65)

    print("Successful tests:", output["successful_tests"])
    print("Total tests:", output["test_count"])
    print("Results:", RESULT_FILE)

    print("\nIMPORTANT: Original model checkpoint was not modified.")


if __name__ == "__main__":
    main()
