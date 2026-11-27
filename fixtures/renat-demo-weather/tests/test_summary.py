import pytest

from weathercli import config
from weathercli.summary import InputError, format_summary, load_readings, summarise


def write_csv(tmp_path, body):
    path = tmp_path / "r.csv"
    path.write_text("station,celsius\n" + body, encoding="utf-8")
    return path


def test_default_unit_is_supported():
    assert config.DEFAULT_UNIT in ("celsius", "fahrenheit")


def test_summarise_default_unit_fahrenheit():
    stats = summarise([0.0, 10.0])
    assert stats == {"n": 2, "min": 32.0, "max": 50.0, "mean": 41.0, "unit": "fahrenheit"}


def test_load_and_format_celsius(tmp_path):
    path = write_csv(tmp_path, "a,1.0\nb,2.0\nc,4.5\n")
    line = format_summary(summarise(load_readings(path), "celsius"))
    assert line == "n=3 min=1.0 max=4.5 mean=2.5 unit=celsius"


def test_bad_row_raises(tmp_path):
    path = write_csv(tmp_path, "a,warm\n")
    with pytest.raises(InputError):
        load_readings(path)
