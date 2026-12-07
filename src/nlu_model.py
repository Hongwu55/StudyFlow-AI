"""Run the exported StudyFlow language model (ONNX) on CPU - the light runtime the app will use.

Needs only ``onnxruntime``, ``tokenizers`` and ``numpy`` (no PyTorch). The chatbot uses it through
``src/nlu_service.py`` (version 1.7), which loads it in the background and falls back to the rules when the model is
missing or less than 50% sure. Loaded, it takes about 0.5 GB of memory (about half for the 250,000-word multilingual
tokenizer), once per server process.

A model folder holds ``model.onnx``, ``tokenizer.json`` and ``model_config.json`` (written by
``training/export_onnx.py``).
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Sequence

from src.nlu_labels import BIO_LABELS, INTENT_NAMES, SCHEMA_VERSION, decode_spans


class NLUModel:
    def __init__(self, model_dir: str | Path, *, threads: int = 1):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model_dir = Path(model_dir)
        config = json.loads((model_dir / 'model_config.json').read_text(encoding='utf-8'))
        if config.get('schema_version') != SCHEMA_VERSION or config.get('intents') != list(INTENT_NAMES) \
                or config.get('bio_labels') != list(BIO_LABELS):
            raise RuntimeError(f'{model_dir}: model was trained with another label schema.')
        self.config = config
        self._np = np
        self.tokenizer = Tokenizer.from_file(str(model_dir / 'tokenizer.json'))
        self.tokenizer.enable_truncation(max_length=int(config['max_length']))
        self.tokenizer.enable_padding(pad_id=int(config['pad_token_id']), pad_token=config['pad_token'])
        options = ort.SessionOptions()
        options.intra_op_num_threads = threads
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(model_dir / config.get('model_file', 'model.onnx')), options,
                                            providers=['CPUExecutionProvider'])

    def predict(self, texts: Sequence[str], batch_size: int = 32) -> list[dict]:
        """[{text, intent, confidence, alternatives, slots: [{label, start, end, text}]}] for every text."""
        np = self._np
        out = []
        for start in range(0, len(texts), batch_size):
            chunk = [str(t) for t in texts[start:start + batch_size]]
            encodings = self.tokenizer.encode_batch(chunk)
            ids = np.array([e.ids for e in encodings], dtype=np.int64)
            mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)
            intent_logits, slot_logits = self.session.run(None, {'input_ids': ids, 'attention_mask': mask})
            shifted = intent_logits - intent_logits.max(axis=-1, keepdims=True)
            probs = np.exp(shifted) / np.exp(shifted).sum(axis=-1, keepdims=True)
            tag_ids = slot_logits.argmax(axis=-1)
            for i, (text, encoding) in enumerate(zip(chunk, encodings)):
                order = probs[i].argsort()[::-1]
                n = int(mask[i].sum())
                tags = [BIO_LABELS[k] for k in tag_ids[i][:n]]
                out.append({'text': text, 'intent': INTENT_NAMES[order[0]], 'confidence': round(float(probs[i][order[0]]), 4),
                            'alternatives': [(INTENT_NAMES[k], round(float(probs[i][k]), 4)) for k in order[1:3]],
                            'slots': decode_spans(text, encoding.offsets[:n], tags)})
        return out

    def understand(self, text: str) -> dict:
        return self.predict([text])[0]
