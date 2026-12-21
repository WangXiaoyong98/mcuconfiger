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
# @file        xbar.py
#
# Input X-BAR (INPUT1..16 -> GPIO / constant), Output X-BAR (OUTPUT1..8 = OR
# of the selected mux signals, latch, inversion) and ePWM X-BAR (TRIP4/5/7..12)
# through the vendor xbar.h API. INPUT4/5/6/13/14 belong to XINT1..5 while
# those are enabled (xint.py writes them). Mux keys are shared with the
# database spec csp/tools/database/sp28038/ip_xbar.py (RM tables 9-2 / 9-3).
#
# xbar.h fixes (CSP fix comments in the driver): XBAR_enableOutputMux() /
# XBAR_disableOutputMux() / XBAR_disableEPWMMux() used wrong byte offsets and
# XBAR_lockInput() the 16-bit word offset of INPUTSELECTLOCK.
#

from __future__ import annotations

from typing import TYPE_CHECKING

from ..chipdata import pinmux
from .common import ConfigError, Function, Model, c_hex, cfg, cfg_bool, clock_enable

if TYPE_CHECKING:  # pragma: no cover
    from csp.project import Project

# key -> (mux, value, Output X-BAR enumerator suffix, ePWM X-BAR enumerator suffix); None = not on that X-BAR
MUX_SIGNALS: dict[str, tuple[int, int, str | None, str | None]] = {
    "cmp1_h": (0, 0, "CMPSS1_CTRIPOUTH", "CMPSS1_CTRIPH"),
    "cmp1_h_or_l": (0, 1, "CMPSS1_CTRIPOUTH_OR_L", "CMPSS1_CTRIPH_OR_L"),
    "adcaevt1": (0, 2, "ADCAEVT1", "ADCAEVT1"),
    "ecap1_out": (0, 3, "ECAP1_OUT", "ECAP1_OUT"),
    "cmp1_l": (1, 0, "CMPSS1_CTRIPOUTL", "CMPSS1_CTRIPL"),
    "inputxbar1": (1, 1, "INPUTXBAR1", "INPUTXBAR1"),
    "adccevt1": (1, 3, "ADCCEVT1", "ADCCEVT1"),
    "cmp2_h": (2, 0, "CMPSS2_CTRIPOUTH", "CMPSS2_CTRIPH"),
    "cmp2_h_or_l": (2, 1, "CMPSS2_CTRIPOUTH_OR_L", "CMPSS2_CTRIPH_OR_L"),
    "adcaevt2": (2, 2, "ADCAEVT2", "ADCAEVT2"),
    "ecap2_out": (2, 3, "ECAP2_OUT", "ECAP2_OUT"),
    "cmp2_l": (3, 0, "CMPSS2_CTRIPOUTL", "CMPSS2_CTRIPL"),
    "inputxbar2": (3, 1, "INPUTXBAR2", "INPUTXBAR2"),
    "adccevt2": (3, 3, "ADCCEVT2", "ADCCEVT2"),
    "adcaevt3": (4, 2, "ADCAEVT3", "ADCAEVT3"),
    "ecap3_out": (4, 3, "ECAP3_OUT", "ECAP3_OUT"),
    "inputxbar3": (5, 1, "INPUTXBAR3", "INPUTXBAR3"),
    "adccevt3": (5, 3, "ADCCEVT3", "ADCCEVT3"),
    "adcaevt4": (6, 2, "ADCAEVT4", "ADCAEVT4"),
    "inputxbar4": (7, 1, "INPUTXBAR4", "INPUTXBAR4"),
    "adccevt4": (7, 3, "ADCCEVT4", "ADCCEVT4"),
    "adcbevt1": (8, 2, "ADCBEVT1", "ADCBEVT1"),
    "inputxbar5": (9, 1, "INPUTXBAR5", "INPUTXBAR5"),
    "adcbevt2": (10, 2, "ADCBEVT2", "ADCBEVT2"),
    "inputxbar6": (11, 1, "INPUTXBAR6", "INPUTXBAR6"),
    "adcbevt3": (12, 2, "ADCBEVT3", "ADCBEVT3"),
    "adcsoca": (13, 1, "ADCSOCA", "ADCSOCA"),
    "adcbevt4": (14, 2, "ADCBEVT4", "ADCBEVT4"),
    "adcsocb": (15, 1, "ADCSOCB", "ADCSOCB"),
    "inputxbar7": (17, 1, None, "INPUTXBAR7"),
    "inputxbar8": (19, 1, None, "INPUTXBAR8"),
    "inputxbar9": (21, 1, None, "INPUTXBAR9"),
    "inputxbar10": (23, 1, None, "INPUTXBAR10"),
    "inputxbar11": (25, 1, None, "INPUTXBAR11"),
    "inputxbar12": (27, 1, None, "INPUTXBAR12"),
    "inputxbar13": (29, 1, None, "INPUTXBAR13"),
    "inputxbar14": (31, 1, None, "INPUTXBAR14"),
    "errorsts": (31, 2, None, "ERRORSTS"),
}
OUTPUTS = tuple(range(1, 9))
TRIPS = (4, 5, 7, 8, 9, 10, 11, 12)
INPUT_CONSTANTS = {"low": (0xFFFF, "logic 0"), "high": (0xFFFD, "logic 1")}


def muxes(xbar: str) -> list[int]:
    """Mux numbers that carry at least one signal on the 'output' or 'epwm' X-BAR."""
    index = 2 if xbar == "output" else 3
    return sorted({entry[0] for entry in MUX_SIGNALS.values() if entry[index]})


def _enumerator(xbar: str, key: str, mux: int) -> str:
    entry = MUX_SIGNALS.get(key)
    index = 2 if xbar == "output" else 3
    if entry is None or entry[0] != mux or entry[index] is None:
        raise ConfigError(f"{xbar} X-BAR mux {mux}: unsupported signal {key}")
    prefix = "XBAR_OUT" if xbar == "output" else "XBAR_EPWM"
    return f"{prefix}_MUX{mux:02d}_{entry[index]}"


def _selected(project: "Project", prefix: str, xbar: str) -> list[tuple[int, str, str]]:
    """[(mux, key, enumerator)] of the muxes used by OUTPUTn / TRIPn."""
    out = []
    for mux in muxes(xbar):
        key = str(cfg(project, f"XBAR.{prefix}_mux{mux}"))
        if key != "none":
            out.append((mux, key, _enumerator(xbar, key, mux)))
    return out


def _mask(selected: list[tuple[int, str, str]]) -> str:
    return " | ".join(f"XBAR_MUX{mux:02d}" for mux, _key, _name in selected)


def _inputs(project: "Project", lines: list[str]) -> None:
    from .gpio import pin_uses
    from .xint import active_inputs

    xint = active_inputs(project)
    uses = {u.gpio: u for u in pin_uses(project)}
    for i in range(1, 17):
        source = str(cfg(project, f"XBAR.input{i}_source"))
        if source == "default":
            continue
        owner = xint.get(i)
        gpio = pinmux.gpio_number(source)
        if owner is not None:
            if gpio is not None and gpio == owner[1]:
                lines.append(f"/* INPUT{i} <- GPIO{gpio}: selected by {owner[0]} (csp_xint.c) */")
                continue
            raise ConfigError(f"INPUT{i} belongs to {owner[0]} (RM table 9-1); configure the pin on the {owner[0]} "
                              f"page or select the same GPIO here")
        if source in INPUT_CONSTANTS:
            value, text = INPUT_CONSTANTS[source]
            lines.append(f"XBAR_setInputPin(INPUTXBAR_BASE, XBAR_INPUT{i}, {c_hex(value, 4)}); /* INPUT{i} = {text} */")
            continue
        if gpio is None or gpio not in pinmux.DIGITAL_MUX:
            raise ConfigError(f"INPUT{i}: unknown source {source}")
        use = uses.get(gpio)
        if use is None:
            raise ConfigError(f"INPUT{i}: configure GPIO{gpio} on the pin page (GPIO:Input or a peripheral "
                              f"function); its input buffer is off after reset")
        if use.preset not in ("Input", "Output", "Peripheral"):
            raise ConfigError(f"INPUT{i}: GPIO{gpio} is used as {use.function} (no digital input)")
        lines.append(f"XBAR_setInputPin(INPUTXBAR_BASE, XBAR_INPUT{i}, {gpio}U); /* INPUT{i} <- GPIO{gpio} "
                     f"({use.function}) */")
    if cfg_bool(project, "XBAR.input_lock"):
        locked = [i for i in range(1, 17) if str(cfg(project, f"XBAR.input{i}_source")) != "default" and i not in xint]
        if locked:
            lines.append("/* lock the configured INPUTxSELECT registers until reset */")
            lines += [f"XBAR_lockInput(INPUTXBAR_BASE, XBAR_INPUT{i});" for i in locked]
        if xint:
            lines.append("/* the inputs of the enabled XINTs are locked by csp_xint_init() */")


def _outputs(project: "Project", lines: list[str]) -> None:
    from .gpio import pin_uses

    pins: dict[int, list[str]] = {}
    for use in pin_uses(project):
        if use.function.startswith("OUTPUTXBAR:OUT"):
            pins.setdefault(int(use.function[len("OUTPUTXBAR:OUT"):]), []).append(use.name)
    for n in OUTPUTS:
        enabled = str(cfg(project, f"XBAR.output{n}_mode")) == "enable"
        if not enabled:
            if n in pins:
                raise ConfigError(f"{', '.join(pins[n])} is set to OUTPUTXBAR:OUT{n} but OUTPUT{n} is disabled")
            continue
        selected = _selected(project, f"output{n}", "output")
        if not selected:
            raise ConfigError(f"OUTPUT{n} is enabled but selects no mux signal")
        if n not in pins:
            raise ConfigError(f"OUTPUT{n} is enabled but no pin is set to OUTPUTXBAR:OUT{n}")
        lines.append(f"/* OUTPUT{n} -> {', '.join(pins[n])}: " + " | ".join(key for _m, key, _e in selected) + " */")
        lines += [f"XBAR_setOutputMuxConfig(OUTPUTXBAR_BASE, XBAR_OUTPUT{n}, {name});" for _m, _k, name in selected]
        lines.append(f"XBAR_enableOutputMux(OUTPUTXBAR_BASE, XBAR_OUTPUT{n}, {_mask(selected)});")
        if cfg_bool(project, f"XBAR.output{n}_latch"):
            lines.append(f"XBAR_setOutputLatchMode(OUTPUTXBAR_BASE, XBAR_OUTPUT{n}, true);")
        if cfg_bool(project, f"XBAR.output{n}_invert"):
            lines.append(f"XBAR_invertOutputSignal(OUTPUTXBAR_BASE, XBAR_OUTPUT{n}, true);")
    if cfg_bool(project, "XBAR.output_lock"):
        lines.append("XBAR_lockOutput(OUTPUTXBAR_BASE); /* read-only until reset */")


def _trips(project: "Project", lines: list[str]) -> None:
    for n in TRIPS:
        if str(cfg(project, f"XBAR.trip{n}_mode")) != "enable":
            continue
        selected = _selected(project, f"trip{n}", "epwm")
        if not selected:
            raise ConfigError(f"TRIP{n} is enabled but selects no mux signal")
        lines.append(f"/* ePWM TRIP{n}: " + " | ".join(key for _m, key, _e in selected) + " */")
        lines += [f"XBAR_setEPWMMuxConfig(XBAR_TRIP{n}, {name});" for _m, _k, name in selected]
        lines.append(f"XBAR_enableEPWMMux(XBAR_TRIP{n}, {_mask(selected)});")
        if cfg_bool(project, f"XBAR.trip{n}_invert"):
            lines.append(f"XBAR_invertEPWMSignal(XBAR_TRIP{n}, true);")
    if cfg_bool(project, "XBAR.epwm_lock"):
        lines.append("XBAR_lockEPWM(); /* read-only until reset */")


def _model(project: "Project", summary=None) -> Model:
    m = Model()
    if str(cfg(project, "XBAR.mode")) == "disable":
        return m
    m.init += clock_enable("XBAR")
    for name, brief, fill in (
        ("csp_xbar_input_init", "Input X-BAR: INPUTxSELECT", _inputs),
        ("csp_xbar_output_init", "Output X-BAR: OUTPUT1..8", _outputs),
        ("csp_xbar_epwm_init", "ePWM X-BAR: TRIP4/5/7..12", _trips),
    ):
        body: list[str] = []
        fill(project, body)
        if body:
            m.call(Function(name, body, brief, static=True))
    return m
