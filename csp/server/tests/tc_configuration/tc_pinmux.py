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
# @file        tc_pinmux.py
#
# SP28038 pin multiplexing: chipdata/pinmux.py tables and filters/gpio.py.
#

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from . import sp28038_harness as h


class PinmuxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_pinmux_"))
        coder = h.generate(
            h.project_data("pinmux"), cls.tmp / "pinmux"
        )  # loads the generator package
        package = coder._package_name
        cls.gpio = sys.modules[f"{package}.filters.gpio"]
        cls.common = sys.modules[f"{package}.filters.common"]
        cls.pinmux = sys.modules[f"{package}.chipdata.pinmux"]

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def project(self, pins, gpio=None, modules=("SYSCTL", "SYS", "GPIO", "NVIC")):
        data = h.project_data(
            "pinmux", modules=modules, configs={"pins": pins, "GPIO": gpio or {}}
        )
        return h.Project(
            data, {"hal_folder": str(h.HAL), "path": str(self.tmp / "pinmux.csp")}
        )

    def uses(self, pins, gpio=None):
        return {u.name: u for u in self.gpio.pin_uses(self.project(pins, gpio))}

    # ------------------------------------------------------------------ tables
    def test_summary_pins_match_chipdata(self):
        from ruamel.yaml import YAML

        with open(h.SUMMARY_FILE, encoding="utf-8") as fp:
            pins = YAML(typ="safe").load(fp)["pins"]
        self.assertIn("GPIO9", pins)
        for pin, info in pins.items():
            for signal in info.get("signals") or []:
                self.assertIn(signal, self.pinmux.pin_signals(pin), f"{pin}: {signal}")

    def test_mux_values_follow_the_reference_manual(self):
        self.assertEqual(self.pinmux.SIGNAL_MUX[9]["SCI1:TX"], 2)
        self.assertEqual(self.pinmux.SIGNAL_MUX[7]["SCI1:RX"], 2)
        self.assertEqual(self.pinmux.SIGNAL_MUX[10]["SYSCTL:CLKOUT"], 4)
        self.assertEqual(self.pinmux.gpio_number("GPIO46"), 46)
        self.assertIsNone(self.pinmux.gpio_number("PA0"))

    # ------------------------------------------------------------------ classification
    def test_alternate_function_uses_signal_mux(self):
        uses = self.uses({"GPIO9": {"function": "SCI1:TX"}})
        self.assertEqual(uses["GPIO9"].preset, "Peripheral")
        self.assertEqual(uses["GPIO9"].mux, 2)

    def test_gpio_presets(self):
        uses = self.uses(
            {
                "GPIO22": {"function": "GPIO:Input", "label": "key"},
                "GPIO23": {"function": "GPIO:Output"},
                "GPIO36": {"function": "JTAG:TMS"},
            }
        )
        self.assertEqual(uses["GPIO22"].preset, "Input")
        self.assertEqual(uses["GPIO22"].label, "key")
        self.assertEqual(uses["GPIO23"].preset, "Output")
        self.assertEqual(uses["GPIO36"].preset, "Debug")
        self.assertEqual(uses["GPIO22"].port, "A")
        self.assertEqual(
            self.uses({"GPIO40": {"function": "GPIO:Input"}})["GPIO40"].port, "B"
        )

    def test_analog_function(self):
        uses = self.uses({"GPIO46": {"function": "ADCA:IN6"}})
        self.assertEqual(uses["GPIO46"].preset, "Analog")

    def test_unavailable_function_is_rejected(self):
        with self.assertRaises(self.common.ConfigError):
            self.uses({"GPIO9": {"function": "I2C9:SDA"}})
        with self.assertRaises(self.common.ConfigError):
            self.uses({"GPIO9": {"function": "GPIO:Analog"}})  # GPIO9 is not an AGPIO

    # ------------------------------------------------------------------ generated code
    def test_generated_pad_and_interrupt_code(self):
        project = self.project(
            {
                "GPIO22": {"function": "GPIO:Input", "label": "KEY"},
                "GPIO23": {"function": "GPIO:Output", "label": "LED"},
            },
            {
                "GPIO22": {"pull": "pullup", "interrupt": "both"},
                "GPIO23": {"level": "high", "output_type": "open_drain"},
            },
        )
        model = self.gpio._model(project)
        init = "\n".join(model.init)
        self.assertIn(
            "GPIO_setPadConfig(22U, GPIO_PIN_TYPE_IE | GPIO_PIN_TYPE_PULLUP);", init
        )
        self.assertIn(
            "GPIO_setPadConfig(23U, GPIO_PIN_TYPE_IE | GPIO_PIN_TYPE_OD);", init
        )
        self.assertIn("PORT_PCR_IRQC_SET(11U)", init)
        self.assertLess(
            init.index("GPIO_writePin(23U, 1U)"),
            init.index("GPIO_setDirectionMode(23U, GPIO_DIR_MODE_OUT)"),
        )
        defines = "\n".join(model.defines)
        self.assertIn("#define LED_PIN", defines)
        self.assertIn("#define KEY_PIN", defines)

    def test_port_filter_clock_comes_from_the_clock_page(self):
        project = self.project(
            {"GPIO22": {"function": "GPIO:Input"}}, {"GPIO22": {"filter": "enable"}}
        )
        init = "\n".join(self.gpio._model(project).init)
        self.assertIn(
            "PORTA->DFCR = PORT_DFCR_CS_SET(0U);", init
        )  # bus clock (default)
        data = h.project_data(
            "pinmux",
            configs={
                "pins": {"GPIO22": {"function": "GPIO:Input"}},
                "GPIO": {"GPIO22": {"filter": "enable"}},
                "SYSCTL": {"porta_filtclk": "LPO"},
            },
        )
        project = h.Project(
            data, {"hal_folder": str(h.HAL), "path": str(self.tmp / "pinmux.csp")}
        )
        self.assertIn(
            "PORTA->DFCR = PORT_DFCR_CS_SET(1U);",
            "\n".join(self.gpio._model(project).init),
        )

    def test_duplicate_labels_are_rejected(self):
        project = self.project(
            {
                "GPIO22": {"function": "GPIO:Input", "label": "X"},
                "GPIO23": {"function": "GPIO:Output", "label": "x"},
            }
        )
        with self.assertRaises(self.common.ConfigError):
            self.gpio._model(project)

    # ------------------------------------------------------------------ signals claimed by the configuration
    def configured(self, modules, configs):
        data = h.project_data(
            "pinmux",
            modules=["SYSCTL", "SYS", "GPIO", "NVIC", *modules],
            configs=configs,
        )
        return h.Project(
            data, {"hal_folder": str(h.HAL), "path": str(self.tmp / "pinmux.csp")}
        )

    def test_every_signal_condition_evaluates(self):
        signals = sys.modules[
            f"{self.common.__name__.rsplit('.', 2)[0]}.chipdata.signals"
        ]
        defines = self.common.INSTANCE_DEFINES
        all_instances = [i for i, d in defines.items() if d in signals.SIGNALS]
        self.assertIn("SCI1", all_instances)
        project = self.configured(all_instances, {})
        for instance in all_instances:
            self.common.required_signals(
                project, instance
            )  # raises on unsupported syntax
        with self.assertRaises(ValueError):
            self.common.evaluate_condition(project, "__import__('os')")

    def test_claimed_signals_follow_the_configuration(self):
        required = self.common.required_signals
        project = self.configured(
            ["SCI1", "SCI2", "SPI1", "SPI2", "MCAN1", "MCAN2"],
            {
                "SCI1": {"mode": "async"},
                "SPI1": {"mode": "master", "cs1": "enable"},
                "SPI2": {
                    "mode": "master",
                    "cs1": "enable",
                },  # CS1..3 only exist on SPI1
                "MCAN1": {"mode": "normal", "clkout": "div2"},
                "MCAN2": {
                    "clkout": "div2"
                },  # the option only counts while the module is on
            },
        )
        self.assertEqual(required(project, "SCI1"), ["SCI1:TX", "SCI1:RX"])
        self.assertEqual(required(project, "SCI2"), [])
        self.assertEqual(
            sorted(required(project, "SPI1")),
            ["SPI1:CLK", "SPI1:CS0", "SPI1:CS1", "SPI1:SIN", "SPI1:SOUT"],
        )
        self.assertEqual(
            sorted(required(project, "SPI2")),
            ["SPI2:CLK", "SPI2:CS0", "SPI2:SIN", "SPI2:SOUT"],
        )
        self.assertEqual(
            required(project, "MCAN1"), ["MCAN1:TX0", "MCAN1:RX", "MCAN1:CLK"]
        )
        self.assertEqual(required(project, "MCAN2"), [])
        self.assertEqual(required(project, "SYS"), ["JTAG:TMS", "JTAG:TCK"])
        self.assertEqual(
            self.common.unassigned_signals(project, "SYS"), []
        )  # debug pins reset to JTAG

    def test_missing_pins_become_errors(self):
        summary = h.summary()
        configs = {
            "EWM": {"mode": "in_out"},
            "pins": {"GPIO24": {"function": "EWM:IN"}},
        }
        model = self.common.peripheral_model(
            self.configured(["EWM"], configs), "EWM", summary
        )
        self.assertIn("EWM: no pin assigned to EWM:OUT_B", model.errors)
        configs["pins"]["GPIO39"] = {"function": "EWM:OUT_B"}
        model = self.common.peripheral_model(
            self.configured(["EWM"], configs), "EWM", summary
        )
        self.assertEqual(model.errors, [])
        # modules with their own pin check report it once
        model = self.common.peripheral_model(
            self.configured(["I2C1"], {"I2C1": {"mode": "master"}}), "I2C", summary
        )
        self.assertEqual(len([e for e in model.errors if "no pin assigned" in e]), 1)

    def test_shared_analog_pad_provides_the_signal(self):
        adca = {"ADCA": {"mode": "enable", "soc0_channel": "IN2"}}
        project = self.configured(
            ["ADCA"], {**adca, "pins": {"GPIO50": {"function": "CMP1:INP"}}}
        )
        self.assertEqual(
            self.common.unassigned_signals(project, "ADCA"), []
        )  # COMP1A shares the ADCINA2 pad
        project = self.configured(
            ["ADCA"], {**adca, "pins": {"GPIO50": {"function": "GPIO:Output"}}}
        )
        self.assertEqual(self.common.unassigned_signals(project, "ADCA"), ["ADCA:IN2"])
        errors = self.common.peripheral_model(project, "ADC", h.summary()).errors
        self.assertEqual(
            len([e for e in errors if "ADCA:IN2" in e]), 1
        )  # adc.py's own message, not repeated


if __name__ == "__main__":
    unittest.main()
