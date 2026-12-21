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
# @file        tc_sp28038_cmp.py
#
# SP28038 comparator generator (filters/cmp.py): generated register values,
# ConfigError -> #error cases and a compile + link test.
#

from __future__ import annotations

import copy
import shutil
import tempfile
import unittest
from pathlib import Path

from . import sp28038_harness as h

BASE_MODULES = ["SYSCTL", "SYS", "GPIO", "NVIC"]
CLOCK_120M = {  # core 120 MHz, bus 60 MHz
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
PINS = {
    "GPIO50": {"function": "CMP1:INP"},
    "GPIO57": {"function": "CMP1:INN"},
    "GPIO42": {"function": "CMP1:OUT"},
    "GPIO48": {"function": "CMP2:INP"},
    "GPIO55": {"function": "CMP2:INN"},
    "GPIO21": {"function": "CMP2:OUT"},
}
CMP1_FULL = {
    "mode": "enable_out",
    "hysteresis": "mid",
    "invert": True,
    "filter_enable": True,
    "filter_ns": 200,
    "blank_enable": True,
    "blank_source": "epwm3",
    "blank_ns": 1000,
    "blank_order": "blank_first",
    "event_edge": "both",
    "interrupt": True,
}


class SP28038CmpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_cmp_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def generate(self, name: str, configs: dict, modules=("CMP1", "CMP2")):
        configs = copy.deepcopy(configs)
        configs.setdefault("SYSCTL", CLOCK_120M)
        configs.setdefault("pins", copy.deepcopy(PINS))
        data = h.project_data(name, "CMake", BASE_MODULES + list(modules), configs)
        out = self.tmp / name
        coder = h.generate(data, out)
        return coder, out

    @staticmethod
    def text(out: Path, rel: str) -> str:
        return (out / rel).read_text(encoding="utf-8")

    def assertCmpError(
        self, name: str, configs: dict, fragment: str, modules=("CMP1",)
    ):
        _c, out = self.generate(name, configs, modules)
        errors = h.core_errors(out)
        self.assertTrue(errors, f"{name}: no #error")
        self.assertTrue(all(e.startswith("csp_cmp.") for e in errors), errors)
        self.assertTrue(any(fragment in e for e in errors), errors)

    def test_full_content(self):
        configs = {
            "CMP1": CMP1_FULL,
            "CMP2": {"mode": "enable", "speed": "slow", "hysteresis": "high"},
            "NVIC": {"CMP1_enable": True},
        }
        _c, out = self.generate("full", configs)
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_cmp.c")
        # one shared COMP1 clock gate for both comparators
        self.assertEqual(
            src.count("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_CMPSS1);"), 1
        )
        # 200 ns / 1000 ns at the 60 MHz bus clock -> 12 / 60 cycles
        self.assertIn("ACMP_CON1_FILTER_SET(12U)", src)
        self.assertIn("ACMP_CON1_BLANKW_SET(60U)", src)
        self.assertIn("ACMP_CON1_BLANKSEL_SET(3U)", src)
        self.assertIn("ACMP_CON1_PROG_SET(2U)", src)
        self.assertIn("ACMP_CON1_INTMODE_SET(2U)", src)
        self.assertIn("ACMP_CON1_SPEED_SET(1U)", src)
        # polarity in ACMPCFG bit 8 (RM table 15-6), not the sp28038.h bit 1
        self.assertIn("#define CSP_ACMP_CFG_ACMP1POLAR (1UL << 8U)", src)
        self.assertIn(
            "ACMP_CFG_ACMP1PREBLANK_MASK | CSP_ACMP_CFG_ACMP1POLAR | ACMP_CFG_ACMP1EN_MASK;",
            src,
        )
        self.assertIn("CMP->ACMPIMSC |= ACMP_IMSC_ACMP1IMSC_MASK;", src)
        self.assertIn("void CMP1_IRQHandler(void)", src)
        self.assertIn(
            "CMP->ACMPRIS = ACMP_RIS_ACMP1RIS_MASK; /* write 1 to clear */", src
        )
        self.assertIn("csp_cmp1_callback();", src)
        # CMP2: slow, PROG 3, rising edge, no interrupt
        self.assertIn(
            "ACMP_CON2_SPEED_SET(0U) | ACMP_CON2_PROG_SET(3U) | ACMP_CON2_INTMODE_SET(1U);",
            src,
        )
        cmp2_body = src.split("static void csp_cmp2_init(void)\n{")[1].split("\n}")[0]
        self.assertIn("CMP->ACMPIMSC &= ~ACMP_IMSC_ACMP2IMSC_MASK;", cmp2_body)
        self.assertNotIn("CMP->ACMPIMSC |=", cmp2_body)
        self.assertNotIn("CMP2_IRQHandler", src)
        header = self.text(out, "core/inc/csp_cmp.h")
        self.assertIn(
            "#define CSP_CMP2_EVENT() ((CMP->ACMPRIS & ACMP_RIS_ACMP2RIS_MASK) != 0U)",
            header,
        )
        self.assertIn("void csp_cmp1_callback(void);", header)
        gpio = self.text(out, "core/src/csp_gpio.c")
        self.assertIn(
            "GPIO_setPinConfig(CSP_PINMUX(42U, 1U));", gpio
        )  # COMP1OUT1 on GPIO42 mux 1
        nvic = self.text(out, "core/src/csp_nvic.c")
        self.assertIn("NVIC_EnableIRQ(CMP1_IRQn);", nvic)
        self.assertNotIn("CMP1_IRQHandler", nvic)

    def test_defaults(self):
        _c, out = self.generate(
            "defaults", {"SYSCTL": {}, "CMP1": {"mode": "enable"}}, ("CMP1",)
        )
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_cmp.c")
        self.assertIn(
            "CMP->ACMPCON1 = ACMP_CON1_SPEED_SET(1U) | ACMP_CON1_PROG_SET(0U) | ACMP_CON1_INTMODE_SET(1U);",
            src,
        )
        self.assertIn("ACMP_CFG_ACMP1EN_MASK;", src)
        self.assertNotIn("FLTEN", src)
        self.assertNotIn("IRQHandler", src)

    def test_config_errors(self):
        cases = [
            (
                "filter_long",
                {"CMP1": {"mode": "enable", "filter_enable": True, "filter_ns": 5000}},
                "1..255",
            ),
            (
                "blank_long",
                {"CMP1": {"mode": "enable", "blank_enable": True, "blank_ns": 10000}},
                "blanking window",
            ),
            (
                "nvic",
                {"CMP1": {"mode": "enable"}, "NVIC": {"CMP1_enable": True}},
                "enabled in NVIC",
            ),
            (
                "out_pin",
                {
                    "CMP1": {"mode": "enable_out"},
                    "pins": {k: v for k, v in PINS.items() if k != "GPIO42"},
                },
                "CMP1:OUT is not assigned",
            ),
            (
                "in_pin",
                {
                    "CMP1": {"mode": "enable"},
                    "pins": {
                        "GPIO50": {"function": "CMP1:INP"},
                        "GPIO57": {"function": "GPIO:Input"},
                    },
                },
                "used as GPIO:Input",
            ),
        ]
        for name, configs, fragment in cases:
            with self.subTest(name):
                self.assertCmpError(name, configs, fragment)

    def test_shared_adc_pad(self):
        # COMP1B shares GPIO57 with ADCINB2 / ADCINC2: the pad assigned to ADCB:IN2 is an analog input too
        pins = {"GPIO50": {"function": "CMP1:INP"}, "GPIO57": {"function": "ADCB:IN2"}}
        _c, out = self.generate(
            "shared", {"CMP1": {"mode": "enable"}, "pins": pins}, ("CMP1",)
        )
        self.assertEqual(h.core_errors(out), [])

    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build(self):
        configs = {
            "CMP1": CMP1_FULL,
            "CMP2": {"mode": "enable_out", "interrupt": True, "event_edge": "falling"},
            "NVIC": {"CMP1_enable": True, "CMP2_enable": True, "CMP2_preempt": 2},
        }
        coder, out = self.generate("cmp_build", configs)
        self.assertEqual(h.core_errors(out), [])
        elf = h.build(coder, out)
        self.assertEqual(getattr(h.build, "warnings", {}), {})
        table = h.symbols(elf)
        for name in (
            "CMP1_IRQHandler",
            "CMP2_IRQHandler",
            "csp_cmp1_callback",
            "csp_cmp2_callback",
            "csp_cmp_init",
        ):
            self.assertIn(name, table)


if __name__ == "__main__":
    unittest.main()
