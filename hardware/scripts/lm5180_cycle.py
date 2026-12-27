"""Deterministic cycle-by-cycle LM5180 + Coilcraft TA7788-ALD BCM/PSR engine.

Replaces the ngspice B-source latch model (Newton could not converge the
150 pF Coss commutation edge - timestep=0 at the first ring, independent of
integration method).  Every edge is computed analytically from circuit
state; nothing here is an injected clock or a lumped-Coss invention:

  ON phase     : i_pri ramps 0 -> Ipk(demand) through Lp + DCR.
  Turn-off     : leakage energy 0.5*Llk*Ipk^2 rings into Coss (150 pF); the
                 board ZDC clamp (SMAJ22A + US1J, ~35 V stack) bounds SW.
  Demag        : secondary peak NPS*Ipk decays linearly; BCM set condition
                 is demagnetisation end AND min-off-time (350 kHz clamp).
  PSR          : plateau NPS*(Vo+Vd) is sampled each cycle and integrated
                 into Ipk demand toward plateau target VRSET*RFB/RSET.
  FFM/foldback : demand below the tON-MIN energy floor fires minimum
                 pulses at foldback frequency (9-12 kHz band); further
                 demand -> pulses skipped (burst) while Vo decays.

Datasheet anchors (TI SNVSB06D, Rev. May 2020):
  p6  : ISW-PEAK 1.23/1.5/1.73 A min/typ/max; failsafe 2.4 A (p15)
  p6  : FSW 12 kHz min / 350 kHz max; tON-MIN 140 ns; EN 1.45/1.5/1.53 V
  p6  : VRSET 1.191/1.21/1.224 V at RSET = 12.1 k (fixed)
  p12 : variable-frequency peak-current mode, BCM, 350 kHz clamp
  p15 : ~9 kHz foldback under overload; failsafe hiccup at 2.4 A
  Eq.8: VOUT = VRSET*(RFB/RSET)/NPS - VD

Transformer (Coilcraft TA7788-ALD, Doc 1320 - LEAD DECISION 2026-12):
  Lp 25 uH +/-5%, ratio 1:1.25:0.75 (NPS = 0.8, Sec2 open), Isat 1.4 A
  typ at 30% L drop / 25 C, Llk <= 0.6 uH, DCRmax 0.265/0.437 ohm,
  5000 Vrms, reinforced, 8 mm creepage, -40..+125 C, 10x17x6 mm.
  Rated output re-specified: >=160 mA guaranteed, ~166 mA nominal limit,
  <=185 mA max (~3.0 W) so full-load Ipk ~0.9 A < hot Isat.
  Hot Isat ~1.0-1.15 A at 100 C is an ESTIMATE (ferrite Bsat falls
  ~0.4%/C from the 25 C/30%-drop point; Coilcraft publishes no L(T)
  curve for TA7788 - bench/thermal gate).

Loss model (hand budget, W at 24 V / 170 mA out ~ 2.9 W):
  primary DCR   Ipk_rms^2*0.265    ~0.04
  secondary DCR Is_rms^2*0.437     ~0.10
  D_FLY         Vd*Is_avg          ~0.08
  switch Rds    Ipk_rms^2*0.6      ~0.10
  Coss+ring     0.5*Coss*Vsw^2*f   ~0.02
  ZDC clamp     0.5*Llk*Ipk^2*f    ~0.10
  bias/quiescent ~0.02 -> eta ~ 0.82 at full load
"""
from __future__ import annotations

from dataclasses import dataclass, field

# ---- datasheet / BOM constants (single source, cited above) ----
LP = 25.0e-6          # magnetizing inductance, H (TA7788-ALD)
NPS = 1.0 / 1.25      # NP/NS turns ratio (Sec1; Sec2 0.75 tap open)
LLK = 0.6e-6          # primary leakage, H
DCR_P = 0.265         # primary winding, ohm (max, 25 C)
DCR_S = 0.437         # secondary winding, ohm (max, 25 C)
COSS = 150.0e-12      # integrated-FET Coss estimate (replaces 2.2 nF lump)
RDS_ON = 0.6          # LM5180 switch Rds(on), ohm
VD = 0.45             # SS110 forward drop at ~0.5 A plateau
C_OUT = 100.0e-6      # C_ISO bulk
R_PRE = 4700.0        # preload
VRSET = 1.21          # RSET reference voltage
RSET = 12.1e3
RFB = 140.0e3
PLATEAU_TGT = VRSET * (RFB / RSET)      # = 14.0 V
IPK_LIM = 1.5         # typ peak limit (corners: 1.23 / 1.73)
IPK_FAILSAFE = 2.4    # hard failsafe clamp
FFM_FRac = 5.0        # FFM minimum peak = ILIM/5 (SNVSB06D p12)
ISAT = 1.4            # TA7788 Isat: 30% L drop, 25 C (Doc 1320)
ISAT_KNEE = 1.0 / 0.43 ** (1.0 / 6.0)   # knee so L(Isat) = 0.70 * LP
T_SENSE = 100.0e-9    # est. peak-current comparator+sense delay (conservative)
TON_MIN = 140.0e-9
FMAX = 350.0e3
FMIN = 9.0e3          # overload foldback floor
VZDC = 22.0 + 1.0     # SMAJ22A clamp + US1J drop, above VIN
EN_HI = 1.455         # EN rising threshold, typ
ETA = 0.80            # aggregate transfer efficiency into VISO


@dataclass
class Corner:
    vin: float
    rload: float | None = None  # ohm across VISO-RTN (None = preload only)
    ipk_lim: float = IPK_LIM
    t_end: float = 4.0e-3
    en: bool = True
    vo0: float | None = None   # None -> start near regulation; 0 -> cold start
    # overrides for cross-validation against other LM5180 designs
    lp: float | None = None
    nps: float | None = None
    plateau_tgt: float | None = None
    vout_set: float | None = None   # regulated output V (engine: VISO=17.2)
    vd: float | None = None
    eta: float | None = None
    r_pre: float | None = None     # None -> use module R_PRE; -1 -> no preload
    isat: float | None = None


@dataclass
class Result:
    cycles: int = 0
    viso_avg: float = 0.0
    viso_min: float = 1e9
    viso_max: float = 0.0
    sw_peak: float = 0.0
    dfly_piv: float = 0.0
    ipk_max: float = 0.0
    fsw_last: float = 0.0
    trace: list = field(default_factory=list)


def _l_eff(ipk: float, isat: float = ISAT) -> float:
    """Saturation knee calibrated to the datasheet Isat point: L = 0.70*LP
    at ipk = isat (TA7788: 30% drop at 1.4 A, 25 C), steeper above.
    For the hot corner pass isat ~ 1.0-1.15 A (estimate, see header)."""
    return LP / (1.0 + (ipk / (isat * ISAT_KNEE)) ** 6)


def _on_time(ipk: float, vin: float, isat: float = ISAT) -> float:
    """Exact ramp through DCR on the effective (saturated) inductance."""
    r = DCR_P + RDS_ON
    l = _l_eff(ipk, isat)
    x = 1.0 - ipk * r / vin
    if x <= 0.0:
        return 1e9
    return -l / r * __import__("math").log(x)


def run(c: Corner) -> Result:
    import math
    lp = c.lp or LP
    nps = c.nps or NPS
    vd = VD if c.vd is None else c.vd
    eta = ETA if c.eta is None else c.eta
    isat = c.isat or ISAT
    r_pre = R_PRE if c.r_pre is None else (1e12 if c.r_pre < 0 else c.r_pre)
    plateau_tgt = c.plateau_tgt if c.plateau_tgt is not None else PLATEAU_TGT
    v_set = c.vout_set if c.vout_set is not None else (plateau_tgt / NPS - VD * 0.9)
    l_eff = lambda i: lp / (1.0 + (i / (isat * ISAT_KNEE)) ** 6)
    on_time = lambda i: (-l_eff(i) / (DCR_P + RDS_ON)
                         * math.log(max(1.0 - i * (DCR_P + RDS_ON) / c.vin, 1e-9)))

    res = Result()
    vo = v_set if c.vo0 is None else c.vo0
    dem = c.ipk_lim                     # Ipk demand integrator (starts at limit)
    t = 0.0
    # measurement window = last 45% of run (settled)
    t_meas0 = c.t_end * 0.55
    acc, n_acc = 0.0, 0

    while t < c.t_end:
        if not c.en:
            break
        # ---- PSR: clip demand into [0, ipk_lim]; failsafe bounds raw ----
        ipk = min(max(dem, 0.0), c.ipk_lim)
        ipk = min(ipk, IPK_FAILSAFE)
        # FFM floor: minimum peak = ILIM/5 (datasheet p12); tON-MIN also binds
        ipk_min = max(TON_MIN * c.vin / lp, c.ipk_lim / FFM_FRac)
        plateau = nps * (vo + vd)
        burst_skip = dem < ipk_min and plateau >= plateau_tgt - 0.15

        if burst_skip:
            # burst idle: foldback-rate dead time while Vo decays on load
            dt_idle = 1.0 / FMIN
            il0 = (vo / c.rload if c.rload else 0.0) + vo / r_pre
            vo += -il0 * dt_idle / C_OUT
            # PSR integrator keeps pulling demand down while over target
            dem += 0.6 * (plateau_tgt - plateau)
            t += dt_idle
            res.fsw_last = FMIN
            if t > t_meas0:
                acc += vo
                n_acc += 1
                res.viso_min = min(res.viso_min, vo)
            res.viso_max = max(res.viso_max, vo)
            res.trace.append((t, vo, 0.0, FMIN))
            continue

        ipk = max(ipk, ipk_min)
        res.ipk_max = max(res.ipk_max, ipk)

        # ---- ON phase ----
        ton = max(on_time(ipk), TON_MIN)

        # ---- turn-off: SW spike = reflected + leakage ring, ZDC-capped ----
        v_reflected = nps * (vo + vd)
        ring_v = ipk * math.sqrt(LLK / COSS)
        sw_pk = c.vin + min(v_reflected + ring_v, VZDC + v_reflected)
        res.sw_peak = max(res.sw_peak, sw_pk)
        res.dfly_piv = max(res.dfly_piv, vo + c.vin / nps)

        # ---- demag: charge delivered to output ----
        l = l_eff(ipk)
        is2_pk = ipk * nps
        toff = l * ipk / (nps * (vo + vd))           # BCM demagnetisation
        e_in = 0.5 * l * ipk * ipk * eta             # magnetising energy out
        q_out = e_in / max(vo + vd, 1.0)

        # ---- cycle timing: BCM + 350 kHz clamp ----
        t_cyc = max(ton + toff, 1.0 / FMAX)
        res.fsw_last = 1.0 / t_cyc

        # ---- output update (trapezoid on load) ----
        il = (vo / c.rload if c.rload else 0.0) + vo / r_pre
        dvo = (q_out - il * t_cyc) / C_OUT
        vo += dvo

        # ---- PSR integrator (sampled plateau) ----
        plateau = nps * (vo + vd)
        dem += 0.6 * (plateau_tgt - plateau)
        dem = min(max(dem, 0.0), IPK_FAILSAFE)

        t += t_cyc
        res.cycles += 1
        if t > t_meas0:
            acc += vo
            n_acc += 1
            res.viso_min = min(res.viso_min, vo)
        res.viso_max = max(res.viso_max, vo)
        res.trace.append((t, vo, ipk, res.fsw_last))

    res.viso_avg = acc / max(n_acc, 1)
    if res.viso_min == 1e9:
        res.viso_min = vo
    res.viso_max = max(res.viso_max, vo)
    return res


# Power available at the minimum peak limit, worst case VIN = 18 V
# (datasheet p38 capability sanity, ~450 mA at 24 V / 12 Vout reference):
def max_output_power(vin: float, ipk: float = 1.23, vout: float = 17.0,
                     isat: float = ISAT) -> float:
    ton = _on_time(ipk, vin)
    l_eff = _l_eff(ipk, isat)
    toff = l_eff * ipk / (NPS * (vout + VD))
    f = 1.0 / max(ton + toff, 1.0 / FMAX)
    return 0.5 * l_eff * ipk * ipk * f * ETA


def overload_peak(vin: float, i_lim: float = 1.73, isat: float = ISAT,
                  t_sense: float = T_SENSE) -> float:
    """Worst-case peak after the current limit trips: the magnetizing ramp
    keeps rising for t_sense (comparator + blanking delay) through the
    saturated effective inductance.  di = vin * t / L_eff(i_lim).
    Returns the estimated true peak before the 2.4 A failsafe can act."""
    l = _l_eff(i_lim, isat)
    return i_lim + vin * t_sense / l


def steady_ipk(vin: float, iout: float, vout: float = 17.0,
               isat: float = ISAT) -> tuple[float, float]:
    """Analytic steady-state BCM peak current for a given load: smallest
    Ipk whose per-cycle energy at the BCM period (350 kHz clamped)
    delivers the output power.  The PSR demand integrator in run() has a
    limit cycle; this is the reference number for margin reporting."""
    p = vout * iout + vout * vout / R_PRE
    for i in range(10, 300):
        ipk = i / 100.0
        l = _l_eff(ipk, isat)
        ton = _on_time(ipk, vin, isat)
        toff = l * ipk / (NPS * (vout + VD))
        f = 1.0 / max(ton + toff, 1.0 / FMAX)
        if 0.5 * l * ipk * ipk * ETA * f >= p:
            return ipk, f
    return 3.0, 0.0
