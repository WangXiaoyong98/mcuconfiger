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
# @file        adc.py
#
# ADCA/ADCB/ADCC through the vendor ADC driver (adc.h). Power-up follows RM
# 14.9 (clock, prescaler, ADCPWDNZ, one delay for every ADC) after leaving the
# ADC reset state (ADCCTL1.RSTCLR resets to 1). ADCCLK = SYSCLK / PRESCALE and
# the sample window (ACQPS) is counted in ADCCLK cycles (RM 14.10 and
# 14.12.2.19: "000h~004h 采样窗口为 4 个 ADCCLK ... 1FFh 511 个 ADCCLK"), so
# ACQPS is the cycle count itself (the vendor ADC_setupSOC() writes it as is).
#

from __future__ import annotations

import math

from csp.project import Project

from ..chipdata import pinmux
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

SOCS = 16
INTS = 4
PPBS = 4

# The RM gives no ADCCLK limit (it refers to the datasheet); 50 MHz is the
# limit of the TI F28004x class converter this ADC is modelled on.
ADC_CLOCK_MAX_HZ = 50_000_000
ACQPS_MIN = 4  # ADCCLK cycles (RM 14.10 / 14.12.2.19)
ACQPS_MAX = 511  # 9-bit ACQPS field
POWER_UP_US = 1000  # RM 14.9 step 4 refers to the datasheet; TI F28004x class value (500 us) with margin
CHANNELS = {"ADCA": 8, "ADCB": 8, "ADCC": 16}  # RM figure 13-1 / table 13-1

TRIGGERS = {
    "sw": "ADC_TRIGGER_SW_ONLY",
    "ptim0": "ADC_TRIGGER_CPU1_TINT0",
    "ptim1": "ADC_TRIGGER_CPU1_TINT1",
    "ptim2": "ADC_TRIGGER_CPU1_TINT2",
    "gpio": "ADC_TRIGGER_GPIO",
    **{f"epwm{i}_soc{ab}": f"ADC_TRIGGER_EPWM{i}_SOC{ab.upper()}" for i in range(1, 8) for ab in "ab"},
}
TRIGGER_TEXT = {
    "sw": "software",
    "ptim0": "PTIM TINT0",
    "ptim1": "PTIM TINT1",
    "ptim2": "PTIM TINT2",
    "gpio": "Input X-BAR INPUT5",
    **{f"epwm{i}_soc{ab}": f"EPWM{i} SOC{ab.upper()}" for i in range(1, 8) for ab in "ab"},
}
PRIORITY = {  # ADCSOCPRICTL.SOCPRIORITY -> ADC_PriorityMode
    0: "ADC_PRI_ALL_ROUND_ROBIN",
    1: "ADC_PRI_SOC0_HIPRI",
    **{n: f"ADC_PRI_THRU_SOC{n - 1}_HIPRI" for n in range(2, 16)},
    16: "ADC_PRI_ALL_HIPRI",
}
INT_SOC_TRIGGER = {"adcint1": "ADC_INT_SOC_TRIGGER_ADCINT1", "adcint2": "ADC_INT_SOC_TRIGGER_ADCINT2"}
PULSE = {"end_of_conv": "ADC_PULSE_END_OF_CONV", "end_of_acq": "ADC_PULSE_END_OF_ACQ_WIN"}
PPB_FLAGS = {
    "none": [],
    "hi": ["ADC_EVT_TRIPHI"],
    "lo": ["ADC_EVT_TRIPLO"],
    "hi_lo": ["ADC_EVT_TRIPHI", "ADC_EVT_TRIPLO"],
    "zero": ["ADC_EVT_ZERO"],
    "all": ["ADC_EVT_TRIPHI", "ADC_EVT_TRIPLO", "ADC_EVT_ZERO"],
}
PPB_BITS = {"ADC_EVT_TRIPHI": 1, "ADC_EVT_TRIPLO": 2, "ADC_EVT_ZERO": 4}


# ----------------------------------------------------------------------------
# analog pins (shared with filters/cmp.py)
# ----------------------------------------------------------------------------
analog_pads = pinmux.analog_pads


def check_analog_pin(project: Project, signal: str) -> str:
    """Pin that provides ``signal``; ConfigError when the pad is missing or used digitally.

    A pad assigned to another analog function of the same pad (for example
    COMP1A while ADCA converts ADCINA2) is accepted: the analog inputs of one
    pad can be used at the same time (RM 13.1.2).
    """
    pins = cfg(project, "pins", {}) or {}
    pads = analog_pads(signal)
    if not pads:
        raise ConfigError(f"{signal} has no pin on this package")
    for pad in pads:
        if (pins.get(pad) or {}).get("function") == signal:
            return pad
    for pad in pads:
        function = (pins.get(pad) or {}).get("function") or ""
        if pinmux.is_analog_signal(function) or function == "GPIO:Analog":
            return pad
    for pad in pads:
        function = (pins.get(pad) or {}).get("function") or ""
        if function:
            raise ConfigError(f"{signal}: pin {pad} is used as {function}, not as an analog input")
    raise ConfigError(f"{signal} is not assigned to a pin ({' / '.join(pads)})")


def ceil_cycles(seconds: float, freq: float) -> int:
    """Cycles of ``freq`` that cover ``seconds`` (rounded up, float noise ignored)."""
    return int(math.ceil(seconds * freq - 1e-6))


def _prescaler(inst: str, sysclk: float, target: float) -> int:
    if target > ADC_CLOCK_MAX_HZ:
        raise ConfigError(f"{inst}: ADCCLK {hz(target)} is above the {hz(ADC_CLOCK_MAX_HZ)} converter limit")
    for div in range(1, 17):
        if sysclk / div <= target * (1 + 1e-9):
            return div
    raise ConfigError(f"{inst}: ADCCLK {hz(target)} is not reachable, SYSCLK {hz(sysclk)} / 16 = {hz(sysclk / 16)}")


# ----------------------------------------------------------------------------
# generator
# ----------------------------------------------------------------------------
def _instance(project: Project, m: Model, inst: str, sysclk: float) -> tuple[list[str], list[str]]:
    """(power-up lines, configuration body) of one ADC; adds defines / handlers to ``m``."""
    low = inst.lower()
    base = f"{inst}_BASE"
    result = f"{inst}RESULT_BASE"

    target = cfg_float(project, f"{inst}.clock_mhz") * 1e6
    div = _prescaler(inst, sysclk, target)
    adcclk = sysclk / div
    pulse = str(cfg(project, f"{inst}.int_pulse"))
    if pulse not in PULSE:
        raise ConfigError(f"{inst}.int_pulse: unsupported value {pulse!r}")
    power = [
        f"/* {inst}: ADCCLK = SYSCLK {hz(sysclk)} / {div} = {hz(adcclk)} */",
        f"ADC_ExitReset({base}); /* ADCCTL1.RSTCLR resets to 1 (ADC held in reset) */",
        f"ADC_setPrescaler({base}, ADC_CLK_DIV_{div}_0);",
        f"ADC_setInterruptPulseMode({base}, {PULSE[pulse]});",
        f"ADC_enableConverter({base}); /* ADCCTL1.ADCPWDNZ */",
    ]

    vref = cfg_float(project, f"{inst}.vref")
    m.defines += [
        "",
        f"/* {inst} */",
        f"#define CSP_{inst}_CLOCK_HZ ({int(round(adcclk))}U) /* ADCCLK = SYSCLK / {div} */",
        f"#define CSP_{inst}_VREF_MV ({int(round(vref * 1000))}U) /* VREFHI - VREFLO */",
        f"#define CSP_{inst}_TO_MV(code) ((((uint32_t)(code)) * CSP_{inst}_VREF_MV) / 4096U)",
    ]

    # ------------------------------------------------------------------ SOCs
    body: list[str] = []
    enabled_socs: list[int] = []
    int_triggers: dict[int, str] = {}
    pins = []
    for n in range(SOCS):
        if not cfg_bool(project, f"{inst}.soc{n}_enable"):
            continue
        enabled_socs.append(n)
        channel = str(cfg(project, f"{inst}.soc{n}_channel"))
        if not channel.startswith("IN") or not channel[2:].isdigit() or int(channel[2:]) >= CHANNELS[inst]:
            raise ConfigError(f"{inst} SOC{n}: channel {channel} does not exist (ADCIN0..{CHANNELS[inst] - 1})")
        pad = check_analog_pin(project, f"{inst}:{channel}")
        pins.append(pad)
        trigger = str(cfg(project, f"{inst}.soc{n}_trigger"))
        if trigger not in TRIGGERS:
            raise ConfigError(f"{inst} SOC{n}: unsupported trigger {trigger!r}")
        window_ns = cfg_int(project, f"{inst}.soc{n}_sample_ns")
        cycles = ceil_cycles(window_ns * 1e-9, adcclk)
        if cycles < ACQPS_MIN:
            raise ConfigError(
                f"{inst} SOC{n}: sample window {window_ns} ns is shorter than {ACQPS_MIN} ADCCLK "
                f"({ACQPS_MIN * 1e9 / adcclk:.0f} ns at {hz(adcclk)})"
            )
        if cycles > ACQPS_MAX:
            raise ConfigError(
                f"{inst} SOC{n}: sample window {window_ns} ns needs {cycles} ADCCLK, ACQPS allows {ACQPS_MAX} "
                f"({ACQPS_MAX * 1e9 / adcclk:.0f} ns at {hz(adcclk)}); lower the ADC clock"
            )
        body += [
            f"/* SOC{n}: ADCIN{channel[2:]} ({pad}), {TRIGGER_TEXT[trigger]}, {cycles} ADCCLK = "
            f"{cycles * 1e9 / adcclk:.0f} ns */",
            f"ADC_setupSOC({base}, ADC_SOC_NUMBER{n}, {TRIGGERS[trigger]}, ADC_CH_ADCIN{channel[2:]}, {cycles}U);",
        ]
        retrigger = str(cfg(project, f"{inst}.soc{n}_int_trigger"))
        if retrigger != "none":
            if retrigger not in INT_SOC_TRIGGER:
                raise ConfigError(f"{inst} SOC{n}: unsupported ADCINT trigger {retrigger!r}")
            int_triggers[n] = retrigger
            body.append(f"ADC_setInterruptSOCTrigger({base}, ADC_SOC_NUMBER{n}, {INT_SOC_TRIGGER[retrigger]});")
        m.defines.append(
            f"#define CSP_{inst}_SOC{n}_RESULT() ADC_readResult({result}, ADC_SOC_NUMBER{n}) /* ADCIN{channel[2:]} */"
        )
    if not enabled_socs:
        raise ConfigError(f"{inst}: enable at least one SOC")
    mask = sum(1 << n for n in enabled_socs)
    m.defines += [
        f"#define CSP_{inst}_SOC_MASK (0x{mask:04X}U) /* enabled SOCs */",
        f"/* software start of every enabled SOC (works whatever their trigger is) */",
        f"#define CSP_{inst}_START() ADC_forceMultipleSOC({base}, CSP_{inst}_SOC_MASK)",
    ]

    # ------------------------------------------------------------------ priority / burst
    priority = cfg_int(project, f"{inst}.priority")
    if priority not in PRIORITY:
        raise ConfigError(f"{inst}: SOC priority {priority} outside 0..16")
    body += ["", f"ADC_setSOCPriority({base}, {PRIORITY[priority]});"]
    if cfg_bool(project, f"{inst}.burst_enable"):
        size = cfg_int(project, f"{inst}.burst_size")
        trigger = str(cfg(project, f"{inst}.burst_trigger"))
        round_robin = list(range(priority, SOCS))
        if trigger not in TRIGGERS:
            raise ConfigError(f"{inst}: unsupported burst trigger {trigger!r}")
        if not 1 <= size <= len(round_robin):
            raise ConfigError(f"{inst}: burst size {size} must be 1..{len(round_robin)} (number of round robin SOCs)")
        missing = [n for n in round_robin if n not in enabled_socs]
        if missing:
            raise ConfigError(
                f"{inst}: burst mode walks every round robin SOC (SOC{priority}..SOC15); enable SOC"
                f"{', SOC'.join(map(str, missing))} or raise the SOC priority so they become high priority"
            )
        body += [
            f"/* burst: {TRIGGER_TEXT[trigger]} converts {size} round robin SOC(s) per trigger */",
            f"ADC_setBurstModeConfig({base}, {TRIGGERS[trigger]}, {size}U);",
            f"ADC_enableBurstMode({base});",
        ]

    # ------------------------------------------------------------------ interrupts
    if pulse == "end_of_acq":
        delay_ns = cfg_int(project, f"{inst}.int_delay_ns")
        delay = ceil_cycles(delay_ns * 1e-9, sysclk) if delay_ns > 0 else 0
        if delay > 0xFFFF:
            raise ConfigError(f"{inst}: early interrupt delay {delay_ns} ns needs {delay} SYSCLK cycles (max 65535)")
        body.append(f"ADC_setInterruptCycleOffset({base}, {delay}U); /* {delay_ns} ns after the acquisition window */")
    int_enabled: list[int] = []
    for k in range(1, INTS + 1):
        vector = f"{inst}_INT{k}"
        if not cfg_bool(project, f"{inst}.int{k}_enable"):
            if irq_enabled(project, vector):
                raise ConfigError(f"{vector} is enabled in NVIC but ADCINT{k} of {inst} is disabled")
            continue
        int_enabled.append(k)
        source = str(cfg(project, f"{inst}.int{k}_source"))
        soc = int(source[3:]) if source.startswith("soc") and source[3:].isdigit() else -1
        if soc not in enabled_socs:
            raise ConfigError(f"{inst} ADCINT{k}: source EOC{soc if soc >= 0 else source} belongs to a disabled SOC")
        number = f"ADC_INT_NUMBER{k}"
        continuous = cfg_bool(project, f"{inst}.int{k}_continuous")
        body += [
            "",
            f"/* ADCINT{k}: EOC{soc}{', continuous' if continuous else ''} */",
            f"ADC_setInterruptSource({base}, {number}, ADC_SOC_NUMBER{soc});",
            f"ADC_{'enable' if continuous else 'disable'}ContinuousMode({base}, {number});",
            f"ADC_clearInterruptStatus({base}, {number});",
            f"ADC_clearInterruptOverflowStatus({base}, {number});",
            f"ADC_enableInterrupt({base}, {number});",
        ]
        if cfg_bool(project, f"{inst}.int{k}_dma"):
            body.append(f"ADC_DMARequestEnable({base}, ADC_DMA_NUMBER{k});")
        m.defines += [
            f"#define CSP_{inst}_INT{k}_FLAG() ADC_getInterruptStatus({base}, {number})",
            f"#define CSP_{inst}_INT{k}_CLEAR() ADC_clearInterruptStatus({base}, {number})",
        ]
        if irq_enabled(project, vector):
            m.declarations.append(f"/* called from {vector}_IRQHandler (weak, override it) */\nvoid csp_{low}_int{k}_callback(void);")
            m.globals += [f"__attribute__((weak)) void csp_{low}_int{k}_callback(void)", "{", "}"]
            irq_handler(
                m,
                vector,
                [
                    f"ADC_clearInterruptStatus({base}, {number});",
                    f"if (ADC_getInterruptOverflowStatus({base}, {number}))",
                    "{",
                    "    /* an EOC arrived while the flag was still set (RM 14.7.1) */",
                    f"    ADC_clearInterruptOverflowStatus({base}, {number});",
                    f"    ADC_clearInterruptStatus({base}, {number});",
                    f"    csp_adc_overflow_callback({base}, {number});",
                    "}",
                    f"csp_{low}_int{k}_callback();",
                ],
                f"{inst} ADCINT{k}: acknowledge the flag and call csp_{low}_int{k}_callback()",
            )
    for n, retrigger in int_triggers.items():
        k = int(retrigger[-1])
        if k not in int_enabled:
            raise ConfigError(f"{inst} SOC{n}: re-trigger from ADCINT{k} needs ADCINT{k} enabled")

    # ------------------------------------------------------------------ post-processing blocks
    evt_int_mask = 0
    for p in range(1, PPBS + 1):
        if not cfg_bool(project, f"{inst}.ppb{p}_enable"):
            continue
        number = f"ADC_PPB_NUMBER{p}"
        source = str(cfg(project, f"{inst}.ppb{p}_soc"))
        soc = int(source[3:]) if source.startswith("soc") and source[3:].isdigit() else -1
        if soc not in enabled_socs:
            raise ConfigError(f"{inst} PPB{p}: SOC{soc if soc >= 0 else source} is not enabled")
        offcal = cfg_int(project, f"{inst}.ppb{p}_offcal")
        offref = cfg_int(project, f"{inst}.ppb{p}_offref")
        hi = cfg_int(project, f"{inst}.ppb{p}_limit_hi")
        lo = cfg_int(project, f"{inst}.ppb{p}_limit_lo")
        if not -512 <= offcal <= 511:
            raise ConfigError(f"{inst} PPB{p}: offset calibration {offcal} outside -512..511 (10-bit OFFCAL)")
        if not 0 <= offref <= 4095:
            raise ConfigError(f"{inst} PPB{p}: reference {offref} outside 0..4095")
        if not (-4096 <= hi <= 4095 and -4096 <= lo <= 4095):
            raise ConfigError(f"{inst} PPB{p}: limits must be -4096..4095 (13-bit signed, RM 14.12.2.28)")
        epwm = str(cfg(project, f"{inst}.ppb{p}_epwm"))
        interrupt = str(cfg(project, f"{inst}.ppb{p}_interrupt"))
        if epwm not in PPB_FLAGS or interrupt not in PPB_FLAGS:
            raise ConfigError(f"{inst} PPB{p}: unsupported event selection")
        body += [
            "",
            f"/* PPB{p}: SOC{soc}, offset {offcal}, reference {offref}, limits {lo}..{hi} */",
            f"ADC_setupPPB({base}, {number}, ADC_SOC_NUMBER{soc});",
            f"ADC_setPPBCalibrationOffset({base}, {number}, {offcal});",
            f"ADC_setPPBReferenceOffset({base}, {number}, {offref}U);",
            f"ADC_{'enable' if cfg_bool(project, f'{inst}.ppb{p}_invert') else 'disable'}PPBTwosComplement({base}, {number});",
            f"ADC_setPPBTripLimits({base}, {number}, {hi}, {lo});",
            f"ADC_{'enable' if cfg_bool(project, f'{inst}.ppb{p}_cbc') else 'disable'}PPBEventCBCClear({base}, {number});",
            f"ADC_clearPPBEventStatus({base}, {number}, ADC_EVT_TRIPHI | ADC_EVT_TRIPLO | ADC_EVT_ZERO);",
        ]
        if PPB_FLAGS[epwm]:
            body.append(f"ADC_enablePPBEvent({base}, {number}, {' | '.join(PPB_FLAGS[epwm])});")
        if PPB_FLAGS[interrupt]:
            body.append(f"ADC_enablePPBEventInterrupt({base}, {number}, {' | '.join(PPB_FLAGS[interrupt])});")
            evt_int_mask |= sum(PPB_BITS[f] for f in PPB_FLAGS[interrupt]) << ((p - 1) * 4)
        m.defines += [
            f"#define CSP_{inst}_PPB{p}_RESULT() ADC_readPPBResult({result}, {number}) /* SOC{soc} - reference */",
            f"#define CSP_{inst}_PPB{p}_EVENTS() ADC_getPPBEventStatus({base}, {number}) /* ADC_EVT_TRIPHI/TRIPLO/ZERO */",
        ]
    vector = f"{inst}_EVT"
    if irq_enabled(project, vector):
        if not evt_int_mask:
            raise ConfigError(f"{vector} is enabled in NVIC but no PPB event of {inst} raises it")
        m.declarations.append(
            f"/* called from {vector}_IRQHandler with the ADCEVTSTAT bits (PPBn: bits 4(n-1)..4(n-1)+2) */\n"
            f"void csp_{low}_evt_callback(uint32_t flags);"
        )
        m.globals += [f"__attribute__((weak)) void csp_{low}_evt_callback(uint32_t flags)", "{", "    (void)flags;", "}"]
        irq_handler(
            m,
            vector,
            [
                f"uint32_t flags = HWREG({base} + ADC_O_EVTSTAT) & HWREG({base} + ADC_O_EVTINTSEL);",
                "",
                f"HWREG({base} + ADC_O_EVTCLR) = flags; /* write 1 to clear */",
                f"csp_{low}_evt_callback(flags);",
            ],
            f"{inst} PPB events: acknowledge ADCEVTSTAT and call csp_{low}_evt_callback()",
        )

    m.notes.append(f"{inst}: ADCCLK {hz(adcclk)}, SOC {', '.join(map(str, enabled_socs))}, pins {', '.join(dict.fromkeys(pins))}")
    return power, body


def _model(project: Project, summary=None) -> Model:
    m = Model()
    active = [i for i in instances(project, "ADC") if str(cfg(project, f"{i}.mode")) != "disable"]
    if not active:
        return m
    sysclk = clock_hz(project, "core")
    if sysclk <= 0:
        raise ConfigError("ADC: SYSCLK has no clock")

    power = ["/* RM 14.9 power-up: clock, prescaler, ADCPWDNZ, then one delay for every ADC */"]
    for inst in active:
        power += clock_enable(inst)
    bodies = []
    for inst in active:
        lines, body = _instance(project, m, inst, sysclk)
        power += [""] + lines
        bodies.append((inst, body))
    loops = int(math.ceil(POWER_UP_US * sysclk / 1e6))
    power += [
        "",
        f"/* analog power-up time before the first conversion: >= {POWER_UP_US} us (at least one",
        "   SYSCLK cycle per SysCtl_delay() loop, so the real delay is longer) */",
        f"SysCtl_delay({loops}U);",
    ]
    m.call(Function("csp_adc_power_up", power, "ungate, configure the clock of and power up every used ADC", static=True))
    for inst, body in bodies:
        m.call(Function(f"csp_{inst.lower()}_init", body, f"{inst}: SOCs, interrupts and post-processing", static=True))

    if any(f.name.endswith("_IRQHandler") and "_INT" in f.name for f in m.functions):
        m.declarations.append(
            "/* called from the ADC interrupt handlers on an ADCINT overflow (weak, override it) */\n"
            "void csp_adc_overflow_callback(uint32_t base, ADC_IntNumber intNumber);"
        )
        m.globals += [
            "__attribute__((weak)) void csp_adc_overflow_callback(uint32_t base, ADC_IntNumber intNumber)",
            "{",
            "    (void)base;",
            "    (void)intNumber;",
            "}",
        ]
    return m
