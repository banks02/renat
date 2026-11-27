# wordfreq

Tiny word-frequency CLI (seeded RENAT fixture #2: it contains intentionally introduced defects).

    python -m wordfreq top FILE [--n N]

Contract:
- Words are maximal runs of letters `a-z` (and apostrophes inside a word), compared case-insensitively.
- `top` prints the N most frequent words (default 3), one per line as `word count`, ordered by count
  descending and then alphabetically for ties. If there are fewer than N distinct words, all are printed.
- A missing or unreadable FILE prints `error: cannot read FILE` to stderr and exits with code 2.
- `--n` must be a positive integer; otherwise print `error: --n must be positive` and exit 2.
