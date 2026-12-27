"""The cascaded-line model against closed forms, and the drawn pads it is applied to."""

import math

import numpy as np
import pytest

from agentpic.electro_optic import C_M_PER_S, modulation_response
from agentpic.frequency_response import bandwidth_hz, line_response


def sections(*rows):
    """Each row: length (m), impedance (ohm), loss (Np/m), microwave index, weight, group index."""
    return [np.array(column, dtype=float) for column in zip(*rows, strict=True)]


def respond(frequency, rows, **ends):
    length, z, loss, index, weight, group = sections(*rows)
    gamma = loss + 2j * math.pi * frequency * index / C_M_PER_S
    return line_response(frequency, length, z, gamma, weight, group, **ends)


@pytest.mark.parametrize("frequency", [1e9, 20e9, 67e9, 110e9])
def test_a_matched_uniform_line_equals_the_closed_form(frequency):
    result = respond(frequency, [(0.01, 50, 60, 1.85, 1, 2.2)])
    expected = modulation_response(frequency, 0.01, 60, 1.85 - 2.2)
    assert result["modulation"] == pytest.approx(expected, rel=1e-9)
    assert result["reflection"] == pytest.approx(0, abs=1e-12)
    assert result["transmission"] == pytest.approx(math.exp(-0.6), rel=1e-9)


def test_cutting_a_line_into_pieces_changes_nothing():
    whole = respond(40e9, [(0.01, 42, 50, 1.9, 1, 2.2)], load_ohm=60)
    pieces = [(length, 42, 50, 1.9, 1, 2.2) for length in (0.001, 0.0045, 0.0005, 0.004)]
    cut = respond(40e9, pieces, load_ohm=60)
    assert cut == pytest.approx(whole, rel=1e-9)


def test_lossless_sections_conserve_power():
    rows = [(0.0003, 74, 0, 1.9, 1, 2.1), (0.005, 47, 0, 2.0, 1, 2.1), (0.0003, 60, 0, 1.9, 1, 2.1)]
    for frequency in (5e9, 33e9, 90e9):
        r = respond(frequency, rows)
        assert r["reflection"] ** 2 + r["transmission"] ** 2 == pytest.approx(1, rel=1e-9)
        assert r["reflection"] > 0.001


def test_mismatched_ends_agree_with_direct_integration_of_the_standing_wave():
    f, length, z, loss, n, group, load = 35e9, 0.008, 44.0, 40.0, 1.9, 2.2, 70.0
    omega = 2 * math.pi * f
    gamma = loss + 1j * omega * n / C_M_PER_S
    at_load, at_source = (load - z) / (load + z), (50 - z) / (50 + z)
    x = np.linspace(0, length, 200001)
    round_trip = at_load * np.exp(-2 * gamma * length)
    volts = z / (z + 50) * (np.exp(-gamma * x) + round_trip * np.exp(gamma * x))
    volts = volts / (1 - at_source * round_trip)
    phase = np.trapezoid(volts * np.exp(1j * omega * group * x / C_M_PER_S), x)
    expected = abs(phase) / (length * load / (50 + load))
    found = respond(f, [(length, z, loss, n, 1, group)], load_ohm=load)["modulation"]
    assert found == pytest.approx(expected, rel=1e-6)


def test_response_starts_at_one_for_any_termination():
    rows = [(0.0003, 74, 0, 1.9, 0.1, 2.1), (0.01, 47, 0, 2.0, 1, 2.1)]
    for load in (40, 50, 65):
        assert respond(1e3, rows, load_ohm=load)["modulation"] == pytest.approx(1, abs=1e-6)


def test_bandwidth_is_the_first_crossing_and_absent_when_never_crossed():
    f = np.arange(1, 101) * 1e9
    falling = 10 ** (-0.1 * f / 1e9 / 20)
    assert bandwidth_hz(f, falling) == pytest.approx(30e9, rel=1e-6)
    assert bandwidth_hz(f[:20], falling[:20]) is None
