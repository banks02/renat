import pytest

from weathercli.units import c_to_f, convert


def test_c_to_f_freezing_and_boiling():
    assert c_to_f(0) == 32.0
    assert c_to_f(100) == 212.0


def test_convert_celsius_is_identity():
    assert convert(21.5, "celsius") == 21.5


def test_convert_rejects_unknown_unit():
    with pytest.raises(ValueError):
        convert(1.0, "kelvin")
