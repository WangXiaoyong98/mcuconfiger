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
# @file        eqep.py
#
# EQEP1..2 (RM chapter 16) through the vendor eqep.h API. eQEP runs from the
# bus clock (RM figure 4-1), which is "SYSCLKOUT" in chapter 16: the unit
# timer counts it, the watchdog counts it / 64, the capture timer counts it /
# 2^CCPS and the compare sync pulse is (PCSPW + 1) x 4 of its cycles. Pins come
# from the mode enum (EQEPx:A/B/I/S); QEPA/B/I can also come from the
# comparators or the PWM X-BAR (QEPSRCSEL, RM table 16-1).
#

from __future__ import annotations

from csp.project import Project

from .common import (
    ConfigError,
    Function,
    Model,
    c_bool,
    cfg,
    cfg_bool,
    cfg_float,
    cfg_int,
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

PINS = {"ab": "AB", "abi": "ABI", "abs": "ABS", "abis": "ABIS", "a": "A", "internal": ""}
SOURCE = {
    "pin": "EQEP_SOURCE_DEVICE_PIN",
    "cmp1": "EQEP_SOURCE_CMPSS1",  # RM table 16-1: 1 = CMP1OUT
    "cmp2": "EQEP_SOURCE_CMPSS2",  # 2 = CMP2OUT
    **{f"pwmxbar{i}": f"EQEP_SOURCE_PWMXBAR{i}" for i in range(1, 8)},
}
COUNT_MODE = {
    "quadrature": "EQEP_CONFIG_QUADRATURE",
    "direction": "EQEP_CONFIG_CLOCK_DIR",
    "up": "EQEP_CONFIG_UP_COUNT",
    "down": "EQEP_CONFIG_DOWN_COUNT",
}
RESOLUTION = {"both": "EQEP_CONFIG_2X_RESOLUTION", "rising": "EQEP_CONFIG_1X_RESOLUTION"}
RESET_MODE = {
    "index": "EQEP_POSITION_RESET_IDX",
    "max": "EQEP_POSITION_RESET_MAX_POS",
    "first_index": "EQEP_POSITION_RESET_1ST_IDX",
    "unit_time": "EQEP_POSITION_RESET_UNIT_TIME_OUT",
}
INDEX_INIT = {"none": None, "rising": "EQEP_INIT_RISING_INDEX", "falling": "EQEP_INIT_FALLING_INDEX"}
STROBE_INIT = {"none": None, "rising": "EQEP_INIT_RISING_STROBE", "direction": "EQEP_INIT_EDGE_DIR_STROBE"}
INDEX_LATCH = {"rising": "EQEP_LATCH_RISING_INDEX", "falling": "EQEP_LATCH_FALLING_INDEX", "marker": "EQEP_LATCH_SW_INDEX_MARKER"}
STROBE_LATCH = {"rising": "EQEP_LATCH_RISING_STROBE", "direction": "EQEP_LATCH_EDGE_DIR_STROBE"}
LATCH_MODE = {"cpu_read": "EQEP_LATCH_CNT_READ_BY_CPU", "unit_timeout": "EQEP_LATCH_UNIT_TIME_OUT"}
CAPCLK = {str(1 << i): f"EQEP_CAPTURE_CLK_DIV_{1 << i}" for i in range(8)}
UPEVNT = {str(1 << i): f"EQEP_UNIT_POS_EVNT_DIV_{1 << i}" for i in range(12)}
SHADOW = {"none": "EQEP_COMPARE_NO_SHADOW", "zero": "EQEP_COMPARE_LOAD_ON_ZERO", "match": "EQEP_COMPARE_LOAD_ON_MATCH"}
SYNC_OUT = {"none": "EQEP_COMPARE_NO_SYNC_OUT", "index": "EQEP_COMPARE_IDX_SYNC_OUT", "strobe": "EQEP_COMPARE_STROBE_SYNC_OUT"}
EMULATION = {
    "stop": "EQEP_EMULATIONMODE_STOPIMMEDIATELY",
    "rollover": "EQEP_EMULATIONMODE_STOPATROLLOVER",
    "free": "EQEP_EMULATIONMODE_RUNFREE",
}
INTERRUPTS = {
    "int_pce": "EQEP_INT_POS_CNT_ERROR",
    "int_phe": "EQEP_INT_PHASE_ERROR",
    "int_qdc": "EQEP_INT_DIR_CHANGE",
    "int_wto": "EQEP_INT_WATCHDOG",
    "int_pcu": "EQEP_INT_UNDERFLOW",
    "int_pco": "EQEP_INT_OVERFLOW",
    "int_pcr": "EQEP_INT_POS_COMP_READY",
    "int_pcm": "EQEP_INT_POS_COMP_MATCH",
    "int_sel": "EQEP_INT_STROBE_EVNT_LATCH",
    "int_iel": "EQEP_INT_INDEX_EVNT_LATCH",
    "int_uto": "EQEP_INT_UNIT_TIME_OUT",
}
INT_ALL = "CSP_EQEP_INT_ALL"
STS_W1C = "EQEP_STS_UNIT_POS_EVNT | EQEP_STS_CAP_OVRFLW_ERROR | EQEP_STS_CAP_DIR_ERROR | EQEP_STS_1ST_IDX_FLAG"


def unit_period(clock: float, period_us: float) -> int:
    """QUPRD for a unit time-out every ``period_us`` (QUTMR counts 0..QUPRD)."""
    counts = int(round(period_us * clock / 1e6))
    if counts < 2 or counts - 1 > U32_MAX:
        raise ConfigError(f"unit period {period_us:g} us is outside 2..2^32 bus clock cycles ({hz(clock)})")
    return counts - 1


def watchdog_period(clock: float, timeout_us: float) -> int:
    """QWDPRD for a watchdog time-out after ``timeout_us`` (QWDTMR counts bus clock / 64)."""
    counts = int(round(timeout_us * clock / 64e6))
    if not 1 <= counts <= 0xFFFF:
        raise ConfigError(f"watchdog time-out {timeout_us:g} us needs 1..65535 periods of bus clock / 64 "
                          f"(got {counts}, {hz(clock / 64)})")
    return counts


def pulse_cycles(clock: float, width_us: float) -> int:
    """EQEP_setCompareConfig() cycles argument: pulse = cycles x 4 bus clocks (PCSPW = cycles - 1)."""
    cycles = int(round(width_us * clock / 4e6))
    if not 1 <= cycles <= 4096:
        raise ConfigError(f"sync pulse width {width_us:g} us needs 1..4096 x 4 bus clocks (got {cycles})")
    return cycles


def _model(project: Project, summary=None) -> Model:
    m = Model()
    for inst in instances(project, "EQEP"):
        try:
            _instance(project, inst, m)
        except ConfigError as error:
            text = str(error)
            raise ConfigError(text if text.startswith(f"{inst}") else f"{inst}: {text}") from None
    if m.functions:
        m.defines.insert(0, f"#define {INT_ALL} (0x0FFEU) /* every EQEP_INT_* source (QEINT bits 1..11) */")
    return m


def _instance(project: Project, inst: str, m: Model) -> None:
    mode = str(cfg(project, f"{inst}.mode"))
    if mode == "disable":
        return
    if mode not in PINS:
        raise ConfigError(f"{inst}.mode: unsupported value {mode!r}")
    pins = PINS[mode]
    low = inst.lower()
    base = f"{inst}_BASE"
    clock = clock_hz(project, "bus")
    if clock <= 0:
        raise ConfigError(f"{inst}: the bus clock is off")

    def p(name: str):
        return cfg(project, f"{inst}.{name}")

    def b(name: str) -> bool:
        return cfg_bool(project, f"{inst}.{name}")

    # ------------------------------------------------------------ inputs
    source = {sig: str(p(f"qep{sig.lower()}_source")) for sig in "ABI"}
    for sig, value in source.items():
        if value not in SOURCE:
            raise ConfigError(f"{inst}.qep{sig.lower()}_source: unsupported value {value!r}")
    count_mode = str(p("count_mode"))
    if count_mode not in COUNT_MODE:
        raise ConfigError(f"{inst}.count_mode: unsupported value {count_mode!r}")
    needed = {"A"} | ({"B"} if count_mode in ("quadrature", "direction") else set())
    for sig in sorted(needed):
        if source[sig] == "pin" and sig not in pins:
            raise ConfigError(f"{inst}: {count_mode} counting needs QEP{sig}: select a mode with the "
                              f"{inst}:{sig} pin or an internal QEP{sig} source")
    has_index = "I" in pins or source["I"] != "pin"
    has_strobe = "S" in pins

    reset_mode = str(p("reset_mode"))
    index_init = str(p("index_init"))
    strobe_init = str(p("strobe_init"))
    unit_timer = b("unit_timer")
    watchdog = b("watchdog")
    compare = b("compare")
    capture = b("capture")
    if reset_mode in ("index", "first_index") and not has_index:
        raise ConfigError(f"{inst}: reset on index needs an index signal (mode with {inst}:I or an index source)")
    if reset_mode == "unit_time" and not unit_timer:
        raise ConfigError(f"{inst}: reset on unit time-out needs the unit timer")
    if index_init != "none" and not has_index:
        raise ConfigError(f"{inst}: position init on index needs an index signal")
    if strobe_init != "none" and not has_strobe:
        raise ConfigError(f"{inst}: position init on strobe needs the {inst}:S pin")
    if b("index_gate") and not has_strobe:
        raise ConfigError(f"{inst}: index gating needs the {inst}:S pin")
    if str(p("latch_mode")) == "unit_timeout" and not unit_timer:
        raise ConfigError(f"{inst}: latching on unit time-out needs the unit timer")

    max_position = cfg_int(project, f"{inst}.max_position")
    init_position = cfg_int(project, f"{inst}.init_position")
    if not 1 <= max_position <= U32_MAX:
        raise ConfigError(f"{inst}: maximum position must be 1..0xFFFFFFFF")
    if not 0 <= init_position <= max_position:
        raise ConfigError(f"{inst}: initial position {init_position} is above the maximum position {max_position}")

    decoder = [enum_value(project, f"{inst}.count_mode", COUNT_MODE),
               enum_value(project, f"{inst}.resolution", RESOLUTION),
               "EQEP_CONFIG_SWAP" if b("swap") else "EQEP_CONFIG_NO_SWAP",
               "EQEP_CONFIG_IGATE_ENABLE" if b("index_gate") else "EQEP_CONFIG_IGATE_DISABLE"]
    init_mode = [v for v in (enum_value(project, f"{inst}.index_init", INDEX_INIT),
                             enum_value(project, f"{inst}.strobe_init", STROBE_INIT)) if v]
    latch = [enum_value(project, f"{inst}.latch_mode", LATCH_MODE),
             enum_value(project, f"{inst}.strobe_latch", STROBE_LATCH),
             enum_value(project, f"{inst}.index_latch", INDEX_LATCH)]

    m.defines += [
        f"#define CSP_{inst}_CLOCK_HZ ({int(clock)}U) /* eQEP clock (bus clock, SYSCLKOUT in RM chapter 16) */",
        f"#define CSP_{inst}_MAX_POSITION ({max_position}U)",
    ]
    body = [
        *clock_enable(inst),
        "",
        f"EQEP_disableModule({base});",
        f"EQEP_disableInterrupt({base}, {INT_ALL});",
        f"EQEP_clearInterruptStatus({base}, {INT_ALL} | EQEP_INT_GLOBAL);",
        "",
        "/* QEPSRCSEL must be written while the module is disabled (RM 16.3.1) */",
        "{",
        "    EQEP_SourceSelect source = {",
        f"        .sourceA = {SOURCE[source['A']]},",
        f"        .sourceB = {SOURCE[source['B']]},",
        f"        .sourceIndex = {SOURCE[source['I']]},",
        "    };",
        f"    EQEP_selectSource({base}, source);",
        "}",
        f"EQEP_setDecoderConfig({base}, {' | '.join(decoder)});",
        "EQEP_setInputPolarity({}, {}, {}, {}, {});".format(
            base, *(c_bool(b(f"invert_{s}")) for s in "abis")),
        f"EQEP_{'enable' if b('index_dir_enhance') else 'disable'}DirectionChangeDuringIndex({base});",
        f"EQEP_setEmulationMode({base}, {enum_value(project, f'{inst}.emulation', EMULATION)});",
        "",
        f"EQEP_setPositionCounterConfig({base}, {enum_value(project, f'{inst}.reset_mode', RESET_MODE)}, CSP_{inst}_MAX_POSITION);",
        f"EQEP_setInitialPosition({base}, {init_position}U);",
        f"EQEP_setPositionInitMode({base}, {flags(init_mode, 'EQEP_INIT_DO_NOTHING')});",
        f"EQEP_setLatchMode({base}, {' | '.join(latch)});",
    ]
    text = [f"{count_mode}", f"pins {'/'.join(pins) or 'none'}", f"reset on {reset_mode}"]

    # ------------------------------------------------------------ unit timer
    if unit_timer:
        period_us = cfg_float(project, f"{inst}.unit_period_us")
        quprd = unit_period(clock, period_us)
        m.defines.append(f"#define CSP_{inst}_UNIT_PERIOD ({quprd}U) /* QUPRD: unit time-out every {period_us:g} us */")
        body += ["", f"EQEP_enableUnitTimer({base}, CSP_{inst}_UNIT_PERIOD);"]
        text.append(f"unit timer {period_us:g} us")
    else:
        body += ["", f"EQEP_disableUnitTimer({base});"]

    # ------------------------------------------------------------ watchdog
    if watchdog:
        timeout_us = cfg_float(project, f"{inst}.watchdog_us")
        qwdprd = watchdog_period(clock, timeout_us)
        body.append(f"EQEP_enableWatchdog({base}, {qwdprd}U); /* {qwdprd * 64e6 / clock:g} us */")
    else:
        body.append(f"EQEP_disableWatchdog({base});")

    # ------------------------------------------------------------ edge capture
    body.append(f"EQEP_disableCapture({base}); /* CCPS / UPPS may only change while disabled */")
    if capture:
        ccps = str(p("capture_prescaler"))
        upps = str(p("upevnt_prescaler"))
        capclk = clock / int(ccps)
        m.defines += [
            f"#define CSP_{inst}_CAPCLK_HZ ({int(round(capclk))}U) /* QCTMR clock, longest period {65535 / capclk * 1e3:g} ms */",
            f"#define CSP_{inst}_UPEVNT_EDGES ({int(upps)}U) /* counted edges per unit position event */",
        ]
        body += [
            f"EQEP_setCaptureConfig({base}, {enum_value(project, f'{inst}.capture_prescaler', CAPCLK)}, "
            f"{enum_value(project, f'{inst}.upevnt_prescaler', UPEVNT)});",
            f"EQEP_enableCapture({base});",
        ]

    # ------------------------------------------------------------ position compare
    body.append(f"EQEP_disableCompare({base});")
    if compare:
        value = cfg_int(project, f"{inst}.compare_value")
        if not 0 <= value <= max_position:
            raise ConfigError(f"{inst}: compare position {value} is above the maximum position {max_position}")
        sync_out = str(p("compare_sync_out"))
        if sync_out == "index" and "I" not in pins:
            raise ConfigError(f"{inst}: sync pulse output on the index pin needs a mode with {inst}:I")
        if sync_out == "strobe" and not has_strobe:
            raise ConfigError(f"{inst}: sync pulse output on the strobe pin needs a mode with {inst}:S")
        cycles = 1
        if sync_out != "none":
            width_us = cfg_float(project, f"{inst}.compare_pulse_us")
            cycles = pulse_cycles(clock, width_us)
        config = [enum_value(project, f"{inst}.compare_sync_out", SYNC_OUT),
                  enum_value(project, f"{inst}.compare_shadow", SHADOW)]
        body.append(f"EQEP_setCompareConfig({base}, {' | '.join(config)}, {value}U, {cycles}U);"
                    + (f" /* pulse {cycles * 4e6 / clock:g} us */" if sync_out != "none" else ""))
        if sync_out != "none" and str(p("compare_polarity")) == "low":
            # no driver API for QPOSCTL.PCPOL: register access through sp28038.h
            body.append(f"{inst}->QPOSCTL |= EQEP_QPOSCTL_PCPOL_MASK; /* active low sync pulse */")
        body.append(f"EQEP_enableCompare({base});")
        text.append(f"compare {value}")

    # ------------------------------------------------------------ interrupts
    requires = {
        "int_pce": reset_mode == "index",
        "int_wto": watchdog,
        "int_pcr": compare and str(p("compare_shadow")) != "none",
        "int_pcm": compare,
        "int_sel": has_strobe,
        "int_iel": has_index,
        "int_uto": unit_timer,
    }
    sources = [flag for name, flag in INTERRUPTS.items() if b(name) and requires.get(name, True)]
    vector = irq_enabled(project, inst)
    if sources and not vector:
        raise ConfigError(f"{inst}: interrupt sources are selected but the {inst} vector is disabled in NVIC")
    if sources:
        m.defines.append(f"#define CSP_{inst}_INT_MASK ({flags(sources)})")
    body += ["", f"EQEP_clearStatus({base}, {STS_W1C});",
             f"EQEP_clearInterruptStatus({base}, {INT_ALL} | EQEP_INT_GLOBAL);"]
    if sources:
        body.append(f"EQEP_enableInterrupt({base}, CSP_{inst}_INT_MASK);")
    if b("start"):
        body += [
            "",
            f"EQEP_enableModule({base});",
            f"EQEP_setSWPositionInit({base}, true); /* QPOSCNT = QPOSINIT */",
            f"EQEP_setSWPositionInit({base}, false);",
        ]
    m.call(Function(f"csp_{low}_init", body, f"{inst}: {', '.join(text)}", static=True))

    if vector:
        if not sources:
            m.notes.append(f"{inst}: the vector is enabled in NVIC but no interrupt source is selected")
        mask = f"CSP_{inst}_INT_MASK" if sources else INT_ALL
        irq_handler(m, inst, [
            f"uint16_t flags = EQEP_getInterruptStatus({base}) & ({mask});",
            "",
            "/* clear the events and the global flag so the next event raises a new interrupt (RM 16.9) */",
            f"EQEP_clearInterruptStatus({base}, flags | EQEP_INT_GLOBAL);",
            f"csp_{low}_callback(flags);",
        ])
        m.declarations.append(
            f"/* called from {inst}_IRQHandler with the EQEP_INT_* flags (weak, override it) */\n"
            f"void csp_{low}_callback(uint16_t flags);"
        )
        m.globals += [f"__attribute__((weak)) void csp_{low}_callback(uint16_t flags)", "{", "    (void)flags;", "}"]

