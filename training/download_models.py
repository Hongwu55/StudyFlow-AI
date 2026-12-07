"""Download the candidate backbones once, on a machine with internet (the HPC login node).

    python -m training.download_models                     # every model in training/hpc/candidates.txt
    python -m training.download_models --models FacebookAI/xlm-roberta-base

Files go to $HF_HOME (set in training/hpc/config.env), so training jobs on compute nodes without internet can load
them with HF_HUB_OFFLINE=1. Only PyTorch/safetensors weights and tokenizer files are fetched.
"""
from __future__ import annotations

import argparse
from pathlib import Path

HERE = Path(__file__).resolve().parent
CANDIDATES = HERE / 'hpc' / 'candidates.txt'


def read_candidates(path: Path = CANDIDATES) -> list[str]:
    models = []
    for line in path.read_text(encoding='utf-8').splitlines():
        line = line.split('#', 1)[0].strip()
        if line:
            models.append(line.split()[0])
    return models


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description='Pre-download backbone models.')
    p.add_argument('--models', nargs='*', help='model ids (default: training/hpc/candidates.txt)')
    args = p.parse_args(argv)
    from huggingface_hub import snapshot_download
    from transformers import AutoConfig

    from training.joint_model import load_tokenizer

    for model in args.models or read_candidates():
        print(f'Downloading {model} ...', flush=True)
        path = snapshot_download(repo_id=model, ignore_patterns=[
            '*.h5', '*.msgpack', '*.onnx', '*.ot', '*.tflite', 'onnx/*', 'openvino/*', 'coreml/*', '*.gguf'])
        config = AutoConfig.from_pretrained(model)
        tokenizer = load_tokenizer(model)  # also checks that a fast tokenizer (with character offsets) works
        print(f'  ok: {config.model_type}, hidden {config.hidden_size}, vocab {tokenizer.vocab_size}, {path}',
              flush=True)


if __name__ == '__main__':
    main()
