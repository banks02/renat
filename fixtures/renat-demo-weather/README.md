# renat-demo-weather

> **SEEDED DEMO FIXTURE.** This repository was created on 2026-11-26 for the RENAT
> Fly.io Hacksgiving demo. It contains *intentionally introduced* defects so that
> RENAT can demonstrate diagnosis and repair. It is **not** a genuinely abandoned project.

A tiny command-line tool that summarises temperature readings from a CSV file.

## Usage

```sh
PYTHONPATH=src python -m weathercli summary readings.csv            # default unit
PYTHONPATH=src python -m weathercli summary readings.csv --unit celsius
```

CSV format: a header row `station,celsius`, then one reading per line.

Output (one line): `n=<count> min=<min> max=<max> mean=<mean> unit=<unit>`
with values rounded to one decimal place. The default unit is Fahrenheit.

Exit codes: `0` success, `2` input error (missing file, bad row, no readings).

## Tests

```sh
PYTHONPATH=src python -m pytest -q
```

Licence: MIT.
