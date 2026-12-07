"""Fine-tune one backbone on the StudyFlow intent + slot data.

    python -m training.train --model sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2 --seed 42
    python -m training.train --model <backbone> --smoke          # 1 short epoch on 400 examples: checks the setup

Writes to --out (default training/outputs/runs/<backbone>-s<seed>/):
    model/            best checkpoint (encoder/, tokenizer/, heads.pt, meta.json)
    metrics.json      best validation score + results on test, challenge (and real_user if present)
    report.md         the same as readable tables
    errors_*.jsonl    wrongly understood messages, for error analysis
    train_log.jsonl   loss and validation scores per epoch

The best epoch is chosen on the validation set only (0.5 x intent macro-F1 + 0.5 x slot F1); test sets are scored
once, at the end, so they stay an honest estimate.
"""
from __future__ import annotations

import argparse
import json
import math
import platform
import random
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUNS = HERE / 'outputs' / 'runs'


def parse_args(argv=None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description='Train the StudyFlow intent + slot model.')
    p.add_argument('--model', required=True, help='Hugging Face model id or local folder of the backbone')
    p.add_argument('--seed', type=int, default=42)
    p.add_argument('--out', type=Path, help='output folder (default: training/outputs/runs/<model>-s<seed>)')
    p.add_argument('--data-dir', type=Path, default=HERE / 'data' / 'generated')
    p.add_argument('--extra-train', type=Path, action='append', default=[],
                   help='extra labelled training file (.jsonl or .tsv); never add the real-user TEST set here')
    p.add_argument('--epochs', type=int, default=12)
    p.add_argument('--batch-size', type=int, default=32)
    p.add_argument('--lr', type=float, default=5e-5, help='learning rate of the encoder')
    p.add_argument('--head-lr', type=float, default=1e-3, help='learning rate of the two new heads')
    p.add_argument('--weight-decay', type=float, default=0.01)
    p.add_argument('--warmup', type=float, default=0.1, help='share of steps used for learning-rate warm-up')
    p.add_argument('--dropout', type=float, default=0.1)
    p.add_argument('--slot-weight', type=float, default=1.0, help='weight of the slot loss vs. the intent loss')
    p.add_argument('--max-length', type=int, default=64)
    p.add_argument('--patience', type=int, default=3, help='stop after this many epochs without improvement')
    p.add_argument('--precision', choices=('auto', 'bf16', 'fp16', 'fp32'), default='auto')
    p.add_argument('--grad-clip', type=float, default=1.0)
    p.add_argument('--max-train', type=int, default=0, help='use only this many training examples (0 = all)')
    p.add_argument('--smoke', action='store_true', help='quick pipeline check: 400 examples, 1 epoch')
    p.add_argument('--cpu', action='store_true', help='train on CPU even if a GPU is available')
    args = p.parse_args(argv)
    if args.smoke:
        args.max_train, args.epochs, args.patience = args.max_train or 400, 1, 1
    if args.out is None:
        slug = str(args.model).rstrip('/\\').replace('\\', '/').split('/')[-1] if Path(str(args.model)).exists() \
            else str(args.model).replace('/', '_')
        args.out = RUNS / f"{slug}-s{args.seed}{'-smoke' if args.smoke else ''}"
    return args


def set_seed(seed: int) -> None:
    import numpy as np
    import torch
    random.seed(seed)
    np.random.seed(seed)
    torch.manual_seed(seed)
    torch.cuda.manual_seed_all(seed)


def main(argv=None) -> dict:
    args = parse_args(argv)
    import torch
    from torch.utils.data import DataLoader
    from transformers import get_linear_schedule_with_warmup

    from training import joint_model as jm
    from training.data_io import eval_sets, load_extra, load_split
    from training.evaluate import write_report
    from training.metrics import errors, evaluate_rows, selection_score
    from src.nlu_labels import INTENT_NAMES

    set_seed(args.seed)
    device = torch.device('cuda' if torch.cuda.is_available() and not args.cpu else 'cpu')
    precision = args.precision
    if precision == 'auto':
        precision = ('bf16' if torch.cuda.is_bf16_supported() else 'fp16') if device.type == 'cuda' else 'fp32'
    amp_dtype = {'bf16': torch.bfloat16, 'fp16': torch.float16}.get(precision)
    scaler = torch.amp.GradScaler('cuda', enabled=precision == 'fp16')

    train_rows = load_split('train', args.data_dir)
    for extra in args.extra_train:
        train_rows += load_extra(extra)
    valid_rows = load_split('valid', args.data_dir)
    if args.max_train:
        random.Random(args.seed).shuffle(train_rows)
        train_rows = train_rows[:args.max_train]
        valid_rows = valid_rows[:max(100, args.max_train // 4)]
    print(f'device={device} precision={precision} train={len(train_rows)} valid={len(valid_rows)} model={args.model}',
          flush=True)

    tokenizer = jm.load_tokenizer(args.model)
    model = jm.JointIntentSlotModel(args.model, dropout=args.dropout).to(device)
    loader = DataLoader(train_rows, batch_size=args.batch_size, shuffle=True,
                        collate_fn=lambda rows: jm.encode(tokenizer, rows, args.max_length),
                        generator=torch.Generator().manual_seed(args.seed))

    no_decay = ('bias', 'LayerNorm.weight', 'layer_norm.weight', 'norm.weight')
    groups = [
        {'params': [p for n, p in model.encoder.named_parameters() if not n.endswith(no_decay)],
         'lr': args.lr, 'weight_decay': args.weight_decay},
        {'params': [p for n, p in model.encoder.named_parameters() if n.endswith(no_decay)],
         'lr': args.lr, 'weight_decay': 0.0},
        {'params': list(model.intent_head.parameters()) + list(model.slot_head.parameters()),
         'lr': args.head_lr, 'weight_decay': 0.0},
    ]
    optimizer = torch.optim.AdamW(groups)
    total_steps = max(1, len(loader) * args.epochs)
    scheduler = get_linear_schedule_with_warmup(optimizer, int(args.warmup * total_steps), total_steps)
    loss_fn = torch.nn.CrossEntropyLoss(ignore_index=jm.IGNORE)

    args.out.mkdir(parents=True, exist_ok=True)
    log_path = args.out / 'train_log.jsonl'
    log_path.write_text('', encoding='utf-8')
    meta = {'backbone': str(args.model), 'seed': args.seed, 'max_length': args.max_length, 'dropout': args.dropout,
            'hyperparameters': json.loads(json.dumps({k: v for k, v in vars(args).items() if k != 'out'}, default=str)),
            'pad_token': tokenizer.pad_token, 'pad_token_id': tokenizer.pad_token_id}
    best, best_epoch, waited, started = -1.0, 0, 0, time.time()

    for epoch in range(1, args.epochs + 1):
        model.train()
        total, batches = 0.0, 0
        for batch in loader:
            ids, mask = batch['input_ids'].to(device), batch['attention_mask'].to(device)
            with torch.autocast(device.type, dtype=amp_dtype, enabled=amp_dtype is not None):
                intent_logits, slot_logits = model(ids, mask)
            loss = loss_fn(intent_logits.float(), batch['intent_labels'].to(device)) + args.slot_weight * loss_fn(
                slot_logits.float().reshape(-1, slot_logits.shape[-1]), batch['slot_labels'].to(device).reshape(-1))
            optimizer.zero_grad(set_to_none=True)
            scaler.scale(loss).backward()
            scaler.unscale_(optimizer)
            torch.nn.utils.clip_grad_norm_(model.parameters(), args.grad_clip)
            scaler.step(optimizer)
            scaler.update()
            scheduler.step()
            total, batches = total + float(loss), batches + 1
            if not math.isfinite(float(loss)):
                raise RuntimeError('Loss became NaN/inf - try --precision fp32 or a lower --lr.')
        predictions = jm.predict(model, tokenizer, [r['text'] for r in valid_rows], max_length=args.max_length,
                                 device=device)
        report = evaluate_rows(valid_rows, predictions, INTENT_NAMES)
        score = selection_score(report)
        entry = {'epoch': epoch, 'train_loss': round(total / max(1, batches), 4), 'valid_score': score,
                 'valid_intent_acc': report['intent']['accuracy'], 'valid_intent_macro_f1': report['intent']['macro_f1'],
                 'valid_slot_f1': report['slots']['f1'], 'minutes': round((time.time() - started) / 60, 2)}
        with open(log_path, 'a', encoding='utf-8') as handle:
            handle.write(json.dumps(entry) + '\n')
        print(json.dumps(entry), flush=True)
        if score > best:
            best, best_epoch, waited = score, epoch, 0
            jm.save(model, tokenizer, args.out / 'model', {**meta, 'best_epoch': epoch, 'valid_score': score})
        else:
            waited += 1
            if waited >= args.patience:
                print(f'Early stop: no improvement for {args.patience} epoch(s).', flush=True)
                break

    model, tokenizer, _ = jm.load(args.out / 'model', device)
    results = {}
    for name, rows in eval_sets(args.data_dir).items():
        predictions = jm.predict(model, tokenizer, [r['text'] for r in rows], max_length=args.max_length,
                                 device=device)
        results[name] = evaluate_rows(rows, predictions, INTENT_NAMES)
        with open(args.out / f'errors_{name}.jsonl', 'w', encoding='utf-8') as handle:
            for item in errors(rows, predictions):
                handle.write(json.dumps(item, ensure_ascii=False) + '\n')
    metrics = {
        'backbone': str(args.model), 'seed': args.seed, 'best_epoch': best_epoch, 'valid_score': best,
        'encoder_parameters': model.encoder_parameters(), 'train_examples': len(train_rows),
        'train_minutes': round((time.time() - started) / 60, 2), 'precision': precision,
        'device': torch.cuda.get_device_name(0) if device.type == 'cuda' else platform.processor() or 'cpu',
        'torch': torch.__version__, 'smoke': args.smoke, 'results': results,
    }
    (args.out / 'metrics.json').write_text(json.dumps(metrics, indent=2), encoding='utf-8')
    write_report(results, args.out / 'report.md', title=f'{args.model} (seed {args.seed}, best epoch {best_epoch})')
    print(f"Done. valid score {best:.4f}; test intent acc {results['test']['intent']['accuracy']:.4f}; "
          f"challenge intent acc {results['challenge']['intent']['accuracy']:.4f}. Saved to {args.out}", flush=True)
    return metrics


if __name__ == '__main__':
    main()
