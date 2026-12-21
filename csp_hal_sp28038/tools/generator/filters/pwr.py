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
# @file        pwr.py
#
# PWR: voltage detectors (RM 4.5, VDTxCON / VDTxTRIM), temperature alarm
# (RM 4.6, TDTALARM) and the wait / stop low power modes (RM 4.1). The vendor
# sysctl driver has no API for VDT/TDT, so the registers are written through
# sp28038.h. VDTxCON/VDTxTRIM are protected by SYSCTRL->UNLOCK (RM 4.5.2.6).
# SysCtl_enterIdleMode() (sysctl.h) masks SCB->SCR instead of clearing
# SLEEPDEEP, so the sleep helpers are generated here.
#

from __future__ import annotations

from csp.project import Project

from .common import ConfigError, Function, Model, cfg, cfg_bool, enum_value, flags, instances, irq_enabled, irq_handler
from .sysctl import clock_hz

UNLOCK = "SYSCTRL->UNLOCK = 0x5A5AU; /* VDTxCON / VDTxTRIM are write protected */"
THRESHOLDS = {"2v7": 2.7, "2v8": 2.8, "2v9": 2.9, "3v0": 3.0}
VDT_FLAGS = "(SYSCTRL_VDTCON_PIF_MASK | SYSCTRL_VDTCON_NIF_MASK)"
TDT_FLAGS = "(SYSCTRL_TDTALARM_ALARMH_STS_MASK | SYSCTRL_TDTALARM_ALARML_STS_MASK)"
ALARM_BITS = {  # (rising edge enable, falling edge enable, asynchronous enable)
    "high": ("SYSCTRL_TDTALARM_HTREIE_MASK", "SYSCTRL_TDTALARM_HTFEIE_MASK", "SYSCTRL_TDTALARM_ASHTIE_MASK"),
    "low": ("SYSCTRL_TDTALARM_LTREIE_MASK", "SYSCTRL_TDTALARM_LTFEIE_MASK", "SYSCTRL_TDTALARM_ASLTIE_MASK"),
}


def vdt_trim(volts: float) -> int:
    """VDTxTRIM code (RM 4.5: 1.5 V .. 3.0 V in 0.1 V steps; encoding assumed linear from 0)."""
    code = int(round((volts - 1.5) / 0.1))
    if not 0 <= code <= 15:
        raise ConfigError(f"PWR: VDT threshold {volts} V is outside 1.5..3.0 V")
    return code


def _vdt(project: Project, m: Model, n: int) -> list[str]:
    p = f"PWR.vdt{n}_"
    mode = str(cfg(project, f"{p}mode"))
    if mode == "disable":
        return []
    body = [f"/* VDT{n}: {mode} */"]
    threshold = str(cfg(project, f"{p}threshold"))
    if threshold != "factory":
        if threshold not in THRESHOLDS:
            raise ConfigError(f"PWR: unknown VDT{n} threshold {threshold!r}")
        volts = THRESHOLDS[threshold]
        body += [UNLOCK, f"SYSCTRL->VDT{n}TRIM = {vdt_trim(volts)}U; /* {volts:.1f} V = 1.5 V + TRIM x 0.1 V (RM 4.5) */"]
    bits = []
    if not cfg_bool(project, f"{p}hysteresis"):
        bits.append("SYSCTRL_VDTCON_HSYTEN_MASK")  # active low: 1 disables the hysteresis
    if mode == "reset":
        bits.append("SYSCTRL_VDTCON_RSTEN_MASK")
    else:
        irq = f"VDT{n}"
        if not irq_enabled(project, irq):
            raise ConfigError(f"PWR: VDT{n} interrupt mode needs {irq} enabled in NVIC")
        bits += enum_value(project, f"{p}edge", {
            "falling": ["SYSCTRL_VDTCON_NIE_MASK"],
            "rising": ["SYSCTRL_VDTCON_PIE_MASK"],
            "both": ["SYSCTRL_VDTCON_NIE_MASK", "SYSCTRL_VDTCON_PIE_MASK"],
        })
        callback = f"csp_pwr_vdt{n}_callback"
        irq_handler(m, irq, [
            f"uint32_t con = SYSCTRL->VDT{n}CON;",
            "",
            f"if ((con & {VDT_FLAGS}) != 0U)",
            "{",
            "    " + UNLOCK,
            f"    SYSCTRL->VDT{n}CON = con; /* writing the set flags back clears them (W1C) */",
            f"    {callback}(con & {VDT_FLAGS});",
            "}",
        ], f"VDT{n} voltage detector")
        m.declarations.append(f"/* VDT{n} edge: flags = CSP_PWR_VDT_FALLING and/or CSP_PWR_VDT_RISING (weak, override it) */\n"
                              f"void {callback}(uint32_t flags);")
        m.globals += [f"__attribute__((weak)) void {callback}(uint32_t flags)", "{", "    (void)flags;", "}"]
    body += [
        UNLOCK,
        f"SYSCTRL->VDT{n}CON = {flags(bits)} | {VDT_FLAGS}; /* EN = 0: enabled (active low, RM table 4-29), "
        "stale flags cleared */",
    ]
    return body


def _tdt(project: Project, m: Model) -> list[str]:
    if str(cfg(project, "PWR.tdt_mode")) == "disable":
        return []
    bits = ["SYSCTRL_TDTALARM_TDEN_MASK"]
    wake = cfg_bool(project, "PWR.tdt_wakeup")
    edges = {"none": (), "enter": (0,), "leave": (1,), "both": (0, 1)}
    handlers = []
    for kind, irq in (("high", "TDTHT"), ("low", "TDTLT")):
        sel = enum_value(project, f"PWR.tdt_{kind}_irq", edges)
        if not sel:
            continue
        if not irq_enabled(project, irq):
            raise ConfigError(f"PWR: the {kind} temperature alarm interrupt needs {irq} enabled in NVIC")
        bits += [ALARM_BITS[kind][i] for i in sel]
        if wake:
            bits.append(ALARM_BITS[kind][2])
        handlers.append((kind, irq))
    for kind, irq in handlers:
        flag = f"SYSCTRL_TDTALARM_ALARM{'H' if kind == 'high' else 'L'}_STS_MASK"
        other = f"SYSCTRL_TDTALARM_ALARM{'L' if kind == 'high' else 'H'}_STS_MASK"
        irq_handler(m, irq, [
            "uint32_t alarm = SYSCTRL->TDTALARM;",
            "",
            f"if ((alarm & {flag}) != 0U)",
            "{",
            f"    SYSCTRL->TDTALARM = alarm & ~{other}; /* W1C: clear only this flag */",
            f"    csp_pwr_tdt_callback({flag});",
            "}",
        ], f"temperature alarm: {'above 105' if kind == 'high' else 'below -40'} degC")
    if handlers:
        m.declarations.append("/* temperature alarm edge: alarm = SYSCTRL_TDTALARM_ALARMH_STS_MASK (high) or "
                              "SYSCTRL_TDTALARM_ALARML_STS_MASK (low) (weak, override it) */\n"
                              "void csp_pwr_tdt_callback(uint32_t alarm);")
        m.globals += ["__attribute__((weak)) void csp_pwr_tdt_callback(uint32_t alarm)", "{", "    (void)alarm;", "}"]
    m.defines.append(f"#define CSP_PWR_TDTALARM ({' | '.join(bits)})")
    body = ["/* temperature alarm: > 105 degC high, < -40 degC low (fixed thresholds, RM 4.6) */"]
    test = str(cfg(project, "PWR.tdt_self_test"))
    if test != "none":
        # loop counts for ~100 us set-up time and ~1 ms timeout at the core clock (>= 4 cycles per iteration)
        core = clock_hz(project, "core")
        setup, timeout = max(1, int(core * 100e-6 / 4)), max(1, int(core * 1e-3 / 4))
        m.functions.append(Function("csp_pwr_tdt_self_test", [
            "volatile uint32_t wait;",
            "bool passed;",
            "",
            "/* RM 4.6: with TDEN set, TSTEN enables the self test, TSTIN then forces both alarms */",
            f"SYSCTRL->TDTALARM = SYSCTRL_TDTALARM_TDEN_MASK | {TDT_FLAGS}; /* interrupts off, flags cleared */",
            "SYSCTRL->TDTALARM = SYSCTRL_TDTALARM_TDEN_MASK | SYSCTRL_TDTALARM_TSTEN_MASK;",
            f"for (wait = {setup}U; wait != 0U; wait--) /* ~100 us set-up time */",
            "{",
            "}",
            "SYSCTRL->TDTALARM = SYSCTRL_TDTALARM_TDEN_MASK | SYSCTRL_TDTALARM_TSTEN_MASK | SYSCTRL_TDTALARM_TSTIN_MASK;",
            f"for (wait = {timeout}U; (wait != 0U) && ((SYSCTRL->TDTALARM & {TDT_FLAGS}) != {TDT_FLAGS}); wait--)",
            "{",
            "}",
            f"passed = (SYSCTRL->TDTALARM & {TDT_FLAGS}) == {TDT_FLAGS};",
            "",
            "/* end of the test: release the forced alarms, then clear their edges and restore the configuration */",
            "SYSCTRL->TDTALARM = SYSCTRL_TDTALARM_TDEN_MASK;",
            f"for (wait = {setup}U; wait != 0U; wait--)",
            "{",
            "}",
            f"SYSCTRL->TDTALARM = SYSCTRL_TDTALARM_TDEN_MASK | {TDT_FLAGS};",
            *([f"NVIC_ClearPendingIRQ({irq}_IRQn);" for _kind, irq in handlers]),
            "SYSCTRL->TDTALARM = CSP_PWR_TDTALARM;",
            "return passed;",
        ], "temperature alarm self test: true when both alarms were raised", returns="bool", user_code=False))
    if test == "init":
        body.append("(void)csp_pwr_tdt_self_test(); /* result: call it again from the application to check it */")
    body.append(f"SYSCTRL->TDTALARM = CSP_PWR_TDTALARM | {TDT_FLAGS}; /* enable, clear stale flags */")
    return body


def _lowpower(project: Project, m: Model) -> list[str]:
    if str(cfg(project, "PWR.lowpower")) == "disable":
        return []
    wait = enum_value(project, "PWR.wait_instruction", {"wfi": "__WFI();", "wfe": "__WFE();"})
    m.functions += [
        Function("csp_pwr_enter_sleep", [
            "/* wait mode: core clock stopped, peripherals keep running, any enabled interrupt wakes up */",
            "SCB->SCR &= ~SCB_SCR_SLEEPDEEP_Msk;",
            "__DSB();",
            wait,
            "__ISB();",
        ], "enter wait (sleep) mode"),
        Function("csp_pwr_enter_deep_sleep", [
            "/* stop mode: clocks stopped (PLL off, RM table 4-2), wake-up through the AWIC; the flash",
            "   leaves deep standby in 20 us (5 us with FLSFASTWKUP) */",
            "SCB->SCR |= SCB_SCR_SLEEPDEEP_Msk;",
            "__DSB();",
            wait,
            "__ISB();",
            "SCB->SCR &= ~SCB_SCR_SLEEPDEEP_Msk;",
            "/* if the PLL clocked the system, check the clock configuration here (csp_sysctl_init()) */",
        ], "enter stop (deep sleep) mode"),
    ]
    body = []
    if cfg_bool(project, "PWR.sleep_on_exit"):
        body.append("SCB->SCR |= SCB_SCR_SLEEPONEXIT_Msk; /* sleep again after every interrupt handler */")
    if cfg_bool(project, "PWR.flash_fast_wakeup"):
        body.append("SYSCTRL->FLSFASTWKUP = 1U; /* flash fast wake-up from stop mode (RM 6.5) */")
    return body


def _model(project: Project, summary=None) -> Model:
    m = Model()
    if not instances(project, "PWR"):
        return m
    m.defines += [
        "#define CSP_PWR_VDT_FALLING SYSCTRL_VDTCON_NIF_MASK /* supply fell below the threshold */",
        "#define CSP_PWR_VDT_RISING SYSCTRL_VDTCON_PIF_MASK /* supply recovered */",
    ]
    for n in (1, 2):
        body = _vdt(project, m, n)
        if body:
            m.call(Function(f"csp_pwr_vdt{n}_config", body, f"voltage detector VDT{n}", static=True))
    body = _tdt(project, m)
    if body:
        m.call(Function("csp_pwr_tdt_config", body, "temperature alarm", static=True))
    m.init += _lowpower(project, m)
    m.functions += [
        Function("csp_pwr_vdt_reset_occurred", ["return (RCM->SRS0 & RCM_SRS0_VDT_MASK) != 0U;"],
                 "last reset caused by a voltage detector or power-on (RCM_SRS0[VDT])", returns="bool",
                 user_code=False),
    ]
    return m
