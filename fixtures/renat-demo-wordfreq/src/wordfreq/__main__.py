import argparse
import sys

from wordfreq.count import top


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="wordfreq")
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("top")
    t.add_argument("file")
    t.add_argument("--n", type=int, default=3)
    a = p.parse_args(argv)
    if a.n <= 0:
        print("error: --n must be positive", file=sys.stderr)
        return 2
    try:
        with open(a.file, encoding="utf-8") as fh:
            text = fh.read()
    except ValueError:
        print(f"error: cannot read {a.file}", file=sys.stderr)
        return 2
    for word, c in top(text, a.n):
        print(f"{word} {c}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
