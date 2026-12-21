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
# @file        lptim.py
#
# LPTIM (RM chapter 24): 16-bit time / pulse counter. The prescaler and the
# compare value are computed here from the selected clock (PSR[PCS], RM table
# 24-1). LPTIM_Init() does not ungate the module clock (ISP1CGC1[LPTIM]).
#
# The LPTIM vector (IRQ 108, LPTIM_IRQn in sp28038.h and RM table 2-x) is not
# part of chipdata/irq.py yet: the compare interrupt is rejected until it is,
# because the generated vector table leaves the slot empty.
#

from __future__ import annotations

from csp.project import Project

from ..chipdata import irq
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
    hz,
    instances,
    irq_enabled,
    irq_handler,
)
from .ptim import fmt_time
from .sysctl import clock_hz

# SYSCTL.lptim_clksrc (clock configuration page) -> PSR[PCS] value (RM table 24-1), C comment
SOURCES = {
    "IOSC8M": ("LPTIM_PrescalerClock_0", "IOSC 8 MHz"),
    "LPO": ("LPTIM_PrescalerClock_1", "LPO 1 kHz"),
    "IOSC30K": ("LPTIM_PrescalerClock_2", "IOSC 30 kHz"),
    "XOSC": ("LPTIM_PrescalerClock_3", "external oscillator"),
}
MAX_COUNT = 0x10000  # CMR is 16 bits: period = CMR + 1 counts
MAX_ERROR = 0.02
UNLOCK = "SYSCTRL->UNLOCK = 0x5A5AU; /* POWERCFG is write protected */"


def iosc30k_on(comment: str) -> list[str]:
    """Power the 30 kHz oscillator up (POWERCFG[IOSC30K_PD], harmless when it already runs)."""
    return [UNLOCK, f"SYSCTRL->POWERCFG &= ~SYSCTRL_POWERCFG_IOSC32K_PD_MASK; /* IOSC 30 kHz on: {comment} */"]


def timer_prescaler(src_hz: float, period_s: float, choice: str) -> tuple[int | None, int]:
    """(PRESCALE or None for bypass, counts) for a period; rejects unreachable values."""
    total = period_s * src_hz
    if choice == "auto":
        options = [None] + list(range(16))
    elif choice == "bypass":
        options = [None]
    else:
        options = [int(choice[3:]).bit_length() - 2]
    for value in options:
        div = 1 if value is None else 1 << (value + 1)
        counts = int(round(total / div))
        if counts <= MAX_COUNT:
            break
    if counts > MAX_COUNT:
        raise ConfigError(f"LPTIM: {fmt_time(period_s)} exceeds the 16-bit counter at {hz(src_hz)} / {div} "
                          f"(max {fmt_time(MAX_COUNT * div / src_hz)})")
    if counts < 1:
        raise ConfigError(f"LPTIM: {fmt_time(period_s)} is shorter than one count ({fmt_time(div / src_hz)})")
    error = abs(counts * div / src_hz - period_s) / period_s
    if error > MAX_ERROR:
        raise ConfigError(f"LPTIM: {fmt_time(period_s)} is not reachable from {hz(src_hz)} / {div} "
                          f"(closest {fmt_time(counts * div / src_hz)}, {error:.1%})")
    return value, counts


def _model(project: Project, summary=None) -> Model:
    m = Model()
    if not instances(project, "LPTIM"):
        return m
    mode = str(cfg(project, "LPTIM.mode"))
    if mode == "disable":
        return m
    source = str(cfg(project, "SYSCTL.lptim_clksrc"))  # clock configuration page
    if source not in SOURCES:
        raise ConfigError(f"LPTIM: unknown clock source {source!r} (SYSCTL.lptim_clksrc)")
    pcs, clock_text = SOURCES[source]
    src = clock_hz(project, "LPTIM")
    if src <= 0:
        raise ConfigError(f"LPTIM: the LPTIM clock {clock_text} is not running (clock configuration page)")

    body = ["lptim_config_t config;", ""]
    if source == "IOSC30K":
        body += iosc30k_on("LPTIM clock") + [""]
    body.append("LPTIM_GetDefaultConfig(&config);")
    free = cfg_bool(project, "LPTIM.free_running")
    if mode == "timer":
        value, counts = timer_prescaler(src, cfg_float(project, "LPTIM.period_ms") * 1e-3,
                                        str(cfg(project, "LPTIM.prescaler")))
        div = 1 if value is None else 1 << (value + 1)
        period = counts * div / src
        what = f"{counts} x {fmt_time(div / src)} = {fmt_time(period)}"
        if free:
            what += f", then every {fmt_time(MAX_COUNT * div / src)} (free running)"
        body += [
            "config.timerMode = LPTIM_TimerModeTimeCounter;",
            f"config.bypassPrescaler = {c_bool(value is None)};",
            f"config.value = LPTIM_Prescale_Glitch_{value or 0}; /* {clock_text} / {div} = {hz(src / div)} */",
        ]
    else:
        pin = int(mode[-1])
        counts = cfg_int(project, "LPTIM.pulse_count")
        if not 1 <= counts <= MAX_COUNT:
            raise ConfigError(f"LPTIM: pulse count {counts} is outside 1..{MAX_COUNT}")
        filt = str(cfg(project, "LPTIM.glitch_filter"))
        value = None if filt == "bypass" else int(filt[1:]).bit_length() - 1
        if value is not None and not 1 <= value <= 15:
            raise ConfigError(f"LPTIM: unsupported glitch filter {filt!r}")
        what = f"{counts} pulse(s) on LPTIM_{pin}"
        body += [
            "config.timerMode = LPTIM_TimerModePulseCounter;",
            f"config.pinSelect = LPTIM_PinSelectInput_{pin}; /* LPTIM_{pin} pin (LPTIM:ALT{pin}) */",
            "config.pinPolarity = "
            + enum_value(project, "LPTIM.polarity", {"rising": "LPTIM_PinPolarityActiveHigh;",
                                                      "falling": "LPTIM_PinPolarityActiveLow;"}),
            f"config.bypassPrescaler = {c_bool(value is None)};",
            f"config.value = LPTIM_Prescale_Glitch_{value or 0};"
            + ("" if value is None else f" /* input stable for {1 << value} edges of {clock_text} */"),
        ]
    body += [
        f"config.enableFreeRunning = {c_bool(free)};",
        f"config.prescalerClockSource = {pcs}; /* {clock_text} (clock configuration page) */",
        "LPTIM_Init(LPTIM, &config);",
        "LPTIM_SetTimerPeriod(LPTIM, CSP_LPTIM_COMPARE_COUNTS);",
    ]
    m.defines.append(f"#define CSP_LPTIM_COMPARE_COUNTS ({counts}U) /* CMR + 1: {what} */")

    has_vector = "LPTIM" in irq.by_name()
    if cfg_bool(project, "LPTIM.interrupt"):
        if not has_vector:
            raise ConfigError("LPTIM: the LPTIM vector (IRQ 108) is missing from the vector table "
                              "(chipdata/irq.py); poll csp_lptim_expired() instead")
        if not irq_enabled(project, "LPTIM"):
            raise ConfigError("LPTIM: the compare interrupt needs LPTIM enabled in NVIC")
        body.append("LPTIM_EnableInterrupts(LPTIM, (uint32_t)LPTIM_TimerInterruptEnable);")
    if has_vector and irq_enabled(project, "LPTIM"):
        irq_handler(m, "LPTIM", [
            "if ((LPTIM_GetStatusFlags(LPTIM) & (uint32_t)LPTIM_TimerCompareFlag) != 0U)",
            "{",
            "    LPTIM_ClearStatusFlags(LPTIM, (uint32_t)LPTIM_TimerCompareFlag);",
            "    csp_lptim_callback();",
            "}",
        ], "LPTIM compare match (CSR[TCF])")
        m.declarations.append("/* called from LPTIM_IRQHandler (weak, override it) */\nvoid csp_lptim_callback(void);")
        m.globals += ["__attribute__((weak)) void csp_lptim_callback(void)", "{", "}"]
    if cfg_bool(project, "LPTIM.start"):
        body.append("LPTIM_StartTimer(LPTIM);")

    m.call(Function("csp_lptim_config", body, f"LPTIM: {what}", static=True))
    m.init[:0] = clock_enable("LPTIM")
    m.functions += [
        Function("csp_lptim_start", ["LPTIM_StartTimer(LPTIM);"], "start the LPTIM (CSR[TEN] = 1)", user_code=False),
        Function("csp_lptim_stop", ["LPTIM_StopTimer(LPTIM); /* also resets CNR and TCF */"],
                 "stop the LPTIM", user_code=False),
        Function("csp_lptim_get_count", ["return LPTIM_GetCurrentTimerCount(LPTIM);"],
                 "current counter value (CNR is latched by a write before the read)", returns="uint32_t",
                 user_code=False),
        Function(
            "csp_lptim_expired",
            [
                "if ((LPTIM_GetStatusFlags(LPTIM) & (uint32_t)LPTIM_TimerCompareFlag) == 0U)",
                "{",
                "    return false;",
                "}",
                "LPTIM_ClearStatusFlags(LPTIM, (uint32_t)LPTIM_TimerCompareFlag);",
                "return true;",
            ],
            "polls and clears the compare flag (CSR[TCF])",
            returns="bool",
            user_code=False,
        ),
    ]
    m.notes.append("the LPTIM compare event is also a hardware trigger (asserted until the next count)")
    return m
