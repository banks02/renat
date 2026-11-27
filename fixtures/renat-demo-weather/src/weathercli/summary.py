"""Read a readings CSV and compute summary statistics."""
import csv

from weathercli.config import DECIMALS, DEFAULT_UNIT
from weathercli.units import celsius_to_fahrenheit, convert  # noqa: F401


class InputError(Exception):
    """Raised for unreadable or invalid input files."""


def load_readings(path):
    try:
        with open(path, newline="", encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
    except FileNotFoundError:
        raise InputError(f"file not found: {path}")
    values = []
    for lineno, row in enumerate(rows, start=2):
        try:
            values.append(float(row["celsius"]))
        except (KeyError, TypeError, ValueError):
            raise InputError(f"bad reading on line {lineno}")
    if not values:
        raise InputError("no readings")
    return values


def summarise(values_c, unit=DEFAULT_UNIT):
    converted = [convert(v, unit) for v in values_c]
    mean = sum(converted) / len(converted)
    return {
        "n": len(converted),
        "min": round(min(converted), DECIMALS),
        "max": round(max(converted), DECIMALS),
        "mean": round(mean, DECIMALS),
        "unit": unit,
    }


def format_summary(stats):
    return "n={n} min={min} max={max} mean={mean} unit={unit}".format(**stats)
