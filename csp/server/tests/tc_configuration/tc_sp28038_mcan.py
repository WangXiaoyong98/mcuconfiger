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
# @file        tc_sp28038_mcan.py
#
# MCAN1/2 code generation (SJA1000 compatible CAN 2.0B controller clocked by
# the external oscillator): bit timing search, acceptance filter registers,
# interrupt handler / callbacks, configuration errors and a compile + link test.
#

from __future__ import annotations

import copy
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from . import sp28038_harness as h

BASE = ["SYSCTL", "SYS", "GPIO", "NVIC"]
XTAL = {"xosc_mode": "crystal", "xtal_freq": 16000000}
PINS = {
    "GPIO31": {"function": "MCAN1:TX0"},
    "GPIO30": {"function": "MCAN1:RX"},
    "GPIO42": {"function": "MCAN2:TX0"},
    "GPIO43": {"function": "MCAN2:RX"},
}
DEMO = {
    "modules": BASE + ["MCAN1", "MCAN2"],
    "configs": {
        "SYSCTL": {
            **XTAL,
            "clksrcsel": "XTAL",
            "prediv": "/2",
            "pll_refdiv": "/1",
            "pll_imult": "*30",
            "pll_odiv": "/2",
            "pllclksel": "PLLCLK",
            "sysdiv": "/1",
            "busdiv": "/2",
            "ftfdiv": "/2",
        },
        "MCAN1": {
            "mode": "normal",
            "bitrate": 500000,
            "transfer": "interrupt",
            "int_tx": True,
            "int_bus_error": True,
            "int_arbitration_lost": True,
            "int_wakeup": True,
            "int_error_passive": True,
            "bus_off_recovery": True,
            "filter_mode": "std_dual",
            "std_id1": 0x123,
            "std_id2": 0x500,
            "std_mask2": 0x700,
            "std_rtr2": "data",
            "tx1_output": "inverted",
            "clkout": "div8",
        },
        "MCAN2": {
            "mode": "self_test",
            "bitrate": 1000000,
            "sample_point": 75,
            "auto_retransmission": False,
            "filter_mode": "ext_single",
            "ext_id1": 0x12345678,
            "ext_mask1": 0x1FFFFF00,
        },
        "NVIC": {"MCAN1_enable": True, "MCAN1_preempt": 2},
        "pins": {
            **PINS,
            "GPIO34": {"function": "MCAN1:TX1"},
            "GPIO18": {"function": "MCAN1:CLK"},
        },
    },
}


def filters_module(coder, name: str):
    return sys.modules[f"{coder._package_name}.filters.{name}"]


class SP28038McanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_mcan_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def generate(self, name: str, modules=None, configs=None):
        configs = copy.deepcopy(configs or {})
        configs.setdefault("SYSCTL", dict(XTAL))
        configs.setdefault("pins", copy.deepcopy(PINS))
        data = h.project_data(name, "CMake", modules or BASE + ["MCAN1"], configs)
        out = self.tmp / name
        coder = h.generate(data, out)
        return coder, out

    @staticmethod
    def text(out: Path, rel: str) -> str:
        return (out / rel).read_text(encoding="utf-8")

    def source(self, out: Path) -> str:
        return self.text(out, "core/src/csp_mcan.c")

    def assert_error(self, name: str, configs: dict, needle: str, modules=None):
        _c, out = self.generate(name, modules, configs)
        errors = h.core_errors(out)
        self.assertTrue(
            errors and all(e.startswith("csp_mcan.") for e in errors), errors
        )
        self.assertIn(needle, " ".join(errors))

    # ------------------------------------------------------------------ bit timing
    def test_bit_timing_search(self):
        coder, _out = self.generate("timing", configs={"MCAN1": {"mode": "normal"}})
        mcan = filters_module(coder, "mcan")
        t = mcan.bit_timing(16e6, 500000, 87.5, 0.005)
        self.assertEqual(
            (t.prescaler, t.tseg1, t.tseg2, t.sjw, t.error), (1, 13, 2, 2, 0.0)
        )
        self.assertAlmostEqual(t.sample_point, 87.5)
        t = mcan.bit_timing(16e6, 1000000, 87.5, 0.005)  # 8 TQ, TSEG2 >= 2 TQ -> 75 %
        self.assertEqual((t.prescaler, t.tq, t.tseg2), (1, 8, 2))
        t = mcan.bit_timing(
            16e6, 10000, 87.5, 0.005
        )  # CiA 10 kbit/s: prescaler 50 x 16 TQ
        self.assertEqual((t.prescaler * 2 * t.tq, t.error), (1600, 0.0))
        self.assertIsNone(
            mcan.bit_timing(8e6, 1000000, 87.5, 0.005)
        )  # only 4 TQ per bit
        t = mcan.bit_timing(16e6, 250000, 80, 0.005, sjw="4")
        self.assertEqual(t.sjw, 4)
        self.assertGreaterEqual(t.tseg2, 4)

    def test_default_normal_polling(self):
        _c, out = self.generate("normal", configs={"MCAN1": {"mode": "normal"}})
        self.assertEqual(h.core_errors(out), [])
        src = self.source(out)
        self.assertIn("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_CANA);", src)
        self.assertIn("MCAN_Init(MCAN1, &config);", src)
        self.assertIn("config.timingConfig.brp = 0;", src)
        self.assertIn("config.timingConfig.tseg1 = 12U;", src)  # 13 TQ
        self.assertIn("config.timingConfig.tseg2 = 1U;", src)  # 2 TQ
        self.assertIn("config.timingConfig.rJumpwidth = 1U;", src)  # SJW 2 TQ
        self.assertIn("sample point 87.5 %", src)
        self.assertIn("config.enableFilterdMode = true;", src)
        for i in range(4):  # accept every frame
            self.assertIn(f"MCAN1->ACCEPT.AMR[{i}] = 0xFFU;", src)
        self.assertIn("MCAN1->OCR = MCAN_OCR_OCMODE_SET(2U);", src)
        self.assertIn("MCAN1->CDR = MCAN_CDR_CLKOFF_MASK;", src)
        self.assertIn("MCAN_Set_Error_Warning_Value(MCAN1, 96U);", src)
        self.assertIn("sstat_t csp_mcan1_send(const mcan_frame_t *frame)", src)
        self.assertIn("MCAN1->CMR = MCAN_CMR_TR_MASK;", src)
        self.assertNotIn("IRQHandler", src)
        self.assertNotIn("MCAN_EnableInterrupts", src)
        header = self.text(out, "core/inc/csp_mcan.h")
        self.assertIn("#define CSP_MCAN1_BITRATE (500000U)", header)
        self.assertIn("csp_mcan_init();", self.text(out, "core/src/csp_main.c"))

    def test_modes_and_transmit_requests(self):
        configs = {
            "MCAN1": {
                "mode": "listen_only",
                "sampling": "triple",
                "error_warning_limit": 120,
            },
            "MCAN2": {
                "mode": "normal",
                "auto_retransmission": False,
                "self_reception": True,
                "bitrate": 125000,
                "sjw": "1",
            },
        }
        _c, out = self.generate("modes", BASE + ["MCAN1", "MCAN2"], configs)
        self.assertEqual(h.core_errors(out), [])
        src = self.source(out)
        self.assertIn("config.enableListenOnlyMode = true;", src)
        self.assertIn("config.timingConfig.sam = THREE_SAMPLING;", src)
        self.assertIn("MCAN_Set_Error_Warning_Value(MCAN1, 120U);", src)
        self.assertNotIn("csp_mcan1_send", src)  # listen only never transmits
        self.assertIn("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_CANB);", src)
        self.assertIn("MCAN2->CMR = MCAN_CMR_SRR_MASK | MCAN_CMR_AT_MASK;", src)
        self.assertIn("config.timingConfig.rJumpwidth = 0U;", src)

    # ------------------------------------------------------------------ filters / pins
    def test_demo_filters_outputs_and_interrupts(self):
        _c, out = self.generate("demo", DEMO["modules"], DEMO["configs"])
        self.assertEqual(h.core_errors(out), [])
        src = self.source(out)
        # std dual: filter 1 = 0x123 exact (any RTR), filter 2 = 0x5xx data frames
        expected = {"ACR": (0x24, 0x60, 0xA0, 0x00), "AMR": (0x00, 0x1F, 0x1F, 0xEF)}
        for reg, values in expected.items():
            for i, value in enumerate(values):
                self.assertIn(f"MCAN1->ACCEPT.{reg}[{i}] = 0x{value:02X}U;", src)
        self.assertIn("config.enableFilterdMode = false;", src)
        # ext single: 0x12345678 with the lowest 8 ID bits don't care
        expected = {"ACR": (0x91, 0xA2, 0xB0, 0x00), "AMR": (0x00, 0x00, 0x07, 0xFF)}
        for reg, values in expected.items():
            for i, value in enumerate(values):
                self.assertIn(f"MCAN2->ACCEPT.{reg}[{i}] = 0x{value:02X}U;", src)
        self.assertIn("MCAN1->CDR = 3U;", src)  # XTAL / 8
        self.assertIn("config.enableSelfTestMode = true;", src)
        self.assertIn("MCAN2->CMR = MCAN_CMR_SRR_MASK | MCAN_CMR_AT_MASK;", src)
        # interrupt handler + weak callbacks
        self.assertIn("void MCAN1_IRQHandler(void)", src)
        self.assertNotIn("MCAN2_IRQHandler", src)
        self.assertIn("uint8_t flags = MCAN_GetItStatusFlags(MCAN1);", src)
        self.assertIn("while (MCAN_GetRBStatusFlags(MCAN1) != 0U)", src)
        self.assertIn("MCAN1->CMR = MCAN_CMR_CDO_MASK;", src)
        self.assertIn("MCAN_Enter_Operating_Mode(MCAN1); /* automatic recovery", src)
        self.assertIn(
            "MCAN_RIE_InterruptEnable | MCAN_TIE_InterruptEnable | MCAN_EIE_InterruptEnable",
            src,
        )
        for cb in (
            "rx_callback(const mcan_frame_t *frame, sstat_t status)",
            "tx_callback(bool completed)",
            "wakeup_callback(void)",
            "bus_off_callback(void)",
            "error_callback(const csp_mcan_error_t *error)",
        ):
            self.assertIn(f"__attribute__((weak)) void csp_mcan1_{cb}", src)
        header = self.text(out, "core/inc/csp_mcan.h")
        self.assertIn("} csp_mcan_error_t;", header)
        self.assertIn(
            "void csp_mcan1_rx_callback(const mcan_frame_t *frame, sstat_t status);",
            header,
        )
        nvic = self.text(out, "core/src/csp_nvic.c")
        self.assertIn("NVIC_EnableIRQ(MCAN1_IRQn);", nvic)
        self.assertNotIn("MCAN1_IRQHandler", nvic)  # generated by csp_mcan.c
        gpio = self.text(out, "core/src/csp_gpio.c")
        self.assertIn("GPIO_setPinConfig(CSP_PINMUX(31U, 1U));", gpio)  # MCAN1:TX0
        self.assertIn("GPIO_setPinConfig(CSP_PINMUX(43U, 2U));", gpio)  # MCAN2:RX

    def test_other_filters_and_clock_output(self):
        configs = {
            "MCAN1": {
                "mode": "normal",
                "filter_mode": "std_single",
                "std_id1": 0x7E0,
                "std_mask1": 0x7F0,
                "std_rtr1": "remote",
                "tx1_output": "clock",
                "clkout": "div1",
            },
            "MCAN2": {
                "mode": "normal",
                "filter_mode": "ext_dual",
                "ext_id1": 0x18FF0000,
                "ext_mask1": EXT_ALL,
                "ext_id2": 0x0CF00400,
                "ext_mask2": 0x1FFF0000,
            },
            # TX1 and the clock output claim pins of their own
            "pins": {
                **PINS,
                "GPIO34": {"function": "MCAN1:TX1"},
                "GPIO13": {"function": "MCAN1:CLK"},
            },
        }
        _c, out = self.generate("filters", BASE + ["MCAN1", "MCAN2"], configs)
        self.assertEqual(h.core_errors(out), [])
        src = self.source(out)
        # std single: ID28..18 = 0x7E0 (low 4 bits don't care), RTR must be 1, data bytes don't care
        for i, value in enumerate((0xFC, 0x10, 0x00, 0x00)):
            self.assertIn(f"MCAN1->ACCEPT.ACR[{i}] = 0x{value:02X}U;", src)
        for i, value in enumerate((0x01, 0xEF, 0xFF, 0xFF)):
            self.assertIn(f"MCAN1->ACCEPT.AMR[{i}] = 0x{value:02X}U;", src)
        self.assertIn("MCAN1->OCR = MCAN_OCR_OCMODE_SET(3U);", src)
        self.assertIn("MCAN1->CDR = 7U;", src)  # XTAL / 1
        # ext dual: ID28..13 of both filters
        for i, value in enumerate((0xC7, 0xF8, 0x67, 0x80)):
            self.assertIn(f"MCAN2->ACCEPT.ACR[{i}] = 0x{value:02X}U;", src)
        for i, value in enumerate((0x00, 0x00, 0x00, 0x07)):
            self.assertIn(f"MCAN2->ACCEPT.AMR[{i}] = 0x{value:02X}U;", src)
        self.assertIn("config.enableFilterdMode = false;", src)

    # ------------------------------------------------------------------ errors
    def test_needs_external_oscillator(self):
        self.assert_error(
            "no_xtal",
            {"SYSCTL": {"xosc_mode": "off"}, "MCAN1": {"mode": "normal"}},
            "external oscillator",
        )

    def test_unreachable_bit_rate(self):
        self.assert_error(
            "bad_rate",
            {
                "SYSCTL": {**XTAL, "xtal_freq": 8000000},
                "MCAN1": {"mode": "normal", "bitrate": 1000000},
            },
            "not reachable",
        )
        self.assert_error(
            "bad_tol",
            {"MCAN1": {"mode": "normal", "bitrate": 33000, "bitrate_tolerance": 0}},
            "not reachable",
        )

    def test_interrupt_configuration_errors(self):
        self.assert_error(
            "irq_off",
            {"MCAN1": {"mode": "normal", "transfer": "interrupt"}},
            "enabled in NVIC",
        )
        self.assert_error(
            "irq_polling",
            {"MCAN1": {"mode": "normal"}, "NVIC": {"MCAN1_enable": True}},
            "polling",
        )
        no_source = {
            name: False for name in ("int_rx", "int_error_warning", "int_overrun")
        }
        self.assert_error(
            "irq_empty",
            {
                "MCAN1": {"mode": "normal", "transfer": "interrupt", **no_source},
                "NVIC": {"MCAN1_enable": True},
            },
            "interrupt source",
        )

    def test_mcan2_has_no_tx1(self):
        self.assert_error(
            "tx1",
            {"MCAN2": {"mode": "normal", "tx1_output": "inverted"}},
            "no TX1 pin",
            BASE + ["MCAN2"],
        )

    # ------------------------------------------------------------------ build
    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_demo(self):
        coder, out = self.generate("build_demo", DEMO["modules"], DEMO["configs"])
        self.assertEqual(h.core_errors(out), [])
        elf = h.build(coder, out)
        table = h.symbols(elf)
        for name in (
            "MCAN1_IRQHandler",
            "csp_mcan_init",
            "csp_mcan1_rx_callback",
            "MCAN_Init",
            "MCAN_ReadRxBuffer",
        ):
            self.assertIn(
                name, table
            )  # (csp_mcanX_send is unused here: --gc-sections drops it)
        self.assertEqual(getattr(h.build, "warnings", {}), {})

    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_minimal_interrupt(self):
        configs = {
            "SYSCTL": DEMO["configs"][
                "SYSCTL"
            ],  # (XTAL on without PLL: csp_sysctl.c warns, not ours)
            "MCAN1": {
                "mode": "normal",
                "transfer": "interrupt",
                "int_error_warning": False,
                "int_overrun": False,
            },
            "NVIC": {"MCAN1_enable": True},
        }
        coder, out = self.generate("build_rx_only", configs=configs)
        self.assertEqual(h.core_errors(out), [])
        self.assertNotIn(
            "uint8_t status", self.source(out)
        )  # would be an unused variable
        h.build(coder, out)
        self.assertEqual(getattr(h.build, "warnings", {}), {})


EXT_ALL = 0x1FFFFFFF

if __name__ == "__main__":
    unittest.main()
