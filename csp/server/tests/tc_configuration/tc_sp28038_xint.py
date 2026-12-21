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
# @file        tc_sp28038_xint.py
#
# SP28038 XINT1..5 generator: generated content, configuration errors and a
# compile + link of the result with arm-none-eabi-gcc.
#

from __future__ import annotations

import copy
import shutil
import tempfile
import unittest
from pathlib import Path

from . import sp28038_harness as h

MODULES = ["SYSCTL", "SYS", "GPIO", "NVIC", "XINT1", "XINT2", "XINT3", "XINT5"]
DEMO = {
    "XINT1": {"mode": "enable", "gpio": "GPIO22", "polarity": "rising"},
    "XINT2": {
        "mode": "enable",
        "gpio": "GPIO23",
        "polarity": "both",
        "enable_at_init": False,
    },
    "XINT3": {"mode": "enable", "gpio": "GPIO24"},
    "XINT5": {"mode": "enable", "gpio": "GPIO25"},
    "NVIC": {"XINT1_enable": True, "XINT5_enable": True},
    "pins": {
        "GPIO22": {"function": "GPIO:Input"},
        "GPIO23": {"function": "GPIO:Input"},
        "GPIO24": {"function": "GPIO:Input"},
        "GPIO25": {"function": "GPIO:Input"},
    },
}


class SP28038XintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_xint_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def generate(self, name: str, modules=None, configs=None):
        data = h.project_data(
            name, "CMake", modules or MODULES, copy.deepcopy(configs or DEMO)
        )
        out = self.tmp / name
        return h.generate(data, out), out

    @staticmethod
    def text(out: Path, rel: str) -> str:
        return (out / rel).read_text(encoding="utf-8")

    def errors_of(self, name: str, configs: dict, modules=None) -> str:
        _c, out = self.generate(name, modules, configs)
        return "\n".join(h.core_errors(out))

    # ------------------------------------------------------------------ content
    def test_demo_content(self):
        _c, out = self.generate("xintdemo")
        self.assertEqual(h.core_errors(out), [])
        header = self.text(out, "core/inc/csp_xint.h")
        self.assertIn("#define CSP_XINT1_GPIO (22U) /* Input X-BAR INPUT4 */", header)
        self.assertIn("#define CSP_XINT5_GPIO (25U) /* Input X-BAR INPUT14 */", header)
        self.assertIn("void csp_xint1_enable(void);", header)
        self.assertIn("void csp_xint2_disable(void);", header)
        self.assertIn("uint16_t csp_xint3_get_counter(void);", header)
        self.assertNotIn("csp_xint5_get_counter", header)  # XINT4/5 have no counter
        self.assertIn("void csp_xint1_callback(void);", header)
        self.assertNotIn("csp_xint2_callback", header)

        src = self.text(out, "core/src/csp_xint.c")
        self.assertEqual(
            src.count("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_XINT);"), 1
        )
        self.assertEqual(
            src.count("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_XBAR);"), 1
        )
        # the input is selected on INPUTXBAR_BASE, not through GPIO_setInterruptPin() (XBAR_BASE)
        self.assertNotIn("GPIO_setInterruptPin(GPIO", src)
        self.assertIn("XBAR_setInputPin(INPUTXBAR_BASE, XBAR_INPUT4, 22U);", src)
        self.assertIn("XBAR_setInputPin(INPUTXBAR_BASE, XBAR_INPUT5, 23U);", src)
        self.assertIn("XBAR_setInputPin(INPUTXBAR_BASE, XBAR_INPUT6, 24U);", src)
        self.assertIn("XBAR_setInputPin(INPUTXBAR_BASE, XBAR_INPUT14, 25U);", src)
        self.assertIn(
            "GPIO_setInterruptType(GPIO_INT_XINT1, GPIO_INT_TYPE_RISING_EDGE);", src
        )
        self.assertIn(
            "GPIO_setInterruptType(GPIO_INT_XINT2, GPIO_INT_TYPE_BOTH_EDGES);", src
        )
        self.assertIn(
            "GPIO_setInterruptType(GPIO_INT_XINT3, GPIO_INT_TYPE_FALLING_EDGE);", src
        )
        self.assertIn(
            "GPIO_disableInterrupt(GPIO_INT_XINT2); /* enabled later by csp_xint2_enable() */",
            src,
        )
        self.assertIn("GPIO_enableInterrupt(GPIO_INT_XINT5);", src)
        self.assertIn("HWREG(XINT_BASE + XINT_O_1CTR)", src)
        self.assertIn("HWREG(XINT_BASE + XINT_O_3CTR)", src)
        self.assertNotIn("XBAR_lockInput", src)
        self.assertIn("void XINT1_IRQHandler(void)", src)
        self.assertIn("void XINT5_IRQHandler(void)", src)
        self.assertNotIn("XINT2_IRQHandler", src)
        self.assertIn("__attribute__((weak)) void csp_xint1_callback(void)", src)

        nvic = self.text(out, "core/src/csp_nvic.c")
        self.assertIn("NVIC_EnableIRQ(XINT1_IRQn);", nvic)
        self.assertNotIn("XINT1_IRQHandler", nvic)
        self.assertIn("csp_xint_init();", self.text(out, "core/src/csp_main.c"))

    def test_xbar_input_lock(self):
        configs = copy.deepcopy(DEMO)
        configs["XBAR"] = {"mode": "enable", "input_lock": True}
        _c, out = self.generate("xint_lock", MODULES + ["XBAR"], configs)
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_xint.c")
        for i in (4, 5, 6, 14):
            self.assertIn(f"XBAR_lockInput(INPUTXBAR_BASE, XBAR_INPUT{i});", src)
        main = self.text(out, "core/src/csp_main.c")
        self.assertLess(main.index("csp_xbar_init();"), main.index("csp_xint_init();"))

    def test_disabled_instance(self):
        configs = copy.deepcopy(DEMO)
        configs["XINT3"] = {"mode": "disable", "gpio": "GPIO24"}
        _c, out = self.generate("xint_off", None, configs)
        self.assertEqual(h.core_errors(out), [])
        self.assertNotIn("XINT3", self.text(out, "core/src/csp_xint.c"))

    # ------------------------------------------------------------------ errors
    def test_pin_not_configured(self):
        configs = copy.deepcopy(DEMO)
        del configs["pins"]["GPIO22"]
        self.assertIn(
            "XINT1: set GPIO22 to GPIO:Input on the pin page",
            self.errors_of("xint_e1", configs),
        )

    def test_pin_used_as_output(self):
        configs = copy.deepcopy(DEMO)
        configs["pins"]["GPIO23"] = {"function": "GPIO:Output"}
        self.assertIn(
            "XINT2: GPIO23 is used as GPIO:Output; an XINT pin must be configured as GPIO:Input",
            self.errors_of("xint_e2", configs),
        )

    def test_pin_used_by_peripheral(self):
        configs = copy.deepcopy(DEMO)
        configs["XINT1"]["gpio"] = "GPIO7"
        configs["pins"]["GPIO7"] = {"function": "SCI1:RX"}
        self.assertIn(
            "XINT1: GPIO7 is used as SCI1:RX", self.errors_of("xint_e3", configs)
        )

    def test_no_pin_selected(self):
        configs = copy.deepcopy(DEMO)
        configs["XINT3"] = {"mode": "enable"}
        self.assertIn("XINT3: select the input pin", self.errors_of("xint_e4", configs))

    def test_xbar_input_owned_by_xint(self):
        configs = copy.deepcopy(DEMO)
        configs["XBAR"] = {"mode": "enable", "input4_source": "GPIO30"}
        configs["pins"]["GPIO30"] = {"function": "GPIO:Input"}
        self.assertIn(
            "INPUT4 belongs to XINT1",
            self.errors_of("xint_e5", configs, MODULES + ["XBAR"]),
        )

    # ------------------------------------------------------------------ build
    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_demo(self):
        configs = copy.deepcopy(DEMO)
        configs["XBAR"] = {"mode": "enable", "input_lock": True}
        coder, out = self.generate("xintbuild", MODULES + ["XBAR"], configs)
        self.assertEqual(h.core_errors(out), [])
        elf = h.build(coder, out)
        self.assertEqual(h.build.warnings, {})
        table = h.symbols(elf)
        for name in (
            "csp_xint_init",
            "csp_xint1_callback",
            "csp_xint5_callback",
            "csp_xint1_init",
        ):
            self.assertIn(name, table)
        for name in ("XINT1_IRQHandler", "XINT5_IRQHandler"):
            self.assertNotEqual(table[name], table["Default_Handler"], name)


if __name__ == "__main__":
    unittest.main()
