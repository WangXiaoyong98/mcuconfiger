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
# @file        dcc.py
#
# DCC1/DCC2 (dcc.h, TI DCC): counter 0 counts the reference clock, counter 1
# the clock under test. Seeds come from the algorithm of the vendor
# DCC_verifyClockFrequency() (TI SPRUHM8 "DCC"), evaluated here with the
# clock tree frequencies (F0 reference, F1 test, Fsys = bus clock):
#
#   async error  = 2 + 2 * Fsys / F0                  (F1 > F0)
#                  2 * F0 / F1 + 2 * Fsys / F0        (F1 <= F0)
#   total error  = async error + 8 (digitization), in counter 0 cycles
#   window       = total error / (tolerance / 100)
#   total error += window * allowed deviation / 100
#   COUNTSEED0   = window - total error
#   VALIDSEED0   = 2 * total error
#   COUNTSEED1   = window * F1 / F0
#
# The measurement passes when counter 1 reaches zero while counter 0 is in
# its valid window ((COUNTSEED0 .. COUNTSEED0 + VALIDSEED0) reference cycles).
# The DCC has no clock gate (RM table 4-5 / ISP1CGCx).
#

from __future__ import annotations

from csp.project import Project

from ..chipdata import clock, irq
from .common import ConfigError, Function, Model, cfg, cfg_bool, cfg_float, hz, instances, irq_enabled, irq_handler
from .lptim import iosc30k_on
from .ptim import fmt_time
from .sysctl import clock_hz

# reference (counter 0) of every instance: clock_hz() name, text
REFERENCE = {"DCC1": ("iosc8m", "IOSC 8 MHz"), "DCC2": ("xtal", "XOSC")}
# counter 1 source -> (DCC_Count1ClockSource, clock_hz() name or None for the PLL, text)
TEST_SOURCES = {
    "XOSC": ("DCC_COUNT1SRC_XOSC_INTOSC1", "xtal", "XOSC"),  # DCC1 only
    "IOSC8M": ("DCC_COUNT1SRC_XOSC_INTOSC1", "iosc8m", "IOSC 8 MHz"),  # DCC2 only
    "PLL": ("DCC_COUNT1SRC_PLL", None, "PLLRAWCLK"),
    "IOSC30K": ("DCC_COUNT1SRC_INTOSC2", "iosc30k", "IOSC 30 kHz"),
}
ALLOWED = {"DCC1": ("XOSC", "PLL", "IOSC30K"), "DCC2": ("IOSC8M", "PLL", "IOSC30K")}
COUNT_MAX = 0xFFFFF
VALID_MIN, VALID_MAX = 4, 0xFFFF


def dcc_seeds(f0: float, f1: float, fsys: float, tolerance: float, allowed: float) -> tuple[int, int, int]:
    """(COUNTSEED0, VALIDSEED0, COUNTSEED1) like DCC_verifyClockFrequency()."""
    if f1 > f0:
        total = 2.0 + 2.0 * fsys / f0
    else:
        total = 2.0 * f0 / f1 + 2.0 * fsys / f0
    total += 8.0
    window = total / (0.01 * tolerance)
    total += window * allowed / 100.0
    return int(window - total), 2 * int(total), int(window * f1 / f0)


def pll_raw_hz(project: Project) -> float:
    """PLLRAWCLK when the PLL runs (filters.sysctl powers it only when PLLCLK is selected), else 0."""
    c = clock.compute(lambda name: cfg(project, f"SYSCTL.{name}", None))
    return c.pllclk if c.use_pll else 0.0


def _vectors(inst: str) -> tuple[str, str] | None:
    names = irq.by_name()
    done, err = f"{inst}_INTR", f"{inst}_ERR"
    return (done, err) if done in names and err in names else None


def _model(project: Project, summary=None) -> Model:
    m = Model()
    fsys = clock_hz(project, "bus")
    for inst in instances(project, "DCC"):
        mode = str(cfg(project, f"{inst}.mode"))
        if mode == "disable":
            continue
        low = inst.lower()
        source = str(cfg(project, f"{inst}.clock1"))
        if source not in ALLOWED[inst]:
            raise ConfigError(f"{inst}: counter 1 cannot count {source} (allowed: {', '.join(ALLOWED[inst])})")
        ref_name, ref_text = REFERENCE[inst]
        f0 = clock_hz(project, ref_name)
        if f0 <= 0:
            raise ConfigError(f"{inst}: the reference clock {ref_text} is not running (enable the external oscillator)")
        enum, test_name, test_text = TEST_SOURCES[source]
        f1 = pll_raw_hz(project) if test_name is None else clock_hz(project, test_name)
        if f1 <= 0:
            hint = "select PLLCLK in the clock tree" if test_name is None else "enable the external oscillator"
            raise ConfigError(f"{inst}: the clock under test {test_text} is not running ({hint})")
        tolerance = cfg_float(project, f"{inst}.tolerance")
        allowed = cfg_float(project, f"{inst}.allowed_error")
        if tolerance <= 0 or allowed < 0:
            raise ConfigError(f"{inst}: tolerance and allowed deviation must be positive")
        seed0, valid0, seed1 = dcc_seeds(f0, f1, fsys, tolerance, allowed)
        if not 1 <= seed0 <= COUNT_MAX or not 1 <= seed1 <= COUNT_MAX:
            raise ConfigError(f"{inst}: counter seeds {seed0}/{seed1} are outside 1..{COUNT_MAX} for {test_text} "
                              f"({hz(f1)}) against {ref_text} ({hz(f0)}); increase the tolerance")
        if not VALID_MIN <= valid0 <= VALID_MAX:
            raise ConfigError(f"{inst}: valid window {valid0} is outside {VALID_MIN}..{VALID_MAX} "
                              "(reduce the allowed deviation or increase the tolerance)")
        window = (seed0 + valid0) / f0
        P = f"CSP_{inst}"
        m.defines += [
            f"/* {inst}: {test_text} ({hz(f1)}) measured against {ref_text} ({hz(f0)}), tolerance {tolerance:g} %, "
            f"allowed deviation {allowed:g} %, window {fmt_time(seed0 / f0)} .. {fmt_time(window)} */",
            f"#define {P}_COUNTSEED0 ({seed0}U)",
            f"#define {P}_VALIDSEED0 ({valid0}U)",
            f"#define {P}_COUNTSEED1 ({seed1}U)",
        ]
        base = f"{inst}_BASE"
        single = mode == "single"
        vectors = _vectors(inst)
        done_irq = single and cfg_bool(project, f"{inst}.done_interrupt")
        err_irq = cfg_bool(project, f"{inst}.error_interrupt")
        if (done_irq or err_irq) and vectors is None:
            raise ConfigError(f"{inst}: no interrupt vector for {inst} in the vector table (chipdata/irq.py); "
                              f"poll csp_{low}_status() instead")
        if done_irq and not irq_enabled(project, vectors[0]):
            raise ConfigError(f"{inst}: the done interrupt needs {vectors[0]} enabled in NVIC")
        if err_irq and not irq_enabled(project, vectors[1]):
            raise ConfigError(f"{inst}: the error interrupt needs {vectors[1]} enabled in NVIC")

        start = [
            f"DCC_disableModule({base});",
            f"DCC_clearErrorFlag({base});",
            f"DCC_clearDoneFlag({base});",
            f"DCC_setCounterSeeds({base}, {P}_COUNTSEED0, {P}_VALIDSEED0, {P}_COUNTSEED1);",
            f"DCC_enableModule({base});",
        ]
        config = []
        if test_name == "iosc30k":
            config += iosc30k_on(f"{inst} counter 1") + [""]
        config += [
            f"DCC_disableModule({base});",
            f"DCC_disableErrorSignal({base});",
            f"DCC_disableDoneSignal({base});",
            f"DCC_setCounter0ClkSource({base}, DCC_COUNT0SRC_INTOSC1_XOSC); /* {ref_text} */",
            f"DCC_setCounter1ClkSource({base}, {enum}); /* {test_text} */",
        ]
        config.append(f"DCC_enableSingleShotMode({base}, DCC_MODE_COUNTER_ZERO);" if single
                      else f"DCC_disableSingleShotMode({base}); /* continuous: the counters reload after every window */")
        if err_irq:
            config.append(f"DCC_enableErrorSignal({base});")
        if done_irq:
            config.append(f"DCC_enableDoneSignal({base});")
        if cfg_bool(project, f"{inst}.start"):
            config.append(f"csp_{low}_start();")
        m.call(Function(f"csp_{low}_config", config, f"{inst}: {test_text} against {ref_text}", static=True))
        m.functions += [
            Function(f"csp_{low}_start", start, f"start a {'measurement' if single else 'monitoring'} with {inst}",
                     user_code=False),
            Function(f"csp_{low}_stop", [f"DCC_disableModule({base});"], f"stop {inst}", user_code=False),
            Function(f"csp_{low}_status", [f"return {inst}->STATUS & (DCC_STATUS_ERR | DCC_STATUS_DONE);"],
                     f"{inst} status: DCC_STATUS_ERR (clock out of tolerance) / DCC_STATUS_DONE (single shot passed)",
                     returns="uint32_t", user_code=False),
        ]
        for vector, flag, clear, kind, enabled in (
            (vectors[0] if vectors else None, "DCC_getSingleShotStatus", "DCC_clearDoneFlag", "done", done_irq),
            (vectors[1] if vectors else None, "DCC_getErrorStatus", "DCC_clearErrorFlag", "error", err_irq),
        ):
            if vector is None or not irq_enabled(project, vector):
                continue
            callback = f"csp_{low}_{kind}_callback"
            irq_handler(m, vector, [
                f"if ({flag}({base}))",
                "{",
                f"    {clear}({base});",
                f"    {callback}();",
                "}",
            ], f"{inst} {kind} ({'single shot passed' if kind == 'done' else 'clock out of tolerance'})")
            hint = " (counting stopped: restart with csp_" + low + "_start())" if kind == "error" else ""
            m.declarations.append(f"/* called from {vector}_IRQHandler{hint} (weak, override it) */\nvoid {callback}(void);")
            m.globals += [f"__attribute__((weak)) void {callback}(void)", "{", "}"]
            if not enabled:
                m.notes.append(f"{vector} is enabled in NVIC but the {inst} {kind} signal is off")
    return m

