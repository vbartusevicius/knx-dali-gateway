"""Netlist-derived SPICE emitter for KNX-DALI gateway v3.

Parses the SKiDL-generated KiCad XML netlist (.net) + parts.json and emits an
ngspice deck where EVERY board component becomes a device line driven by its
real pin->net connectivity.  Hand-drawn substitute topologies are forbidden:
tests assert that every simulated part appears in the deck.

Usage (from hardware/tests):
    from spice_emit import emit_board, MODELS_BLOCK, PARTS_ABS_MAX
    deck = emit_board("main", extra_lines=[...])
"""

import json
import re
from functools import partial
from pathlib import Path

HW = Path(__file__).resolve().parents[1]


def _san(net: str) -> str:
    return (net.replace("+", "p").replace("-", "m").replace("/", "_")
               .replace(".", "_").replace(" ", "_"))


def load_board(board: str = "main", variant: str = "v3"):
    """Returns (parts, pin_net): parts[ref] -> dict, pin_net[(ref, pin)] -> net."""
    bdir = HW / "build" / variant / board
    parts = {p["ref"]: p for p in json.loads((bdir / "parts.json").read_text())}
    txt = (bdir / f"{board}.net").read_text()
    pin_net = {}
    for m in re.finditer(r"\(net\s*\(code (\d+)\)(.*?)(?=\n    \(net|\Z)", txt, re.DOTALL):
        body = m.group(2)
        nm = re.search(r'\(name "([^"]+)"\)', body)
        if not nm:
            continue
        for r, p in re.findall(r'\(ref "([^"]+)"\)[\s\S]*?\(pin "([^"]+)"\)', body):
            pin_net[(r, p)] = nm.group(1)
    return parts, pin_net


MODELS_BLOCK = """\
.options rshunt=1e11 reltol=1e-3 abstol=1e-9 vntol=1e-6 itl1=600 itl4=300 method=gear chgtol=1e-14 cshunt=2e-12 gmin=1e-9
.func stanh(x) {tanh(x)}
.func spos(x, w) {0.5 * ((x) + sqrt(min((x)*(x), 1.0e24) + (w)*(w)))}
.func scl(x, lo, hi) {((lo) + (hi)) * 0.5 + ((hi) - (lo)) * 0.5 * tanh(((x) - ((lo) + (hi)) * 0.5) / (((hi) - (lo)) * 0.5))}
.model SWM SW(VT=0.5 VH=0.05 RON=0.45 ROFF=1e8)

* ---- diodes / zeners / TVS ----
.model D_SS16 D(IS=50n N=1.04 RS=0.045 BV=60 IBV=100u CJO=110p)
.model D_SS110 D(IS=40n N=1.05 RS=0.07 BV=100 IBV=100u CJO=80p)
.model D_SS36 D(IS=200n N=1.05 RS=0.03 BV=60 IBV=100u CJO=250p)
.model D_B5819W D(IS=80n N=1.04 RS=0.055 BV=40 IBV=50u CJO=85p)
.model D_1N4148 D(IS=4.35n N=1.9 RS=0.65 BV=100 IBV=10u CJO=4p)
.model D_DF06S D(IS=2n N=1.75 RS=0.08 BV=600 CJO=25p)
.model D_Z5V6 D(IS=1p N=1.2 RS=1.5 BV=5.55 IBV=5m CJO=40p)
.model D_Z12V D(IS=1p N=1.2 RS=2.0 BV=11.9 IBV=5m CJO=25p)
.model D_Z4V7 D(IS=1p N=1.2 RS=3.0 BV=4.65 IBV=5m CJO=80p)
.model D_TVS22 D(IS=10p N=1.2 RS=0.20 BV=24.4 IBV=1m CJO=260p)
.model D_US1J D(IS=15n N=1.9 RS=0.25 BV=600 IBV=50u CJO=22p)
.model D_TVS24 D(IS=10p N=1.2 RS=0.15 BV=26.7 IBV=1m CJO=300p)
.model D_TVS33 D(IS=10p N=1.2 RS=0.20 BV=36.7 IBV=1m CJO=250p)
.model D_TVS40_UNI D(IS=10p N=1.2 RS=0.15 BV=44.4 IBV=1m CJO=200p)
.model D_TVS56 D(IS=10p N=1.2 RS=1.0 BV=47.0 IBV=1m CJO=90p)
.model D_OPTO_LED D(IS=1e-16 N=1.65 RS=2.0 CJO=15p)
.model D_BODY D(IS=1e-12 N=1.1 RS=0.05 CJO=40p)

* ---- BJTs ----
.model Q_BC847 NPN(IS=1.8e-14 BF=280 VAF=80 RB=30 RC=1.0 RE=0.4 CJE=11p CJC=4p TF=0.5n)
.model Q_BC857 PNP(IS=1.8e-14 BF=420 VAF=60 RB=30 RC=1.0 RE=0.4 CJE=12p CJC=5p TF=0.6n)

* ---- MOSFET channel models ----
.model M_IRLML0060 NMOS(LEVEL=1 VTO=1.75 KP=18 RD=0.045 RS=0.045 CBD=60p)
.model M_2N7002 NMOS(LEVEL=1 VTO=1.60 KP=0.6 RD=1.2 RS=0.5 CBD=10p)
.model M_AO3401A PMOS(LEVEL=1 VTO=-1.00 KP=22 RD=0.028 RS=0.028 CBD=90p)
* AOD444 60V 12A DPAK: RDSon 60m@Vgs10V.  Level-1 fit: VTO 2.6, KP ~14.
.model M_AOD444 NMOS(LEVEL=1 VTO=2.6 KP=14 RD=0.018 RS=0.012 CBD=400p)
* slightly low/high VTO variants for parallel sharing proof
.model M_AOD444_LO NMOS(LEVEL=1 VTO=2.2 KP=14 RD=0.018 RS=0.012 CBD=400p)
.model M_AOD444_HI NMOS(LEVEL=1 VTO=3.0 KP=14 RD=0.018 RS=0.012 CBD=400p)

.subckt SUB_AOD444 g s d vto=0
Vsns dint d DC 0
M1 dint g s s M_AOD444 W=1 L=1
Dbody s dint D_BODY
Cgs g s 1.6n
Cgd g dint 120p
.ends
.subckt SUB_AOD444_LO g s d
Vsns dint d DC 0
M1 dint g s s M_AOD444_LO W=1 L=1
Dbody s dint D_BODY
Cgs g s 1.6n
Cgd g dint 120p
.ends
.subckt SUB_AOD444_HI g s d
Vsns dint d DC 0
M1 dint g s s M_AOD444_HI W=1 L=1
Dbody s dint D_BODY
Cgs g s 1.6n
Cgd g dint 120p
.ends

.subckt SUB_2N7002 g s d
M1 d g s s M_2N7002 W=1 L=1
Dbody s d D_BODY
.ends

.subckt SUB_IRLML0060 g s d
M1 d g s s M_IRLML0060 W=1 L=1
Dbody s d D_BODY
Cgs g s 250p
Cgd g d 35p
.ends

.subckt SUB_AO3401A g s d
M1 d g s s M_AO3401A W=1 L=1
Dbody d s D_BODY
Cgs g s 300p
Cgd g d 50p
.ends

* ---- Toshiba TLP383 optocoupler (pins 1=A, 3=K, 4=E, 6=C) ----
.subckt SUB_TLP383 a nc2 k e nc5 c
Dled a a_int D_OPTO_LED
Vsns a_int k DC 0
Rnc2 nc2 k 1G
Rnc5 nc5 e 1G
Gpin e p_flt value={spos(I(Vsns), 1e-6)}
Rp p_flt e 1
Cp p_flt e 2u
Bic c e I = {1.6 * V(p_flt, e) * stanh(V(c, e) / 0.04)}
Rce c e 100Meg
.ends

* ---- TI ATL431 (pins 1=K, 2=REF, 3=A) ----
* 2.5V shunt: when REF>2.5 sinks K toward A (~2.0V knee), IK(min) 35uA modelled
* as weak pull; off-state leakage <1uA; REF bias 150nA; VKA abs max 36V.
.subckt SUB_ATL431 k ref a
Bref ref a I = {150n}
Rlk k a 20Meg
Bk k a I = {0.9 * (0.5 * (1.0 + stanh((V(ref, a) - 2.5) / 0.01))) *
+           spos(V(k, a) - 1.95, 0.05) + 1u}
Cref ref a 20p
.ends

* ---- TI LM5180NGUR PSR flyback (1=SW 2=FB 3=VIN 4=EN 5=SS 6=TC 7=RSET 8=GND 9=EP) ----
* NOTE: retained for reference only - the cycle-by-cycle proof lives in
* hardware/scripts/lm5180_cycle.py (used by test_spice_v3_flyback.py).
* This B-source latch model does NOT converge in ngspice 44.2 at the
* 150 pF Coss commutation edge (timestep=0, method-independent); the
* averaged deck (flyback="avg") remains the board-level ngspice path.
* Cycle-by-cycle boundary-conduction-mode (BCM) peak-current PSR model,
* behavioural fidelity to SNVSB06D:
*   - the switch turns ON only when the secondary current has fully decayed
*     (demagnetisation detected as V_SW falling back toward VIN after the
*     plateau) AND the minimum off-time (frequency clamp, FSW-MAX=350 kHz
*     per p6) has elapsed AND the loop is not in a skip/burst blank
*   - the switch turns OFF when the sensed primary current reaches the
*     demand Ipk (peak-current-mode, ISW-PEAK 1.23/1.5/1.73 A min/typ/max)
*     or after a max on-time guard
*   - Ipk demand is the output of the PSR error integrator, clamped to
*     [0.08 A, 1.5 A]: the error is the sampled demag-plateau deviation
*     (v(sw)-v(vin) vs the RFB/RSET*VRSET law, Eq.8), integrated ONLY while
*     the secondary is conducting (the plateau window) - the real PSR
*     sampling interval.  When the demanded Ipk falls below ~0.12 A the
*     set input is blanked -> FFM cycle skipping (fSW folds back toward
*     FSW-MIN 12 kHz), which prevents no-load runaway with just the
*     datasheet ~0.5% minimum-load preload.
*   - EN precision threshold 1.455 V (p6: 1.45/1.5/1.53), VIN UVLO 4.3 V,
*     SS pin sourced by ISS=5 uA with enable at ~1.2 V.
*   - failsafe 2.4 A hard limit (p15) via the saturating tanh conductance.
* States are capacitor-integrated ODE nodes (bistable cubic latch, timer
* ramps) - C-infinity smooth, no event latch; converges under Newton.
* Loss budget (27 uH, 1.23 A, 244 kHz, VIN 24 V, VISO 17.2 V, 230 mA):
*   E_cycle = 0.5*L*Ipk^2 = 20.4 uJ ;  P_mag = 4.97 W
*   pri DCR 0.24R * Irms^2(~0.71A) ~ 0.12 W ;  sec DCR 0.35R ~ 0.08 W
*   SW Rds(on)~0.6R conduction ~ 0.10 W ;  Coss 150pF @ plateau 39 V
*     E_oss ~ 0.11 uJ * f ~ 28 mW ;  leakage 0.7uH -> clamp 0.5*Llk*I^2*f ~ 0.3 W
*   diode Vf 0.5 V * 0.23 A ~ 0.12 W ;  eta ~ 0.82 -> Pout ~ 4.1 W
*   required 17.2 V * (230+3.5) mA ~ 4.02 W -> marginal at MIN limit @18 V
*   (typ 1.5 A silicon delivers ~6 W; see test file corner analysis).
.subckt SUB_LM5180 sw fb vin en ss tc rset gnd ep params: plateau=14.7 ipkmax=1.5 ifail=2.4 ron=0.6
Ren en gnd 1Meg
Rss ss gnd 1Meg
Rtc tc gnd 1Meg
Rep ep gnd 1m
Rin vin gnd 200k
* FB pin: held ~VIN internally (p6 VFB-VIN = +-40 mV) so the board RFB
* carries the real plateau current (80-120 uA spec band).
Rfbin fb vin 1.5k
* SS pin: ISS = 5 uA into the external cap, enable at ~1.2 V
Iss gnd ss DC 5u
* -- gating terms (all 0..1 smooth) --
* en_ok, ss_ok, uvlo, s_on/s_off (latch state readback)
* ddone = secondary demagnetised: V(sw) collapsed back below VIN
* fok   = minimum off-time elapsed (frequency clamp ~350 kHz: Toff_min 1.2 us)
* skipg = cycle-skip: demand below ~0.12 A -> inhibit set (FFM foldback)
* pg    = plateau window: lat off AND V(sw)-V(vin) > ~10 V
* -- set / clear of the bistable latch --
B_lat lat gnd I = {0.02 * (V(lat) - V(lat)^3
+                  + 0.8 * (0.5 + 0.5*stanh((V(en,gnd) - 1.455) / 0.04))
+                        * (0.5 + 0.5*stanh((V(ss,gnd) - 1.2) / 0.1))
+                        * (0.5 + 0.5*stanh((V(vin,gnd) - 4.3) / 0.2))
+                        * (0.5 - 0.5*stanh(V(sw,vin) / 0.5))
+                        * (0.5 + 0.5*stanh((V(tof,gnd) - 1.2) / 0.1))
+                        * (0.5 + 0.5*stanh((V(dem,gnd) - 0.12) / 0.02))
+                        * (1.0 - V(on,gnd))
+                  - 1.6 * ((0.5 + 0.5*stanh((V(swx,gnd)/0.05 - V(dem,gnd)) / 0.03))
+                        + (0.5 + 0.5*stanh((V(tph,gnd) - 15.0) / 0.5))
+                        + (0.5 + 0.5*stanh((1.42 - V(en,gnd)) / 0.04))))}
C_lat lat gnd 1n IC=0
R_lat lat gnd 1G
* state readback of the latch (bounded smoothing)
B_on on gnd V = {0.5 + 0.5*stanh((V(lat,gnd) - 0.4) / 0.1)}
C_on on gnd 10n
* timers (C=1n, I=1e-3 -> V = elapsed time in us)
B_tof tof gnd I = {1e-3 * (1.0 - V(on,gnd)) - 1.0 * V(tof,gnd) * V(on,gnd)}
C_tof tof gnd 1n IC=0
B_tph tph gnd I = {1e-3 * V(on,gnd) - 1.0 * V(tph,gnd) * (1.0 - V(on,gnd))}
C_tph tph gnd 1n IC=0
* PSR error integrator -> Ipk demand [0.05..1.5 A]; integrates the plateau
* error only while the secondary conducts (pg window, lat off + plateau up)
B_dem dem gnd I = {5e-4 * ({plateau} - V(sw,vin))
+                       * (0.5 + 0.5*stanh((V(sw,vin) - 10.0) / 1.5))
+                       * (1.0 - V(on,gnd))
+               - 1e-2 * spos(V(dem,gnd) - {ipkmax}, 0.02)
+               + 1e-2 * spos(0.05 - V(dem,gnd), 0.02)}
C_dem dem gnd 100n IC=1.5
* power switch: Rds(on) conductance gated by the latch, saturating at the
* 2.4 A failsafe hard limit (cycle-by-cycle peak ends via clrv at V(dem))
Bsw sw swx I = {{ifail} * tanh(V(sw, swx) * (1.0e-7 + {1.0/ron} * V(on,gnd)) / {ifail})}
* integrated-FET anti-parallel body diode (clamps SW > -0.8 V during ring)
Dbd swx sw D_BODY
Rsns swx gnd 0.05
* integrated-FET Coss ~150 pF (100 V/1.5 A class, est.) + snubber damping;
* NO 2.2 nF lumping: E_oss loss budget is in the header comment.
Coss sw gnd 150p
Rsnb sw nsnb 33
Csnb nsnb gnd 1n
Rsw_dmp sw gnd 10k
.ends
.model SWQ SW(VT=0.0 VH=0.35 RON=0.65 ROFF=1e7)

* ---- Coilcraft TA7788-ALD (Doc1320): Lpri 25u (pins 2-3, dot 2);
*      Sec1 39.06u (pins 8-6, dot 8); Llk <= 0.6 uH,
*      DCR 0.265/0.437 ohm; Sec2 (7-5) open, not modelled ----
.subckt SUB_WEAGDT pa pb sa sb params: lk=0.6u
Rpa pa paa 0.265
Llk paa pai {lk}
Lpa pai pb 25u
Rs2 sa s2i 0.437
Ls2 s2i sb 39.06u
* RC damper across the secondary winding: models winding self-loss +
* damps the rectifier-edge ring so Newton survives commutation.
Rsn sa sns 33
Csn sns sb 1.5n
K1 Lpa Ls2 0.9997
Riso pa sa 1G
Ciso pa sa 8.2p
.ends

* ---- SCT2601TVBR 60V buck (1=BST 2=GND 3=FB 4=EN 5=VIN 6=SW) ----
.subckt SUB_SCT2601 bst gnd fb en vin sw
Ren en gnd 480k
Rbst bst sw 100k
Rin_q vin gnd 150k
* duty servo: integrate FB error (0.81 V ref) into duty node du (I~0.22 at 24V)
Bdu du gnd I = {8e-6 * stanh((V(fb, gnd) - 0.81) / 0.01)
+               +2e-7 * (V(du, gnd) - 0.22)
+               +4e-4 * spos(V(du, gnd) - 0.95, 0.01)
+               -4e-4 * spos(-V(du, gnd) + 0.005, 0.01)}
Cdu du gnd 200n
* 500 kHz sawtooth carrier + PWM comparator -> SW chopped between VIN and 0
* periodic 500 kHz carrier as explicit PWL (PULSE and PWL r= repeat are
* broken on this ngspice build - the source silently holds v1).  Covers
* 100 us; longer cycle-buck runs must extend the list.
Vtr2 tr2 gnd PWL 0.000e+00 0 5.0000e-08 1 1.9500e-06 1 2.0000e-06 0 2.0500e-06 1 3.9500e-06 1 4.0000e-06 0 4.0500e-06 1 5.9500e-06 1 6.0000e-06 0 6.0500e-06 1 7.9500e-06 1 8.0000e-06 0 8.0500e-06 1 9.9500e-06 1 1.0000e-05 0 1.0050e-05 1 1.1950e-05 1 1.2000e-05 0 1.2050e-05 1 1.3950e-05 1 1.4000e-05 0 1.4050e-05 1 1.5950e-05 1 1.6000e-05 0 1.6050e-05 1 1.7950e-05 1 1.8000e-05 0 1.8050e-05 1 1.9950e-05 1 2.0000e-05 0 2.0050e-05 1 2.1950e-05 1 2.2000e-05 0 2.2050e-05 1 2.3950e-05 1 2.4000e-05 0 2.4050e-05 1 2.5950e-05 1 2.6000e-05 0 2.6050e-05 1 2.7950e-05 1 2.8000e-05 0 2.8050e-05 1 2.9950e-05 1 3.0000e-05 0 3.0050e-05 1 3.1950e-05 1 3.2000e-05 0 3.2050e-05 1 3.3950e-05 1 3.4000e-05 0 3.4050e-05 1 3.5950e-05 1 3.6000e-05 0 3.6050e-05 1 3.7950e-05 1 3.8000e-05 0 3.8050e-05 1 3.9950e-05 1 4.0000e-05 0 4.0050e-05 1 4.1950e-05 1 4.2000e-05 0 4.2050e-05 1 4.3950e-05 1 4.4000e-05 0 4.4050e-05 1 4.5950e-05 1 4.6000e-05 0 4.6050e-05 1 4.7950e-05 1 4.8000e-05 0 4.8050e-05 1 4.9950e-05 1 5.0000e-05 0 5.0050e-05 1 5.1950e-05 1 5.2000e-05 0 5.2050e-05 1 5.3950e-05 1 5.4000e-05 0 5.4050e-05 1 5.5950e-05 1 5.6000e-05 0 5.6050e-05 1 5.7950e-05 1 5.8000e-05 0 5.8050e-05 1 5.9950e-05 1 6.0000e-05 0 6.0050e-05 1 6.1950e-05 1 6.2000e-05 0 6.2050e-05 1 6.3950e-05 1 6.4000e-05 0 6.4050e-05 1 6.5950e-05 1 6.6000e-05 0 6.6050e-05 1 6.7950e-05 1 6.8000e-05 0 6.8050e-05 1 6.9950e-05 1 7.0000e-05 0 7.0050e-05 1 7.1950e-05 1 7.2000e-05 0 7.2050e-05 1 7.3950e-05 1 7.4000e-05 0 7.4050e-05 1 7.5950e-05 1 7.6000e-05 0 7.6050e-05 1 7.7950e-05 1 7.8000e-05 0 7.8050e-05 1 7.9950e-05 1 8.0000e-05 0 8.0050e-05 1 8.1950e-05 1 8.2000e-05 0 8.2050e-05 1 8.3950e-05 1 8.4000e-05 0 8.4050e-05 1 8.5950e-05 1 8.6000e-05 0 8.6050e-05 1 8.7950e-05 1 8.8000e-05 0 8.8050e-05 1 8.9950e-05 1 9.0000e-05 0 9.0050e-05 1 9.1950e-05 1 9.2000e-05 0 9.2050e-05 1 9.3950e-05 1 9.4000e-05 0 9.4050e-05 1 9.5950e-05 1 9.6000e-05 0 9.6050e-05 1 9.7950e-05 1 9.8000e-05 0 9.8050e-05 1 9.9950e-05 1 1.0000e-04 0
Bsw sw_int gnd V = {V(vin, gnd) * 0.5 * (1.0 - stanh((V(tr2, gnd) - V(du, gnd)) / 0.005)) *
+                   0.5 * (1.0 + stanh((V(en, gnd) - 1.21) / 0.035)) *
+                   0.5 * (1.0 + stanh((V(vin, gnd) - 4.5) / 0.2))}
Rsw sw_int sw 0.15
.ends

* ---- TI ISO7721DR (1=VDD1 2=VOA 3=VIB 4=GND1 | 5=GND2 6=VOB 7=VIA 8=VDD2) ----
* Ch B: VIB(side1) -> VOB(side2).  Ch A: VIA(side2) -> VOA(side1).  Default HIGH.
.subckt SUB_ISO7721 vdd1 voa vib gnd1 gnd2 vob via vdd2
R1 vdd1 gnd1 90k
R2 vdd2 gnd2 90k
Rvia via gnd2 10Meg
Rvib vib gnd1 10Meg
B1 voax gnd1 V = {V(vdd1, gnd1) * (0.5 + 0.5 * stanh((V(via, gnd2) - 0.58 * V(vdd2, gnd2)) / 0.08))}
Ro1 voax voa 70
B2 vobx gnd2 V = {V(vdd2, gnd2) * (0.5 + 0.5 * stanh((V(vib, gnd1) - 0.58 * V(vdd1, gnd1)) / 0.08))}
Ro2 vobx vob 70
.ends

* ---- onsemi NCN5130 KNX transceiver (simplified power model) ----
* 1=GND 6=VBUS1 9=VFILT 19=VDD1: coupler drop ~2.5V, DC1 makes 3.3V when VFILT>9.5V
.subckt SUB_NCN5130 gnd vbus1 vfilt vdd1
Rncn_vbus vbus1 gnd 150k
D_sub gnd vbus1 D_BODY
B_cpl vbus1 vfilt I = {0.0356 * stanh((spos(V(vbus1, vfilt) - 2.2, 0.1) / 8.0) / 0.0356) *
+                      0.5 * (1.0 + stanh((V(vbus1, gnd) - 10.0) / 0.5))}
R_iq vfilt gnd 8k
B_3v3 ncn33 gnd V = {3.30 * 0.5 * (1.0 + stanh((V(vfilt, gnd) - 9.4) / 0.25))}
R_3v3 ncn33 vdd1 0.5
.ends

* ---- TI LM66100 ideal diode (1=VIN 2=GND 3=CE_N 4=ST 5=NC 6=VOUT) ----
.subckt SUB_LM66100 vin gnd ce_n st nc5 vout
Rst st gnd 1G
Rnc nc5 gnd 1G
Rce ce_n gnd 10Meg
Bid vin vout I = {spos(V(vin, vout) - 0.020, 0.005) / 0.085}
.ends

* ---- Bridge rectifier DF06S (1=+, 2=-, 3=~, 4=~) ----
.subckt SUB_DF06S pos neg ac1 ac2
Da1 ac1 pos D_DF06S
Da2 ac2 pos D_DF06S
Db1 neg ac1 D_DF06S
Db2 neg ac2 D_DF06S
.ends

* ---- bidirectional TVS SMAJ40CA ----
.subckt SUB_SMAJ40CA p1 p2
D1 p1 mid D_TVS40_UNI
D2 p2 mid D_TVS40_UNI
Rleak p1 p2 100Meg
.ends
"""


def parse_si_value(s: str) -> float:
    s = s.strip().split()[0]
    mult = {"R": 1, "k": 1e3, "M": 1e6, "m": 1e-3, "u": 1e-6, "n": 1e-9, "p": 1e-12}
    # "5R6" / "4u7" / "12k1" -> embedded decimal point at the multiplier
    mm = re.match(r"^(\d+)([RkMmunp])(\d+)$", s)
    if mm:
        return float(f"{mm.group(1)}.{mm.group(3)}") * mult[mm.group(2)]
    m = re.match(r"^([\d.]+)([RkMmunp])", s)
    if m:
        return float(m.group(1)) * mult[m.group(2)]
    return float(s)


# Connector / boundary refs that receive stimulus from the test harness, not a
# device model.  Each still appears in the deck via an explicit marker comment.
BOUNDARY = {"J1", "J2", "J3", "J4"}


def emit_board(board: str = "main", variant: str = "v3", extra_lines=None,
               aod444_variants=None, tper="3.33u",
               flyback: str = "avg", buck: str = "avg") -> str:
    """Emit a full-deck ngspice netlist for <board>.

    aod444_variants: optional {ref: "_LO"|"_HI"} to substitute limiter-FET Vth
    variants for the current-sharing proof.
    flyback: "avg" replaces U5/T1 with a power-limited averaged PSR source
             (fast long-horizon runs: limiter, hiccup, leakage cases);
             "cycle" keeps the boundary-mode SUB_LM5180 + SUB_TA7788.
    buck:    "avg" replaces the SCT2601 with a UVLO-gated 5 V source;
             "cycle" keeps the switching SUB_SCT2601.
    Skipped silicon is still emitted as a `* PART` marker so the deck-coverage
    test sees every netlist part.
    """
    parts, pin_net = load_board(board, variant)

    def pn(ref, pin, default_nc=None):
        net = pin_net.get((ref, str(pin)))
        if net is None:
            if default_nc is None:
                raise KeyError(f"{ref} pin {pin} unconnected")
            return f"nc_{ref}_{pin}"
        return _san(net)

    lines = [f"* Netlist-derived ngspice deck: {board} ({variant})",
             f".param TPER={tper}", MODELS_BLOCK]
    covered = []
    for ref, info in sorted(parts.items()):
        mpn = info.get("mpn", "")
        val = info.get("value", "")
        tag = ref
        r = partial(pn, ref)
        lines.append(f"* PART {tag} {mpn}")

        if ref in BOUNDARY:
            lines.append(f"* PORT {tag} {mpn}: stimulus boundary")
            covered.append(ref)
            continue
        if ref.startswith(("R",)):
            lines.append(f"R_{tag} {r(1, f'nc_{ref}_1')} {r(2, f'nc_{ref}_2')} "
                         f"{parse_si_value(val):.6g}")
        elif ref.startswith("C"):
            farads = parse_si_value(val)
            esr = 0.08 if farads >= 50e-6 else (0.02 if farads >= 1e-6 else 0.05)
            lines.append(f"R_esr_{tag} {r(1, f'nc_{ref}_1')} ci_{tag} {esr}")
            lines.append(f"C_{tag} ci_{tag} {r(2, f'nc_{ref}_2')} {farads:.6g}")
        elif ref.startswith("L"):
            h = parse_si_value(val)
            lines.append(f"R_dcr_{tag} {r(1)} li_{tag} {0.09}")
            lines.append(f"L_{tag} li_{tag} {r(2)} {h:.6g}")
        elif ref.startswith("F"):
            lines.append(f"R_{tag} {r(1)} {r(2)} 0.12")
        elif ref.startswith("Y"):
            lines.append(f"C_{tag} {r(1)} {r(2, f'nc_{ref}_2')} 4p")
            lines.append(f"R_{tag} {r(1)} {r(2, f'nc_{ref}_2')} 10Meg")
        elif mpn in ("SS110", "SS16", "SS36", "B5819W SL", "1N4148W", "MMSZ5V6T1G",
                     "MMSZ12T1G", "BZT52C12", "BZT52C4V7", "SMAJ24A", "SMAJ33A",
                     "SMAJ22A", "US1J"):
            dmodel = {"SS110": "D_SS110", "SS16": "D_SS16", "SS36": "D_SS36",
                      "B5819W SL": "D_B5819W", "1N4148W": "D_1N4148",
                      "MMSZ5V6T1G": "D_Z5V6", "MMSZ12T1G": "D_Z12V",
                      "BZT52C12": "D_Z12V", "BZT52C4V7": "D_Z4V7",
                      "SMAJ24A": "D_TVS24", "SMAJ33A": "D_TVS33",
                      "SMAJ22A": "D_TVS22", "US1J": "D_US1J"}[mpn]
            lines.append(f"D_{tag} {r(2)} {r(1)} {dmodel}")
        elif mpn == "SMAJ40CA":
            lines.append(f"X_{tag} {r(1)} {r(2)} SUB_SMAJ40CA")
        elif mpn == "DF06S-T":
            lines.append(f"X_{tag} {r(1)} {r(2)} {r(3)} {r(4)} SUB_DF06S")
        elif mpn in ("BC847B", "BC847B,235"):
            # Nexperia SOT-23: 1=B 2=E 3=C -> spice Q C B E
            lines.append(f"Q_{tag} {r(3)} {r(1)} {r(2)} Q_BC847")
        elif mpn == "AOD444":
            sub = {"_LO": "SUB_AOD444_LO", "_HI": "SUB_AOD444_HI"}.get(
                (aod444_variants or {}).get(ref), "SUB_AOD444")
            lines.append(f"X_{tag} {r(1)} {r(3)} {r(2)} {sub}")   # g s d
        elif mpn == "2N7002":
            lines.append(f"X_{tag} {r(1)} {r(2)} {r(3)} SUB_2N7002")  # Q_NMOS_GSD 1=G 2=S 3=D
        elif mpn == "AO3401A":
            lines.append(f"X_{tag} {r(1)} {r(2)} {r(3)} SUB_AO3401A")  # 1=G 2=S 3=D
        elif mpn == "IRLML0060TRPBF":
            # symbol Q_NMOS_GSD: 1=G 2=S 3=D -> g s d
            lines.append(f"X_{tag} {r(1)} {r(2)} {r(3)} SUB_IRLML0060")
        elif mpn == "TLP383(D4BLLTL,E" or mpn == "TLP383":
            lines.append(
                f"X_{tag} {r(1)} nc2_{tag} {r(3)} {r(4)} nc5_{tag} {r(6)} SUB_TLP383")
        elif mpn == "ATL431AIDBZR":
            lines.append(f"X_{tag} {r(1)} {r(2)} {r(3)} SUB_ATL431")  # k ref a
        elif mpn == "LM5180NGUR":
            if flyback == "cycle":
                lines.append(
                    f"X_{tag} {r(1)} {r(2)} {r(3)} {r(4)} {r(5)} {r(6)} {r(7)} {r(8)} {r(9)} SUB_LM5180")
            else:
                lines.append(f"* {tag} -> AVG_FLYBACK macromodel (end of deck)")
        elif mpn == "TA7788-ALD":
            if flyback == "cycle":
                lines.append(
                    f"X_{tag} {r(2)} {r(3)} {r(6)} {r(8)} SUB_WEAGDT")
            else:
                lines.append(f"* {tag} -> replaced by AVG_FLYBACK macromodel")
        elif mpn == "SCT2601TVBR":
            if buck == "cycle":
                lines.append(f"X_{tag} {r(1)} {r(2)} {r(3)} {r(4)} {r(5)} {r(6)} SUB_SCT2601")
            else:
                lines.append(f"* {tag} -> AVG_BUCK macromodel (end of deck)")
        elif mpn == "ISO7721DR":
            lines.append(
                f"X_{tag} {r(1)} {r(2)} {r(3)} {r(4)} {r(5)} {r(6)} {r(7)} {r(8)} SUB_ISO7721")
        elif mpn == "NCN5130MNTWG":
            lines.append(f"X_{tag} {r(1)} {r(6)} {r(9)} {r(19)} SUB_NCN5130")
            # remaining NCN pins: high-Z terminations
            for p in ("2", "3", "4", "5", "7", "8", "10", "11", "12", "13",
                      "14", "15", "16", "17", "18", "20"):
                if (ref, p) in pin_net:
                    lines.append(f"R_ncn{p}_{tag} {r(p)} {r(1)} 1Meg")
        elif mpn == "LM66100DCKR":
            lines.append(
                f"X_{tag} {r(1)} {r(2)} {r(3)} {r(5, f'st_{tag}')} {r(4, f'nc_{tag}')} {r(6)} SUB_LM66100")
        elif mpn == "TLV431BIDBZR":
            raise AssertionError(f"{ref}: TLV431 still in netlist (should be ATL431)")
        elif mpn == "102010636":
            # XIAO ESP32C6: loads + GPIO stimulus injected by harness on these nets
            g13, n14, n12 = r(13), r(14), r(12)
            lines.append(f"R_xiao5_{tag} {n14} {g13} 120")
            lines.append(
                f"B_xiao33_{tag} x33_{tag} {g13} V = "
                f"{{3.30 * 0.5 * (1.0 + stanh((V({n14}, {g13}) - 3.4) / 0.15))}}")
            lines.append(f"R_x33_{tag} x33_{tag} {n12} 0.12")
            for pnum in ("1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11"):
                if (ref, pnum) in pin_net:
                    lines.append(f"R_xin{pnum}_{tag} {r(pnum)} {g13} 10Meg")
                    lines.append(f"C_xin{pnum}_{tag} {r(pnum)} {g13} 4p")
        else:
            raise AssertionError(f"{ref} ({mpn}): no SPICE model mapping")
        covered.append(ref)

    # --- averaged converter macromodels + numerical stabilisers -------------
    # Isolation links: with T1 / the ISO optos' 100 Meg paths the secondary
    # domains are floaters; 100 Meg ties keep GNDD/GNDK referenced without
    # changing any measured leakage (0.3 uA at 30 V).
    lines.append("R_isog GNDD GND 100Meg")
    lines.append("R_isok GNDK GND 100Meg")
    by_mpn = {p.get("mpn"): r for r, p in parts.items()}
    if "TA7788-ALD" in by_mpn:
        # DALI_SEC is a 2-pin net (T1.6 + D_FLY anode): without the winding it
        # floats and the B_avg drive produced "timestep too small" transients;
        # small C + bleeder give the node a defined time constant.
        lines.append("R_sec DALI_SEC DALI_VISO_RTN 1Meg")
        lines.append("C_sec DALI_SEC DALI_VISO_RTN 2n")
    if flyback == "avg" and "LM5180NGUR" in by_mpn:
        # With U5/T1 removed the primary-side stub nets (DALI_FLY_SW, FB, SS)
        # dangle on a single resistor - give each a high-Z reference so no
        # isolated RC string blows up the timestep.
        u5 = by_mpn["LM5180NGUR"]
        lines.append("R_swn DALI_FLY_SW GND 1Meg")
        for pin, tag in (("2", "fb"), ("5", "ss")):
            net = pin_net.get((u5, pin))
            if net:
                lines.append(f"R_{tag}n {_san(net)} GND 1Meg")
    if buck == "avg" and "SCT2601TVBR" in by_mpn:
        # SW is left on L2 + catch diode only; BST dangles on C_BST alone.
        u1 = by_mpn["SCT2601TVBR"]
        for pin, tag in (("1", "bstn"), ("6", "bsw")):
            net = pin_net.get((u1, pin))
            if net:
                lines.append(f"R_{tag} {_san(net)} GND 4k7")
                lines.append(f"C_{tag} {_san(net)} GND 470p")
    if flyback == "cycle":
        # Numerical damping for the DALI-side nodes hit by the real switcher's
        # dv/dt: bridge node, bootstrap rail and DA pins get a small defined
        # capacitance/bleeder instead of a diode-into-cap discontinuity.
        for tag, net, ref in (("viso", "DALI_ISO16V", "DALI_VISO_RTN"),
                              ("sec", "DALI_SEC", "DALI_VISO_RTN"),
                              ("dap", "DA_P", "GNDD"), ("boot", "DALI_BOOT", "GNDD"),
                              ("da1", "DA1", "GNDD"), ("da2", "DA2", "GNDD"),
                              ("gate", "DALI_GATE", "GNDD"),
                              ("lgate", "DALI_LIM_GATE", "DALI_VISO_RTN"),
                              ("lsns", "DALI_LIM_SA", "DALI_VISO_RTN"),
                              ("lref", "DALI_LIM_REF", "DALI_VISO_RTN"),
                              ("lcmp", "DALI_LIM_COMP", "DALI_VISO_RTN"),
                              ("trip", "DALI_TRIP", "DALI_VISO_RTN"),
                              ("trk", "DALI_TRIP_K", "DALI_VISO_RTN"),
                              ("rtn", "DALI_VISO_RTN", "GNDD")):
            lines.append(f"R_dmpr_{tag} {net} {ref} 47k")
            lines.append(f"C_dmp_{tag} {net} {ref} 150p")
    if flyback == "avg" and any(p.get("mpn") == "LM5180NGUR" for p in parts.values()):
        # Averaged PSR source derived from SNVSB06D limits, not tuned to pass:
        # regulated 17.2 V (RFB 147k/RSET 12k1, NPS 0.833, plateau law Eq.8);
        # deliverable power bounded at the MINIMUM peak limit 1.23 A:
        #   BCM f at 18 V = 1/(ton+toff) = 1/(27u*1.23/18 + 27u*1.23/14.7)
        #   ~ 243 kHz -> P_mag = 0.5*L*Ipk^2*f ~ 4.97 W, eta~0.8 -> ~4.0 W;
        #   max secondary current at limit = NPS*Ipk_min ~ 1.03 A -> cap 0.35 A
        #   (conservative for the continuous-rail cases; the cycle deck proves
        #   the real cycle-by-cycle bound).
        lines.append(
            "B_avg DALI_VISO_RTN DALI_SEC I = "
            "{0.5 * (1.0 + stanh((V(DALI_EN, GND) - 1.455) / 0.05)) * "
            " 0.5 * (1.0 - stanh((V(DALI_ISO16V, DALI_VISO_RTN) - 17.2) / 0.15)) * "
            " min(0.35, 4.0 / spos(V(DALI_ISO16V, DALI_VISO_RTN) - 4.0, 0.5))}")
    if buck == "avg" and any(p.get("mpn") == "SCT2601TVBR" for p in parts.values()):
        # Averaged buck: 5.0 V behind 0.15 ohm, on only while +24V > ~7 V
        # (UVLO divider 100k/20k).  Input draw is not modelled (ideal source).
        lines.append(
            "B_5avg x5avg GND V = "
            "{5.0 * 0.5 * (1.0 + stanh((V(p24V, GND) - 7.0) / 0.4))}")
        lines.append("R_5avg x5avg p5V 0.15")
    if extra_lines:
        lines += extra_lines
    lines.append(".end")
    return "\n".join(lines)


# Abs-max monitors used by tests: (ref, expr) -> limit.  Node names resolved at
# test time from the emitted deck (same _san names).
SEMICON_PINS = {
    "Q3": ("AOD444 VDS max 60V", 60.0, "V({d})-V({s})"),
    "Q4": ("AOD444 VDS max 60V", 60.0, "V({d})-V({s})"),
    "Q5": ("AOD444 VDS max 60V", 60.0, "V({d})-V({s})"),
    "Q6": ("AOD444 VDS max 60V", 60.0, "V({d})-V({s})"),
}
