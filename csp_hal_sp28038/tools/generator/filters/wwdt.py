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
# @file        wwdt.py
#
# WWDT (RM chapter 25). SystemInit() stops the watchdog after reset and leaves
# STCTRLH[ALLOWUPDATE] set, so csp_wwdt_init() (last peripheral before NVIC)
# unlocks it again and programs it through WWDT_Init(). TOVAL / WIN / PRESC
# are computed here from the selected clock. The WWDT has no clock gate (RM
# table 4-5: bus clock, ISP1CGCx have no WWDT bit).
#
# WWDT and EWM share one vector (WWDT_EWM). This module owns the handler when
# the WWDT is active (it also dispatches the EWM interrupt); filters/ewm.py
# emits it only when the WWDT is not part of the project.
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
    hz,
    instances,
    irq_enabled,
    irq_handler,
    is_active,
)
from .ptim import fmt_time
from .sysctl import clock_hz

WCT_BUS_CLOCKS = 256  # watchdog configuration time (RM 25.4.2)
MAX_TOVAL = 0xFFFFFFFF


def shared_irq_handler(project: Project, m: Model, wwdt: bool, ewm: bool) -> None:
    """WWDT_EWM_IRQHandler for the active sources (called by wwdt.py or ewm.py)."""
    if not irq_enabled(project, "WWDT_EWM"):
        return
    body: list[str] = []
    if wwdt:
        body += [
            "if ((WWDT_GetStatusFlags(WWDT) & (uint32_t)WWDT_TimeoutFlag) != 0U)",
            "{",
            "    /* the reset follows 256 bus clocks later (WCT): save diagnostics only */",
            "    WWDT_ClearStatusFlags(WWDT, (uint32_t)WWDT_TimeoutFlag);",
            "    csp_wwdt_timeout_callback();",
            "}",
        ]
    if ewm:
        body += [
            ("else " if wwdt else "") + "if ((EWM->CTRL & EWM_CTRL_INTEN_MASK) != 0U)",
            "{",
            "    /* EWM_OUT_b asserted" + (" (the EWM has no status flag: any other entry is the EWM)" if wwdt else "")
            + ", the request is cancelled by clearing CTRL[INTEN] (RM 26.4.2.1) */",
            "    EWM_DisableInterrupts(EWM, (uint32_t)EWM_InterruptEnable);",
            "    csp_ewm_callback();",
            "}",
        ]
    if not body:
        body = ["/* no interrupt source configured (WWDT reset mode, EWM interrupt off) */"]
    names = " and ".join(n for n, on in (("WWDT timeout", wwdt), ("EWM", ewm)) if on) or "no source"
    irq_handler(m, "WWDT_EWM", body, f"shared WWDT / EWM vector: {names}")


def ewm_interrupt(project: Project) -> bool:
    """EWM active with CTRL[INTEN] (its branch of the shared handler)."""
    return (is_active(project, "EWM") and str(cfg(project, "EWM.mode")) != "disable"
            and cfg_bool(project, "EWM.interrupt"))


def wwdt_counts(src_hz: float, timeout_s: float, prescaler: str) -> tuple[int, int]:
    """(PRESCVAL, TOVAL) for a timeout; 'auto' picks the smallest divider that fits."""
    options = range(8) if prescaler == "auto" else [int(prescaler[3:]) - 1]
    for presc in options:
        toval = int(round(timeout_s * src_hz / (presc + 1)))
        if toval <= MAX_TOVAL:
            return presc, toval
    raise ConfigError(f"WWDT: {fmt_time(timeout_s)} exceeds the 32-bit timeout at {hz(src_hz / (presc + 1))}")


def _model(project: Project, summary=None) -> Model:
    m = Model()
    if not instances(project, "WWDT"):
        return m
    mode = str(cfg(project, "WWDT.mode"))
    ewm = ewm_interrupt(project)
    if mode == "disable":
        shared_irq_handler(project, m, False, ewm)
        return m

    bus = clock_hz(project, "bus")
    source = str(cfg(project, "SYSCTL.wwdt_clksrc"))  # clock configuration page, STCTRLH[CLKSRC]
    if source not in ("LPO", "BUS"):
        raise ConfigError(f"WWDT: unknown clock source {source!r} (SYSCTL.wwdt_clksrc)")
    src = clock_hz(project, "WWDT")
    if src <= 0:
        raise ConfigError(f"WWDT: the WWDT clock ({'LPO' if source == 'LPO' else 'bus clock'}) is not running")
    timeout = cfg_float(project, "WWDT.timeout_ms") * 1e-3
    if timeout <= 0:
        raise ConfigError("WWDT: the timeout must be positive")
    presc, toval = wwdt_counts(src, timeout, str(cfg(project, "WWDT.prescaler")))
    wdclk = src / (presc + 1)
    if toval < 4:
        raise ConfigError(f"WWDT: the timeout must be at least 4 watchdog clocks ({fmt_time(4 / wdclk)} at "
                          f"{hz(wdclk)}, RM 25.9)")
    if toval / wdclk <= (2 * WCT_BUS_CLOCKS + 20) / bus:
        raise ConfigError(f"WWDT: the timeout must exceed 2 x WCT + 20 bus clocks ({fmt_time(532 / bus)}, RM 25.4.2)")
    error = abs(toval / wdclk - timeout) / timeout
    if error > 0.01:
        raise ConfigError(f"WWDT: {fmt_time(timeout)} is not reachable with {hz(wdclk)} "
                          f"(closest {fmt_time(toval / wdclk)})")
    window = cfg_bool(project, "WWDT.window")
    win = 0
    if window:
        win = int(round(cfg_float(project, "WWDT.window_ms") * 1e-3 * wdclk))
        if not 0 <= win < toval:
            raise ConfigError("WWDT: the window must open before the timeout")
    interrupt = mode == "interrupt"
    if interrupt and not irq_enabled(project, "WWDT_EWM"):
        raise ConfigError("WWDT: interrupt mode needs WWDT_EWM enabled in NVIC")

    m.defines += [
        f"#define CSP_WWDT_TIMEOUT_COUNTS ({toval}U) /* {fmt_time(toval / wdclk)} at {hz(wdclk)} */",
        f"#define CSP_WWDT_WINDOW_COUNTS ({win}U) /* "
        + (f"refresh accepted after {fmt_time(win / wdclk)}" if window else "window mode off") + " */",
    ]
    clock_text = f"LPO {hz(src)}" if source == "LPO" else f"bus clock {hz(src)}"
    body = [
        "wwdt_config_t config;",
        "",
        "WWDT_GetDefaultConfig(&config);",
        "config.enableWdog = true;",
        "config.clockSource = "
        + ("WWDT_LpoClockSource;" if source == "LPO" else "WWDT_AlternateClockSource; /* bus clock */"),
        f"config.prescaler = WWDT_ClockPrescalerDivide{presc + 1}; /* {clock_text} / {presc + 1} */",
        f"config.workMode.enableWait = {c_bool(cfg_bool(project, 'WWDT.run_in_wait'))};",
        f"config.workMode.enableStop = {c_bool(cfg_bool(project, 'WWDT.run_in_stop'))};",
        f"config.workMode.enableDebug = {c_bool(cfg_bool(project, 'WWDT.run_in_debug'))};",
        f"config.enableUpdate = {c_bool(cfg_bool(project, 'WWDT.allow_update'))};",
        f"config.enableInterrupt = {c_bool(interrupt)}; /* "
        + ("interrupt, reset after WCT" if interrupt else "reset on timeout") + " */",
        f"config.enableWindowMode = {c_bool(window)};",
        "config.windowValue = CSP_WWDT_WINDOW_COUNTS;",
        "config.timeoutValue = CSP_WWDT_TIMEOUT_COUNTS;",
        "",
        "WWDT_ClearStatusFlags(WWDT, (uint32_t)WWDT_TimeoutFlag);",
        "/* unlock + configuration inside the 256 bus clock WCT window, interrupts masked */",
        "WWDT_Init(WWDT, &config);",
    ]
    m.call(Function("csp_wwdt_config", body, f"WWDT: timeout {fmt_time(toval / wdclk)}", static=True))
    m.notes.append("call csp_wwdt_refresh() periodically"
                   + (f", not earlier than {fmt_time(win / wdclk)} after the previous refresh" if window else ""))
    m.functions += [
        Function("csp_wwdt_refresh", ["WWDT_Refresh(WWDT); /* 0xA602, 0xB480 within 20 bus clocks */"],
                 "refresh (service) the watchdog", user_code=False),
        Function("csp_wwdt_get_reset_count", ["return WWDT_GetResetCount(WWDT);"],
                 "number of watchdog resets since power-on (RSTCNT)", returns="uint16_t", user_code=False),
    ]
    if interrupt:
        m.declarations.append("/* called from WWDT_EWM_IRQHandler before the watchdog reset (weak, override it) */\n"
                              "void csp_wwdt_timeout_callback(void);")
        m.globals += ["__attribute__((weak)) void csp_wwdt_timeout_callback(void)", "{", "}"]
    shared_irq_handler(project, m, interrupt, ewm)
    return m
