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
# @file        tc_sp28038_eqep.py
#
# EQEP1..2 code generation and compile + link of the result.
#

from __future__ import annotations

import copy
import importlib
import shutil
import tempfile
import unittest
from pathlib import Path

from . import sp28038_harness as h

# 16 MHz crystal, PLL 240 MHz, core 120 MHz, bus 60 MHz (eQEP clock)
SYSCTL = {
    "xosc_mode": "crystal",
    "xtal_freq": 16000000,
    "clksrcsel": "XTAL",
    "prediv": "/2",
    "pll_refdiv": "/1",
    "pll_imult": "*30",
    "pll_odiv": "/2",
    "pllclksel": "PLLCLK",
    "sysdiv": "/1",
    "busdiv": "/2",
    "ftfdiv": "/2",
}
BASE_MODULES = ["SYSCTL", "SYS", "GPIO", "NVIC"]
EQEP1_PINS = {
    "GPIO20": {"function": "EQEP1:A"},
    "GPIO21": {"function": "EQEP1:B"},
    "GPIO22": {"function": "EQEP1:S"},
    "GPIO23": {"function": "EQEP1:I"},
}

DEMO = {
    "modules": BASE_MODULES + ["EQEP1", "EQEP2"],
    "configs": {
        "SYSCTL": SYSCTL,
        "EQEP1": {
            "mode": "abis",
            "max_position": 3999,
            "reset_mode": "index",
            "index_latch": "marker",
            "invert_i": True,
            "unit_timer": True,
            "unit_period_us": 1000,
            "latch_mode": "unit_timeout",
            "capture": True,
            "capture_prescaler": "64",
            "upevnt_prescaler": "32",
            "watchdog": True,
            "watchdog_us": 20000,
            "compare": True,
            "compare_value": 1000,
            "compare_shadow": "zero",
            "compare_sync_out": "strobe",
            "compare_pulse_us": 2,
            "compare_polarity": "low",
            "int_uto": True,
            "int_pce": True,
            "int_wto": True,
            "int_iel": True,
            "int_pcm": True,
            "int_sel": True,
        },
        "EQEP2": {
            "mode": "internal",
            "qepa_source": "cmp1",
            "qepb_source": "pwmxbar3",
            "count_mode": "direction",
            "resolution": "rising",
            "swap": True,
            "init_position": 100,
            "max_position": 1000,
            "int_pco": True,
            "int_uto": True,  # UTO without the unit timer: ignored
            "start": False,
        },
        "NVIC": {"EQEP1_enable": True, "EQEP2_enable": True},
        "pins": dict(EQEP1_PINS),
    },
}


class SP28038EqepTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_eqep_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def generate(self, name: str, modules, configs):
        data = h.project_data(name, "CMake", modules, copy.deepcopy(configs))
        out = self.tmp / name
        return h.generate(data, out), out

    @staticmethod
    def text(out: Path, rel: str) -> str:
        return (out / rel).read_text(encoding="utf-8")

    def errors_for(self, name: str, config: dict, nvic: dict | None = None):
        configs = {
            "SYSCTL": SYSCTL,
            "EQEP1": config,
            "NVIC": nvic or {},
            "pins": dict(EQEP1_PINS),
        }
        _c, out = self.generate(name, BASE_MODULES + ["EQEP1"], configs)
        return h.core_errors(out)

    # ------------------------------------------------------------------ content
    def test_quadrature_content(self):
        _c, out = self.generate("quadrature", DEMO["modules"], DEMO["configs"])
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_eqep.c")
        for line in (
            "csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_EQEP1);",
            "EQEP_disableModule(EQEP1_BASE);",
            ".sourceA = EQEP_SOURCE_DEVICE_PIN,",
            "EQEP_setDecoderConfig(EQEP1_BASE, EQEP_CONFIG_QUADRATURE | EQEP_CONFIG_2X_RESOLUTION | "
            "EQEP_CONFIG_NO_SWAP | EQEP_CONFIG_IGATE_DISABLE);",
            "EQEP_setInputPolarity(EQEP1_BASE, false, false, true, false);",
            "EQEP_setPositionCounterConfig(EQEP1_BASE, EQEP_POSITION_RESET_IDX, CSP_EQEP1_MAX_POSITION);",
            "EQEP_setLatchMode(EQEP1_BASE, EQEP_LATCH_UNIT_TIME_OUT | EQEP_LATCH_RISING_STROBE | "
            "EQEP_LATCH_SW_INDEX_MARKER);",
            "EQEP_enableUnitTimer(EQEP1_BASE, CSP_EQEP1_UNIT_PERIOD);",
            "EQEP_enableWatchdog(EQEP1_BASE, 18750U);",  # 20 ms * 60 MHz / 64
            "EQEP_setCaptureConfig(EQEP1_BASE, EQEP_CAPTURE_CLK_DIV_64, EQEP_UNIT_POS_EVNT_DIV_32);",
            "EQEP_setCompareConfig(EQEP1_BASE, EQEP_COMPARE_STROBE_SYNC_OUT | EQEP_COMPARE_LOAD_ON_ZERO, 1000U, 30U);",
            "EQEP1->QPOSCTL |= EQEP_QPOSCTL_PCPOL_MASK;",
            "EQEP_enableCompare(EQEP1_BASE);",
            "EQEP_enableInterrupt(EQEP1_BASE, CSP_EQEP1_INT_MASK);",
            "EQEP_enableModule(EQEP1_BASE);",
            "EQEP_setSWPositionInit(EQEP1_BASE, true);",
            "void EQEP1_IRQHandler(void)",
            "EQEP_clearInterruptStatus(EQEP1_BASE, flags | EQEP_INT_GLOBAL);",
            "csp_eqep1_callback(flags);",
        ):
            self.assertIn(line, src)
        self.assertLess(
            src.index("EQEP_selectSource(EQEP1_BASE"),
            src.index("EQEP_enableModule(EQEP1_BASE)"),
        )
        header = self.text(out, "core/inc/csp_eqep.h")
        self.assertIn(
            "#define CSP_EQEP1_UNIT_PERIOD (59999U)", header
        )  # 1 ms at 60 MHz, QUTMR counts 0..QUPRD
        self.assertIn("#define CSP_EQEP1_CAPCLK_HZ (937500U)", header)
        self.assertIn("#define CSP_EQEP1_MAX_POSITION (3999U)", header)
        self.assertIn(
            "#define CSP_EQEP1_INT_MASK (EQEP_INT_POS_CNT_ERROR | EQEP_INT_WATCHDOG | "
            "EQEP_INT_POS_COMP_MATCH | EQEP_INT_STROBE_EVNT_LATCH | EQEP_INT_INDEX_EVNT_LATCH | "
            "EQEP_INT_UNIT_TIME_OUT)",
            header,
        )
        self.assertIn("void csp_eqep1_callback(uint16_t flags);", header)
        gpio = self.text(out, "core/src/csp_gpio.c")
        for gpio_pin in (20, 21, 22, 23):  # RM table 7-3: EQEP1 on mux 1
            self.assertIn(f"GPIO_setPinConfig(CSP_PINMUX({gpio_pin}U, 1U));", gpio)
        self.assertIn("csp_eqep_init();", self.text(out, "core/src/csp_main.c"))

    def test_internal_sources(self):
        _c, out = self.generate("internal", DEMO["modules"], DEMO["configs"])
        src = self.text(out, "core/src/csp_eqep.c")
        self.assertIn(".sourceA = EQEP_SOURCE_CMPSS1,", src)
        self.assertIn(".sourceB = EQEP_SOURCE_PWMXBAR3,", src)
        self.assertIn(
            "EQEP_setDecoderConfig(EQEP2_BASE, EQEP_CONFIG_CLOCK_DIR | EQEP_CONFIG_1X_RESOLUTION | "
            "EQEP_CONFIG_SWAP | EQEP_CONFIG_IGATE_DISABLE);",
            src,
        )
        self.assertIn("EQEP_setInitialPosition(EQEP2_BASE, 100U);", src)
        self.assertIn("EQEP_disableUnitTimer(EQEP2_BASE);", src)
        self.assertNotIn("EQEP_enableModule(EQEP2_BASE)", src)  # start = false
        header = self.text(out, "core/inc/csp_eqep.h")
        self.assertIn("#define CSP_EQEP2_INT_MASK (EQEP_INT_OVERFLOW)", header)

    def test_no_handler_without_vector(self):
        configs = {"SYSCTL": SYSCTL, "EQEP1": {"mode": "ab"}, "pins": dict(EQEP1_PINS)}
        _c, out = self.generate("no_vector", BASE_MODULES + ["EQEP1"], configs)
        self.assertEqual(h.core_errors(out), [])
        self.assertNotIn("EQEP1_IRQHandler", self.text(out, "core/src/csp_eqep.c"))
        self.assertNotIn("EQEP_enableInterrupt(", self.text(out, "core/src/csp_eqep.c"))

    def test_timing_helpers(self):
        coder, _out = self.generate(
            "load",
            BASE_MODULES + ["EQEP1"],
            {"EQEP1": {"mode": "ab"}, "pins": EQEP1_PINS},
        )
        eqep = importlib.import_module(f"{coder._package_name}.filters.eqep")
        self.assertEqual(eqep.unit_period(60e6, 1000.0), 59999)
        self.assertEqual(eqep.watchdog_period(60e6, 20000.0), 18750)
        self.assertEqual(eqep.pulse_cycles(60e6, 2.0), 30)  # 30 x 4 bus clocks = 2 us
        self.assertEqual(eqep.pulse_cycles(60e6, 273.0), 4095)
        with self.assertRaises(eqep.ConfigError):
            eqep.watchdog_period(60e6, 100000.0)  # 93750 > 16 bit
        with self.assertRaises(eqep.ConfigError):
            eqep.pulse_cycles(60e6, 300.0)  # 4500 > PCSPW range
        with self.assertRaises(eqep.ConfigError):
            eqep.unit_period(60e6, 0.01)

    # ------------------------------------------------------------------ errors
    def test_config_errors(self):
        cases = {
            "quadrature_without_b": ({"mode": "a"}, None),
            "index_reset_without_index": ({"mode": "ab", "reset_mode": "index"}, None),
            "strobe_init_without_strobe": (
                {"mode": "abi", "strobe_init": "rising"},
                None,
            ),
            "unit_reset_without_timer": (
                {"mode": "ab", "reset_mode": "unit_time"},
                None,
            ),
            "watchdog_too_long": (
                {"mode": "ab", "watchdog": True, "watchdog_us": 100000},
                None,
            ),
            "irq_without_vector": ({"mode": "ab", "int_phe": True}, None),
            "sync_out_without_pin": (
                {"mode": "abi", "compare": True, "compare_sync_out": "strobe"},
                None,
            ),
            "init_above_max": (
                {"mode": "ab", "max_position": 99, "init_position": 100},
                None,
            ),
            "compare_above_max": (
                {
                    "mode": "ab",
                    "max_position": 99,
                    "compare": True,
                    "compare_value": 100,
                },
                None,
            ),
        }
        for name, (config, nvic) in cases.items():
            with self.subTest(name):
                errors = self.errors_for(f"err_{name}", config, nvic)
                self.assertTrue(
                    errors
                    and all(e.startswith("csp_eqep.") and "EQEP1" in e for e in errors),
                    errors,
                )

    # ------------------------------------------------------------------ build
    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build(self):
        coder, out = self.generate("build_eqep", DEMO["modules"], DEMO["configs"])
        self.assertEqual(h.core_errors(out), [])
        elf = h.build(coder, out)
        self.assertEqual(getattr(h.build, "warnings", {}), {})
        table = h.symbols(elf)
        for name in (
            "EQEP1_IRQHandler",
            "EQEP2_IRQHandler",
            "csp_eqep1_callback",
            "csp_eqep_init",
        ):
            self.assertIn(name, table)


if __name__ == "__main__":
    unittest.main()
