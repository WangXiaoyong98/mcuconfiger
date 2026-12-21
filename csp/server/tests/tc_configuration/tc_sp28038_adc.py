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
# @file        tc_sp28038_adc.py
#
# SP28038 ADC generator (filters/adc.py): generated content, ConfigError ->
# #error cases and a compile + link of a full featured configuration.
#

from __future__ import annotations

import copy
import shutil
import tempfile
import unittest
from pathlib import Path

from . import sp28038_harness as h

BASE_MODULES = ["SYSCTL", "SYS", "GPIO", "NVIC"]
CLOCK_120M = {  # 16 MHz crystal, PLL 240 MHz -> core 120 MHz, bus 60 MHz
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
ADCA_BASIC = {
    "mode": "enable",
    "clock_mhz": 30,
    "soc0_channel": "IN6",
    "soc0_trigger": "epwm1_soca",
    "soc0_sample_ns": 500,
    "soc1_enable": True,
    "soc1_channel": "IN2",
    "soc1_trigger": "epwm1_soca",
    "soc1_sample_ns": 200,
    "int1_enable": True,
    "int1_source": "soc1",
}
PINS = {
    "GPIO46": {"function": "ADCA:IN6"},
    "GPIO50": {"function": "ADCA:IN2"},
    "GPIO52": {"function": "ADCA:IN0"},
    "ADCINB7": {"function": "ADCC:IN7"},
    "ADCINA7": {"function": "ADCC:IN15"},
    "GPIO59": {"function": "ADCC:IN0"},
}
FULL = {  # every feature, used by the build test
    "modules": BASE_MODULES + ["ADCA", "ADCB", "ADCC"],
    "configs": {
        "SYSCTL": CLOCK_120M,
        "ADCA": {
            **ADCA_BASIC,
            "soc1_int_trigger": "adcint1",
            "ppb1_enable": True,
            "ppb1_soc": "soc0",
            "ppb1_offcal": -3,
            "ppb1_offref": 2048,
            "ppb1_invert": True,
            "ppb1_limit_hi": 1000,
            "ppb1_limit_lo": -1000,
            "ppb1_epwm": "all",
            "ppb1_interrupt": "hi_lo",
            "ppb1_cbc": True,
            "ppb4_enable": True,
            "ppb4_soc": "soc1",
            "ppb4_interrupt": "zero",
            "int4_enable": True,
            "int4_source": "soc0",
            "int4_dma": True,
        },
        "ADCB": {
            "mode": "enable",
            "soc0_channel": "IN7",
            "soc0_trigger": "ptim1",
            "int3_enable": True,
            "int3_source": "soc0",
        },
        "ADCC": {
            "mode": "enable",
            "clock_mhz": 25,
            "int_pulse": "end_of_acq",
            "int_delay_ns": 100,
            "priority": "12",
            "burst_enable": True,
            "burst_trigger": "ptim0",
            "burst_size": 2,
            "soc12_enable": True,
            "soc12_channel": "IN14",
            "soc13_enable": True,
            "soc13_channel": "IN7",
            "soc14_enable": True,
            "soc14_channel": "IN15",
            "soc15_enable": True,
            "soc15_channel": "IN0",
            "int2_enable": True,
            "int2_source": "soc15",
            "int2_continuous": True,
        },
        "NVIC": {
            "ADCA_INT1_enable": True,
            "ADCA_INT4_enable": True,
            "ADCA_EVT_enable": True,
            "ADCB_INT3_enable": True,
            "ADCC_INT2_enable": True,
        },
        "pins": {**PINS, "ADCINB7": {"function": "ADCB:IN7"}},
    },
}


class SP28038AdcTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_adc_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def generate(self, name: str, configs: dict, modules=("ADCA",)):
        configs = copy.deepcopy(configs)
        configs.setdefault("pins", copy.deepcopy(PINS))
        data = h.project_data(name, "CMake", BASE_MODULES + list(modules), configs)
        out = self.tmp / name
        coder = h.generate(data, out)
        return coder, out

    @staticmethod
    def text(out: Path, rel: str) -> str:
        return (out / rel).read_text(encoding="utf-8")

    def assertAdcError(
        self, name: str, configs: dict, fragment: str, modules=("ADCA",)
    ):
        _c, out = self.generate(name, configs, modules)
        errors = h.core_errors(out)
        self.assertTrue(errors, f"{name}: no #error")
        self.assertTrue(all(e.startswith("csp_adc.") for e in errors), errors)
        self.assertTrue(any(fragment in e for e in errors), errors)

    # ------------------------------------------------------------------ content
    def test_basic_content(self):
        _c, out = self.generate(
            "basic",
            {
                "SYSCTL": CLOCK_120M,
                "ADCA": ADCA_BASIC,
                "NVIC": {"ADCA_INT1_enable": True},
            },
        )
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_adc.c")
        # RM 14.9 power-up sequence: gate, leave reset, prescaler, ADCPWDNZ, one delay
        for line in (
            "csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_ADCA);",
            "ADC_ExitReset(ADCA_BASE);",
            "ADC_setPrescaler(ADCA_BASE, ADC_CLK_DIV_4_0);",
            "ADC_setInterruptPulseMode(ADCA_BASE, ADC_PULSE_END_OF_CONV);",
            "ADC_enableConverter(ADCA_BASE);",
            "SysCtl_delay(120000U);",
        ):
            self.assertIn(line, src)
        self.assertLess(
            src.index("ADC_enableConverter(ADCA_BASE)"),
            src.index("SysCtl_delay(120000U)"),
        )
        # 500 ns / 200 ns at ADCCLK 30 MHz -> 15 / 6 cycles (ACQPS = ADCCLK cycles)
        self.assertIn(
            "ADC_setupSOC(ADCA_BASE, ADC_SOC_NUMBER0, ADC_TRIGGER_EPWM1_SOCA, ADC_CH_ADCIN6, 15U);",
            src,
        )
        self.assertIn(
            "ADC_setupSOC(ADCA_BASE, ADC_SOC_NUMBER1, ADC_TRIGGER_EPWM1_SOCA, ADC_CH_ADCIN2, 6U);",
            src,
        )
        self.assertIn(
            "ADC_setInterruptSource(ADCA_BASE, ADC_INT_NUMBER1, ADC_SOC_NUMBER1);", src
        )
        self.assertIn("ADC_enableInterrupt(ADCA_BASE, ADC_INT_NUMBER1);", src)
        self.assertIn("void ADCA_INT1_IRQHandler(void)", src)
        self.assertIn(
            "ADC_clearInterruptOverflowStatus(ADCA_BASE, ADC_INT_NUMBER1);", src
        )
        self.assertIn("csp_adca_int1_callback();", src)
        self.assertIn("__attribute__((weak)) void csp_adca_int1_callback(void)", src)
        header = self.text(out, "core/inc/csp_adc.h")
        self.assertIn("#define CSP_ADCA_CLOCK_HZ (30000000U)", header)
        self.assertIn(
            "#define CSP_ADCA_SOC0_RESULT() ADC_readResult(ADCARESULT_BASE, ADC_SOC_NUMBER0)",
            header,
        )
        self.assertIn("#define CSP_ADCA_SOC_MASK (0x0003U)", header)
        self.assertIn("void csp_adca_int1_callback(void);", header)
        nvic = self.text(out, "core/src/csp_nvic.c")
        self.assertIn("NVIC_EnableIRQ(ADCA_INT1_IRQn);", nvic)
        self.assertNotIn(
            "ADCA_INT1_IRQHandler", nvic
        )  # generated by csp_adc.c, no stub
        main = self.text(out, "core/src/csp_main.c")
        self.assertIn("csp_adc_init();", main)

    def test_defaults(self):
        # reset clock (8 MHz core): ADCCLK 8 MHz, SOC0 on ADCIN0 with 500 ns = 4 ADCCLK
        _c, out = self.generate("defaults", {"ADCA": {"mode": "enable"}})
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_adc.c")
        self.assertIn("ADC_setPrescaler(ADCA_BASE, ADC_CLK_DIV_1_0);", src)
        self.assertIn(
            "ADC_setupSOC(ADCA_BASE, ADC_SOC_NUMBER0, ADC_TRIGGER_SW_ONLY, ADC_CH_ADCIN0, 4U);",
            src,
        )
        self.assertIn("SysCtl_delay(8000U);", src)
        self.assertNotIn("IRQHandler", src)

    def test_adcc_burst_priority_and_shared_pads(self):
        configs = copy.deepcopy(FULL["configs"])
        _c, out = self.generate(
            "adcc",
            {
                "SYSCTL": CLOCK_120M,
                "ADCC": configs["ADCC"],
                "NVIC": {"ADCC_INT2_enable": True},
            },
            ("ADCC",),
        )
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_adc.c")
        self.assertIn(
            "ADC_setPrescaler(ADCC_BASE, ADC_CLK_DIV_5_0);", src
        )  # 120 / 5 = 24 MHz <= 25 MHz
        self.assertIn(
            "ADC_setInterruptPulseMode(ADCC_BASE, ADC_PULSE_END_OF_ACQ_WIN);", src
        )
        self.assertIn(
            "ADC_setInterruptCycleOffset(ADCC_BASE, 12U);", src
        )  # 100 ns at 120 MHz
        self.assertIn("ADC_setSOCPriority(ADCC_BASE, ADC_PRI_THRU_SOC11_HIPRI);", src)
        self.assertIn(
            "ADC_setBurstModeConfig(ADCC_BASE, ADC_TRIGGER_CPU1_TINT0, 2U);", src
        )
        self.assertIn("ADC_enableBurstMode(ADCC_BASE);", src)
        # ADCINC14 shares GPIO46 with ADCINA6 (assigned to ADCA:IN6): accepted
        self.assertIn("ADC_CH_ADCIN14, 12U);", src)
        self.assertIn("/* SOC14: ADCIN15 (ADCINA7)", src)
        self.assertIn("ADC_enableContinuousMode(ADCC_BASE, ADC_INT_NUMBER2);", src)

    def test_ppb_and_event_interrupt(self):
        configs = copy.deepcopy(FULL["configs"])
        _c, out = self.generate(
            "ppb",
            {"SYSCTL": CLOCK_120M, "ADCA": configs["ADCA"], "NVIC": configs["NVIC"]},
        )
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_adc.c")
        for line in (
            "ADC_setupPPB(ADCA_BASE, ADC_PPB_NUMBER1, ADC_SOC_NUMBER0);",
            "ADC_setPPBCalibrationOffset(ADCA_BASE, ADC_PPB_NUMBER1, -3);",
            "ADC_setPPBReferenceOffset(ADCA_BASE, ADC_PPB_NUMBER1, 2048U);",
            "ADC_enablePPBTwosComplement(ADCA_BASE, ADC_PPB_NUMBER1);",
            "ADC_setPPBTripLimits(ADCA_BASE, ADC_PPB_NUMBER1, 1000, -1000);",
            "ADC_enablePPBEventCBCClear(ADCA_BASE, ADC_PPB_NUMBER1);",
            "ADC_enablePPBEvent(ADCA_BASE, ADC_PPB_NUMBER1, ADC_EVT_TRIPHI | ADC_EVT_TRIPLO | ADC_EVT_ZERO);",
            "ADC_enablePPBEventInterrupt(ADCA_BASE, ADC_PPB_NUMBER1, ADC_EVT_TRIPHI | ADC_EVT_TRIPLO);",
            "ADC_enablePPBEventInterrupt(ADCA_BASE, ADC_PPB_NUMBER4, ADC_EVT_ZERO);",
            "ADC_setInterruptSOCTrigger(ADCA_BASE, ADC_SOC_NUMBER1, ADC_INT_SOC_TRIGGER_ADCINT1);",
            "ADC_DMARequestEnable(ADCA_BASE, ADC_DMA_NUMBER4);",
            "void ADCA_EVT_IRQHandler(void)",
            "HWREG(ADCA_BASE + ADC_O_EVTCLR) = flags;",
            "csp_adca_evt_callback(flags);",
            "void ADCA_INT4_IRQHandler(void)",
        ):
            self.assertIn(line, src)
        header = self.text(out, "core/inc/csp_adc.h")
        self.assertIn(
            "#define CSP_ADCA_PPB1_RESULT() ADC_readPPBResult(ADCARESULT_BASE, ADC_PPB_NUMBER1)",
            header,
        )

    # ------------------------------------------------------------------ errors
    def test_config_errors(self):
        def adca(**changes):
            return {
                "SYSCTL": CLOCK_120M,
                "ADCA": {**ADCA_BASIC, "int1_enable": False, **changes},
            }

        cases = [
            (
                "ch_missing",
                adca(soc0_channel="IN8"),
                "does not exist",
            ),  # ADCA has ADCIN0..7
            (
                "short_window",
                adca(soc0_sample_ns=100),
                "shorter than 4 ADCCLK",
            ),  # 3 cycles at 30 MHz
            ("long_window", adca(soc0_sample_ns=20000), "ACQPS allows 511"),
            ("fast_clock", adca(clock_mhz=60), "converter limit"),
            (
                "slow_clock",
                adca(clock_mhz=1),
                "not reachable",
            ),  # 120 MHz / 16 = 7.5 MHz
            ("no_soc", adca(soc0_enable=False, soc1_enable=False), "at least one SOC"),
            ("int_source", adca(int2_enable=True, int2_source="soc3"), "disabled SOC"),
            ("retrigger", adca(soc1_int_trigger="adcint2"), "needs ADCINT2"),
            (
                "burst_size",
                adca(priority="14", burst_enable=True, burst_size=3),
                "burst size 3",
            ),
            (
                "burst_gaps",
                adca(burst_enable=True, burst_size=2),
                "walks every round robin SOC",
            ),
            (
                "ppb_soc",
                adca(ppb2_enable=True, ppb2_soc="soc5"),
                "PPB2: SOC5 is not enabled",
            ),
        ]
        for name, configs, fragment in cases:
            with self.subTest(name):
                self.assertAdcError(name, configs, fragment)

    def test_nvic_errors(self):
        configs = {
            "SYSCTL": CLOCK_120M,
            "ADCA": {**ADCA_BASIC, "int1_enable": False},
            "NVIC": {"ADCA_INT2_enable": True},
        }
        self.assertAdcError("nvic_int", configs, "ADCA_INT2 is enabled in NVIC")
        configs["NVIC"] = {"ADCA_EVT_enable": True}
        self.assertAdcError("nvic_evt", configs, "no PPB event")

    def test_pin_errors(self):
        configs = {
            "SYSCTL": CLOCK_120M,
            "ADCA": ADCA_BASIC,
            "pins": {"GPIO50": {"function": "ADCA:IN2"}},
        }
        self.assertAdcError("pin_missing", configs, "ADCA:IN6 is not assigned")
        configs["pins"]["GPIO46"] = {"function": "GPIO:Output"}
        self.assertAdcError("pin_digital", configs, "used as GPIO:Output")
        # COMP1A shares GPIO50 with ADCINA2: an analog function of the same pad is accepted
        configs["pins"] = {
            "GPIO46": {"function": "ADCA:IN6"},
            "GPIO50": {"function": "CMP1:INP"},
        }
        _c, out = self.generate("pin_shared", configs)
        self.assertEqual(h.core_errors(out), [])

    # ------------------------------------------------------------------ build
    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_all_features(self):
        data = h.project_data(
            "adc_build", "CMake", FULL["modules"], copy.deepcopy(FULL["configs"])
        )
        out = self.tmp / "adc_build"
        coder = h.generate(data, out)
        self.assertEqual(h.core_errors(out), [])
        elf = h.build(coder, out)
        self.assertEqual(getattr(h.build, "warnings", {}), {})
        table = h.symbols(elf)
        for name in (
            "ADCA_INT1_IRQHandler",
            "ADCA_INT4_IRQHandler",
            "ADCA_EVT_IRQHandler",
            "ADCB_INT3_IRQHandler",
            "ADCC_INT2_IRQHandler",
            "csp_adca_int1_callback",
            "csp_adc_overflow_callback",
            "csp_adc_init",
        ):
            self.assertIn(name, table)


if __name__ == "__main__":
    unittest.main()
