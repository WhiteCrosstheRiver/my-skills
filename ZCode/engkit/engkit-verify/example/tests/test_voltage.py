"""Run with python -m pytest -q tests from the RC example directory."""
from pathlib import Path
import sys
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "verification" / "F-001"))
from candidate import voltage


def test_initial_voltage_is_five_volts():
    assert float(voltage("0")) == 5.0


def test_voltage_drops_after_one_second():
    assert float(voltage("1")) == pytest.approx(1.8393972, abs=0.000002)


def test_discharge_approaches_zero_without_going_negative():
    assert 0 <= float(voltage("25")) < 1e-8
    assert float(voltage("5")) < float(voltage("1")) < float(voltage("0"))


@pytest.mark.parametrize("time", ["-1", "0.03"])
def test_rejects_negative_time_and_unsupported_intervals(time):
    with pytest.raises(ValueError):
        voltage(time)
