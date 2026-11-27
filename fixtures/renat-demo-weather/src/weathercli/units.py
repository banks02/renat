"""Unit conversion helpers."""

SUPPORTED_UNITS = ("celsius", "fahrenheit")


def c_to_f(value: float) -> float:
    """Convert degrees Celsius to degrees Fahrenheit."""
    return value * 9.0 / 5.0 + 32.0


def convert(value_c: float, unit: str) -> float:
    """Convert a Celsius reading to the requested unit."""
    if unit == "celsius":
        return value_c
    if unit == "fahrenheit":
        return c_to_f(value_c)
    raise ValueError(f"unsupported unit: {unit!r} (expected one of {SUPPORTED_UNITS})")
