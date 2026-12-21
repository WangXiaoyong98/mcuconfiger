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
# @file        ecap.py
#
# ECAP1..3 (RM chapter 18) through the vendor ecap.h API. The time-stamp
# counter runs from the bus clock (RM figure 4-1: OUTDIV2 feeds eCAP), so
# APWM period/compare and the phase value are computed from
# sysctl.clock_hz("bus"). Capture inputs follow RM table 18-1; ecap.h numbers
# the ADC events in the reverse order (ADC_C_EVENT4 = 36), so those are
# written as raw INPUTSEL values. The init sequence follows RM 18.8.10: stop
# counter, mask + clear interrupts, configure, clear flags, unmask, start.
#

from __future__ import annotations

from csp.project import Project

from .common import (
    ConfigError,
    Function,
    Model,
    cfg,
    cfg_bool,
    cfg_float,
    clock_enable,
    enum_value,
    flags,
    hz,
    instances,
    irq_enabled,
    irq_handler,
)
from .sysctl import clock_hz

U32_MAX = 0xFFFFFFFF

EVENT = {str(n): f"ECAP_EVENT_{n}" for n in range(1, 5)}
POLARITY = {"rising": "ECAP_EVNT_RISING_EDGE", "falling": "ECAP_EVNT_FALLING_EDGE"}
CAPTURE_MODE = {"continuous": "ECAP_CONTINUOUS_CAPTURE_MODE", "one_shot": "ECAP_ONE_SHOT_CAPTURE_MODE"}
EMULATION = {"stop": "ECAP_EMULATION_STOP", "run_to_zero": "ECAP_EMULATION_RUN_TO_ZERO", "free": "ECAP_EMULATION_FREE_RUN"}
SYNC_OUT = {"syncin": "ECAP_SYNC_OUT_SYNCI", "prd": "ECAP_SYNC_OUT_COUNTER_PRD", "disable": "ECAP_SYNC_OUT_DISABLED"}
APWM_POLARITY = {"active_high": "ECAP_APWM_ACTIVE_HIGH", "active_low": "ECAP_APWM_ACTIVE_LOW"}
SYNC_IN = {
    "disable": "ECAP_SYNC_IN_PULSE_SRC_DISABLE",
    **{f"epwm{i}": f"ECAP_SYNC_IN_PULSE_SRC_SYNCOUT_EPWM{i}" for i in range(1, 8)},
    **{f"ecap{i}": f"ECAP_SYNC_IN_PULSE_SRC_SYNCOUT_ECAP{i}" for i in range(1, 4)},
    "inputxbar5": "ECAP_SYNC_IN_PULSE_SRC_INPUTXBAR_OUT5",
    "inputxbar6": "ECAP_SYNC_IN_PULSE_SRC_INPUTXBAR_OUT6",
}
PRESCALERS = [1] + list(range(2, 63, 2))
DIRECT_GPIOS = (8, 9, 22, 23)


def _inputs() -> dict[str, str]:
    """ECCTL0.INPUTSEL value (C text) of every capture input (RM table 18-1)."""
    table = {f"inputxbar{i}": f"ECAP_INPUT_INPUTXBAR{i}" for i in range(1, 17)}
    table.update({f"outputxbar{i}": f"ECAP_INPUT_OUTPUTXBAR{i}" for i in range(1, 9)})
    for base, adc in ((36, "c"), (40, "b"), (44, "a")):
        for n in range(1, 5):
            # RM: ADCxEVT1..4 = base..base+3; ecap.h lists them reversed, so no driver name is used
            table[f"adc{adc}evt{n}"] = f"(ECAP_InputCaptureSignals){base + n - 1}U /* ADC{adc.upper()}EVT{n} (RM table 18-1) */"
    table.update({f"gpio{g}": f"ECAP_INPUT_GPIO{g}" for g in DIRECT_GPIOS})
    return table


INPUTS = _inputs()

# interrupt sources: parameter -> (ecap.h flag, modes where the flag exists)
INTERRUPTS = {
    "int_cevt1": ("ECAP_ISR_SOURCE_CAPTURE_EVENT_1", ("capture",)),
    "int_cevt2": ("ECAP_ISR_SOURCE_CAPTURE_EVENT_2", ("capture",)),
    "int_cevt3": ("ECAP_ISR_SOURCE_CAPTURE_EVENT_3", ("capture",)),
    "int_cevt4": ("ECAP_ISR_SOURCE_CAPTURE_EVENT_4", ("capture",)),
    "int_ctrovf": ("ECAP_ISR_SOURCE_COUNTER_OVERFLOW", ("capture", "apwm")),
    "int_ctr_prd": ("ECAP_ISR_SOURCE_COUNTER_PERIOD", ("apwm",)),
    "int_ctr_cmp": ("ECAP_ISR_SOURCE_COUNTER_COMPARE", ("apwm",)),
}
INT_ALL = "CSP_ECAP_INT_ALL"


def apwm_counts(clock: float, frequency: float, duty: float) -> tuple[int, int, float]:
    """(CAP1 period, CAP2 compare, actual frequency) of an APWM output (RM figure 18-11)."""
    if frequency <= 0:
        raise ConfigError("APWM frequency must be positive")
    if not 0.0 <= duty <= 100.0:
        raise ConfigError("APWM duty cycle must be 0..100 %")
    counts = int(round(clock / frequency))
    if counts < 2:
        raise ConfigError(f"APWM frequency {frequency:g} Hz is above bus clock / 2 ({hz(clock / 2)})")
    if counts - 1 > U32_MAX:
        raise ConfigError(f"APWM frequency {frequency:g} Hz is below the 32 bit counter range")
    actual = clock / counts
    error = abs(actual - frequency) / frequency
    if error > 0.01:
        raise ConfigError(f"APWM frequency {frequency:g} Hz is not reachable from {hz(clock)} "
                          f"(closest {actual:.6g} Hz, {error:.1%})")
    compare = int(round(duty / 100.0 * counts))  # CAP2 = CAP1 + 1 -> 100 %
    return counts - 1, compare, actual


def _pin_used(project: Project, gpio: int) -> bool:
    pins = cfg(project, "pins", {}) or {}
    return bool((pins.get(f"GPIO{gpio}") or {}).get("function"))


def _capture(project: Project, inst: str, base: str) -> tuple[list[str], str]:
    events = str(cfg(project, f"{inst}.events"))
    if events not in EVENT:
        raise ConfigError(f"{inst}.events: unsupported value {events!r}")
    count = int(events)
    prescale = int(str(cfg(project, f"{inst}.prescaler")))
    if prescale not in PRESCALERS:
        raise ConfigError(f"{inst}: event prescaler must be 1 or an even value 2..62")
    source = str(cfg(project, f"{inst}.input"))
    if source not in INPUTS:
        raise ConfigError(f"{inst}.input: unsupported value {source!r}")
    if source.startswith("gpio") and not _pin_used(project, int(source[4:])):
        raise ConfigError(f"{inst}: capture input {source.upper()} is read directly from the pad; "
                          f"configure the pin (e.g. GPIO:Input) on the pins page")
    mode = enum_value(project, f"{inst}.capture_mode", CAPTURE_MODE)
    body = [
        f"ECAP_enableCaptureMode({base});",
        f"ECAP_setCaptureMode({base}, {mode}, {EVENT[events]}); /* {count} event(s) per sequence */",
        f"ECAP_setEventPrescaler({base}, {prescale // 2}U); /* /{prescale} */",
    ]
    for n in range(1, count + 1):
        polarity = enum_value(project, f"{inst}.event{n}_polarity", POLARITY)
        reset = cfg_bool(project, f"{inst}.event{n}_reset")
        body += [
            f"ECAP_setEventPolarity({base}, ECAP_EVENT_{n}, {polarity});",
            f"ECAP_{'enable' if reset else 'disable'}CounterResetOnEvent({base}, ECAP_EVENT_{n});",
        ]
    body += [
        f"ECAP_selectECAPInput({base}, {INPUTS[source]});",
        f"ECAP_setDMASource({base}, {enum_value(project, f'{inst}.dma_event', EVENT)}); /* DMA needs CAPLDEN, set below */",
        f"ECAP_enableTimeStampCapture({base});",
    ]
    text = f"capture {source}, {cfg(project, f'{inst}.capture_mode')}, {count} event(s), prescaler /{prescale}"
    return body, text


def _apwm(project: Project, inst: str, base: str, clock: float, m: Model) -> tuple[list[str], str, int]:
    frequency = cfg_float(project, f"{inst}.apwm_frequency")
    duty = cfg_float(project, f"{inst}.apwm_duty")
    try:
        period, compare, actual = apwm_counts(clock, frequency, duty)
    except ConfigError as error:
        raise ConfigError(f"{inst}: {error}") from None
    m.defines += [
        f"#define CSP_{inst}_APWM_PERIOD  ({period}U) /* CAP1: {actual:.6g} Hz */",
        f"#define CSP_{inst}_APWM_COMPARE ({compare}U) /* CAP2: {100.0 * compare / (period + 1):.4g} % active */",
    ]
    body = [
        f"ECAP_enableAPWMMode({base});",
        "/* active registers first: in APWM mode CAP1/CAP2 writes are copied to the shadows CAP3/CAP4 */",
        f"ECAP_setAPWMPeriod({base}, CSP_{inst}_APWM_PERIOD);",
        f"ECAP_setAPWMCompare({base}, CSP_{inst}_APWM_COMPARE);",
        f"ECAP_setAPWMPolarity({base}, {enum_value(project, f'{inst}.apwm_polarity', APWM_POLARITY)});",
    ]
    return body, f"APWM {actual:.6g} Hz, {duty:g} %", period


def _model(project: Project, summary=None) -> Model:
    m = Model()
    for inst in instances(project, "ECAP"):
        mode = str(cfg(project, f"{inst}.mode"))
        if mode == "disable":
            continue
        if mode not in ("capture", "apwm"):
            raise ConfigError(f"{inst}.mode: unsupported value {mode!r}")
        low = inst.lower()
        base = f"{inst}_BASE"
        clock = clock_hz(project, "bus")
        if clock <= 0:
            raise ConfigError(f"{inst}: the bus clock is off")
        m.defines.append(f"#define CSP_{inst}_CLOCK_HZ ({int(clock)}U) /* time-stamp counter clock (bus clock) */")

        period = U32_MAX
        if mode == "capture":
            setup, text = _capture(project, inst, base)
        else:
            setup, text, period = _apwm(project, inst, base, clock, m)

        # sync / phase (both modes)
        sync_out = str(cfg(project, f"{inst}.sync_out"))
        if sync_out == "prd" and mode != "apwm":
            raise ConfigError(f"{inst}: sync-out on counter = period only exists in APWM mode")
        sync = [
            f"ECAP_setSyncInPulseSource({base}, {enum_value(project, f'{inst}.sync_in', SYNC_IN)});",
            f"ECAP_setSyncOutMode({base}, {enum_value(project, f'{inst}.sync_out', SYNC_OUT)});",
        ]
        if cfg_bool(project, f"{inst}.phase_load"):
            phase_us = cfg_float(project, f"{inst}.phase_us")
            phase = int(round(phase_us * clock / 1e6))
            if phase < 0 or phase > U32_MAX:
                raise ConfigError(f"{inst}: phase {phase_us:g} us is outside the 32 bit counter range")
            if mode == "apwm" and phase > period:
                raise ConfigError(f"{inst}: phase {phase_us:g} us ({phase} counts) exceeds the APWM period ({period} counts)")
            sync += [
                f"ECAP_setPhaseShiftCount({base}, {phase}U); /* {phase_us:g} us */",
                f"ECAP_enableLoadCounter({base}); /* TSCTR = CTRPHS on sync-in / software sync */",
            ]
        else:
            sync += [f"ECAP_disableLoadCounter({base});"]

        # interrupt sources valid in this mode (CEVTn only for the events of the sequence)
        events = int(str(cfg(project, f"{inst}.events"))) if mode == "capture" else 0
        sources = []
        for name, (flag, modes) in INTERRUPTS.items():
            if mode not in modes or not cfg_bool(project, f"{inst}.{name}"):
                continue
            if name.startswith("int_cevt") and int(name[-1]) > events:
                continue  # greyed out in the UI: that event never happens
            sources.append(flag)
        vector = irq_enabled(project, inst)
        if sources and not vector:
            raise ConfigError(f"{inst}: interrupt sources are selected but the {inst} vector is disabled in NVIC")
        if sources:
            m.defines.append(f"#define CSP_{inst}_INT_MASK ({flags(sources)})")

        body = [
            *clock_enable(inst),
            "",
            "/* RM 18.8.10: stop the counter and mask the interrupts while configuring */",
            f"ECAP_stopCounter({base});",
            f"ECAP_disableInterrupt({base}, {INT_ALL});",
            f"ECAP_clearInterrupt({base}, {INT_ALL});",
            f"ECAP_clearGlobalInterrupt({base});",
            "",
            *setup,
            "",
            *sync,
            f"ECAP_setEmulationMode({base}, {enum_value(project, f'{inst}.emulation', EMULATION)});",
            "",
            f"ECAP_resetCounters({base}); /* event filter, modulo counter and flags */",
            f"ECAP_clearInterrupt({base}, {INT_ALL});",
            f"ECAP_clearGlobalInterrupt({base});",
        ]
        if sources:
            body.append(f"ECAP_enableInterrupt({base}, CSP_{inst}_INT_MASK);")
        if cfg_bool(project, f"{inst}.start"):
            body += ["", f"ECAP_startCounter({base});"]
            if mode == "capture":
                body.append(f"ECAP_reArm({base}); /* start the capture sequence */")
        m.call(Function(f"csp_{low}_init", body, f"{inst}: {text}", static=True))

        if vector:
            if not sources:
                m.notes.append(f"{inst}: the vector is enabled in NVIC but no interrupt source is selected")
            mask = f"CSP_{inst}_INT_MASK" if sources else INT_ALL
            irq_handler(m, inst, [
                f"uint16_t flags = ECAP_getInterruptSource({base}) & ({mask});",
                "",
                f"ECAP_clearInterrupt({base}, flags);",
                f"ECAP_clearGlobalInterrupt({base}); /* allows the next interrupt pulse (RM 18.5.7) */",
                f"csp_{low}_callback(flags);",
            ])
            m.declarations.append(
                f"/* called from {inst}_IRQHandler with the ECAP_ISR_SOURCE_* flags (weak, override it) */\n"
                f"void csp_{low}_callback(uint16_t flags);"
            )
            m.globals += [f"__attribute__((weak)) void csp_{low}_callback(uint16_t flags)", "{", "    (void)flags;", "}"]

    if m.functions:
        m.defines.insert(0, f"#define {INT_ALL} (0x00FEU) /* every ECAP_ISR_SOURCE_* flag */")
    return m
