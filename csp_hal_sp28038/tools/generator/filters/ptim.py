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
# @file        ptim.py
#
# PTIM (RM chapter 23): four 32-bit down counters clocked by the bus clock.
# LDVAL = ticks - 1 is computed here from the clock tree; chained channels
# (TCTRLn[CHN]) count expirations of channel n - 1. The vendor PTIM_Init()
# only clears MDIS/FRZ, so the clock gate is opened with clock_enable().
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
    hz,
    instances,
    irq_enabled,
    irq_handler,
)
from .sysctl import clock_hz

CHANNELS = 4
MAX_TICKS = 0xFFFFFFFF
MAX_ERROR = 0.01  # relative period error accepted for rounded LDVAL values


def fmt_time(seconds: float) -> str:
    """Human readable duration for comments."""
    for unit, scale in (("s", 1.0), ("ms", 1e-3), ("us", 1e-6)):
        if seconds >= scale:
            return f"{seconds / scale:.6g} {unit}"
    return f"{seconds * 1e9:.6g} ns"


def channel_ticks(bus_hz: float, wanted_s: float, name: str) -> int:
    """Bus clock ticks of one period (LDVAL + 1); rejects unreachable periods."""
    if wanted_s <= 0:
        raise ConfigError(f"{name}: the period must be positive")
    ticks = int(round(wanted_s * bus_hz))
    if ticks < 1:
        raise ConfigError(f"{name}: {fmt_time(wanted_s)} is shorter than one bus clock ({hz(bus_hz)})")
    if ticks > MAX_TICKS:
        raise ConfigError(f"{name}: {fmt_time(wanted_s)} exceeds the 32-bit counter "
                          f"({fmt_time(MAX_TICKS / bus_hz)} at {hz(bus_hz)}); chain it to the previous channel")
    error = abs(ticks / bus_hz - wanted_s) / wanted_s
    if error > MAX_ERROR:
        raise ConfigError(f"{name}: {fmt_time(wanted_s)} is not reachable from {hz(bus_hz)} "
                          f"(closest {fmt_time(ticks / bus_hz)}, {error:.1%})")
    return ticks


def _model(project: Project, summary=None) -> Model:
    m = Model()
    if not instances(project, "PTIM") or str(cfg(project, "PTIM.mode")) == "disable":
        return m
    bus = clock_hz(project, "bus")
    if bus <= 0:
        raise ConfigError("PTIM: the bus clock is not running")

    body = [
        "ptim_config_t config;",
        "",
        "PTIM_GetDefaultConfig(&config);",
        f"config.enableRunInDebug = {c_bool(cfg_bool(project, 'PTIM.run_in_debug'))};",
        "PTIM_Init(PTIM, &config); /* MCR[MDIS] = 0, all channels stopped */",
    ]
    periods: dict[int, float] = {}
    starts: list[int] = []
    callbacks: list[str] = []
    for ch in range(CHANNELS):
        p = f"PTIM.ch{ch}_"
        if not cfg_bool(project, f"{p}enable"):
            continue
        chn = f"PTIM_Chnl_{ch}"
        chained = ch > 0 and cfg_bool(project, f"{p}chain")
        if chained:
            if ch - 1 not in periods:
                raise ConfigError(f"PTIM channel {ch} is chained to channel {ch - 1}, which is not enabled")
            ticks = cfg_int(project, f"{p}chain_count")
            if not 1 <= ticks <= MAX_TICKS:
                raise ConfigError(f"PTIM channel {ch}: chain count {ticks} is outside 1..{MAX_TICKS}")
            period = ticks * periods[ch - 1]
            what = f"{ticks} x channel {ch - 1} = {fmt_time(period)}"
        else:
            if str(cfg(project, f"{p}timing")) == "frequency":
                freq = cfg_float(project, f"{p}freq_hz")
                if freq <= 0:
                    raise ConfigError(f"PTIM channel {ch}: the frequency must be positive")
                wanted = 1.0 / freq
            else:
                wanted = cfg_float(project, f"{p}period_us") * 1e-6
            ticks = channel_ticks(bus, wanted, f"PTIM channel {ch}")
            period = ticks / bus
            what = f"{ticks} bus clocks = {fmt_time(period)} ({1.0 / period:.6g} Hz)"
        periods[ch] = period
        m.defines.append(f"#define CSP_PTIM_CH{ch}_TICKS ({ticks}U) /* LDVAL{ch} + 1: {what} */")
        body += [
            "",
            f"/* channel {ch}: {what} */",
            f"PTIM_SetTimerPeriod(PTIM, {chn}, CSP_PTIM_CH{ch}_TICKS);",
            f"PTIM_SetTimerChainMode(PTIM, {chn}, {c_bool(chained)});",
            f"PTIM_ClearStatusFlags(PTIM, {chn}, (uint32_t)PTIM_TimerFlag);",
        ]
        irq = f"PTIM_CH{ch}"
        if cfg_bool(project, f"{p}interrupt"):
            if not irq_enabled(project, irq):
                raise ConfigError(f"PTIM channel {ch}: the interrupt needs {irq} enabled in NVIC")
            body.append(f"PTIM_EnableInterrupts(PTIM, {chn}, (uint32_t)PTIM_TimerInterruptEnable);")
        if irq_enabled(project, irq):
            callback = f"csp_ptim_ch{ch}_callback"
            callbacks.append(callback)
            irq_handler(m, irq, [
                f"if ((PTIM_GetStatusFlags(PTIM, {chn}) & (uint32_t)PTIM_TimerFlag) != 0U)",
                "{",
                f"    PTIM_ClearStatusFlags(PTIM, {chn}, (uint32_t)PTIM_TimerFlag);",
                f"    {callback}();",
                "}",
            ], f"PTIM channel {ch} expired (TFLG{ch}[TIF])")
        if cfg_bool(project, f"{p}start"):
            starts.append(ch)

    if starts:
        # chained channels first so that they see the first expiration of their predecessor
        body += ["", "/* start: chained channels before the channel they count */"]
        body += [f"PTIM_StartTimer(PTIM, PTIM_Chnl_{ch});" for ch in sorted(starts, reverse=True)]

    m.notes += [
        f"PTIM clock: bus clock {hz(bus)}",
        "PTIM channel n also triggers DMA channel n (RM table 23-1) and can start ADC conversions "
        "(ADCSOCxCTL[TRIGSEL])",
    ]
    m.call(Function("csp_ptim_config", body, "PTIM channels", static=True))
    m.init[:0] = clock_enable("PTIM")
    m.functions += [
        Function("csp_ptim_start", ["PTIM_StartTimer(PTIM, channel);"], "start a PTIM channel (reloads LDVAL)",
                 signature="ptim_chnl_t channel", user_code=False),
        Function("csp_ptim_stop", ["PTIM_StopTimer(PTIM, channel);"], "stop a PTIM channel",
                 signature="ptim_chnl_t channel", user_code=False),
    ]
    if 0 in periods and 1 in periods and cfg_bool(project, "PTIM.ch1_chain"):
        m.functions.append(
            Function("csp_ptim_get_lifetime", ["return PTIM_GetLifetimeTimerCount(PTIM);"],
                     "64-bit lifetime timer (channel 1 chained to channel 0, LTMR64H:LTMR64L)",
                     returns="uint64_t", user_code=False))
    for callback in callbacks:
        m.declarations.append(f"/* called from the PTIM interrupt handler (weak, override it) */\nvoid {callback}(void);")
        m.globals += [f"__attribute__((weak)) void {callback}(void)", "{", "}"]
    return m
