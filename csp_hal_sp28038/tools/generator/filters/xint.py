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
# @file        xint.py
#
# XINT1..5: GPIO -> Input X-BAR (fixed input per XINT, RM table 9-1) -> XINTn.
# XINTnCR (enable + polarity) through the vendor GPIO_setInterruptType() /
# GPIO_enableInterrupt(). The handler only calls the weak callback: the XINT
# block has no status flag to acknowledge (RM 4.9).
#
# Vendor issues worked around here (gpio.{c,h} are shared):
#   * GPIO_setInterruptPin() passes XBAR_BASE (the X-BAR flag block) to
#     XBAR_setInputPin(); INPUTxSELECT lives at INPUTXBAR_BASE.
#   * GPIO_getInterruptCounter() reads XINT_BASE + 0x10 + 4n (XINT5CR); the RM
#     and hw_xint.h place XINT1..3CTR at 0x14/0x18/0x1C (sp28038.h XINT_TypeDef
#     even puts them at 0x20), so the counter is read through hw_xint.h.
#

from __future__ import annotations

from typing import TYPE_CHECKING

from ..chipdata import pinmux
from .common import (
    ConfigError,
    Function,
    Model,
    cfg,
    cfg_bool,
    clock_enable,
    enum_value,
    instances,
    irq_enabled,
    irq_handler,
    is_active,
)

if TYPE_CHECKING:  # pragma: no cover
    from csp.project import Project

# RM table 9-1: Input X-BAR input read by every XINT
XINT_INPUT = {"XINT1": 4, "XINT2": 5, "XINT3": 6, "XINT4": 13, "XINT5": 14}
COUNTER = {"XINT1": "XINT_O_1CTR", "XINT2": "XINT_O_2CTR", "XINT3": "XINT_O_3CTR"}  # XINT4/5 have no counter
POLARITY = {
    "falling": "GPIO_INT_TYPE_FALLING_EDGE",
    "rising": "GPIO_INT_TYPE_RISING_EDGE",
    "both": "GPIO_INT_TYPE_BOTH_EDGES",
}
EDGES = {"falling": "falling edge", "rising": "rising edge", "both": "both edges"}


def xint_pin(project: "Project", inst: str) -> int:
    """GPIO number routed to ``inst`` (validated against the pin configuration)."""
    from .gpio import pin_uses

    name = str(cfg(project, f"{inst}.gpio"))
    gpio = pinmux.gpio_number(name)
    if gpio is None or gpio not in pinmux.DIGITAL_MUX:
        raise ConfigError(f"{inst}: select the input pin (got {name})")
    use = next((u for u in pin_uses(project) if u.gpio == gpio), None)
    if use is None:
        raise ConfigError(f"{inst}: set {name} to GPIO:Input on the pin page (its input buffer is off after reset)")
    if use.preset != "Input":
        raise ConfigError(f"{inst}: {name} is used as {use.function}; an XINT pin must be configured as GPIO:Input")
    return gpio


def active_inputs(project: "Project") -> dict[int, tuple[str, int]]:
    """Input X-BAR input -> (XINT instance, GPIO) of every enabled XINT (used by xbar.py)."""
    out: dict[int, tuple[str, int]] = {}
    for inst in instances(project, "XINT"):
        if str(cfg(project, f"{inst}.mode")) == "disable":
            continue
        gpio = pinmux.gpio_number(str(cfg(project, f"{inst}.gpio")))
        out[XINT_INPUT[inst]] = (inst, -1 if gpio is None else gpio)
    return out


def _model(project: "Project", summary=None) -> Model:
    m = Model()
    gates: list[str] = []
    for inst in instances(project, "XINT"):
        if str(cfg(project, f"{inst}.mode")) == "disable":
            continue
        low = inst.lower()
        num = inst[-1]
        gpio = xint_pin(project, inst)
        polarity = enum_value(project, f"{inst}.polarity", POLARITY)
        enable = cfg_bool(project, f"{inst}.enable_at_init")
        for line in clock_enable(inst):
            if line not in gates:
                gates.append(line)
        body = [
            f"/* GPIO{gpio} -> Input X-BAR INPUT{XINT_INPUT[inst]} -> {inst}. GPIO_setInterruptPin() would write",
            "   XBAR_BASE (the flag registers), so the input is selected on INPUTXBAR_BASE directly. */",
            f"XBAR_setInputPin(INPUTXBAR_BASE, XBAR_INPUT{XINT_INPUT[inst]}, {gpio}U);",
            f"GPIO_setInterruptType(GPIO_INT_{inst}, {polarity});",
        ]
        if is_active(project, "XBAR") and str(cfg(project, "XBAR.mode")) != "disable" \
                and cfg_bool(project, "XBAR.input_lock"):
            body.insert(3, f"XBAR_lockInput(INPUTXBAR_BASE, XBAR_INPUT{XINT_INPUT[inst]}); /* XBAR: lock inputs */")
        if enable:
            body.append(f"GPIO_enableInterrupt(GPIO_INT_{inst});")
        else:
            body.append(f"GPIO_disableInterrupt(GPIO_INT_{inst}); /* enabled later by csp_{low}_enable() */")
        m.defines.append(f"#define CSP_{inst}_GPIO ({gpio}U) /* Input X-BAR INPUT{XINT_INPUT[inst]} */")
        edges = EDGES[str(cfg(project, f"{inst}.polarity"))]
        m.call(Function(f"csp_{low}_init", body, f"{inst}: GPIO{gpio}, {edges}", static=True))
        m.functions += [
            Function(f"csp_{low}_enable", [f"GPIO_enableInterrupt(GPIO_INT_{inst});"],
                     f"enable {inst} (interrupt and DMA request)", user_code=False),
            Function(f"csp_{low}_disable", [f"GPIO_disableInterrupt(GPIO_INT_{inst});"],
                     f"disable {inst}", user_code=False),
        ]
        if inst in COUNTER:
            m.functions.append(Function(
                f"csp_{low}_get_counter",
                [
                    "/* XINTnCTR (RM 4.9.2.2): SYSCLK ticks since the last valid edge; GPIO_getInterruptCounter()",
                    "   reads the wrong offset, so use the RM / hw_xint.h address */",
                    f"return (uint16_t)(HWREG(XINT_BASE + {COUNTER[inst]}) & 0xFFFFU);",
                ],
                f"{inst} edge counter (16 bit, SYSCLK rate, reset by every valid edge)",
                returns="uint16_t", user_code=False,
            ))
        if irq_enabled(project, inst):
            m.declarations.append(f"/* called from {inst}_IRQHandler (weak, override it) */\nvoid csp_{low}_callback(void);")
            m.globals += [f"__attribute__((weak)) void csp_{low}_callback(void)", "{", "}"]
            irq_handler(m, inst, [
                "/* XINT has no status flag to clear: the edge is a pulse to the NVIC */",
                f"csp_{low}_callback();",
            ])
    m.init = gates + ([""] if gates and m.init else []) + m.init
    return m
