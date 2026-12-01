"""Validate paper JSON, input JSONL or prediction JSONL."""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.validation import validate_file


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--kind", choices=("paper", "input", "prediction"), required=True)
    parser.add_argument("--path", type=Path, required=True)
    parser.add_argument("--inputs", type=Path)
    args = parser.parse_args()
    if args.kind == "prediction" and args.inputs is None:
        parser.error("--inputs is required for prediction")
    try:
        count = validate_file(args.kind, args.path, args.inputs)
    except (OSError, ValueError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(f"OK: {count} {args.kind} records/blocks")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
