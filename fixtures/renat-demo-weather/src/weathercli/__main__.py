"""Command-line entry point: python -m weathercli summary FILE [--unit UNIT]."""
import argparse
import sys

from weathercli.config import DEFAULT_UNIT
from weathercli.summary import InputError, format_summary, load_readings, summarise
from weathercli.units import SUPPORTED_UNITS


def main(argv=None):
    parser = argparse.ArgumentParser(prog="weathercli")
    sub = parser.add_subparsers(dest="command", required=True)
    p_sum = sub.add_parser("summary", help="summarise a readings CSV")
    p_sum.add_argument("path")
    p_sum.add_argument("--unit", choices=SUPPORTED_UNITS, default=DEFAULT_UNIT)
    args = parser.parse_args(argv)
    try:
        values = load_readings(args.path)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(format_summary(summarise(values, args.unit)))
    return 0


if __name__ == "__main__":
    sys.exit(main())
