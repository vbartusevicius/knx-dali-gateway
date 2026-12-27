# Assembly notes — KNX-DALI Gateway v3 — 2026-12-27

v3 has **no JP1** (removed with the v2-era AUX/REM3 topology — see
`hardware/circuits/variants/v3/main.py`). The DALI flyback supply is
controlled in firmware via `DALI_EN` (`LM5180` EN, U5 pin 4).

**First power-up is firmware-gated:** with an unprogrammed MCU the
`DALI_EN` pin floats low, so the flyback stays off — but a sustained
`DA1`/`DA2` short while the supply runs still needs the limiter:
expect `~166 mA` into a hard short (2 x 2.5 V / 30 Ohm ATL431 limiter),
then LM5180 hiccup. Do not leave a short on the bus longer than the
hiccup soak check (bench E17).

**USB safety:** never plug USB-C while KNX or DALI field wiring is
connected unless a verified USB galvanic isolator (`>= 2.5 kV`) is used
— the UART crosses an `ISO7721DR` functional (`3000 Vrms`, SOIC-8 D)
barrier and SAVEB a `TLP383`, but the USB shell ties to SELV-SYS GND.
