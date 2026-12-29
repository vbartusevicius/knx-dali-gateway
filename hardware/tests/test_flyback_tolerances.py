"""LM5180 + TA7788 supply with every part tolerance varied together.

Regulation limits and the current limit are TI datasheet minima and maxima
(SNVSB06D p6), resistors are 1 %, the transformer is Coilcraft Doc 1320. The
datasheet's 30 % inductance drop at Isat is an incremental inductance, so the
stored energy is integrated over the current. Estimates, to be measured on the
bench: efficiency 0.74..0.85 and a hot saturation current of 1.0..1.15 A.
"""

import random

import numpy as np

SAMPLES = 4000
RATED_OUTPUT_A = 0.160
SUPPLY_MIN_V, SUPPLY_MAX_V = 20.4, 32.0     # 24 V PSU - 15 % .. MDT 30 V supply + margin
VISO_MIN_V, VISO_MAX_V = 15.5, 19.5         # DALI supply window ahead of the series diode and limiter
PRELOAD_OHM = 4700.0
FMAX_HZ = 350e3
MIN_ON_S = 140e-9
TURN_ON_DELAY_S = 350e-9
KNEE = 1.0 / 0.43 ** (1 / 6)                # incremental L = 0.70 * Lp at Isat


def stage_power(vin, viso, limit_a, isat, lp, nps, diode_v, resistance, efficiency):
    """Primary peak currents up to the limit and the output power at each of them."""
    current = np.linspace(0.0, limit_a, 400)
    inductance = lp / (1.0 + (current / (isat * KNEE)) ** 6)

    def integral(values):
        return np.concatenate([[0.0], np.cumsum((values[1:] + values[:-1]) / 2 * np.diff(current))])

    on = np.maximum(integral(inductance / (vin - current * resistance)), MIN_ON_S)
    off = integral(inductance) / (nps * (viso + diode_v))
    period = np.maximum(on + off + TURN_ON_DELAY_S, 1.0 / FMAX_HZ)
    return integral(inductance * current) * efficiency / period


def unit(rng, extremes, isat_range):
    pick = (lambda low, high: rng.choice((low, high))) if extremes else rng.uniform
    nps, diode_v = 0.8 * pick(0.98, 1.02), pick(0.3, 0.6)
    viso = pick(1.191, 1.224) * 140.0 * pick(0.99, 1.01) / (12.1 * pick(0.99, 1.01)) / nps - diode_v
    power = stage_power(pick(SUPPLY_MIN_V, SUPPLY_MAX_V), viso, pick(1.23, 1.73), pick(*isat_range),
                        25e-6 * pick(0.95, 1.05), nps, diode_v, 0.865 * pick(1.0, 1.4), pick(0.74, 0.85))
    return viso, (power.max() - viso ** 2 / PRELOAD_OHM) / viso


def population(isat_range):
    rng = random.Random(1)
    return [unit(rng, k % 2 == 0, isat_range) for k in range(SAMPLES)]


def test_every_unit_delivers_the_rated_dali_current_when_hot():
    units = population((1.0, 1.15))
    weakest = min(current for _, current in units)
    print(f"\n  weakest unit {weakest * 1e3:.0f} mA")
    assert weakest >= RATED_OUTPUT_A


def test_every_unit_regulates_inside_the_dali_supply_window():
    volts = [viso for viso, _ in population((1.0, 1.4))]
    print(f"\n  VISO {min(volts):.2f}..{max(volts):.2f} V")
    assert min(volts) >= VISO_MIN_V
    assert max(volts) <= VISO_MAX_V


def test_sweep_catches_a_transformer_that_saturates_too_early():
    assert min(current for _, current in population((0.8, 0.8))) < RATED_OUTPUT_A
