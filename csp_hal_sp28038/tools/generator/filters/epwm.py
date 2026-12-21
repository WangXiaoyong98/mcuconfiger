#!/usr/bin/env python3
# -*- coding:utf-8 -*-

# Licensed under the Apache License v. 2 (the "License")
# You may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     https://www.apache.org/licenses/LICENSE-2.0.html
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.
#
# @file        epwm.py
#
# EPWM1..7 through the vendor EPWM driver (epwm.h inline API). Timing is
# entered in user units; TBPRD, CLKDIV/HSPCLKDIV, CMPx, TBPHS and the dead-band
# counts are computed here from EPWMCLK (= bus clock, RM 4.2) so the generated
# code contains plain register values and the achieved frequency / duty.
#
# The time bases are started the C2000 way: csp_epwm_init() clears TBCLKSYNC,
# configures every instance (clock gate first) and sets TBCLKSYNC again, so all
# counters start on the same TBCLK edge (RM 17.4.3.2 / 17.4.4).
#

from __future__ import annotations

from dataclasses import dataclass, fields

from csp.project import Project

from .common import (
    ConfigError,
    Function,
    Model,
    cfg,
    cfg_bool,
    cfg_float,
    cfg_int,
    clock_enable,
    hz,
    instances,
    irq_enabled,
    irq_handler,
)
from .sysctl import clock_hz

CLKDIV = (1, 2, 4, 8, 16, 32, 64, 128)  # TBCTL.CLKDIV 0..7
HSPDIV = (1, 2, 4, 6, 8, 10, 12, 14)  # TBCTL.HSPCLKDIV 0..7
MAX_COUNT = 0xFFFF
MAX_DB = 0x3FFF  # DBRED / DBFED are 14 bit (RM 17.14.25/26)
FREQ_TOLERANCE = 0.01

COUNTER_MODE = {
    "up": "EPWM_COUNTER_MODE_UP",
    "down": "EPWM_COUNTER_MODE_DOWN",
    "updown": "EPWM_COUNTER_MODE_UP_DOWN",
    "stop": "EPWM_COUNTER_MODE_STOP_FREEZE",
}
MODE_TEXT = {"up": "up count", "down": "down count", "updown": "up-down count", "stop": "stopped (up-count timing)"}
EMULATION = {
    "free_run": "EPWM_EMULATION_FREE_RUN",
    "stop_cycle": "EPWM_EMULATION_STOP_AFTER_FULL_CYCLE",
    "stop_next": "EPWM_EMULATION_STOP_AFTER_NEXT_TB",
}
CMP_LOAD = {"zero": "EPWM_COMP_LOAD_ON_CNTR_ZERO", "period": "EPWM_COMP_LOAD_ON_CNTR_PERIOD",
            "zero_period": "EPWM_COMP_LOAD_ON_CNTR_ZERO_PERIOD"}
AQ_LOAD = {"zero": "EPWM_AQ_LOAD_ON_CNTR_ZERO", "period": "EPWM_AQ_LOAD_ON_CNTR_PERIOD",
           "zero_period": "EPWM_AQ_LOAD_ON_CNTR_ZERO_PERIOD"}
LOAD_TEXT = {"zero": "counter = 0", "period": "counter = period", "zero_period": "counter = 0 or period"}
SYNC_IN = {
    **{f"epwm{i}": f"EPWM_SYNC_IN_PULSE_SRC_SYNCOUT_EPWM{i}" for i in range(1, 8)},
    **{f"ecap{i}": f"EPWM_SYNC_IN_PULSE_SRC_SYNCOUT_ECAP{i}" for i in range(1, 4)},
    "inputxbar5": "EPWM_SYNC_IN_PULSE_SRC_INPUTXBAR_OUT5",
    "inputxbar6": "EPWM_SYNC_IN_PULSE_SRC_INPUTXBAR_OUT6",
}
SYNC_OUT = {
    "none": None,
    "zero": "EPWM_SYNC_OUT_PULSE_ON_CNTR_ZERO",
    "cmpb": "EPWM_SYNC_OUT_PULSE_ON_CNTR_COMPARE_B",
    "cmpc": "EPWM_SYNC_OUT_PULSE_ON_CNTR_COMPARE_C",
    "cmpd": "EPWM_SYNC_OUT_PULSE_ON_CNTR_COMPARE_D",
}
EVENTS = ["zero", "period", "zero_period"] + [f"{d}_cmp{x}" for x in "abcd" for d in "ud"]
EVENT_SUFFIX = {"zero": "ZERO", "period": "PERIOD", "zero_period": "ZERO_OR_PERIOD",
                **{f"{d}_cmp{x}": f"{d.upper()}_CMP{x.upper()}" for x in "abcd" for d in "ud"}}
EVENT_TEXT = {"zero": "counter = 0", "period": "counter = period", "zero_period": "counter = 0 or period",
              "dcxevt1": "DCxEVT1",
              **{f"{d}_cmp{x}": f"counter = CMP{x.upper()} {'up' if d == 'u' else 'down'}" for x in "abcd" for d in "ud"}}
DB_POLARITY = {  # (RED path polarity, FED path polarity) -> DBCTL.POLSEL
    "ahc": ("EPWM_DB_POLARITY_ACTIVE_HIGH", "EPWM_DB_POLARITY_ACTIVE_LOW"),
    "alc": ("EPWM_DB_POLARITY_ACTIVE_LOW", "EPWM_DB_POLARITY_ACTIVE_HIGH"),
    "ah": ("EPWM_DB_POLARITY_ACTIVE_HIGH", "EPWM_DB_POLARITY_ACTIVE_HIGH"),
    "al": ("EPWM_DB_POLARITY_ACTIVE_LOW", "EPWM_DB_POLARITY_ACTIVE_LOW"),
}
DB_TEXT = {"ahc": "active high complementary", "alc": "active low complementary", "ah": "active high",
           "al": "active low"}
TZ_ACTION = {"low": "EPWM_TZ_ACTION_LOW", "high": "EPWM_TZ_ACTION_HIGH", "high_z": "EPWM_TZ_ACTION_HIGH_Z",
             "no_change": "EPWM_TZ_ACTION_DISABLE"}
CBC_CLEAR = {"zero": "EPWM_TZ_CBC_PULSE_CLR_CNTR_ZERO", "period": "EPWM_TZ_CBC_PULSE_CLR_CNTR_PERIOD",
             "zero_period": "EPWM_TZ_CBC_PULSE_CLR_CNTR_ZERO_PERIOD"}
DC_CONDITION = {
    "h_low": "EPWM_TZ_EVENT_DCXH_LOW",
    "h_high": "EPWM_TZ_EVENT_DCXH_HIGH",
    "l_low": "EPWM_TZ_EVENT_DCXL_LOW",
    "l_high": "EPWM_TZ_EVENT_DCXL_HIGH",
    "l_high_h_low": "EPWM_TZ_EVENT_DCXL_HIGH_DCXH_LOW",
}
TRIP_INPUTS = (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15)
AQ_OUTPUT = {"none": "NO_CHANGE", "low": "LOW", "high": "HIGH", "toggle": "TOGGLE"}
AQ_EVENT = {"zro": "ZERO", "prd": "PERIOD", "cau": "UP_CMPA", "cad": "DOWN_CMPA", "cbu": "UP_CMPB", "cbd": "DOWN_CMPB"}
TZ_ALL_FLAGS = ("EPWM_TZ_FLAG_CBC | EPWM_TZ_FLAG_DCAEVT1 | EPWM_TZ_FLAG_DCAEVT2 | EPWM_TZ_FLAG_DCBEVT1 | "
                "EPWM_TZ_FLAG_DCBEVT2")


@dataclass
class TimeBase:
    clkdiv: int  # index into CLKDIV
    hspdiv: int  # index into HSPDIV
    tbclk: float
    tbprd: int
    freq: float

    @property
    def divider(self) -> int:
        return CLKDIV[self.clkdiv] * HSPDIV[self.hspdiv]


# ----------------------------------------------------------------------------
# timing maths
# ----------------------------------------------------------------------------
def period_counts(counter: str, tbclk: float, freq: float) -> tuple[int, float]:
    """(TBPRD, achieved frequency) for ``counter`` mode (RM figure 17-6)."""
    if counter == "updown":
        tbprd = int(round(tbclk / (2.0 * freq)))
        return tbprd, (tbclk / (2.0 * tbprd) if tbprd > 0 else float("inf"))
    tbprd = int(round(tbclk / freq)) - 1
    return tbprd, (tbclk / (tbprd + 1) if tbprd >= 0 else float("inf"))


def _dividers():
    """(clkdiv index, hspdiv index) sorted by total division, CLKDIV preferred."""
    combos = [(c, h) for c in range(len(CLKDIV)) for h in range(len(HSPDIV))]
    return sorted(combos, key=lambda ch: (CLKDIV[ch[0]] * HSPDIV[ch[1]], ch[1]))


def time_base(inst: str, counter: str, epwmclk: float, freq: float, clkdiv: str, hspdiv: str) -> TimeBase:
    if freq <= 0:
        raise ConfigError(f"{inst}: the PWM frequency must be positive")
    if clkdiv == "auto":
        candidates = _dividers()
    else:
        if int(clkdiv) not in CLKDIV or int(hspdiv) not in HSPDIV:
            raise ConfigError(f"{inst}: unsupported prescaler /{clkdiv} x /{hspdiv}")
        candidates = [(CLKDIV.index(int(clkdiv)), HSPDIV.index(int(hspdiv)))]
    for c, h in candidates:
        tbclk = epwmclk / (CLKDIV[c] * HSPDIV[h])
        tbprd, actual = period_counts(counter, tbclk, freq)
        if tbprd > MAX_COUNT:
            continue
        if tbprd < 1:
            raise ConfigError(f"{inst}: {hz(freq)} is too high for TBCLK {hz(tbclk)} (TBPRD would be {tbprd})")
        error = abs(actual - freq) / freq
        if error > FREQ_TOLERANCE:
            raise ConfigError(f"{inst}: {hz(freq)} is not reachable from TBCLK {hz(tbclk)} "
                              f"(closest {hz(actual)}, {error:.1%} off)")
        return TimeBase(c, h, tbclk, tbprd, actual)
    lowest = epwmclk / (CLKDIV[candidates[-1][0]] * HSPDIV[candidates[-1][1]])
    raise ConfigError(f"{inst}: {hz(freq)} is too low: TBPRD exceeds 65535 even with TBCLK {hz(lowest)}")


def duty_compare(counter: str, tbprd: int, duty: float) -> tuple[int, float]:
    """Compare value of the 'set at 0 / CMPx' presets and the achieved duty (0..1).

    up:     set at 0, clear at CMPx up       high for CMPx counts of TBPRD + 1
    down:   set at 0, clear at CMPx down     high for TBPRD + 1 - CMPx counts (CMPx = 0: always high)
    updown: set at CMPx up, clear down       high for 2 x (TBPRD - CMPx) of 2 x TBPRD counts
    Edge cases follow RM 17.6.3 (event priorities) and table 17-8 (CMPx > TBPRD).
    """
    duty = min(max(duty, 0.0), 1.0)
    if counter in ("up", "stop"):
        value = min(int(round(duty * (tbprd + 1))), MAX_COUNT)
        return value, min(value, tbprd + 1) / (tbprd + 1)
    if counter == "down":
        value = min(int(round((1.0 - duty) * (tbprd + 1))), tbprd)
        return value, (1.0 if value == 0 else (tbprd + 1 - value) / (tbprd + 1))
    value = int(round((1.0 - duty) * tbprd))
    return value, (tbprd - value) / tbprd


def position_compare(tbprd: int, percent: float) -> int:
    return min(max(int(round(percent / 100.0 * tbprd)), 0), MAX_COUNT)


def phase_counts(counter: str, tbprd: int, degrees: float) -> tuple[int, bool]:
    """(TBPHS, count up after sync): the value the sync source reaches ``degrees`` later.

    The sync source is assumed to run with the same period and to emit its
    sync pulse at counter = 0 (period start).
    """
    degrees = degrees % 360.0
    if counter == "updown":
        full = 2 * tbprd
        x = int(round(degrees / 360.0 * full)) % full
        return (x, True) if x < tbprd else (full - x, False)
    full = tbprd + 1
    x = int(round(degrees / 360.0 * full)) % full
    if counter == "down":
        return (full - x) % full, False
    return x, True


def delay_counts(inst: str, what: str, ns: float, tbclk: float, half: bool) -> tuple[int, float]:
    rate = tbclk * (2.0 if half else 1.0)
    counts = int(round(ns * 1e-9 * rate))
    if counts > MAX_DB:
        raise ConfigError(f"{inst}: {what} of {ns:g} ns needs {counts} dead-band counts (max {MAX_DB} at "
                          f"{hz(rate)}); lower the frequency prescaler or the delay")
    if ns > 0 and counts == 0:
        raise ConfigError(f"{inst}: {what} of {ns:g} ns is below the dead-band resolution {1e9 / rate:g} ns")
    return counts, counts / rate * 1e9


# ----------------------------------------------------------------------------
# code generation
# ----------------------------------------------------------------------------
def _pin_of(project: Project, signal: str) -> str | None:
    pins = cfg(project, "pins", {}) or {}
    for name, item in pins.items():
        if (item or {}).get("function") == signal:
            return name
    return None


def _event(inst: str, counter: str, kind: str, value: str) -> str:
    """Validate an ET event against the counter direction; returns the driver suffix."""
    if value not in EVENT_SUFFIX:
        raise ConfigError(f"{inst}.{kind}: unsupported event {value!r}")
    if counter == "stop":
        raise ConfigError(f"{inst}: {kind} needs a running counter (counter mode is 'stopped')")
    if (counter == "up" and value.startswith("d_")) or (counter == "down" and value.startswith("u_")):
        raise ConfigError(f"{inst}: {kind} event '{EVENT_TEXT[value]}' never occurs in {MODE_TEXT[counter]} mode")
    return EVENT_SUFFIX[value]


def _compare_block(base: str, values: dict[str, int], load: str) -> list[str]:
    """Write CMPx into the active and (shadow mode) the shadow register."""
    lines: list[str] = []
    modules = [f"EPWM_COUNTER_COMPARE_{k}" for k in values]
    for module in modules:
        lines.append(f"EPWM_disableCounterCompareShadowLoadMode({base}, {module});")
    for (key, value), module in zip(values.items(), modules):
        lines.append(f"EPWM_setCounterCompareValue({base}, {module}, {value}U);")
    if load != "immediate":
        for module in modules:
            lines.append(f"EPWM_setCounterCompareShadowLoadMode({base}, {module}, {CMP_LOAD[load]});")
        for (key, value), module in zip(values.items(), modules):
            lines.append(f"EPWM_setCounterCompareValue({base}, {module}, {value}U); /* shadow CMP{key} */")
    return lines


def _aq_actions(project: Project, inst: str, counter: str, output_mode: str) -> tuple[str, str, str]:
    """(AQCTLA action, AQCTLB action, description) for the selected waveform."""
    def act(*pairs: tuple[str, str]) -> str:
        items = [f"EPWM_AQ_OUTPUT_{level}_{event}" for level, event in pairs]
        return "(uint16_t)(" + " | ".join(items) + ")" if len(items) > 1 else f"(uint16_t){items[0]}"

    if output_mode == "custom":
        def custom(out: str) -> str:
            pairs = []
            for key, event in AQ_EVENT.items():
                value = str(cfg(project, f"{inst}.aq{out}_{key}"))
                if value not in AQ_OUTPUT:
                    raise ConfigError(f"{inst}.aq{out}_{key}: unsupported action {value!r}")
                if value != "none":
                    pairs.append((AQ_OUTPUT[value], event))
            return act(*pairs) if pairs else "0U"
        return custom("a"), custom("b"), "custom actions"
    rising = {"up": "ZERO", "stop": "ZERO", "down": "ZERO", "updown": "UP_CMP{x}"}[counter]
    falling = {"up": "UP_CMP{x}", "stop": "UP_CMP{x}", "down": "DOWN_CMP{x}", "updown": "DOWN_CMP{x}"}[counter]
    a = act(("HIGH", rising.format(x="A")), ("LOW", falling.format(x="A")))
    if output_mode == "compl":
        b = act(("LOW", rising.format(x="A")), ("HIGH", falling.format(x="A")))
        return a, b, "A active high (CMPA), B complementary"
    b = act(("HIGH", rising.format(x="B")), ("LOW", falling.format(x="B")))
    return a, b, "A active high (CMPA), B active high (CMPB)"


def _instance(project: Project, inst: str, tbs: dict[str, TimeBase], m: Model, uses: dict[str, bool]) -> Function:
    low = inst.lower()
    base = f"{inst}_BASE"
    mode = str(cfg(project, f"{inst}.mode"))
    counter = str(cfg(project, f"{inst}.counter_mode"))
    if counter not in COUNTER_MODE:
        raise ConfigError(f"{inst}.counter_mode: unsupported value {counter!r}")
    tb = tbs[inst]
    epwmclk = clock_hz(project, "bus")
    outputs = mode in ("ab", "a", "b")
    output_mode = str(cfg(project, f"{inst}.output_mode")) if outputs else "custom"
    if output_mode not in ("compl", "indep", "custom"):
        raise ConfigError(f"{inst}.output_mode: unsupported value {output_mode!r}")
    if not outputs:
        output_mode = "none"

    body: list[str] = [*clock_enable(inst), ""]

    # ------------------------------------------------------------ time base
    emulation = str(cfg(project, f"{inst}.emulation"))
    if emulation not in EMULATION:
        raise ConfigError(f"{inst}.emulation: unsupported value {emulation!r}")
    shadow_prd = str(cfg(project, f"{inst}.period_load")) != "immediate"
    body += [
        f"/* time base: {MODE_TEXT[counter]}, TBCLK = EPWMCLK {hz(epwmclk)} / {CLKDIV[tb.clkdiv]} / "
        f"{HSPDIV[tb.hspdiv]} = {hz(tb.tbclk)}, TBPRD {tb.tbprd} -> {hz(tb.freq)} */",
        f"EPWM_setEmulationMode({base}, {EMULATION[emulation]});",
        f"EPWM_setClockPrescaler({base}, EPWM_CLOCK_DIVIDER_{CLKDIV[tb.clkdiv]}, "
        f"EPWM_HSCLOCK_DIVIDER_{HSPDIV[tb.hspdiv]});",
        f"EPWM_setPeriodLoadMode({base}, EPWM_PERIOD_DIRECT_LOAD);",
        f"EPWM_setTimeBasePeriod({base}, CSP_{inst}_TBPRD); /* active register */",
    ]
    if shadow_prd:
        body += [
            f"EPWM_setPeriodLoadMode({base}, EPWM_PERIOD_SHADOW_LOAD); /* run-time writes load at counter = 0 */",
            f"EPWM_setTimeBasePeriod({base}, CSP_{inst}_TBPRD); /* shadow register */",
        ]
    body += [f"EPWM_setTimeBaseCounter({base}, 0U);"]

    # ------------------------------------------------------------ synchronization
    sync_in = str(cfg(project, f"{inst}.sync_in"))
    if sync_in != "disable":
        if sync_in not in SYNC_IN:
            raise ConfigError(f"{inst}.sync_in: unsupported value {sync_in!r}")
        if sync_in == low:
            raise ConfigError(f"{inst}: cannot synchronize to its own SYNCOUT")
        if sync_in.startswith("epwm"):
            source = sync_in.upper()
            if source not in tbs:
                raise ConfigError(f"{inst}: sync input {source} SYNCOUT but {source} is not configured")
            if (str(cfg(project, f"{source}.sync_out")) == "none"
                    and not cfg_bool(project, f"{source}.sync_out_sw")):
                raise ConfigError(f"{inst}: sync input {source} SYNCOUT but {source} has no sync output event")
            if abs(tbs[source].freq - tb.freq) > 1e-6 * tb.freq:
                m.notes.append(f"{inst} runs at {hz(tb.freq)} but its sync source {source} at {hz(tbs[source].freq)}: "
                               f"the phase is reloaded every {source} sync pulse")
            if tbs[source].divider != tb.divider:
                m.notes.append(f"{inst} and its sync source {source} use different TBCLK prescalers "
                               f"(/{tb.divider} vs /{tbs[source].divider}): TBCLK edges are not aligned (RM 17.4.4)")
        degrees = cfg_float(project, f"{inst}.phase_deg")
        tbphs, up = phase_counts(counter, tb.tbprd, degrees)
        body += [
            "",
            f"/* phase: load TBPHS {tbphs} ({degrees:g} deg lead) at every {sync_in.upper()} sync pulse */",
            f"EPWM_setSyncInPulseSource({base}, {SYNC_IN[sync_in]});",
            f"EPWM_setPhaseShift({base}, {tbphs}U);",
        ]
        if counter == "updown":
            direction = "EPWM_COUNT_MODE_UP_AFTER_SYNC" if up else "EPWM_COUNT_MODE_DOWN_AFTER_SYNC"
            body.append(f"EPWM_setCountModeAfterSync({base}, {direction});")
        body.append(f"EPWM_enablePhaseShiftLoad({base});")
    else:
        body += ["", f"EPWM_disablePhaseShiftLoad({base});",
                 f"EPWM_setSyncInPulseSource({base}, EPWM_SYNC_IN_PULSE_SRC_DISABLE);"]
    sync_out = str(cfg(project, f"{inst}.sync_out"))
    if sync_out not in SYNC_OUT:
        raise ConfigError(f"{inst}.sync_out: unsupported value {sync_out!r}")
    sources = [s for s in (SYNC_OUT[sync_out],
                           "EPWM_SYNC_OUT_PULSE_ON_SOFTWARE" if cfg_bool(project, f"{inst}.sync_out_sw") else None) if s]
    body.append(f"EPWM_enableSyncOutPulseSource({base}, {' | '.join(sources) if sources else '0U'}); /* SYNCOUT */")

    # ------------------------------------------------------------ counter compare
    compares: dict[str, int] = {}
    notes: list[str] = []
    if output_mode in ("compl", "indep"):
        duty_a = cfg_float(project, f"{inst}.duty_a")
        compares["A"], actual_a = duty_compare(counter, tb.tbprd, duty_a / 100.0)
        notes.append(f"duty A {duty_a:g} % (achieved {actual_a:.2%})")
        if output_mode == "indep":
            duty_b = cfg_float(project, f"{inst}.duty_b")
            compares["B"], actual_b = duty_compare(counter, tb.tbprd, duty_b / 100.0)
            notes.append(f"duty B {duty_b:g} % (achieved {actual_b:.2%})")
    compares.setdefault("A", position_compare(tb.tbprd, cfg_float(project, f"{inst}.cmpa_pct")))
    compares.setdefault("B", position_compare(tb.tbprd, cfg_float(project, f"{inst}.cmpb_pct")))
    events = {str(cfg(project, f"{inst}.{k}")) for k in ("int_source", "soca_source", "socb_source")}
    events.add(f"u_cmp{sync_out[-1]}" if sync_out in ("cmpc", "cmpd") else "")
    for x in ("c", "d"):
        pct = cfg_float(project, f"{inst}.cmp{x}_pct")
        if pct or any(e.endswith(f"cmp{x}") for e in events):
            compares[x.upper()] = position_compare(tb.tbprd, pct)
    load = str(cfg(project, f"{inst}.cmp_load"))
    if load != "immediate" and load not in CMP_LOAD:
        raise ConfigError(f"{inst}.cmp_load: unsupported value {load!r}")
    body += ["", "/* counter compare: " + ", ".join(f"CMP{k} {v}" for k, v in compares.items())
             + (f"; {', '.join(notes)}" if notes else "")
             + ("; immediate load */" if load == "immediate" else f"; shadow load at {LOAD_TEXT[load]} */")]
    body += _compare_block(base, compares, load)
    m.defines += [f"#define CSP_{inst}_CMP{k} ({v}U)" for k, v in compares.items()]

    # ------------------------------------------------------------ action qualifier
    deadband = str(cfg(project, f"{inst}.deadband")) if outputs else "disable"
    if outputs:
        aq_a, aq_b, text = _aq_actions(project, inst, counter, output_mode)
        aq_load = str(cfg(project, f"{inst}.aq_load"))
        if aq_load != "immediate" and aq_load not in AQ_LOAD:
            raise ConfigError(f"{inst}.aq_load: unsupported value {aq_load!r}")
        body += ["", f"/* action qualifier: {text} */",
                 f"EPWM_setActionQualifierActionComplete({base}, EPWM_AQ_OUTPUT_A, {aq_a});",
                 f"EPWM_setActionQualifierActionComplete({base}, EPWM_AQ_OUTPUT_B, {aq_b});"]
        if aq_load != "immediate":
            body += [
                f"EPWM_setActionQualifierShadowLoadMode({base}, EPWM_ACTION_QUALIFIER_A, {AQ_LOAD[aq_load]});",
                f"EPWM_setActionQualifierShadowLoadMode({base}, EPWM_ACTION_QUALIFIER_B, {AQ_LOAD[aq_load]});",
                f"EPWM_setActionQualifierActionComplete({base}, EPWM_AQ_OUTPUT_A, {aq_a}); /* shadow */",
                f"EPWM_setActionQualifierActionComplete({base}, EPWM_AQ_OUTPUT_B, {aq_b}); /* shadow */",
            ]

        # -------------------------------------------------------- dead band
        if deadband != "disable" and output_mode == "indep":
            # greyed out in the UI: the dead band derives both outputs from EPWMxA
            m.notes.append(f"{inst}: dead band ignored with independent A/B outputs")
            deadband = "disable"
        if deadband != "disable":
            if deadband not in DB_POLARITY:
                raise ConfigError(f"{inst}.deadband: unsupported value {deadband!r}")
            half = cfg_bool(project, f"{inst}.db_half_cycle")
            red_ns = cfg_float(project, f"{inst}.db_rising_ns")
            fed_ns = cfg_float(project, f"{inst}.db_falling_ns")
            if red_ns < 0 or fed_ns < 0:
                raise ConfigError(f"{inst}: dead-band delays must not be negative")
            red, red_real = delay_counts(inst, "rising edge delay", red_ns, tb.tbclk, half)
            fed, fed_real = delay_counts(inst, "falling edge delay", fed_ns, tb.tbclk, half)
            period_ns = 1e9 / tb.freq
            if red_real + fed_real >= period_ns:
                raise ConfigError(f"{inst}: dead band {red_real:g} + {fed_real:g} ns does not fit in the "
                                  f"{period_ns:g} ns PWM period")
            red_pol, fed_pol = DB_POLARITY[deadband]
            body += [
                "",
                f"/* dead band: {DB_TEXT[deadband]}, EPWMxA feeds both delays, RED {red} ({red_real:g} ns), "
                f"FED {fed} ({fed_real:g} ns) */",
                f"EPWM_setRisingEdgeDeadBandDelayInput({base}, EPWM_DB_INPUT_EPWMA);",
                f"EPWM_setFallingEdgeDeadBandDelayInput({base}, EPWM_DB_INPUT_EPWMA);",
                f"EPWM_setDeadBandDelayPolarity({base}, EPWM_DB_RED, {red_pol});",
                f"EPWM_setDeadBandDelayPolarity({base}, EPWM_DB_FED, {fed_pol});",
                f"EPWM_setDeadBandCounterClock({base}, "
                f"{'EPWM_DB_COUNTER_CLOCK_HALF_CYCLE' if half else 'EPWM_DB_COUNTER_CLOCK_FULL_CYCLE'});",
                f"EPWM_setRisingEdgeDelayCount({base}, {red}U);",
                f"EPWM_setFallingEdgeDelayCount({base}, {fed}U);",
                f"EPWM_setDeadBandDelayMode({base}, EPWM_DB_RED, true);",
                f"EPWM_setDeadBandDelayMode({base}, EPWM_DB_FED, true);",
            ]
        if cfg_bool(project, f"{inst}.swap_ab"):
            body += ["", "/* swap the outputs: EPWMxA = B path, EPWMxB = A path */",
                     f"EPWM_setDeadBandOutputSwapMode({base}, EPWM_DB_OUTPUT_A, true);",
                     f"EPWM_setDeadBandOutputSwapMode({base}, EPWM_DB_OUTPUT_B, true);"]

        # -------------------------------------------------------- chopper
        if cfg_bool(project, f"{inst}.chopper"):
            body += _chopper(project, inst, base, epwmclk)

    # ------------------------------------------------------------ digital compare / trip zone
    trip = outputs and cfg_bool(project, f"{inst}.trip_zone")
    soca = str(cfg(project, f"{inst}.soca_source"))
    socb = str(cfg(project, f"{inst}.socb_source"))
    body += _trip_zone(project, inst, base, trip, soca == "dcxevt1", socb == "dcxevt1", uses)

    # ------------------------------------------------------------ event trigger: ADC SOC
    for soc, value in (("A", soca), ("B", socb)):
        if value == "disable":
            continue
        source = "EPWM_SOC_DCxEVT1" if value == "dcxevt1" else f"EPWM_SOC_TBCTR_{_event(inst, counter, f'SOC{soc}', value)}"
        prescale = cfg_int(project, f"{inst}.soc{soc.lower()}_prescale")
        if not 1 <= prescale <= 15:
            raise ConfigError(f"{inst}: SOC{soc} prescale must be 1..15")
        body += [
            "",
            f"/* ADC SOC{soc}: {EVENT_TEXT[value]}, every {prescale} event(s) (select {inst} SOC{soc} as ADC trigger) */",
            f"EPWM_setADCTriggerSource({base}, EPWM_SOC_{soc}, {source});",
            f"EPWM_setADCTriggerEventPrescale({base}, EPWM_SOC_{soc}, {prescale}U);",
            f"EPWM_clearADCTriggerFlag({base}, EPWM_SOC_{soc});",
            f"EPWM_enableADCTrigger({base}, EPWM_SOC_{soc});",
        ]

    # ------------------------------------------------------------ event trigger: interrupt
    int_source = str(cfg(project, f"{inst}.int_source"))
    if int_source != "disable":
        suffix = _event(inst, counter, "interrupt", int_source)
        prescale = cfg_int(project, f"{inst}.int_prescale")
        if not 1 <= prescale <= 15:
            raise ConfigError(f"{inst}: interrupt prescale must be 1..15")
        if not irq_enabled(project, inst):
            raise ConfigError(f"{inst}: the event-trigger interrupt needs the {inst} vector enabled in NVIC")
        body += [
            "",
            f"/* interrupt: {EVENT_TEXT[int_source]}, every {prescale} event(s) -> {inst}_IRQHandler */",
            f"EPWM_setInterruptSource({base}, EPWM_INT_TBCTR_{suffix});",
            f"EPWM_setInterruptEventCount({base}, {prescale}U);",
            f"EPWM_clearEventTriggerInterruptFlag({base});",
            f"EPWM_enableInterrupt({base});",
        ]
    if irq_enabled(project, inst):
        if int_source == "disable":
            m.notes.append(f"{inst} vector enabled in NVIC without an interrupt event: the handler never runs")
        irq_handler(m, inst, [
            f"EPWM_clearEventTriggerInterruptFlag({base}); /* ETFLG.INT: allows the next interrupt pulse */",
            f"csp_{low}_callback();",
        ], f"{inst} event-trigger interrupt")
        m.declarations.append(f"/* {inst} event-trigger interrupt (weak, override it) */\nvoid csp_{low}_callback(void);")
        m.globals += [f"__attribute__((weak)) void csp_{low}_callback(void)", "{", "}"]
    if irq_enabled(project, f"{inst}_TZ"):
        if not (trip and (cfg_bool(project, f"{inst}.tz_int_ost") or cfg_bool(project, f"{inst}.tz_int_cbc"))):
            m.notes.append(f"{inst}_TZ vector enabled in NVIC without a trip-zone interrupt: the handler never runs")
        uses["trip_clear"] = True
        irq_handler(m, f"{inst}_TZ", [
            f"uint16_t flags = EPWM_getTripZoneFlagStatus({base});",
            "",
            f"csp_{low}_tz_callback(flags);",
            f"if ((EPWM_getTripZoneFlagStatus({base}) & EPWM_TZ_FLAG_OST) == 0U)",
            "{",
            "    /* no latched one-shot trip: acknowledge the cycle-by-cycle / digital compare flags and",
            "       TZFLG.INT so that the next trip raises a new interrupt pulse */",
            f"    EPWM_clearCycleByCycleTripZoneFlag({base}, 0xFFU);",
            f"    EPWM_clearTripZoneFlag({base}, EPWM_TZ_INTERRUPT | {TZ_ALL_FLAGS});",
            "}",
            "/* else: the one-shot trip stays latched (outputs in the trip state) and TZFLG.INT stays set",
            "   until csp_epwm_trip_clear() releases it */",
        ], f"{inst} trip-zone interrupt")
        m.declarations.append(
            f"/* {inst} trip-zone interrupt, flags = TZFLG (EPWM_TZ_FLAG_OST, EPWM_TZ_FLAG_CBC, ...) (weak) */\n"
            f"void csp_{low}_tz_callback(uint16_t flags);")
        m.globals += [f"__attribute__((weak)) void csp_{low}_tz_callback(uint16_t flags)", "{", "    (void)flags;", "}"]

    # ------------------------------------------------------------ start
    start = ("frozen: start it with EPWM_setTimeBaseCounterMode(..., EPWM_COUNTER_MODE_UP)" if counter == "stop"
             else "runs once TBCLKSYNC is set")
    body += ["", f"EPWM_setTimeBaseCounterMode({base}, {COUNTER_MODE[counter]}); /* {start} */"]
    if outputs:
        pins = [f"{inst}{s} on {p}" for s in ("A", "B") if s.lower() in mode or mode == "ab"
                for p in [_pin_of(project, f"{inst}:{s}")] if p]
        body.append(f"EPWM_enableOutput({base}); /* EPWMOE: drive the output pads"
                    + (f" ({', '.join(pins)})" if pins else "") + " */")

    m.defines += [
        f"#define CSP_{inst}_TBCLK_HZ ({int(round(tb.tbclk))}U) /* EPWMCLK / {tb.divider} */",
        f"#define CSP_{inst}_TBPRD ({tb.tbprd}U) /* {MODE_TEXT[counter]}: {hz(tb.freq)} "
        f"(requested {hz(cfg_float(project, f'{inst}.frequency'))}) */",
    ]
    brief = f"{inst}: {hz(tb.freq)} {MODE_TEXT[counter]}" + (f", {mode} outputs" if outputs else ", time base only")
    return Function(f"csp_{low}_init", body, brief, static=True)


def _chopper(project: Project, inst: str, base: str, epwmclk: float) -> list[str]:
    target = cfg_float(project, f"{inst}.chopper_freq_hz")
    best = min(range(8), key=lambda n: abs(epwmclk / 8.0 / (n + 1) - target))
    carrier = epwmclk / 8.0 / (best + 1)
    if target <= 0 or abs(carrier - target) / target > 0.1:
        raise ConfigError(f"{inst}: chopper carrier {hz(target)} is not reachable (EPWMCLK / 8 / 1..8: "
                          f"{hz(epwmclk / 64)} .. {hz(epwmclk / 8)}, closest {hz(carrier)})")
    duty = cfg_int(project, f"{inst}.chopper_duty")
    if not 1 <= duty <= 7:
        raise ConfigError(f"{inst}: chopper duty must be 1/8..7/8")
    step_ns = 8e9 / epwmclk
    first_ns = cfg_float(project, f"{inst}.chopper_first_ns")
    width = int(round(first_ns / step_ns))
    if not 1 <= width <= 16:
        raise ConfigError(f"{inst}: chopper first pulse {first_ns:g} ns is outside 1..16 x {step_ns:g} ns")
    return [
        "",
        f"/* chopper: carrier {hz(carrier)}, duty {duty}/8, first pulse {width * step_ns:g} ns */",
        f"EPWM_setChopperFreq({base}, {best}U);",
        f"EPWM_setChopperDutyCycle({base}, {duty - 1}U);",
        f"EPWM_setChopperFirstPulseWidth({base}, {width - 1}U);",
        f"EPWM_enableChopper({base});",
    ]


def _trip_zone(project: Project, inst: str, base: str, trip: bool, soca_dc: bool, socb_dc: bool,
               uses: dict[str, bool]) -> list[str]:
    body: list[str] = []
    use = {"A": soca_dc, "B": socb_dc}
    ost: list[str] = []
    cbc: list[str] = []
    if trip:
        for n in (1, 2, 3):
            value = str(cfg(project, f"{inst}.tz{n}"))
            if value == "ost":
                ost.append(f"EPWM_TZ_SIGNAL_OSHT{n}")
            elif value == "cbc":
                cbc.append(f"EPWM_TZ_SIGNAL_CBC{n}")
            elif value != "disable":
                raise ConfigError(f"{inst}.tz{n}: unsupported value {value!r}")
        for unit in ("A", "B"):
            if cfg_bool(project, f"{inst}.trip_dc{unit.lower()}evt1"):
                ost.append(f"EPWM_TZ_SIGNAL_DC{unit}EVT1")
                use[unit] = True
            if cfg_bool(project, f"{inst}.trip_dc{unit.lower()}evt2"):
                cbc.append(f"EPWM_TZ_SIGNAL_DC{unit}EVT2")
                use[unit] = True

    # digital compare: inputs and event conditions
    for unit in ("A", "B"):
        if not use[unit]:
            continue
        u = unit.lower()
        inputs = {}
        for side, dc_type in (("high", "H"), ("low", "L")):
            value = str(cfg(project, f"{inst}.dc{u}_{side}"))
            number = int(value[6:]) if value.startswith("tripin") and value[6:].isdigit() else 0
            if number not in TRIP_INPUTS:
                raise ConfigError(f"{inst}.dc{u}_{side}: unsupported trip input {value!r}")
            inputs[dc_type] = number
        lines = [f"/* digital compare {unit}: DC{unit}H = TRIPIN{inputs['H']}, DC{unit}L = TRIPIN{inputs['L']} */"]
        for dc_type, number in inputs.items():
            lines.append(f"EPWM_selectDigitalCompareTripInput({base}, EPWM_DC_TRIP_TRIPIN{number}, "
                         f"EPWM_DC_TYPE_DC{unit}{dc_type});")
        for evt in (1, 2):
            cond = str(cfg(project, f"{inst}.dc{u}evt{evt}_cond"))
            needed = (f"EPWM_TZ_SIGNAL_DC{unit}EVT{evt}" in ost + cbc) or (evt == 1 and (soca_dc if unit == "A" else socb_dc))
            if cond == "disable":
                if needed:
                    raise ConfigError(f"{inst}: DC{unit}EVT{evt} is used but its condition is disabled")
                continue
            if cond not in DC_CONDITION:
                raise ConfigError(f"{inst}.dc{u}evt{evt}_cond: unsupported value {cond!r}")
            lines.append(f"EPWM_setTripZoneDigitalCompareEventCondition({base}, EPWM_TZ_DC_OUTPUT_{unit}{evt}, "
                         f"{DC_CONDITION[cond]});")
        if unit == "A" and soca_dc or unit == "B" and socb_dc:
            lines.append(f"EPWM_enableDigitalCompareADCTrigger({base}, EPWM_DC_MODULE_{unit}); /* DC{unit}EVT1.soc */")
        body += [""] + lines
    if use["A"] or use["B"] or trip:
        # a DC event also drives TZCTL.DCxEVTy directly (reset value: high impedance), so the direct
        # actions are disabled: trips act through TZSEL -> TZA/TZB only
        body += ["", "/* digital compare events act only through the trip logic (TZSEL -> TZA / TZB) */"]
        body += [f"EPWM_setTripZoneAction({base}, EPWM_TZ_ACTION_EVENT_{e}, EPWM_TZ_ACTION_DISABLE);"
                 for e in ("DCAEVT1", "DCAEVT2", "DCBEVT1", "DCBEVT2")]
    if not trip:
        return body

    uses["trip_clear"] = True
    action_a = str(cfg(project, f"{inst}.tz_action_a"))
    action_b = str(cfg(project, f"{inst}.tz_action_b"))
    clear = str(cfg(project, f"{inst}.cbc_clear"))
    for name, value, table in (("tz_action_a", action_a, TZ_ACTION), ("tz_action_b", action_b, TZ_ACTION),
                               ("cbc_clear", clear, CBC_CLEAR)):
        if value not in table:
            raise ConfigError(f"{inst}.{name}: unsupported value {value!r}")
    if not ost and not cbc:
        raise ConfigError(f"{inst}: trip zone enabled without a trip source (TZ1..3 or a DC event)")
    interrupts = [s for s, key in (("EPWM_TZ_INTERRUPT_OST", "tz_int_ost"), ("EPWM_TZ_INTERRUPT_CBC", "tz_int_cbc"))
                  if cfg_bool(project, f"{inst}.{key}")]
    if interrupts and not irq_enabled(project, f"{inst}_TZ"):
        raise ConfigError(f"{inst}: the trip-zone interrupt needs the {inst}_TZ vector enabled in NVIC")
    signals = ost + cbc
    body += [
        "",
        f"/* trip zone: one-shot {', '.join(s[15:] for s in ost) or '-'}, cycle-by-cycle "
        f"{', '.join(s[15:] for s in cbc) or '-'}; A {action_a}, B {action_b} */",
        f"EPWM_setTripZoneAction({base}, EPWM_TZ_ACTION_EVENT_TZA, {TZ_ACTION[action_a]});",
        f"EPWM_setTripZoneAction({base}, EPWM_TZ_ACTION_EVENT_TZB, {TZ_ACTION[action_b]});",
        f"EPWM_selectCycleByCycleTripZoneClearEvent({base}, {CBC_CLEAR[clear]});",
        f"EPWM_enableTripZoneSignals({base}, {' | '.join(signals)});",
        f"csp_epwm_trip_clear({base}); /* drop flags latched while configuring */",
    ]
    if interrupts:
        body.append(f"EPWM_enableTripZoneInterrupt({base}, {' | '.join(interrupts)}); /* -> {inst}_TZ_IRQHandler */")
    return body


def _model(project: Project, summary=None) -> Model:
    m = Model()
    epwmclk = clock_hz(project, "bus")
    if epwmclk <= 0:
        raise ConfigError("EPWMCLK (bus clock) is not running")
    active = []
    tbs: dict[str, TimeBase] = {}
    for inst in instances(project, "EPWM"):
        mode = str(cfg(project, f"{inst}.mode"))
        if mode == "disable":
            continue
        if mode not in ("ab", "a", "b", "timer"):
            raise ConfigError(f"{inst}.mode: unsupported value {mode!r}")
        counter = str(cfg(project, f"{inst}.counter_mode"))
        try:
            tbs[inst] = time_base(inst, counter, epwmclk, cfg_float(project, f"{inst}.frequency"),
                                  str(cfg(project, f"{inst}.clock_div")), str(cfg(project, f"{inst}.hsp_div")))
        except ConfigError as error:
            m.errors.append(str(error))
            continue
        active.append(inst)

    # one model per instance: an invalid instance becomes an #error without hiding the others
    uses = {"trip_clear": False}
    functions = []
    for inst in active:
        sub = Model()
        try:
            functions.append(_instance(project, inst, tbs, sub, uses))
        except ConfigError as error:
            m.errors.append(str(error))
            continue
        for item in fields(Model):
            getattr(m, item.name).extend(getattr(sub, item.name))
    if not functions:
        return m
    m.defines[:0] = [f"#define CSP_EPWM_CLOCK_HZ ({int(round(epwmclk))}U) /* EPWMCLK = bus clock */"]
    if uses["trip_clear"]:
        m.functions.append(Function(
            "csp_epwm_trip_clear",
            [
                "EPWM_clearOneShotTripZoneFlag(base, 0xFFU);",
                "EPWM_clearCycleByCycleTripZoneFlag(base, 0xFFU);",
                f"EPWM_clearTripZoneFlag(base, EPWM_TZ_INTERRUPT | EPWM_TZ_FLAG_OST | {TZ_ALL_FLAGS});",
            ],
            "release latched trips (one-shot, cycle-by-cycle, digital compare) and re-arm the trip-zone "
            "interrupt; outputs resume when the trip condition is gone",
            signature="uint32_t base",
            user_code=False,
        ))
    m.functions += functions
    m.init += ["/* stop every time base while the modules are configured (TBCLKSYNC = 0) */",
               "SysCtl_disablePeripheral(SYSCTL_PERIPH_CLK_TBCLKSYNC);"]
    m.init += [f"{f.name}();" for f in functions]
    m.init += ["", "/* start all time bases on the same TBCLK edge */",
               "csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_TBCLKSYNC);"]
    return m
