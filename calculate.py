"""Run from the TradeWise folder with python calculate.py INPUT.json."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))
from tradewise.calculator import calculate


def main():
    parser = argparse.ArgumentParser(description="Offline NSE/BSE paper option calculations")
    parser.add_argument("input", type=Path, help="Path to a calculation JSON file")
    args = parser.parse_args()
    try:
        request = json.loads(args.input.read_text(encoding="utf-8-sig"))
        result = calculate(request)
        result["data_source"] = request["contract"]["source"]
    except (ArithmeticError, ValueError, TypeError, KeyError, AttributeError, OSError) as exc:
        print(json.dumps({"status": "NO TRADE", "reason": str(exc)}))
        return 2
    print(json.dumps(result, default=str, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
