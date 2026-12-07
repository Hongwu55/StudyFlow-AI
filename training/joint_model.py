"""Joint intent + slot model: one pretrained encoder with two small heads.

    message -> tokenizer -> encoder (e.g. multilingual MiniLM) -> token vectors
        * mean of the token vectors -> intent head -> 23 intent scores
        * every token vector        -> slot head   -> 13 BIO scores (O, B-TASK, I-TASK, ...)

Needs torch + transformers (training environment only; the app uses the ONNX export through src/nlu_model.py).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence

import torch
from torch import nn
from transformers import AutoModel, AutoTokenizer

from src.nlu_labels import BIO_LABELS, INTENT_NAMES, SCHEMA_VERSION, decode_spans, token_tags

INTENT_ID = {name: i for i, name in enumerate(INTENT_NAMES)}
BIO_ID = {name: i for i, name in enumerate(BIO_LABELS)}
IGNORE = -100


class JointIntentSlotModel(nn.Module):
    def __init__(self, encoder: str | Path, n_intents: int = len(INTENT_NAMES), n_tags: int = len(BIO_LABELS),
                 dropout: float = 0.1):
        super().__init__()
        self.encoder = AutoModel.from_pretrained(str(encoder))
        hidden = self.encoder.config.hidden_size
        self.dropout = nn.Dropout(dropout)
        self.intent_head = nn.Linear(hidden, n_intents)
        self.slot_head = nn.Linear(hidden, n_tags)

    def forward(self, input_ids: torch.Tensor, attention_mask: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
        hidden = self.encoder(input_ids=input_ids, attention_mask=attention_mask).last_hidden_state
        mask = attention_mask.unsqueeze(-1).to(hidden.dtype)
        pooled = (hidden * mask).sum(dim=1) / mask.sum(dim=1).clamp(min=1e-6)
        return self.intent_head(self.dropout(pooled)), self.slot_head(self.dropout(hidden))

    def encoder_parameters(self) -> int:
        return sum(p.numel() for p in self.encoder.parameters())


def load_tokenizer(name_or_path: str | Path):
    tokenizer = AutoTokenizer.from_pretrained(str(name_or_path), use_fast=True)
    if not tokenizer.is_fast:
        raise RuntimeError(f'{name_or_path}: a "fast" tokenizer is needed for character offsets. '
                           'Install sentencepiece and protobuf, or choose another backbone.')
    return tokenizer


def encode(tokenizer, rows: Sequence[dict], max_length: int, with_labels: bool = True) -> dict:
    """Tokenise a batch. With labels: ``intent_labels`` and per-token ``slot_labels`` (-100 = ignored)."""
    texts = [row['text'] for row in rows]
    batch = tokenizer(texts, truncation=True, max_length=max_length, padding=True,
                      return_offsets_mapping=True, return_tensors='pt')
    offsets = batch.pop('offset_mapping')
    batch.pop('token_type_ids', None)
    out = {'input_ids': batch['input_ids'], 'attention_mask': batch['attention_mask'], 'offsets': offsets}
    if with_labels:
        out['intent_labels'] = torch.tensor([INTENT_ID[row['intent']] for row in rows])
        tags = torch.full(batch['input_ids'].shape, IGNORE, dtype=torch.long)
        for i, row in enumerate(rows):
            for j, tag in enumerate(token_tags(row['text'], offsets[i].tolist(), row['slots'])):
                if tag is not None and batch['attention_mask'][i, j]:
                    tags[i, j] = BIO_ID[tag]
        out['slot_labels'] = tags
    return out


@torch.no_grad()
def predict(model: JointIntentSlotModel, tokenizer, texts: Sequence[str], *, max_length: int = 64,
            batch_size: int = 64, device: str | torch.device = 'cpu') -> list[dict]:
    """[{intent, confidence, slots: [{label, start, end, text}]}] for every text."""
    model.eval()
    results = []
    for start in range(0, len(texts), batch_size):
        chunk = list(texts[start:start + batch_size])
        batch = encode(tokenizer, [{'text': t} for t in chunk], max_length, with_labels=False)
        intent_logits, slot_logits = model(batch['input_ids'].to(device), batch['attention_mask'].to(device))
        probs = intent_logits.float().softmax(-1).cpu()
        tag_ids = slot_logits.argmax(-1).cpu()
        for i, text in enumerate(chunk):
            confidence, best = probs[i].max(-1)
            n = int(batch['attention_mask'][i].sum())
            offsets = batch['offsets'][i][:n].tolist()
            tags = [BIO_LABELS[k] for k in tag_ids[i][:n].tolist()]
            results.append({'text': text, 'intent': INTENT_NAMES[int(best)], 'confidence': round(float(confidence), 4),
                            'slots': decode_spans(text, offsets, tags)})
    return results


# ------------------------------------------------------------------------------------------------ save / load
def save(model: JointIntentSlotModel, tokenizer, out_dir: str | Path, meta: dict) -> None:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    model.encoder.save_pretrained(out_dir / 'encoder', safe_serialization=True)
    tokenizer.save_pretrained(out_dir / 'tokenizer')
    torch.save({'intent_head': model.intent_head.state_dict(), 'slot_head': model.slot_head.state_dict()},
               out_dir / 'heads.pt')
    meta = {**meta, 'schema_version': SCHEMA_VERSION, 'intents': list(INTENT_NAMES), 'bio_labels': list(BIO_LABELS)}
    (out_dir / 'meta.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')


def load(model_dir: str | Path, device: str | torch.device = 'cpu'):
    """Load a model saved by :func:`save`. Returns (model, tokenizer, meta)."""
    model_dir = Path(model_dir)
    meta = json.loads((model_dir / 'meta.json').read_text(encoding='utf-8'))
    if meta.get('schema_version') != SCHEMA_VERSION or meta.get('intents') != list(INTENT_NAMES):
        raise RuntimeError(f'{model_dir} was trained with another label schema - retrain it.')
    model = JointIntentSlotModel(model_dir / 'encoder', dropout=meta.get('dropout', 0.1))
    heads = torch.load(model_dir / 'heads.pt', map_location='cpu', weights_only=True)
    model.intent_head.load_state_dict(heads['intent_head'])
    model.slot_head.load_state_dict(heads['slot_head'])
    model.to(device).eval()
    return model, load_tokenizer(model_dir / 'tokenizer'), meta
