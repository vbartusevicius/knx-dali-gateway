# knx-dali-gateway v3 (main+ui) — function-trace audit evidence
Snapshot /tmp/gate/snap/knx-dali-gateway, releases/v3 boards. No git in snapshot.

## BOARD-KILLER: D6 DF06S pin mapping
LCSC C460867 datasheet (Diodes DF06S-T, hosted at datasheet.lcsc.com dc841807…pdf):
pin1="+", pin2="~", pin3="−", pin4="~". Diodes DF005S–DF10S datasheet DS17001 says the same.
Board: pad1=DA_P(+), pad2=GNDD, pad3=DA1, pad4=DA2 → GNDD sits on an AC pin, DA1 on the "−" pin.
KiCad symbol Diode_Bridge:DF06S numbers pins 1+,2−,3~,4~ (PCBKit mirror of kicad-symbols),
so the symbol/footprint pairing is internally consistent but does NOT match the physical DFS lead
assignment → "−" output lands on DA1, AC lead gets GNDD.
Consequences: JP1 internal supply: sw_in→DA1=pin3(−rail), GNDD→DA2=pin4(AC). The pin3→pin4 diode
then shorts the internal 15 V supply (through Q1 limiter ~180 mA), DA_P≈GNDD−0.7 V → DALI dead.
External bus: works only for the polarity DA2>DA1; reversed polarity shorts the bus via pin3→pin4 diode.
Fix: symbol pins must be 1=+,2=~,3=−,4=~ (edit symbol or add DF06S-DFS symbol) and re-route pads 2/3.
Same bug applies to v2 main if it uses Diode_Bridge:DF06S + Diode_Bridge_Vishay_DFS.

## D6 pad coords (unrotated): 1(-4.37,+2.55)=+, 2(-4.37,-2.55)=~, 3(+4.37,-2.55)=−, 4(+4.37,+2.55)=~

## Verified pad→net (released .kicad_pcb) vs datasheet
- U1 NCN5130 (onsemi ncn5130-d.pdf Fig.2/Fig.12): 1 VSSA,2 VBUS2=GND,3 TXO→R3 27Ω→KNX_P_PROT,
  4 CCP←C1 47n,5 CAV→C3 100n,6 VBUS1=KNX_P_PROT,7 CEQ1,8 CEQ2 (C2 220n),9 VFILT,10 V20V=VFILT,
  11 VDD2MV=3V3,12 VDD2MC NC,13 VDD2 NC,14 VSS2,15 VSW2 NC (DC2 unused),16 VIN=VFILT,17 VSW1→L1 220µ,
  18 VSS1,19 VDD1=3V3_TRX (22µF),20 VDD1M→1Ω sense,21 XCLKC=GND,22 TRIG NC,23 MODE1 GND,24 MODE2 GND,
  25 TREQ GND,26 UC1 GND,27 SDI/RXD→N$4→R9 1k→MCU TX,28 SDO/TXD→MCU RX,29 UC2 GND,30 VDDD,31 VSSD,
  32 XCLK NC,33 XSEL GND,34/35 XTAL 16MHz+2×33p,36 SAVEB+R2 10k→3V3_TRX,37 RESETB NC,38 FANIN→10k→GND,
  39 ANAOUT NC,40 VDDA,EPAD GND. Mode: all strap pins GND → 9-bit UART 19200 (datasheet p26).
  FANIN R6=10k → coupler limit 39.6–47.0 mA typ (datasheet p7; comment "40mA" approx).
- Q1 MJD45H11 (onsemi mjd45h11-d.pdf: "1.Base 2.Collector 3.Emitter", tab=C): pad1 B=N$9, pad2 C=DALI_SUPPLY_SW,
  pad3 E=N$8→R12 3R3→DALI_ISO15V. Correct. PC@TA25=1.75 W.
- Q2 BC857 (1B,2E,3C): 1=N$8,2=DALI_ISO15V,3=N$9 — limiter topology correct.
- Q3 IRLML0060 (1G,2S,3D): G=DALI_GATE,S=DALI_SENSE(R18 2Ω→GNDD),D=DA_P ✓. Q4 BC847 1B=DALI_SENSE,
  2E=GNDD,3C=DALI_GATE → ~300 mA fault clamp ✓.
- U5 TX opto TLP383 (1A,3K,4E,6C): 1→N$10→R14 330R→DALI_TX, 3=GND, 4=DALI_GATE_SW,6=DALI_BOOT ✓.
- U6 RX opto: 1=N$11→D10 zener 5V6→DA_P,3=RX_LIM_IN(Q5/Q6/R20 680R limiter ~0.9 mA),4=GND,6=DALI_RX+R21 4k7→+3V3 ✓.
- U4 supply-off opto: 1=N$5→R10 330R→DALI_SUPPLY_OFF,3=GND,4=N$7(CTRL)+D5 5V6→GNDA,6=N$6→R11 10k→AUX_P ✓.
- U3 REM3-2415S/A/CTRL (recom REM3.pdf: 1=CTRL,2=−Vin,22/23=+Vin,14=+Vout,16=−Vout): board identical ✓.
- U9 TMR 2411 SIP8: 1=GNDA(−Vin),2=AUX_P(+Vin),3=Remote NC(on),6=+Vout=+5V_AUX,7=GND(−Vout) ✓
  (tmr2.pdf: 24 V models 18–36 V, 5 V 400 mA, surge 50 V/100 ms).
- U7 LM66100 SC70-6 (1 VIN,2 GND,3 CE,4 ST,5 NC,6 VOUT): 1=+5V,2=GND,3=CE→+5V_XIAO(=VOUT),6=+5V_XIAO:
  CE-on-VOUT always-on RCB per datasheet §8.3.2 ✓; 1.5 A max.
- U10 TLV803M: 1 GND,2 RESET→CORE_AUX_GOOD,3 VCC→+5V_AUX (4.38 V threshold) ✓.
- Q10 2N7002 (1G2S3D): G=CORE_AUX_GOOD,S=GND,D=CORE_PFET_G; R25 10k gate→+5V; R24 100k pull-up→+5V_AUX ✓.
- Q9 AO3401A (1G2S3D): S=+5V,D=+5V_AUX — body diode AUX→rail only ✓.
- D11 B5819W SOD-123: pin1=K=+5V, pin2=A=+5V_BUCK → OR-diode buck→rail ✓.
- D6 pads: see BOARD-KILLER above.
- J4(main)/J1(ui) FPC: pads 1..8 = +3V3,GND,BTN_LADDER,LED_DATA,+5V,SDA,SCL,GND both; connector
  C48532769 = dual-contact ("Double-Sided Contacts, Top and Bottom Entry" — kinghelm.net product page).
  Both footprints rot −90 on F.Cu; pin1 = highest enc_y on both (perpendicular main & parallel ui):
  +enc_z leg → 1 fold → +enc_x through slot into J1 mouth; zero net twist → pin1→pin1 for Type A OR B.
- J2 OLED: pads 1..14 = C2P,C2N,C1P,C1N,+3V3(VBAT),NC,GND,+3V3(VDD),RES,SCL,SDA,IREF(470k),VCOMH,VOUT
  — matches JLX12864OLED-S096W official manual (jlxlcd.cn PDF): 1 C2P,2 C2N,3 C1P,4 C1N,5 VBAT(→VDD),
  6 VBREF(NC),7 VSS,8 VDD,9 RES#,10 SCL,11 SDA,12 IREF(390k; we use 470k=dimmer),13 VCOMH,14 VCC.
- U8 XIAO pins 1..14 = D0..D10,3V3,GND,5V(+5V_XIAO) matches Board.hpp constexpr map.
- U2 SCT2400 TSOT23-6: 1 BST,2 GND,3 FB(div 51k/…),4 EN(100k/10k UVLO ~13.5 V),5 VIN=VFILT,6 SW→L2 4.7µH ✓ (assumed std TSOT23-6 buck pinout; SCT2400TVBR datasheet not fetched — see UNKNOWN).
- J1 KNX: 1=KNX_P,2=GND; D2 SS16 A=KNX_P,K=KNX_P_PROT; D1 SMAJ40CA bidir ✓.
- F1 1812L110/33: Vmax=33 V at 32 V AUX (97%); D3 SS16 series anti-reverse; D4 SMAJ33A V_BR 36.7–40.6,
  V_C 53.3 V@Ipp vs REM3/TMR 50 V abs max → over-abs-max at high surge current.
- DRC (drc.json): main 90 viol/0 err/0 unconn, ui 29/0/0, panel 132/0/0.

## Power truth table (+5V rail)
AUX only: U10 RESET→Q10 on→Q9 on: +5V_AUX(5.0)→rail; D11 off (buck sees 4.7<5.0). ✓
KNX only: +5V_AUX=0→U10 low→Q10 off→Q9 gate=+5V→off; D11 feeds rail at ~4.65 V. ✓
Both: AUX wins; buck idles behind D11. USB only: U7 RCB blocks →+5V; XIAO only. ✓
USB+AUX/KNX: U7 blocks USB back-feed; XIAO schottky protects VBUS. ✓
Back-feed rail→AUX only possible in 4.38–4.7 V window with Q9 still on — TMR absorbs (reg, not sink) — benign.

## Budgets
TMR 2411 400 mA vs worst case: XIAO ~100–200 mA avg (TX peaks ≈400–500 mA @3V3→same @5V LDO),
3×WS2812-MINI ~18–60 mA each, OLED ~15 mA. Peak > 400 mA → relies on C23 100 µF + XIAO caps → RISK brownout.
KNX-only: coupler limit ~44 mA@~28 V → ~1.1 W → ~200 mA @5V: modem-sleep OK, WiFi TX bursts RISK.
DALI limiter: I=0.6/3R3≈180 mA; sustained short → Q1 P≈15 V×0.18≈2.7 W > DPAK 1.75 W @TA25 → burns
(REM3 SCP threshold above 182 mA → no rescue). TX low ≈ 2×Vf+0.5 V ≈2.5–3 V <4.5 V ✓ (after D6 fix).
TLP383 toff ≈30 µs @RL=4k7 IF=1.6 mA vs 417 µs half-bit → ~7–10 % skew, RISK at 1 mA LED.
