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
# @file        tc_sp28038_ecap.py
#
# ECAP1..3 code generation (capture / APWM) and compile + link of the result.
#

from __future__ import annotations

import copy
import importlib
import shutil
import tempfile
import unittest
from pathlib import Path

from . import sp28038_harness as h

# 16 MHz crystal, PLL 240 MHz, core 120 MHz, bus 60 MHz (eCAP clock)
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

DEMO = {
    "modules": BASE_MODULES + ["ECAP1", "ECAP2", "ECAP3"],
    "configs": {
        "SYSCTL": SYSCTL,
        "ECAP1": {
            "mode": "capture",
            "input": "inputxbar7",
            "events": "2",
            "prescaler": "4",
            "event1_reset": True,
            "event2_reset": True,
            "int_cevt2": True,
            "int_ctrovf": True,
            "int_cevt4": True,
        },  # CEVT4 is outside the 2 event sequence: ignored
        "ECAP2": {
            "mode": "apwm",
            "apwm_frequency": 20000,
            "apwm_duty": 25,
            "apwm_polarity": "active_low",
            "sync_out": "prd",
            "phase_load": True,
            "phase_us": 10,
            "int_ctr_prd": True,
            "int_cevt1": True,
        },  # capture flag in APWM mode: ignored
        "ECAP3": {
            "mode": "capture",
            "input": "adcbevt2",
            "capture_mode": "one_shot",
            "sync_in": "ecap2",
            "phase_load": True,
            "phase_us": 1,
            "start": False,
        },
        "NVIC": {"ECAP1_enable": True, "ECAP2_enable": True},
    },
}


class SP28038EcapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_ecap_"))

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

    def errors_for(
        self,
        name: str,
        instance: str,
        config: dict,
        nvic: dict | None = None,
        pins: dict | None = None,
    ):
        configs = {
            "SYSCTL": SYSCTL,
            instance: config,
            "NVIC": nvic or {},
            "pins": pins or {},
        }
        _c, out = self.generate(name, BASE_MODULES + [instance], configs)
        return h.core_errors(out)

    # ------------------------------------------------------------------ content
    def test_capture_content(self):
        _c, out = self.generate("capture", DEMO["modules"], DEMO["configs"])
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_ecap.c")
        for line in (
            "csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_ECAP1);",
            "ECAP_stopCounter(ECAP1_BASE);",
            "ECAP_setCaptureMode(ECAP1_BASE, ECAP_CONTINUOUS_CAPTURE_MODE, ECAP_EVENT_2);",
            "ECAP_setEventPrescaler(ECAP1_BASE, 2U); /* /4 */",
            "ECAP_setEventPolarity(ECAP1_BASE, ECAP_EVENT_2, ECAP_EVNT_FALLING_EDGE);",
            "ECAP_enableCounterResetOnEvent(ECAP1_BASE, ECAP_EVENT_2);",
            "ECAP_selectECAPInput(ECAP1_BASE, ECAP_INPUT_INPUTXBAR7);",
            "ECAP_enableTimeStampCapture(ECAP1_BASE);",
            "ECAP_enableInterrupt(ECAP1_BASE, CSP_ECAP1_INT_MASK);",
            "ECAP_reArm(ECAP1_BASE);",
            "void ECAP1_IRQHandler(void)",
            "ECAP_clearGlobalInterrupt(ECAP1_BASE); /* allows the next interrupt pulse (RM 18.5.7) */",
            "csp_ecap1_callback(flags);",
            "__attribute__((weak)) void csp_ecap1_callback(uint16_t flags)",
        ):
            self.assertIn(line, src)
        self.assertNotIn(
            "ECAP_setEventPolarity(ECAP1_BASE, ECAP_EVENT_3", src
        )  # 2 event sequence
        header = self.text(out, "core/inc/csp_ecap.h")
        self.assertIn("#define CSP_ECAP1_CLOCK_HZ (60000000U)", header)
        self.assertIn(
            "#define CSP_ECAP1_INT_MASK (ECAP_ISR_SOURCE_CAPTURE_EVENT_2 | ECAP_ISR_SOURCE_COUNTER_OVERFLOW)",
            header,
        )
        self.assertIn("void csp_ecap1_callback(uint16_t flags);", header)
        self.assertIn("csp_ecap_init();", self.text(out, "core/src/csp_main.c"))
        nvic = self.text(out, "core/src/csp_nvic.c")
        self.assertIn("NVIC_EnableIRQ(ECAP1_IRQn);", nvic)
        self.assertNotIn("ECAP1_IRQHandler", nvic)  # generated by csp_ecap.c

    def test_apwm_content(self):
        _c, out = self.generate("apwm", DEMO["modules"], DEMO["configs"])
        src = self.text(out, "core/src/csp_ecap.c")
        header = self.text(out, "core/inc/csp_ecap.h")
        # 60 MHz / 20 kHz = 3000 counts -> CAP1 = 2999, 25 % -> CAP2 = 750
        self.assertIn("#define CSP_ECAP2_APWM_PERIOD  (2999U)", header)
        self.assertIn("#define CSP_ECAP2_APWM_COMPARE (750U)", header)
        self.assertIn(
            "#define CSP_ECAP2_INT_MASK (ECAP_ISR_SOURCE_COUNTER_PERIOD)", header
        )
        self.assertLess(
            src.index("ECAP_enableAPWMMode(ECAP2_BASE);"),
            src.index("ECAP_setAPWMPeriod(ECAP2_BASE"),
        )
        for line in (
            "ECAP_setAPWMCompare(ECAP2_BASE, CSP_ECAP2_APWM_COMPARE);",
            "ECAP_setAPWMPolarity(ECAP2_BASE, ECAP_APWM_ACTIVE_LOW);",
            "ECAP_setSyncOutMode(ECAP2_BASE, ECAP_SYNC_OUT_COUNTER_PRD);",
            "ECAP_setPhaseShiftCount(ECAP2_BASE, 600U); /* 10 us */",
            "ECAP_enableLoadCounter(ECAP2_BASE);",
            "ECAP_startCounter(ECAP2_BASE);",
        ):
            self.assertIn(line, src)
        self.assertNotIn("ECAP_reArm(ECAP2_BASE)", src)

    def test_inputs_and_sync(self):
        _c, out = self.generate("inputs", DEMO["modules"], DEMO["configs"])
        src = self.text(out, "core/src/csp_ecap.c")
        # RM table 18-1: ADCBEVT2 = 41 (ecap.h names 41 ADC_B_EVENT3)
        self.assertIn(
            "ECAP_selectECAPInput(ECAP3_BASE, (ECAP_InputCaptureSignals)41U", src
        )
        self.assertIn(
            "ECAP_setCaptureMode(ECAP3_BASE, ECAP_ONE_SHOT_CAPTURE_MODE, ECAP_EVENT_4);",
            src,
        )
        self.assertIn(
            "ECAP_setSyncInPulseSource(ECAP3_BASE, ECAP_SYNC_IN_PULSE_SRC_SYNCOUT_ECAP2);",
            src,
        )
        self.assertIn("ECAP_setPhaseShiftCount(ECAP3_BASE, 60U);", src)
        self.assertNotIn("ECAP_startCounter(ECAP3_BASE)", src)  # start = false
        self.assertNotIn("ECAP3_IRQHandler", src)  # vector disabled

    def test_direct_gpio_input(self):
        configs = {
            "SYSCTL": SYSCTL,
            "ECAP1": {"mode": "capture", "input": "gpio22"},
            "pins": {"GPIO22": {"function": "GPIO:Input"}},
        }
        _c, out = self.generate("gpio_input", BASE_MODULES + ["ECAP1"], configs)
        self.assertEqual(h.core_errors(out), [])
        self.assertIn(
            "ECAP_selectECAPInput(ECAP1_BASE, ECAP_INPUT_GPIO22);",
            self.text(out, "core/src/csp_ecap.c"),
        )

    def test_vector_without_sources(self):
        configs = {
            "SYSCTL": SYSCTL,
            "ECAP1": {"mode": "capture"},
            "NVIC": {"ECAP1_enable": True},
        }
        _c, out = self.generate("vector_only", BASE_MODULES + ["ECAP1"], configs)
        src = self.text(out, "core/src/csp_ecap.c")
        self.assertIn("ECAP_getInterruptSource(ECAP1_BASE) & (CSP_ECAP_INT_ALL);", src)
        self.assertIn("no interrupt source is selected", src)
        self.assertNotIn("ECAP_enableInterrupt(", src)

    def test_apwm_counts(self):
        coder, _out = self.generate(
            "load", BASE_MODULES + ["ECAP1"], {"ECAP1": {"mode": "apwm"}}
        )
        ecap = importlib.import_module(f"{coder._package_name}.filters.ecap")
        self.assertEqual(
            ecap.apwm_counts(60e6, 1000.0, 100.0)[:2], (59999, 60000)
        )  # 100 % = CAP1 + 1
        self.assertEqual(ecap.apwm_counts(60e6, 1000.0, 0.0)[:2], (59999, 0))
        self.assertEqual(ecap.apwm_counts(60e6, 30e6, 50.0)[:2], (1, 1))
        with self.assertRaises(ecap.ConfigError):
            ecap.apwm_counts(60e6, 7e6, 50.0)  # 60 / 9 = 6.67 MHz: 4.8 % off
        with self.assertRaises(ecap.ConfigError):
            ecap.apwm_counts(60e6, 40e6, 50.0)  # above bus / 2

    # ------------------------------------------------------------------ errors
    def test_config_errors(self):
        cases = {
            "unreachable_apwm": (
                {"mode": "apwm", "apwm_frequency": 7000000},
                None,
                None,
            ),
            "irq_without_vector": ({"mode": "capture", "int_cevt1": True}, None, None),
            "gpio_without_pin": ({"mode": "capture", "input": "gpio9"}, None, None),
            "phase_beyond_period": (
                {
                    "mode": "apwm",
                    "apwm_frequency": 100000,
                    "phase_load": True,
                    "phase_us": 20,
                },
                None,
                None,
            ),
            "prd_sync_in_capture": ({"mode": "capture", "sync_out": "prd"}, None, None),
        }
        for name, (config, nvic, pins) in cases.items():
            with self.subTest(name):
                errors = self.errors_for(f"err_{name}", "ECAP2", config, nvic, pins)
                self.assertTrue(
                    errors and all(e.startswith("csp_ecap.") for e in errors), errors
                )

    # ------------------------------------------------------------------ build
    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build(self):
        coder, out = self.generate("build_ecap", DEMO["modules"], DEMO["configs"])
        self.assertEqual(h.core_errors(out), [])
        elf = h.build(coder, out)
        self.assertEqual(getattr(h.build, "warnings", {}), {})
        table = h.symbols(elf)
        for name in (
            "ECAP1_IRQHandler",
            "ECAP2_IRQHandler",
            "csp_ecap1_callback",
            "csp_ecap_init",
        ):
            self.assertIn(name, table)


if __name__ == "__main__":
    unittest.main()
