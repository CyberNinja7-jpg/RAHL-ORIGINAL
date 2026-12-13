# RAHL ORIGINAL
## RAHL Native Intelligence V1

Power Through Knowledge. Control Through Code.

An independently initialized autoregressive language model.

### Architecture

- RAHL Native Tokenizer (RNT)
- RAHL Native Transformer (RNTF)
- RAHL Native Attention (RNA)
- RMSNorm
- RoPE
- SwiGLU
- Causal multi-head attention
- Residual connections
- Independent model initialization

### Initial configuration

- Vocabulary target: 16,000
- Hidden dimension: 256
- Transformer layers: 6
- Attention heads: 8
- Context length: 512

### Setup

Install dependencies:

    py -m pip install -r requirements.txt

Place UTF-8 training documents in:

    datasets/raw/

Train tokenizer:

    py -m rahl.tokenizer.train

Place prepared training text in:

    datasets/processed/

Run a short training test:

    py -m rahl.training.train --steps 10

Run tests:

    py -m unittest discover -s tests -v

### Independence

RAHL initializes its own weights and trains its own tokenizer.

No Qwen pretrained weights, tokenizer vocabulary or merge rules are used.

This implementation uses independently written code and established
Transformer techniques. Any external dependencies retain their
respective licenses.

Training data must be lawfully obtained and suitable for model training.
