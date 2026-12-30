# Optional local grouping

Use this only when generic errors with different wording occur often enough to justify collecting short redacted summaries. The proxy never imports ML libraries. Installing the extra does not turn it on.

## Prepare a trusted local directory

Tested with Python 3.12, sentence-transformers 5.7.0, transformers 4.57.6, PyTorch 2.8.0+cpu and the [BAAI/bge-small-en-v1.5 snapshot](https://huggingface.co/BAAI/bge-small-en-v1.5/tree/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a). The model is distributed separately. The project's Apache license applies to RetrySift.

Only the following setup step uses the network. Review the source and revision, then download into a new dedicated directory from a connected environment. If you already have the reviewed files, skip the download. The example uses the Hugging Face command-line client installed with the optional dependencies. A separate CPU-only PyTorch installation can reduce dependency size.

```sh
python -m pip install -e ".[semantic,dev]"
export RETRYSIFT_MODEL_DIR="$HOME/models/retrysift-bge"
hf download BAAI/bge-small-en-v1.5 \
  --revision 5c38ec7c405ec4b44b94cc5a9bb96e735b38267a \
  --local-dir "$RETRYSIFT_MODEL_DIR" \
  --include model.safetensors modules.json config.json config_sentence_transformers.json \
  sentence_bert_config.json 1_Pooling/config.json tokenizer.json tokenizer_config.json \
  special_tokens_map.json vocab.txt
```

The SHA-256 of the tested `model.safetensors` file was `3c9f31665447c8911517620762200d2245a2518d6e7208acc78cd9db317e21ad`. Review the complete directory, including configuration and tokenizer files. RetrySift checks the expected module layout and requires local safetensors. It does not authenticate the directory or automatically verify that checksum.

## Record and analyze

Use a stable label and opt into redaction for a new capture.

```sh
retrysift proxy --server docs --capture redacted -- python -m my_docs_server
retrysift mine --semantic --model-dir "$RETRYSIFT_MODEL_DIR"
```

At runtime RetrySift sets `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1` and `HF_HUB_DISABLE_TELEMETRY=1` before ML imports. It uses CPU inference, `local_files_only=True`, `trust_remote_code=False` and `use_safetensors=True`. Missing files or extras produce a diagnostic. Use `retrysift mine` for exact results.

Only revalidated, approved summaries of **unclassified** errors are eligible. No raw input reaches the encoder. Earlier metadata-only records cannot be enriched retroactively. A known error family, absent server label, absent tool label or absent summary prevents merging.

Within each server and tool, the algorithm sorts unique phrases and normalizes vectors. It adds a phrase to the first group where cosine similarity to **every member** is at least 0.86. A chain of individually similar neighbors cannot connect incompatible endpoints. The first 256 unique phrases in each bucket are eligible to keep the work bounded. Other phrases and outliers retain exact identities. This deterministic greedy rule is order-dependent, so lexical order is fixed. The report gives representative wording, minimum within-group cosine and supporting units. Cosine is a similarity score, never a probability or an outcome estimate.

## Verify

```sh
python -m pytest -q -m "not real_model"
python -m pytest -q -m real_model
python scripts/evaluate_semantic.py "$RETRYSIFT_MODEL_DIR"
```

See [validation](validation.md) for the measured misses, test scope and network restrictions.
