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
# @file        gpio.py
#
# Pin multiplexing and pad configuration of every assigned pin
# (configs.pins.<pin>.function + configs.GPIO.<pin>.<param>). Mux slots come
# from chipdata.pinmux (RM tables 7-3/7-4), not from pin_map.h.
#

from __future__ import annotations

from dataclasses import dataclass

from csp.project import Project

from ..chipdata import clock, pinmux
from .common import ConfigError, Function, Model, c_ident, cfg, cfg_int, clock_enable, irq_handler, irq_enabled

PAD_ALL = (
    "GPIO_PIN_TYPE_PULLUP | GPIO_PIN_TYPE_PULLDOWN | GPIO_PIN_TYPE_SRE | GPIO_PIN_TYPE_IE | "
    "GPIO_PIN_TYPE_OD | GPIO_PIN_TYPE_OSE"
)
IRQC = {
    "none": 0,
    "dma_rising": 1,
    "dma_falling": 2,
    "dma_both": 3,
    "low": 8,
    "rising": 9,
    "falling": 10,
    "both": 11,
    "high": 12,
}


@dataclass
class PinUse:
    name: str  # GPIOn
    gpio: int
    function: str  # GPIO:Output / SCI1:TX / ADCA:IN0
    preset: str  # Input / Output / Peripheral / Analog / Debug
    mux: int
    label: str

    @property
    def port(self) -> str:
        return "A" if self.gpio < 32 else "B"

    @property
    def bit(self) -> int:
        return self.gpio % 32


def pin_uses(project: Project) -> list[PinUse]:
    """Every package pin that has a function, sorted by GPIO number."""
    uses: list[PinUse] = []
    pins = cfg(project, "pins", {}) or {}
    for name, item in pins.items():
        function = (item or {}).get("function") or ""
        if not function:
            continue
        mode = (item or {}).get("mode") or ""
        label = (item or {}).get("label") or ""
        gpio = pinmux.gpio_number(name)
        if gpio is None:
            # analog-only pins (ADCINA7 / ADCINB7) need no configuration
            if function not in pinmux.pin_signals(name):
                raise ConfigError(f"{name}: {function} is not available on this pin")
            continue
        instance, _, signal = function.partition(":")
        if instance == "GPIO":
            preset = signal if signal in ("Input", "Output", "Analog") else "Input"
            if preset == "Analog" and not pinmux.analog_signals(gpio):
                raise ConfigError(f"{name}: has no analog function")
            mux = pinmux.gpio_mux(gpio)
        elif instance == "JTAG":
            preset = "Debug"
            mux = pinmux.SIGNAL_MUX[gpio].get(function, 0)
        elif function in pinmux.SIGNAL_MUX.get(gpio, {}):
            preset = "Peripheral"
            mux = pinmux.SIGNAL_MUX[gpio][function]
        elif function in pinmux.analog_signals(gpio):
            preset = "Analog"
            mux = pinmux.gpio_mux(gpio)
        else:
            raise ConfigError(f"{name}: {function} is not available on this pin (RM table 7-3/7-4)")
        if mode.endswith(":Analog"):
            preset = "Analog"
        uses.append(PinUse(name, gpio, function, preset, mux, label))
    return sorted(uses, key=lambda u: u.gpio)


def _pad(project: Project, use: PinUse) -> tuple[list[str], str]:
    base = f"GPIO.{use.name}"
    flags = ["GPIO_PIN_TYPE_IE"]
    text = []
    pull = str(cfg(project, f"{base}.pull"))
    if pull == "pullup":
        flags.append("GPIO_PIN_TYPE_PULLUP")
    elif pull == "pulldown":
        flags.append("GPIO_PIN_TYPE_PULLDOWN")
    text.append(pull)
    if use.preset in ("Output", "Peripheral"):
        if str(cfg(project, f"{base}.output_type")) == "open_drain":
            flags.append("GPIO_PIN_TYPE_OD")
            text.append("open-drain")
        if str(cfg(project, f"{base}.slew")) == "slow":
            flags.append("GPIO_PIN_TYPE_SRE")
            text.append("slow slew")
    return flags, ", ".join(text)


def _model(project: Project, summary=None) -> Model:
    m = Model()
    m.defines += [
        "/* value for GPIO_setPinConfig(): pin in bits 31..24, mux slot in bits 23..16 */",
        "#define CSP_PINMUX(pin, mux) ((((uint32_t)(pin)) << 24U) | (((uint32_t)(mux)) << 16U))",
    ]
    uses = pin_uses(project)
    labels: set[str] = set()
    for use in uses:
        if not use.label:
            continue
        label = c_ident(use.label).upper()
        if label in labels:
            raise ConfigError(f"duplicate pin label {use.label}")
        labels.add(label)
        m.defines += [
            f"#define {label}_PIN  ({use.gpio}U) /* {use.name}: {use.function} */",
            f"#define {label}_PORT (GPIO_PORT_{use.port})",
            f"#define {label}_MASK (1UL << {use.bit}U)",
        ]

    init = [*clock_enable("GPIO"), ""]
    filters: dict[str, list[int]] = {"A": [], "B": []}
    irqs: dict[str, list[tuple[int, int]]] = {"A": [], "B": []}
    for use in uses:
        init.append(f"/* {use.name}: {use.function}" + (f" ({use.label})" if use.label else "") + " */")
        if use.preset == "Debug":
            init.append(f"GPIO_setPinConfig(CSP_PINMUX({use.gpio}U, {use.mux}U));")
            continue
        init.append(f"GPIO_setPinConfig(CSP_PINMUX({use.gpio}U, {use.mux}U));")
        if use.preset == "Analog":
            init += [f"GPIO_clearPadConfig({use.gpio}U, {PAD_ALL});", f"GPIO_setDirectionMode({use.gpio}U, GPIO_DIR_MODE_IN);"]
            continue
        flags, _ = _pad(project, use)
        init += [f"GPIO_clearPadConfig({use.gpio}U, {PAD_ALL});", f"GPIO_setPadConfig({use.gpio}U, {' | '.join(flags)});"]
        if use.preset == "Output":
            level = 1 if str(cfg(project, f"GPIO.{use.name}.level")) == "high" else 0
            init += [f"GPIO_writePin({use.gpio}U, {level}U);", f"GPIO_setDirectionMode({use.gpio}U, GPIO_DIR_MODE_OUT);"]
        elif use.preset == "Input":
            init.append(f"GPIO_setDirectionMode({use.gpio}U, GPIO_DIR_MODE_IN);")
        if use.preset in ("Input", "Peripheral") and str(cfg(project, f"GPIO.{use.name}.filter")) == "enable":
            filters[use.port].append(use.bit)
        if use.preset == "Input":
            irqc = IRQC.get(str(cfg(project, f"GPIO.{use.name}.interrupt")), 0)
            if irqc:
                irqs[use.port].append((use.bit, irqc))

    for port in ("A", "B"):
        bits = filters[port]
        if bits:
            # filter clock selected on the clock page (SYSCTL clock tree, RM 4.2.5.3)
            clock_src = clock.PORT_FILTER_CLOCK_SOURCES.get(str(cfg(project, f"SYSCTL.port{port.lower()}_filtclk")), 0)
            width = cfg_int(project, f"GPIO.port{port.lower()}_filter_width")
            if not 0 <= width <= 31:
                raise ConfigError(f"PORT{port} filter width must be 0..31")
            mask = 0
            for bit in bits:
                mask |= 1 << bit
            init += [
                "",
                f"/* PORT{port} digital filter: {'LPO' if clock_src else 'bus clock'}, width {width} */",
                f"PORT{port}->DFER &= ~0x{mask:08X}U;",
                f"PORT{port}->DFCR = PORT_DFCR_CS_SET({clock_src}U);",
                f"PORT{port}->DFWR = {width}U;",
                f"PORT{port}->DFER |= 0x{mask:08X}U;",
            ]
        if irqs[port]:
            init.append("")
            init.append(f"/* PORT{port} pin interrupts (GPIO{port} vector) */")
            mask = 0
            for bit, irqc in irqs[port]:
                mask |= 1 << bit
                init.append(
                    f"PORT{port}->PCR[{bit}] = (PORT{port}->PCR[{bit}] & ~PORT_PCR_IRQC_MASK) | PORT_PCR_IRQC_SET({irqc}U);"
                )
            init.append(f"PORT{port}->ISFR = 0x{mask:08X}U; /* clear stale flags */")
            m.defines.append(f"#define CSP_GPIO{port}_IRQ_MASK (0x{mask:08X}U)")
            if irq_enabled(project, f"GPIO{port}"):
                irq_handler(
                    m,
                    f"GPIO{port}",
                    [
                        f"uint32_t flags = PORT{port}->ISFR & CSP_GPIO{port}_IRQ_MASK;",
                        "",
                        f"PORT{port}->ISFR = flags; /* write 1 to clear */",
                        f"csp_gpio_irq_callback(GPIO_PORT_{port}, flags);",
                    ],
                )

    if any(irqs.values()):
        m.declarations.append(
            "/* called from GPIOA/GPIOB_IRQHandler with the pending pin mask (weak, override it) */\n"
            "void csp_gpio_irq_callback(GPIO_Port port, uint32_t flags);"
        )
        m.globals += [
            "__attribute__((weak)) void csp_gpio_irq_callback(GPIO_Port port, uint32_t flags)",
            "{",
            "    (void)port;",
            "    (void)flags;",
            "}",
        ]

    while init and init[-1] == "":
        init.pop()
    m.init = init
    return m
