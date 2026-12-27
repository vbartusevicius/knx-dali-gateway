# DALI bus-supply controller (`gateway/src/device/DaliSupplyController.*`)

One firmware image serves v2 (REM3, `GPIO1` HIGH = off) and v3 (LM5180 flyback,
`GPIO1` HIGH = enable, hardware default off). `DaliSupplyController` is a pure,
natively tested state machine that decides when the internal supply may run;
`KnxDevice` maps the output `SupplyPin` to the GPIO and feeds the bus level read
through the existing RX opto (no extra hardware).

## Variant identification (`net_cfg.hardware_variant` / `"hardware_variant"` in the JSON API)

`0 = auto` (default), `2 = v2`, `3 = v3`. Auto is safe by construction: while the
variant is unresolved the pin is only ever **released** (Hi-Z) or driven to the
level that is *off* on the candidate variant — a wrong guess can never energise a
supply into an already-powered bus.

- Boot, pin released, bus **low** ≥ 32 ms: only possible on v3 (v2's REM3 defaults
  ON with an open CTRL). Probe HIGH (v3-on / v2-off) then LOW (v2-on / v3-off),
  150 ms each; the level that raises the bus resolves the variant. Neither → SHORT
  (resolved v3: `DriveHigh`, which is OFF on a misdetected v2 — retries stay safe).
- Boot, pin released, bus **high**: v2 default-on rail *or* an external supply —
  indistinguishable and both same-polarity powered → `External`, pin stays released.
- `force off` (ETS/Web `internal_dali_psu_enabled = false`): supply never enabled.
  There is deliberately no "force on".

## States

```text
                bus high (200 ms window, traffic tolerated)
        ┌───────────────────────────────────────────────┐
        │                                               ▼
   OBSERVE ──low>32ms──► RESOLVE-H → RESOLVE-L ──► STARTUP ──bus high──► INTERNAL
        ▲                    │(auto, 150 ms each)      │              │   │
        │                    └──── neither rises ──────┴── no high in │   │
        │                                                   150 ms  │   │ bus low >80 ms
        │                                                           ▼   ▼
        │                       EXTERNAL ◄── bus high ──── DECAY(100ms)► CLASSIFY
        │                          ▲                          │
        └── bus low >500ms ────────┴───────────────────── low ┴─► SHORT-BACKOFF
        (external lost)                                              │ 1/2/5/10/30 s
        INTERNAL ──probe (≤10 ms off, only while bus quiet)──► high→EXTERNAL
                                                                     low→STARTUP
```

- `traffic_low_ms = 32 ms`: longer than any legal low (24-bit device frame
  ~10.4 ms + collision break ≥ 22·Te = 9.17 ms, IEC 62386-101) and far below
  the 80 ms short-trip.
- `startup_ms = 150 ms` **(est.)**: the hardware doc gives no LM5180 start-up
  figure; conservative for SS = 100 nF.
- `probe_off_ms = 10 ms`: bound by `hardware/docs/v3-power-redesign.md` §6c
  (C_ISO droop). Conservative vs the IEC 62386-101 bus power-down tolerance —
  the exact IEC limit was not available to quote, so the probe is kept an
  order of magnitude below any gear reset threshold.
- `external_loss_ms = 500 ms`, `decay_ms = 100 ms` **(est.)**,
  `gear_settle_ms = 600 ms` **(est.)**, probe period default 30 s.
- Short retry back-off: 1, 2, 5, 10, 30 s then pinned at 30 s. **v2 keeps its
  legacy latch**: a resolved-v2 short stays OFF until an explicit reset.
- No oscillation: every low-condition must persist past its threshold
  (32 / 80 / 500 ms), and the Observe/Decay windows add dwell between
  powered and unpowered verdicts.

## Coordination & reporting

- `dali::bus::SupplyGate` (shared atomics) tells the DALI worker when frames
  are allowed (`ready`: rail on + `gear_settle_ms` elapsed) and tells the
  controller when a probe is legal (no transaction, reply window or
  commissioning job in flight — `SupplyGate::Activity` wraps each job).
  Commands arriving while the bus is unpowered are answered `Timeout`;
  the fault poll is skipped. Each power-up generation re-runs the startup
  recovery/re-query once the rail settles.
- Status surfaces: OLED PSU label (`DALI PSU` / `PSU EXT` / `PSU OFF` /
  `PSU SHT`), live JSON `dali.psu_state` + `dali.hw_variant`, MQTT
  `gateway/state` `"dali_supply"`, diagnostics log (`DALI_BUS_SHORT`,
  `DALI_EXTERNAL_SUPPLY`, `DALI_NO_POWER`). No KNX group object exists for
  supply state in the ETS product — nothing added there.
- User setting: `internal_dali_psu_enabled` (ETS parameter, Web/JSON) maps to
  mode Auto/ForceOff; `hardware_variant` is settable over the JSON config API.

## KNX bus at run time (v3)

The NCN5130 sits behind ISO7721 (UART) + TLP383 (SAVEB), powered by the bus
alone. A missing KNX bus drops SAVEB: `KnxBusSupervisor` isolates UART1 and
flushes state; on return it debounces 50 ms, re-runs `setupUart` and resets
the TP-UART link layer — no reboot, DALI and Wi-Fi keep running. Nothing in
firmware limits Wi-Fi when KNX is absent (v2's KNX-power Wi-Fi constraint was
only a documented power budget, not code).

## Warm reset

On any MCU reset GPIO1 goes Hi-Z: the v3 rail drops within ~10 ms and DALI
power returns after boot + observe (200 ms) + start-up — roughly **1–3 s of
bus loss** (est.) on a warm reset while INTERNAL was active. v2 is unaffected
(REM3 defaults on with an open CTRL).
