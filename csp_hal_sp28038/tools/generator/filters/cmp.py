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
# @file        cmp.py
#
# CMP1/CMP2: the two comparators of the ACMP module (RM chapter 15). There is
# no vendor driver, so the registers are programmed through sp28038.h
# (CMP->ACMPCON1/2, ACMPCFG, ACMPIMSC, ACMPRIS). Both comparators share the
# COMP1 clock gate (ISP1CGC3, SYSCTL_PERIPH_CLK_CMPSS1) and ACMPCFG/ACMPIMSC.
#
# sp28038.h places ACMPCFG.ACMPxPOLAR in bits 1/2 (plus WINMODEEN/WINOUTEN in
# bits 0/3); RM table 15-6 has bits 3..0 reserved and ACMP1POLAR/ACMP2POLAR in
# bits 8/9. The generator follows the manual (CSP_ACMP_CFG_ACMPxPOLAR below).
#

from __future__ import annotations

from csp.project import Project

from ..chipdata import device
from .adc import ceil_cycles, check_analog_pin
from .common import ConfigError, Function, Model, cfg, cfg_bool, cfg_int, hz, instances, irq_enabled, irq_handler
from .sysctl import clock_hz

FIELD_MAX = 255  # FILTER / BLANKW are 8-bit clock counts
SPEED = {"slow": 0, "fast": 1}
HYSTERESIS = {"none": 0, "mid": 2, "high": 3}  # PROG (1 is also 0 mV)
HYSTERESIS_TEXT = {
    "none": "0 mV",
    "mid": {"fast": "35 mV", "slow": "25 mV"},
    "high": {"fast": "100 mV", "slow": "25 mV"},
}
EDGE = {"falling": 0, "rising": 1, "both": 2}  # INTMODE
EDGE_TEXT = {"falling": "falling edges", "rising": "rising edges", "both": "both edges"}
BLANK = {f"epwm{i}": i for i in range(1, 8)}  # BLANKSEL


def _cycles(inst: str, what: str, ns: int, bus: float) -> int:
    cycles = ceil_cycles(ns * 1e-9, bus)
    if not 1 <= cycles <= FIELD_MAX:
        raise ConfigError(
            f"{inst}: {what} {ns} ns is {cycles} bus clock cycles at {hz(bus)}, the field allows 1..{FIELD_MAX} "
            f"({1e9 / bus:.0f}..{FIELD_MAX * 1e9 / bus:.0f} ns)"
        )
    return cycles


def _digital_pin(project: Project, signal: str) -> str:
    pins = cfg(project, "pins", {}) or {}
    for name, item in pins.items():
        if (item or {}).get("function") == signal:
            return name
    raise ConfigError(f"{signal} is not assigned to a pin")


def _model(project: Project, summary=None) -> Model:
    m = Model()
    active = [i for i in instances(project, "CMP") if str(cfg(project, f"{i}.mode")) != "disable"]
    if not active:
        return m
    bus = clock_hz(project, "bus")
    if bus <= 0:
        raise ConfigError("CMP: bus clock has no clock")

    m.globals += [
        "/* ACMPCFG output polarity bits of RM table 15-6 (sp28038.h has them in bits 1/2) */",
        "#define CSP_ACMP_CFG_ACMP1POLAR (1UL << 8U)",
        "#define CSP_ACMP_CFG_ACMP2POLAR (1UL << 9U)",
    ]
    gates: list[str] = []
    for inst in active:
        for line in device.CLOCK_GATES.get(inst, ()):
            if line not in gates:
                gates.append(line)
    m.init += [f"csp_sysctl_enable_peripheral({gate}); /* COMP1 gate, shared by CMP1/CMP2 */" for gate in gates]

    for inst in active:
        n = int(inst[-1])
        low = inst.lower()
        mode = str(cfg(project, f"{inst}.mode"))
        plus = check_analog_pin(project, f"{inst}:INP")
        minus = check_analog_pin(project, f"{inst}:INN")
        speed = str(cfg(project, f"{inst}.speed"))
        hysteresis = str(cfg(project, f"{inst}.hysteresis"))
        edge = str(cfg(project, f"{inst}.event_edge"))
        if speed not in SPEED or hysteresis not in HYSTERESIS or edge not in EDGE:
            raise ConfigError(f"{inst}: unsupported speed / hysteresis / event edge")
        hyst_text = HYSTERESIS_TEXT[hysteresis]
        hyst_text = hyst_text if isinstance(hyst_text, str) else hyst_text[speed]

        con = f"ACMP_CON{n}"
        fields = [
            f"{con}_SPEED_SET({SPEED[speed]}U)",
            f"{con}_PROG_SET({HYSTERESIS[hysteresis]}U)",
            f"{con}_INTMODE_SET({EDGE[edge]}U)",
        ]
        text = [f"{speed}", f"hysteresis {hyst_text}", f"event on {EDGE_TEXT[edge]}"]
        if cfg_bool(project, f"{inst}.filter_enable"):
            ns = cfg_int(project, f"{inst}.filter_ns")
            cycles = _cycles(inst, "filter time", ns, bus)
            fields += [f"{con}_FLTEN_SET(1U)", f"{con}_FILTER_SET({cycles}U)"]
            text.append(f"filter {cycles} bus clocks = {cycles * 1e9 / bus:.0f} ns")
        cfg_bits = []
        if cfg_bool(project, f"{inst}.blank_enable"):
            source = str(cfg(project, f"{inst}.blank_source"))
            if source not in BLANK:
                raise ConfigError(f"{inst}: unsupported blanking source {source!r}")
            ns = cfg_int(project, f"{inst}.blank_ns")
            cycles = _cycles(inst, "blanking window", ns, bus)
            fields += [f"{con}_BLANKEN_SET(1U)", f"{con}_BLANKSEL_SET({BLANK[source]}U)", f"{con}_BLANKW_SET({cycles}U)"]
            text.append(f"blanking by {source.upper()} {cycles} bus clocks = {cycles * 1e9 / bus:.0f} ns")
            if str(cfg(project, f"{inst}.blank_order")) == "blank_first":
                cfg_bits.append(f"ACMP_CFG_ACMP{n}PREBLANK_MASK")
        invert = cfg_bool(project, f"{inst}.invert")
        if invert:
            cfg_bits.append(f"CSP_ACMP_CFG_ACMP{n}POLAR")
        cfg_bits.append(f"ACMP_CFG_ACMP{n}EN_MASK")

        interrupt = cfg_bool(project, f"{inst}.interrupt")
        if irq_enabled(project, inst) and not interrupt:
            raise ConfigError(f"{inst} is enabled in NVIC but the {inst} interrupt (ACMPIMSC) is disabled")
        out = ""
        if mode == "enable_out":
            out = _digital_pin(project, f"{inst}:OUT")

        rows = [" | ".join(fields[i:i + 3]) for i in range(0, len(fields), 3)]
        indent = " " * len(f"CMP->ACMPCON{n} = ")
        body = [
            f"/* + COMP{n}A ({plus}), - COMP{n}B ({minus}){', output ' + out if out else ''}; "
            f"output {'high when P < N' if invert else 'high when P > N'} */",
            f"CMP->ACMPIMSC &= ~ACMP_IMSC_ACMP{n}IMSC_MASK;",
            f"CMP->ACMPCFG &= ~ACMP_CFG_ACMP{n}EN_MASK; /* disabled while configuring */",
            f"/* {', '.join(text)}; PWD = 0 (powered) */",
            *[(f"CMP->ACMPCON{n} = " if i == 0 else indent) + row + (" |" if i < len(rows) - 1 else ";")
              for i, row in enumerate(rows)],
            f"CMP->ACMPCFG = (CMP->ACMPCFG & ~(CSP_ACMP_CFG_ACMP{n}POLAR | ACMP_CFG_ACMP{n}PREBLANK_MASK)) |",
            f"               {' | '.join(cfg_bits)};",
            f"CMP->ACMPRIS = ACMP_RIS_ACMP{n}RIS_MASK; /* drop edges latched while enabling (write 1 to clear) */",
        ]
        if interrupt:
            body.append(f"CMP->ACMPIMSC |= ACMP_IMSC_ACMP{n}IMSC_MASK;")
        m.call(Function(f"csp_{low}_init", body, f"{inst}: {', '.join(text)}", static=True))

        m.defines += [
            "",
            f"/* {inst}: event flag (ACMPRIS, set on {EDGE_TEXT[edge]} of the output) */",
            f"#define CSP_{inst}_EVENT() ((CMP->ACMPRIS & ACMP_RIS_ACMP{n}RIS_MASK) != 0U)",
            f"#define CSP_{inst}_EVENT_CLEAR() (CMP->ACMPRIS = ACMP_RIS_ACMP{n}RIS_MASK)",
        ]
        if irq_enabled(project, inst):
            m.declarations.append(f"/* called from {inst}_IRQHandler (weak, override it) */\nvoid csp_{low}_callback(void);")
            m.globals += [f"__attribute__((weak)) void csp_{low}_callback(void)", "{", "}"]
            irq_handler(
                m,
                inst,
                [
                    f"CMP->ACMPRIS = ACMP_RIS_ACMP{n}RIS_MASK; /* write 1 to clear */",
                    "(void)CMP->ACMPRIS; /* the clear must reach the peripheral before the exception returns */",
                    f"csp_{low}_callback();",
                ],
                f"{inst}: acknowledge ACMPRIS and call csp_{low}_callback()",
            )
        m.notes.append(f"{inst}: + {plus}, - {minus}{', out ' + out if out else ''}; {', '.join(text)}")
    return m
