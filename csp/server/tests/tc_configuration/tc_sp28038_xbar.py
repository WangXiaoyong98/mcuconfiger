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
# @file        tc_sp28038_xbar.py
#
# SP28038 Input / Output / ePWM X-BAR generator: generated content, the mux
# tables against the IP database, configuration errors, the xbar driver fixes
# and a compile + link of the result with arm-none-eabi-gcc.
#

from __future__ import annotations

import copy
import importlib
import shutil
import tempfile
import unittest
from pathlib import Path

from ruamel.yaml import YAML

from . import sp28038_harness as h

YML = (
    h.ROOT
    / "csp"
    / "resources"
    / "database"
    / "ip"
    / "peripherals"
    / "StarPower"
    / "sp28038_xbar.yml"
)
XBAR_H = h.HAL / "libraries" / "std_drivers" / "src" / "xbar.h"
XBAR_C = h.HAL / "libraries" / "std_drivers" / "src" / "xbar.c"

MODULES = ["SYSCTL", "SYS", "GPIO", "NVIC", "XBAR", "XINT1"]
DEMO = {
    "XINT1": {"mode": "enable", "gpio": "GPIO22", "polarity": "rising"},
    "XBAR": {
        "mode": "enable",
        "input1_source": "GPIO25",
        "input2_source": "low",
        "input3_source": "GPIO9",
        "input4_source": "GPIO22",
        "input_lock": True,
        "output1_mode": "enable",
        "output1_mux0": "cmp1_h",
        "output1_mux1": "inputxbar1",
        "output1_invert": True,
        "output3_mode": "enable",
        "output3_mux13": "adcsoca",
        "output3_latch": True,
        "output_lock": True,
        "trip4_mode": "enable",
        "trip4_mux1": "inputxbar1",
        "trip4_mux17": "inputxbar7",
        "trip4_invert": True,
        "trip12_mode": "enable",
        "trip12_mux31": "errorsts",
        "epwm_lock": True,
    },
    "NVIC": {"XINT1_enable": True},
    "pins": {
        "GPIO22": {"function": "GPIO:Input"},
        "GPIO25": {"function": "GPIO:Input"},
        "GPIO9": {"function": "SCI1:TX"},
        "GPIO1": {"function": "OUTPUTXBAR:OUT1"},
        "GPIO12": {"function": "OUTPUTXBAR:OUT3"},
    },
}


class SP28038XbarTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_xbar_"))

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

    def changed(self, **xbar) -> dict:
        configs = copy.deepcopy(DEMO)
        configs["XBAR"].update(xbar)
        return configs

    # ------------------------------------------------------------------ content
    def test_demo_content(self):
        _c, out = self.generate("xbardemo")
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_xbar.c")
        self.assertIn("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_XBAR);", src)
        self.assertIn(
            "XBAR_setInputPin(INPUTXBAR_BASE, XBAR_INPUT1, 25U); /* INPUT1 <- GPIO25 (GPIO:Input) */",
            src,
        )
        self.assertIn(
            "XBAR_setInputPin(INPUTXBAR_BASE, XBAR_INPUT2, 0xFFFFU); /* INPUT2 = logic 0 */",
            src,
        )
        self.assertIn(
            "XBAR_setInputPin(INPUTXBAR_BASE, XBAR_INPUT3, 9U); /* INPUT3 <- GPIO9 (SCI1:TX) */",
            src,
        )
        # INPUT4 belongs to XINT1: written (and locked) by csp_xint.c only
        self.assertIn("/* INPUT4 <- GPIO22: selected by XINT1 (csp_xint.c) */", src)
        self.assertNotIn("XBAR_INPUT4, 22U", src)
        for i in (1, 2, 3):
            self.assertIn(f"XBAR_lockInput(INPUTXBAR_BASE, XBAR_INPUT{i});", src)
        self.assertNotIn("XBAR_lockInput(INPUTXBAR_BASE, XBAR_INPUT4);", src)
        self.assertIn(
            "XBAR_lockInput(INPUTXBAR_BASE, XBAR_INPUT4);",
            self.text(out, "core/src/csp_xint.c"),
        )

        self.assertIn(
            "XBAR_setOutputMuxConfig(OUTPUTXBAR_BASE, XBAR_OUTPUT1, XBAR_OUT_MUX00_CMPSS1_CTRIPOUTH);",
            src,
        )
        self.assertIn(
            "XBAR_setOutputMuxConfig(OUTPUTXBAR_BASE, XBAR_OUTPUT1, XBAR_OUT_MUX01_INPUTXBAR1);",
            src,
        )
        self.assertIn(
            "XBAR_enableOutputMux(OUTPUTXBAR_BASE, XBAR_OUTPUT1, XBAR_MUX00 | XBAR_MUX01);",
            src,
        )
        self.assertIn(
            "XBAR_invertOutputSignal(OUTPUTXBAR_BASE, XBAR_OUTPUT1, true);", src
        )
        self.assertIn(
            "XBAR_setOutputMuxConfig(OUTPUTXBAR_BASE, XBAR_OUTPUT3, XBAR_OUT_MUX13_ADCSOCA);",
            src,
        )
        self.assertIn(
            "XBAR_setOutputLatchMode(OUTPUTXBAR_BASE, XBAR_OUTPUT3, true);", src
        )
        self.assertIn("XBAR_lockOutput(OUTPUTXBAR_BASE);", src)
        self.assertNotIn("XBAR_OUTPUT2", src)

        self.assertIn(
            "XBAR_setEPWMMuxConfig(XBAR_TRIP4, XBAR_EPWM_MUX01_INPUTXBAR1);", src
        )
        self.assertIn(
            "XBAR_setEPWMMuxConfig(XBAR_TRIP4, XBAR_EPWM_MUX17_INPUTXBAR7);", src
        )
        self.assertIn("XBAR_enableEPWMMux(XBAR_TRIP4, XBAR_MUX01 | XBAR_MUX17);", src)
        self.assertIn("XBAR_invertEPWMSignal(XBAR_TRIP4, true);", src)
        self.assertIn(
            "XBAR_setEPWMMuxConfig(XBAR_TRIP12, XBAR_EPWM_MUX31_ERRORSTS);", src
        )
        self.assertIn("XBAR_lockEPWM();", src)
        main = self.text(out, "core/src/csp_main.c")
        self.assertLess(main.index("csp_xbar_init();"), main.index("csp_xint_init();"))

    def test_disabled(self):
        _c, out = self.generate(
            "xbar_off",
            ["SYSCTL", "SYS", "GPIO", "NVIC", "XBAR"],
            {"XBAR": {"mode": "disable"}},
        )
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_xbar.c")
        self.assertNotIn("XBAR_set", src)
        self.assertNotIn("SYSCTL_PERIPH_CLK_XBAR", src)

    def test_mux_tables_match_the_database(self):
        coder, _out = self.generate("xbar_tables")
        xbar = importlib.import_module(f"{coder._package_name}.filters.xbar")
        with open(YML, encoding="utf-8") as fp:
            params = YAML(typ="safe").load(fp)["parameters"]
        for kind, prefixes, index in (
            ("output", [f"output{n}" for n in xbar.OUTPUTS], 2),
            ("epwm", [f"trip{n}" for n in xbar.TRIPS], 3),
        ):
            for prefix in prefixes:
                found = sorted(
                    int(name[len(prefix) + 4 :])
                    for name in params
                    if name.startswith(f"{prefix}_mux")
                )
                self.assertEqual(found, xbar.muxes(kind), prefix)
                for mux in found:
                    keys = set(params[f"{prefix}_mux{mux}"]["values"]) - {"none"}
                    expected = {
                        k
                        for k, e in xbar.MUX_SIGNALS.items()
                        if e[0] == mux and e[index]
                    }
                    self.assertEqual(keys, expected, f"{prefix}_mux{mux}")
        for i in range(1, 17):
            values = set(params[f"input{i}_source"]["values"])
            self.assertTrue(
                {"default", "low", "high", "GPIO0", "GPIO59"} <= values,
                f"input{i}_source",
            )

    def test_driver_fixes_present(self):
        header = XBAR_H.read_text(encoding="utf-8", errors="replace")
        self.assertIn(
            "HWREG(base + XBAR_O_OUTPUT1MUXENABLE + ((uint32_t)outputNum * 2U)) |= muxes;",
            header,
        )
        self.assertIn(
            "HWREG(base + XBAR_O_OUTPUT1MUXENABLE + ((uint32_t)outputNum * 2U)) &= ~(muxes);",
            header,
        )
        self.assertIn(
            "HWREG(XBAR_EPWM_EN_REG_BASE + ((uint32_t)trip << 1)) &= ~(muxes);", header
        )
        self.assertIn("HWREG(base + 0x40U) |= 1UL << (uint16_t)input;", header)
        self.assertEqual(
            XBAR_C.read_text(encoding="utf-8", errors="replace").count("offset *= 2U;"),
            2,
        )

    # ------------------------------------------------------------------ errors
    def test_output_without_mux(self):
        configs = self.changed(output2_mode="enable")
        configs["pins"]["GPIO6"] = {"function": "OUTPUTXBAR:OUT2"}
        self.assertIn(
            "OUTPUT2 is enabled but selects no mux signal",
            self.errors_of("xbar_e1", configs),
        )

    def test_output_without_pin(self):
        configs = self.changed(output2_mode="enable", output2_mux2="adcaevt2")
        self.assertIn(
            "OUTPUT2 is enabled but no pin is set to OUTPUTXBAR:OUT2",
            self.errors_of("xbar_e2", configs),
        )

    def test_pin_on_disabled_output(self):
        configs = self.changed()
        configs["pins"]["GPIO6"] = {"function": "OUTPUTXBAR:OUT2"}
        self.assertIn(
            "GPIO6 is set to OUTPUTXBAR:OUT2 but OUTPUT2 is disabled",
            self.errors_of("xbar_e3", configs),
        )

    def test_trip_without_mux(self):
        self.assertIn(
            "TRIP5 is enabled but selects no mux signal",
            self.errors_of("xbar_e4", self.changed(trip5_mode="enable")),
        )

    def test_input_pin_not_configured(self):
        configs = self.changed()
        del configs["pins"]["GPIO25"]
        self.assertIn(
            "INPUT1: configure GPIO25 on the pin page",
            self.errors_of("xbar_e5", configs),
        )

    def test_input_pin_analog(self):
        configs = self.changed(input5_source="GPIO46")
        configs["pins"]["GPIO46"] = {"function": "ADCA:IN6"}
        self.assertIn(
            "INPUT5: GPIO46 is used as ADCA:IN6 (no digital input)",
            self.errors_of("xbar_e6", configs),
        )

    def test_signal_on_wrong_mux(self):
        self.assertIn(
            "output X-BAR mux 0: unsupported signal inputxbar1",
            self.errors_of("xbar_e7", self.changed(output1_mux0="inputxbar1")),
        )

    def test_input_owned_by_xint(self):
        configs = self.changed(input4_source="high")
        self.assertIn("INPUT4 belongs to XINT1", self.errors_of("xbar_e8", configs))

    # ------------------------------------------------------------------ build
    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_demo(self):
        coder, out = self.generate("xbarbuild")
        self.assertEqual(h.core_errors(out), [])
        elf = h.build(coder, out)
        self.assertEqual(h.build.warnings, {})
        table = h.symbols(elf)
        for name in (
            "csp_xbar_init",
            "csp_xint_init",
            "XBAR_setOutputMuxConfig",
            "XBAR_setEPWMMuxConfig",
        ):
            self.assertIn(name, table)


if __name__ == "__main__":
    unittest.main()
