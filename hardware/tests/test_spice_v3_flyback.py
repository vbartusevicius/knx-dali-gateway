"""A7b: cycle-by-cycle LT8301 + Coilcraft TA7788-ALD BCM PSR proof.

The proof runs the deterministic cycle engine in
``hardware/scripts/lt8301_cycle.py`` - NOT ngspice.  The ngspice B-source
latch model could not converge the realistic 150 pF Coss commutation edge
("timestep too small", timestep=0 at the first SW ring, independent of
integration method and step cap).  The cycle engine computes every edge
analytically from circuit state: ON ramp through Lp+DCR, leakage ring into
Coss bounded by the real ZDC clamp (SMAJ16A + US1J), BCM demagnetisation
with the 430 kHz frequency clamp, per-cycle PSR plateau integration, and
FFM foldback / burst skip below the tON-MIN energy floor.  No injected
clock, no lumped 2.2 nF Coss.

Datasheet anchors (Analog Devices LT8301 Rev. A): see lt8301_cycle.py.

TA7788-ALD selected by lead decision 2026-12: documented REINFORCED
insulation (5000 Vrms 1-min hipot, 8 mm creepage/clearance, Coilcraft
Doc 1320), 6 mm tall inside the 12 mm T1 height budget.  The rated DALI
output was re-specified BECAUSE OF THE LEAD RATING CHANGE ONLY:
64 gear x 2 mA = 128 mA line -> supply guarantees >=160 mA, limiter
nominal ~166 mA (2x 30R 1%), max <=185 mA (~3.0 W) so full-load Ipk
~0.9 A stays under the 1.4 A/25 C Isat (hot ~1.0-1.15 A est.).

Required corners (all must hold):
  * VISO 15.5..19.5 V at VIN 18 / 24 / 32 V, load 0 / 17 / 160 / 185 mA
  * VISO never > 22.5 V, incl. no-load, cold start and load dump
  * SW node peak < 65 V switch abs max (leakage spike counted, ZDC clamp),
    also while D1 holds a surge on the input at 39.6 V
  * D_FLY reverse peak < 100 V
  * primary peak current <= 1.55 A max limit; overload peak incl. sense
    delay < 2.2 A overcurrent threshold at 25 C Isat (100 C corner: estimate, marginal
    - flagged as a bench gate, energy bounded)
"""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import lt8301_cycle as cyc


def test_engine_constants_match_circuit():
    """The engine's electrical constants must equal the values actually
    placed in dali_psu.py - guards the proof against BOM/value drift."""
    src = (Path(__file__).resolve().parents[1]
           / "circuits" / "blocks" / "dali_psu.py").read_text()
    for val, needle in (("140k", '"140k"'),
                        ("4k7", '"4k7"'), ("100u 25V", '"100u 25V"'),
                        ("30R", '"30R 1%"'), ("TA7788", '"TA7788-ALD"')):
        assert needle in src, f"{val} missing from dali_psu.py"
    assert "SMAJ16A" in src and "US1J" in src, "ZDC clamp removed?"
    assert abs(cyc.PLATEAU_TGT - 100e-6 * 140e3) < 1e-9
    assert abs(cyc.NPS - 1.0 / 1.25) < 1e-9
    assert cyc.LP == 25.0e-6 and cyc.LLK <= 0.6e-6
    assert cyc.COSS == 150.0e-12, "no lumped-Coss invention"


def test_datasheet_power_capability():
    """Available power at the MINIMUM 1.20 A peak limit.

    Lead re-rate (2026-12): the 185 mA limiter max draws ~3.2 W incl.
    preload; the min-limit corner at the full-load input minimum (20.4 V)
    must keep >= 15 % headroom."""
    p_required = 17.0 * 0.185 + 17.0 ** 2 / 4700.0     # I_lim max + preload
    p_204 = cyc.max_output_power(20.4)
    assert p_204 >= 1.15 * p_required, \
        f"margin {p_204 / p_required:.2f}x at 20.4 V min limit"
    p18 = cyc.max_output_power(18.0)
    assert 3.0 < p18 < 6.0, f"Pout(18V, Ipk_min) = {p18:.2f} W"
    assert cyc.max_output_power(24.0) > p18


def test_engine_vs_the_datasheet_application():
    """The data sheet's front page: 5 V out, 40 uH, 3:1, RFB 154k. It is
    rated 1.00 A from 24 V."""
    front = {"lp": 40e-6, "nps": 3.0, "plateau_tgt": 15.4, "vout_set": 5.0,
             "vd": 0.3, "eta": 0.86, "r_pre": -1, "isat": 2.5, "t_end": 8e-3}
    r = cyc.run(cyc.Corner(vin=24.0, rload=5.0 / 1.0, **front))
    assert abs(r.viso_avg - 5.0) / 5.0 < 0.10, f"engine Vout {r.viso_avg:.2f} V vs 5.0 V"
    assert r.fsw_last <= 430e3


def test_switch_survives_an_input_surge():
    """7.5 A into D1 (SMCJ30A: 36.8 V max breakdown, 48.4 V at 31 A). VIN stays
    below its 42 V limit and the clamp keeps SW below its 65 V limit."""
    vin = 36.8 + 7.5 * (48.4 - 36.8) / 31.0
    assert vin < 42.0
    r = cyc.run(cyc.Corner(vin=vin, rload=92.0, ipk_lim=1.55))
    assert r.sw_peak < 65.0, f"SW peak {r.sw_peak:.1f} V"


def test_transformer_meets_the_chip_s_minimum_inductance():
    """LT8301 Rev. A: LPRI >= tOFF(MIN)*NPS*(VOUT+VF)/ISW(MIN) and
    >= tON(MIN)*VIN(MAX)/ISW(MIN), with 450 ns and 170 ns."""
    worst = 0.95 * cyc.LP
    assert worst >= 450e-9 * cyc.PLATEAU_TGT / cyc.IPK_MIN
    assert worst >= cyc.TON_MIN * 32.0 / cyc.IPK_MIN


@pytest.mark.parametrize("vin", [18.0, 24.0, 32.0])
@pytest.mark.parametrize("rload,label",
                         [(None, "0mA"), (1000.0, "17mA"), (103.0, "165mA"),
                          (92.0, "185mA")])
def test_bcm_regulation(vin, rload, label):
    """BCM regulation at every line/load corner: VISO must land inside
    15.5..19.5 V and never exceed 22.5 V, with SW/diode/peak-current
    abs max respected."""
    r = cyc.run(cyc.Corner(vin=vin, rload=rload))
    assert 15.5 < r.viso_avg < 19.5, \
        f"VIN {vin} {label}: VISO {r.viso_avg:.2f} V"
    assert r.viso_min > 15.0, \
        f"VIN {vin} {label}: VISO dips to {r.viso_min:.2f} V"
    assert r.viso_max < 22.5, \
        f"VIN {vin} {label}: VISO overshoot {r.viso_max:.2f} V"
    assert r.sw_peak < 65.0, \
        f"VIN {vin} {label}: SW peak {r.sw_peak:.1f} V vs 65 V abs max"
    assert r.dfly_piv < 100.0, \
        f"D_FLY PIV {r.dfly_piv:.1f} V vs 100 V"
    assert r.ipk_max <= cyc.IPK_LIM + 1e-9, \
        f"Ipk {r.ipk_max:.2f} A exceeds the typ limit"
    if rload:
        iout = 17.0 / rload
        ipk_ss, _f_ss = cyc.steady_ipk(vin, iout)
        assert ipk_ss < 1.4, \
            f"VIN {vin} {label}: steady Ipk {ipk_ss:.2f} A vs T1 Isat 1.4 A"


def test_min_limit_still_regulates():
    """Worst-silicon corner: Ipk capped at the 1.20 A datasheet minimum.
    VISO may droop slightly but must stay in the 15.5 V DALI margin."""
    r = cyc.run(cyc.Corner(vin=18.0, rload=103.0, ipk_lim=1.20))
    assert r.ipk_max <= 1.20 + 1e-9
    assert r.viso_avg > 15.5, \
        f"min-limit corner collapsed to {r.viso_avg:.2f} V"


def test_max_limit_bounded_by_saturation():
    """Overload at the 1.55 A max-limit: the comparator sense delay rides
    the saturated inductance past the limit.  Bound: 25 C Isat -> peak <
    2.2 A overcurrent threshold.  100 C hot Isat (~1.0-1.15 A, ESTIMATE - ferrite Bsat
    falls ~22-30% from the 25 C point; Coilcraft publishes no L(T)) gives
    about 2.2 A, where the chip restarts its soft-start - bench gate."""
    r = cyc.run(cyc.Corner(vin=18.0, rload=62.0, ipk_lim=1.55))
    assert r.ipk_max <= 1.55 + 1e-9
    pk25 = cyc.overload_peak(32.0, 1.55, isat=1.4)
    assert pk25 < 2.2, f"25 C overload peak {pk25:.2f} A vs 2.2 A overcurrent threshold"
    pk100 = cyc.overload_peak(32.0, 1.55, isat=1.15)
    assert pk100 < 3.5, f"100 C est peak {pk100:.2f} A unbounded"


def test_cold_start_regulates():
    """From vo = 0 the converter soft-start-equivalent ramp must reach the
    regulation band without exceeding 22.5 V."""
    r = cyc.run(cyc.Corner(vin=24.0, rload=103.0, vo0=0.0, t_end=60e-3))
    assert 15.5 < r.viso_avg < 19.5
    assert r.viso_max < 22.5, f"cold-start overshoot {r.viso_max:.2f} V"


def test_load_dump_viso_bounded():
    """200 mA -> preload-only step while running: burst/FFM must bound
    VISO < 22.5 V through the dump."""
    c = cyc.Corner(vin=24.0, rload=92.0, t_end=2.0e-3)
    r = cyc.run(c)
    assert r.viso_max < 22.5, f"pre-dump overshoot {r.viso_max:.2f} V"
    # dump: continue from regulated Vo with the load removed
    vo_after = r.trace[-1][1] if r.trace else 17.0
    r2 = cyc.run(cyc.Corner(vin=24.0, rload=None, vo0=vo_after,
                            t_end=2.0e-3))
    assert r2.viso_max < 22.5, f"dump overshoot {r2.viso_max:.2f} V"
    assert r2.viso_min > 14.0, "rail collapsed after dump"


def test_demag_plateau_law():
    """PSR plateau law: plateau = NPS*(Vo+Vd) sits at IRFB*RFB=14.0 V
    above VIN during demag; over-drive bounded by the ZDC clamp."""
    r = cyc.run(cyc.Corner(vin=24.0, rload=150.0))
    plateau = cyc.NPS * (r.viso_avg + cyc.VD)
    assert 12.8 < plateau < 15.5, f"plateau {plateau:.2f} V vs ~14.0 V law"
    # SW over-drive above VIN = reflected plateau + clamped leakage spike
    assert r.sw_peak - 24.0 < 22.2, "leakage spike unbounded"
    assert r.viso_avg < 22.5


def test_min_load_ffm_bounded():
    """No-load energy floor: minimum pulses at foldback frequency must be
    swallowed by the 4k7 preload without VISO creeping past 22.5 V."""
    r = cyc.run(cyc.Corner(vin=32.0, rload=None, t_end=10e-3))
    assert r.viso_max < 22.5
    assert 15.5 < r.viso_avg < 19.5
