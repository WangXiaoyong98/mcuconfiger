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
# @file        sysctl.py
#
# SYSCTL: oscillators, PLL, dividers (RM 4.2 / 4.5.2). The clock is programmed
# at register level following the sequence of the vendor SysCtl_setClock():
# the vendor function hard-codes the 16 MHz crystal, computes the PLL output as
# pow(ODIV + 1, 2) and forces BUSDIV/FTFDIV, so it cannot express the tree.
#

from __future__ import annotations

from types import SimpleNamespace

from csp.project import Project

from ..chipdata import clock
from .common import ConfigError, Function, Model, c_hex, cfg, cfg_int, hz

UNLOCK = "SYSCTRL->UNLOCK = 0x5A5AU; /* protected register write */"


def _clocks(project: Project) -> clock.Clocks:
    return clock.compute(lambda name: cfg(project, f"SYSCTL.{name}", None))


def sysctl_clocks(project: Project) -> SimpleNamespace:
    """Derived frequencies for templates (csp_system_sp28038.c.j2)."""
    c = _clocks(project)
    return SimpleNamespace(**vars(c), reset_core=clock.RESET_CORE_HZ)


def clock_hz(project: Project, name: str) -> float:
    """Frequency used by other generators.

    'core', 'bus', 'flash', 'lpo', 'xtal', 'iosc8m', 'iosc30k', 'SCI1'..'SCI6',
    'MCAN1'/'MCAN2' (XTAL), 'ADCA'.. (SYSCLK), 'WWDT', 'LPTIM', 'PORTA'/'PORTB'
    (digital filter clock). 0.0 when the selected source is off.
    """
    c = _clocks(project)
    if name in c.sci:
        return c.sci[name]
    if name.startswith("MCAN"):
        return float(c.mcan)  # RM 4.2.1.1 / fig. 4-1: the CAN bit clock is SOSC_CLK (external oscillator)
    if name.startswith("ADC"):
        return float(c.adc)
    if name in ("PORTA", "PORTB"):
        return float(c.port_filter[name[-1]])
    if name in ("WWDT", "LPTIM"):
        return float(getattr(c, name.lower()))
    return float(getattr(c, name))


def _clock_init(c: clock.Clocks, project: Project) -> list[str]:
    body: list[str] = []
    body += [
        "/* flash read cycles for the target clock (the clock only increases below) */",
        f"FLASH->RDCYCLE = {c.rdcycle}U;",
        "",
        "/* run from INTOSC 8 MHz without PLL while reconfiguring */",
        UNLOCK,
        "SYSCTRL->CLKSW = 0U;",
        "__NOP();",
        "__NOP();",
        "__NOP();",
        "__NOP();",
    ]
    if c.xosc_on:
        mode = clock.XOSC_MODES[str(cfg(project, "SYSCTL.xosc_mode"))]
        startup = cfg_int(project, "SYSCTL.xosc_startup_us")
        body += [
            "",
            f"/* external oscillator: {'external clock (bypass)' if mode else 'crystal'}, {hz(c.xtal)} */",
            f"SYSCTRL->XOSCPYPASS = (SYSCTRL->XOSCPYPASS & ~0x1U) | {mode}U; /* XOSCBYPASS (sp28038.h spells it XOSCPYPASS) */",
            UNLOCK,
            "SYSCTRL->POWERCFG &= ~SYSCTRL_POWERCFG_XOSC_PD_MASK;",
            f"SysCtl_delay({max(1, startup)}U); /* ~{startup} us at 8 MHz, no ready flag on this device */",
        ]
    if c.use_30k:
        body += [
            "",
            "/* INTOSC 30 kHz feeds the system clock */",
            UNLOCK,
            "SYSCTRL->POWERCFG &= ~SYSCTRL_POWERCFG_IOSC32K_PD_MASK;",
            "SysCtl_delay(100U);",
        ]
    body += [
        "",
        f"/* PREDIV /{c.prediv + 1}, core /{c.sysdiv + 1}, bus /{c.busdiv + 1}, flash /{c.ftfdiv + 1} */",
        f"SYSCTRL->PREPLLDIV = {c.prediv}U;",
        "SYSCTRL->CLKDIV = SYSCTRL_CLKDIV_SYSDIV_SET({}U) | SYSCTRL_CLKDIV_BUSDIV_SET({}U) |".format(c.sysdiv, c.busdiv),
        "                  SYSCTRL_CLKDIV_FTFDIV_SET({0}U) | SYSCTRL_CLKDIV_FTFDIV2_SET({0}U);".format(c.ftfdiv),
    ]
    if c.use_xtal:
        body += ["", "/* OSCCLK = XTAL */", UNLOCK, "SYSCTRL->CLKSW = SYSCTRL_CLKSW_CLKSRCSEL_MASK;"]
    if c.use_pll:
        body += [
            "",
            f"/* PLL: {hz(c.preplclk)} / {c.refdiv} * {c.imult} / {1 << c.odiv} = {hz(c.pllclk)} */",
            UNLOCK,
            "SYSCTRL->PLLCFG = SYSCTRL_PLLCFG_REFDIV_SET({}U) | SYSCTRL_PLLCFG_IMULT_SET({}U) | SYSCTRL_PLLCFG_ODIV_SET({}U);".format(
                c.refdiv, c.imult, c.odiv
            ),
            UNLOCK,
            "SYSCTRL->POWERCFG &= ~(SYSCTRL_POWERCFG_PLL_LDO_PD_MASK | SYSCTRL_POWERCFG_PLL_PD_MASK);",
            f"timeout = {1024 * (c.refdiv + 1) * 16}U; /* lock time is 1024 OSCCLK * (REFDIV + 1) */",
            "while (((SYSCTRL->PLLCFG & SYSCTRL_PLLCFG_PLLLOCK_MASK) == 0U) && (timeout != 0U))",
            "{",
            "    timeout--;",
            "}",
            "if (timeout == 0U)",
            "{",
            "    /* the PLL did not lock: keep running from PREPLLCLK */",
            "    csp_sysctl_pll_error();",
            "}",
            "else",
            "{",
            "    " + UNLOCK,
            "    SYSCTRL->CLKSW |= SYSCTRL_CLKSW_PLLCLKSEL_MASK;",
            "}",
        ]
    if c.use_30k:
        body += ["", UNLOCK, "SYSCTRL->CLKSW |= SYSCTRL_CLKSW_SCGCLKSEL_MASK;"]
    body += ["", "SystemCoreClockUpdate();"]
    if any(line.startswith("timeout = ") for line in body):  # PLL lock wait
        body[:0] = ["uint32_t timeout;", ""]
    return body


def _model(project: Project, summary=None) -> Model:
    c = _clocks(project)
    if c.errors:
        raise ConfigError("; ".join(c.errors))

    m = Model()
    m.defines += [
        f"#define CSP_CORE_CLOCK_HZ  ({int(c.core)}U)  /*!< core/system clock: {hz(c.core)} */",
        f"#define CSP_BUS_CLOCK_HZ   ({int(c.bus)}U)  /*!< bus clock: {hz(c.bus)} */",
        f"#define CSP_FLASH_CLOCK_HZ ({int(c.flash)}U)  /*!< flash clock: {hz(c.flash)} */",
        f"#define CSP_XTAL_CLOCK_HZ  ({int(c.xtal)}U)  /*!< external oscillator (0 = off) */",
        f"#define CSP_LPO_CLOCK_HZ   ({int(c.lpo)}U)",
    ]
    for name, value in c.sci.items():
        m.defines.append(f"#define CSP_{name}_CLOCK_HZ ({int(value)}U)")

    m.notes += [
        f"PLLSYSCLK {hz(c.pllsysclk)}, core {hz(c.core)}, bus {hz(c.bus)}, flash {hz(c.flash)} (RDCYC {c.rdcycle})",
    ]

    m.functions.append(
        Function(
            "csp_sysctl_enable_peripheral",
            [
                "SysCtl_enablePeripheral(peripheral);",
                "",
                "/* ISP1CGC3 (EWM, I2C1/2, SCI4..6, COMP1): the reference manual places these gates one",
                "   bit above the sysctl.h encoding. Set both positions until the silicon is confirmed. */",
                "if (((uint32_t)peripheral & 0xF000U) == 0x2000U)",
                "{",
                "    HWREG(SYSCTRL_BASE + SYSCTL_O_ISP1CGC1 + 8U) |= (1UL << (((uint32_t)peripheral & 0x3FU) + 1U));",
                "}",
            ],
            "ungate the clock of a peripheral (SysCtl_enablePeripheral plus the RM bit of ISP1CGC3)",
            signature="SysCtl_PeripheralPCLOCKCR peripheral",
            user_code=False,
        )
    )
    m.functions.append(
        Function(
            "csp_sysctl_pll_error",
            ["/* default: continue on PREPLLCLK; override or add a fault handler here */"],
            "called when the PLL does not report lock",
        )
    )
    m.call(Function("csp_sysctl_clock_init", _clock_init(c, project), "oscillators, PLL and dividers", static=True))

    sci_lines = []
    mask = 0
    value = 0
    for i in range(1, 7):
        source = str(cfg(project, f"SYSCTL.sci{i}clksrc"))
        if source != "BUS":
            mask |= 0x3 << ((i - 1) * 2)
            value |= clock.SCI_CLOCK_SOURCES[source] << ((i - 1) * 2)
            sci_lines.append(f"/* SCI{i}: {source} */")
    if mask:
        m.init += sci_lines + [f"SYSCTRL->SCICLKSEL = (SYSCTRL->SCICLKSEL & ~{c_hex(mask)}) | {c_hex(value)};"]

    if str(cfg(project, "SYSCTL.clkout")) == "enable":
        source = str(cfg(project, "SYSCTL.clkoutsel"))
        m.init += [f"SYSCTRL->CLKOUTSEL = {clock.CLKOUT_SOURCES[source]}U; /* CLKOUT = {source} */"]
    return m
