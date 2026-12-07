"""Try the model on your own messages.

    python -m training.predict --onnx-dir training/outputs/export/studyflow-nlu "esok 8 malam ada kuiz Accounting"
    python -m training.predict --run-dir training/outputs/runs/<run>          # interactive: type messages, Ctrl+C ends
"""
from __future__ import annotations

import argparse
from pathlib import Path


def show(result: dict) -> None:
    slots = ', '.join(f"{s['label']}={s['text']!r}" for s in result['slots']) or 'no slots'
    print(f"  intent: {result['intent']} ({result.get('confidence', 0):.0%})   {slots}")


def main(argv=None) -> None:
    p = argparse.ArgumentParser(description='Run the StudyFlow language model on messages.')
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument('--onnx-dir', type=Path)
    group.add_argument('--run-dir', type=Path)
    p.add_argument('messages', nargs='*')
    args = p.parse_args(argv)
    if args.onnx_dir:
        from training.evaluate import onnx_predictor
        predict = onnx_predictor(args.onnx_dir)
    else:
        from training.evaluate import torch_predictor
        predict = torch_predictor(args.run_dir)
    if args.messages:
        for message in args.messages:
            print(message)
            show(predict([message])[0])
        return
    try:
        while True:
            message = input('> ').strip()
            if message:
                show(predict([message])[0])
    except (KeyboardInterrupt, EOFError):
        print()


if __name__ == '__main__':
    main()
