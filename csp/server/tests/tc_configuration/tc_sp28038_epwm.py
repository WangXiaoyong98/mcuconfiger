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
# @file        tc_sp28038_epwm.py
#
# SP28038 EPWM generator: register values computed from the clock tree,
# interrupt handlers, configuration errors and compile + link of the result.
#

from __future__ import annotations

import copy
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from . import sp28038_harness as h

# 16 MHz crystal -> 120 MHz core, 60 MHz bus clock (= EPWMCLK)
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
BASE = ["SYSCTL", "SYS", "GPIO", "NVIC"]
PINS = {
    "GPIO0": {"function": "EPWM1:A"},
    "GPIO1": {"function": "EPWM1:B"},
    "GPIO2": {"function": "EPWM2:A"},
    "GPIO3": {"function": "EPWM2:B"},
    "GPIO4": {"function": "EPWM3:A"},
    "GPIO36": {"function": "JTAG:TMS"},
    "GPIO38": {"function": "JTAG:TCK"},
}

DEMO = {
    "modules": BASE + ["EPWM1", "EPWM2", "EPWM3", "EPWM4"],
    "configs": {
        "SYSCTL": SYSCTL,
        "SYS": {"timebase": "systick"},
        # 20 kHz up-down, complementary pair with dead band, ADC SOCA at period, interrupt at zero, trip zone
        "EPWM1": {
            "mode": "ab",
            "frequency": 20000,
            "deadband": "ahc",
            "db_rising_ns": 500,
            "db_falling_ns": 300,
            "int_source": "zero",
            "soca_source": "period",
            "sync_out": "zero",
            "trip_zone": True,
            "tz1": "ost",
            "tz2": "cbc",
            "tz_int_ost": True,
            "trip_dcaevt2": True,
            "dcaevt2_cond": "h_high",
            "dca_high": "tripin4",
        },
        # 20 kHz up count, independent duties, 120 deg phase from EPWM1, SOCB at CMPC
        "EPWM2": {
            "mode": "ab",
            "frequency": 20000,
            "counter_mode": "up",
            "output_mode": "indep",
            "duty_a": 25,
            "duty_b": 75,
            "sync_in": "epwm1",
            "phase_deg": 120,
            "socb_source": "u_cmpc",
            "cmpc_pct": 30,
        },
        # 1 kHz down count, chopper, ADC SOCA from digital compare A event 1
        "EPWM3": {
            "mode": "a",
            "frequency": 1000,
            "counter_mode": "down",
            "duty_a": 100,
            "chopper": True,
            "chopper_freq_hz": 1000000,
            "soca_source": "dcxevt1",
            "dcaevt1_cond": "l_low",
            "dca_low": "tripin5",
        },
        # 10 Hz periodic interrupt, no pins
        "EPWM4": {
            "mode": "timer",
            "frequency": 10,
            "counter_mode": "up",
            "int_source": "period",
            "int_prescale": 3,
        },
        "NVIC": {"EPWM1_enable": True, "EPWM1_TZ_enable": True, "EPWM4_enable": True},
        "pins": PINS,
    },
}


def squash(text: str) -> str:
    return re.sub(r"\s+", " ", text)


class SP28038EpwmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_epwm_"))
        cls.demo_coder, cls.demo_out = cls._generate(
            "epwm_demo", DEMO["modules"], DEMO["configs"]
        )
        cls.c = (cls.demo_out / "core/src/csp_epwm.c").read_text(encoding="utf-8")
        cls.h = (cls.demo_out / "core/inc/csp_epwm.h").read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    @classmethod
    def _generate(cls, name: str, modules, configs):
        data = h.project_data(name, "CMake", modules, copy.deepcopy(configs))
        out = cls.tmp / name
        return h.generate(data, out), out

    def single(
        self,
        name: str,
        epwm1: dict,
        nvic: dict | None = None,
        extra: dict | None = None,
    ):
        """Generate a project with EPWM1 only; returns (csp_epwm.c, csp_epwm.h, #error lines)."""
        configs = {
            "SYSCTL": SYSCTL,
            "EPWM1": {"mode": "ab", **epwm1},
            "NVIC": nvic or {},
            "pins": {
                "GPIO0": {"function": "EPWM1:A"},
                "GPIO1": {"function": "EPWM1:B"},
            },
        }
        modules = BASE + ["EPWM1"]
        for inst, values in (extra or {}).items():
            configs[inst] = values
            modules.append(inst)
        _c, out = self._generate(name, modules, configs)
        return (
            (out / "core/src/csp_epwm.c").read_text(encoding="utf-8"),
            (out / "core/inc/csp_epwm.h").read_text(encoding="utf-8"),
            h.core_errors(out),
        )

    def function(self, name: str, text: str | None = None) -> str:
        text = self.c if text is None else text
        match = re.search(
            r"^\S[^\n]*\b" + re.escape(name) + r"\(void\)\n\{\n(.*?)^\}",
            text,
            re.S | re.M,
        )
        self.assertIsNotNone(match, f"{name} not generated")
        return match.group(1)

    # ------------------------------------------------------------------ demo content
    def test_demo_has_no_errors(self):
        self.assertEqual(h.core_errors(self.demo_out), [])

    def test_time_base_values(self):
        # 60 MHz / (2 x 20 kHz) = 1500 in up-down mode, 60 MHz / 20 kHz - 1 = 2999 in up mode
        self.assertIn("#define CSP_EPWM_CLOCK_HZ (60000000U)", self.h)
        self.assertIn("#define CSP_EPWM1_TBPRD (1500U)", self.h)
        self.assertIn("#define CSP_EPWM2_TBPRD (2999U)", self.h)
        self.assertIn("#define CSP_EPWM3_TBPRD (59999U)", self.h)
        # 10 Hz needs a prescaler: 60 MHz / 96 = 625 kHz -> 62499
        self.assertIn("#define CSP_EPWM4_TBCLK_HZ (625000U)", self.h)
        self.assertIn("#define CSP_EPWM4_TBPRD (62499U)", self.h)
        init4 = self.function("csp_epwm4_init")
        self.assertIn(
            "EPWM_setClockPrescaler(EPWM4_BASE, EPWM_CLOCK_DIVIDER_16, EPWM_HSCLOCK_DIVIDER_6);",
            init4,
        )
        self.assertIn("TBPRD 62499 -> 10 Hz", init4)
        init1 = self.function("csp_epwm1_init")
        self.assertIn(
            "EPWM_setClockPrescaler(EPWM1_BASE, EPWM_CLOCK_DIVIDER_1, EPWM_HSCLOCK_DIVIDER_1);",
            init1,
        )
        self.assertIn(
            "EPWM_setTimeBaseCounterMode(EPWM1_BASE, EPWM_COUNTER_MODE_UP_DOWN);", init1
        )
        self.assertIn("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_EPWM1);", init1)

    def test_complementary_pair_with_dead_band(self):
        init1 = self.function("csp_epwm1_init")
        self.assertIn(
            "#define CSP_EPWM1_CMPA (750U)", self.h
        )  # 50 % of 1500, center aligned
        self.assertIn(
            "(uint16_t)(EPWM_AQ_OUTPUT_HIGH_UP_CMPA | EPWM_AQ_OUTPUT_LOW_DOWN_CMPA)",
            init1,
        )
        # 500 ns / 300 ns at TBCLK 60 MHz
        self.assertIn("EPWM_setRisingEdgeDelayCount(EPWM1_BASE, 30U);", init1)
        self.assertIn("EPWM_setFallingEdgeDelayCount(EPWM1_BASE, 18U);", init1)
        self.assertIn(
            "EPWM_setDeadBandDelayPolarity(EPWM1_BASE, EPWM_DB_FED, EPWM_DB_POLARITY_ACTIVE_LOW);",
            init1,
        )
        self.assertIn(
            "EPWM_setDeadBandDelayMode(EPWM1_BASE, EPWM_DB_RED, true);", init1
        )
        self.assertIn("EPWM_enableOutput(EPWM1_BASE);", init1)

    def test_independent_outputs_and_phase(self):
        init2 = self.function("csp_epwm2_init")
        self.assertIn("#define CSP_EPWM2_CMPA (750U)", self.h)  # 25 % of 3000
        self.assertIn("#define CSP_EPWM2_CMPB (2250U)", self.h)  # 75 % of 3000
        self.assertIn("#define CSP_EPWM2_CMPC (900U)", self.h)  # 30 % of 2999
        self.assertIn(
            "(uint16_t)(EPWM_AQ_OUTPUT_HIGH_ZERO | EPWM_AQ_OUTPUT_LOW_UP_CMPB)", init2
        )
        self.assertIn(
            "EPWM_setSyncInPulseSource(EPWM2_BASE, EPWM_SYNC_IN_PULSE_SRC_SYNCOUT_EPWM1);",
            init2,
        )
        self.assertIn(
            "EPWM_setPhaseShift(EPWM2_BASE, 1000U);", init2
        )  # 120 / 360 x 3000
        self.assertIn("EPWM_enablePhaseShiftLoad(EPWM2_BASE);", init2)
        self.assertIn(
            "EPWM_setADCTriggerSource(EPWM2_BASE, EPWM_SOC_B, EPWM_SOC_TBCTR_U_CMPC);",
            init2,
        )
        init1 = self.function("csp_epwm1_init")
        self.assertIn(
            "EPWM_SYNC_OUT_PULSE_ON_CNTR_ZERO | EPWM_SYNC_OUT_PULSE_ON_SOFTWARE", init1
        )

    def test_adc_soc_trigger(self):
        init1 = self.function("csp_epwm1_init")
        self.assertIn(
            "EPWM_setADCTriggerSource(EPWM1_BASE, EPWM_SOC_A, EPWM_SOC_TBCTR_PERIOD);",
            init1,
        )
        self.assertIn(
            "EPWM_setADCTriggerEventPrescale(EPWM1_BASE, EPWM_SOC_A, 1U);", init1
        )
        self.assertIn("EPWM_enableADCTrigger(EPWM1_BASE, EPWM_SOC_A);", init1)
        init3 = self.function("csp_epwm3_init")
        self.assertIn(
            "EPWM_setADCTriggerSource(EPWM3_BASE, EPWM_SOC_A, EPWM_SOC_DCxEVT1);", init3
        )
        self.assertIn(
            "EPWM_enableDigitalCompareADCTrigger(EPWM3_BASE, EPWM_DC_MODULE_A);", init3
        )
        self.assertIn(
            "EPWM_selectDigitalCompareTripInput(EPWM3_BASE, EPWM_DC_TRIP_TRIPIN5, EPWM_DC_TYPE_DCAL);",
            init3,
        )
        # the DC event must not drive the outputs directly (TZCTL reset value = high impedance)
        self.assertIn(
            "EPWM_setTripZoneAction(EPWM3_BASE, EPWM_TZ_ACTION_EVENT_DCAEVT1, EPWM_TZ_ACTION_DISABLE);",
            init3,
        )

    def test_down_count_and_chopper(self):
        init3 = self.function("csp_epwm3_init")
        self.assertIn(
            "#define CSP_EPWM3_CMPA (0U)", self.h
        )  # 100 %: zero (priority) wins over CAD at 0
        self.assertIn(
            "(uint16_t)(EPWM_AQ_OUTPUT_HIGH_ZERO | EPWM_AQ_OUTPUT_LOW_DOWN_CMPA)", init3
        )
        # 60 MHz / 8 / 8 = 937.5 kHz is the closest carrier to 1 MHz
        self.assertIn("EPWM_setChopperFreq(EPWM3_BASE, 7U);", init3)
        self.assertIn("EPWM_setChopperDutyCycle(EPWM3_BASE, 3U);", init3)
        self.assertIn("EPWM_enableChopper(EPWM3_BASE);", init3)

    def test_trip_zone(self):
        init1 = self.function("csp_epwm1_init")
        self.assertIn(
            "EPWM_enableTripZoneSignals(EPWM1_BASE, EPWM_TZ_SIGNAL_OSHT1 | EPWM_TZ_SIGNAL_CBC2 | "
            "EPWM_TZ_SIGNAL_DCAEVT2);",
            init1,
        )
        self.assertIn(
            "EPWM_setTripZoneAction(EPWM1_BASE, EPWM_TZ_ACTION_EVENT_TZA, EPWM_TZ_ACTION_LOW);",
            init1,
        )
        self.assertIn(
            "EPWM_setTripZoneDigitalCompareEventCondition(EPWM1_BASE, EPWM_TZ_DC_OUTPUT_A2, "
            "EPWM_TZ_EVENT_DCXH_HIGH);",
            init1,
        )
        self.assertIn(
            "EPWM_enableTripZoneInterrupt(EPWM1_BASE, EPWM_TZ_INTERRUPT_OST);", init1
        )
        self.assertIn("void csp_epwm_trip_clear(uint32_t base);", self.h)

    def test_interrupt_handlers(self):
        handler = self.function("EPWM1_IRQHandler")
        self.assertLess(
            handler.index("EPWM_clearEventTriggerInterruptFlag(EPWM1_BASE);"),
            handler.index("csp_epwm1_callback();"),
        )
        self.assertIn("csp_epwm4_callback();", self.function("EPWM4_IRQHandler"))
        tz = self.function("EPWM1_TZ_IRQHandler")
        self.assertIn("csp_epwm1_tz_callback(flags);", tz)
        self.assertIn("EPWM_TZ_INTERRUPT", tz)
        self.assertIn("void csp_epwm1_callback(void);", self.h)
        self.assertIn("void csp_epwm1_tz_callback(uint16_t flags);", self.h)
        self.assertIn("__attribute__((weak)) void csp_epwm1_callback(void)", self.c)
        self.assertNotIn("EPWM2_IRQHandler", self.c)
        init1 = self.function("csp_epwm1_init")
        self.assertIn(
            "EPWM_setInterruptSource(EPWM1_BASE, EPWM_INT_TBCTR_ZERO);", init1
        )
        self.assertIn(
            "EPWM_setInterruptEventCount(EPWM4_BASE, 3U);",
            self.function("csp_epwm4_init"),
        )

    def test_tbclksync_start(self):
        init = squash(self.function("csp_epwm_init"))
        self.assertRegex(
            init,
            r"SysCtl_disablePeripheral\(SYSCTL_PERIPH_CLK_TBCLKSYNC\);.*csp_epwm1_init\(\);.*"
            r"csp_epwm4_init\(\);.*csp_sysctl_enable_peripheral\(SYSCTL_PERIPH_CLK_TBCLKSYNC\);",
        )

    # ------------------------------------------------------------------ calculations
    def test_duty_edges(self):
        c, h_, errors = self.single(
            "duty_up", {"counter_mode": "up", "frequency": 10000, "duty_a": 100}
        )
        self.assertEqual(errors, [])
        self.assertIn("#define CSP_EPWM1_TBPRD (5999U)", h_)
        self.assertIn(
            "#define CSP_EPWM1_CMPA (6000U)", h_
        )  # CMPA > TBPRD: never cleared
        c, h_, errors = self.single("duty_ud", {"frequency": 10000, "duty_a": 0})
        self.assertIn("#define CSP_EPWM1_CMPA (3000U)", h_)  # = TBPRD: never set

    def test_half_cycle_dead_band_and_manual_prescaler(self):
        c, h_, errors = self.single(
            "manual",
            {
                "frequency": 5000,
                "clock_div": "4",
                "hsp_div": "2",
                "deadband": "alc",
                "db_rising_ns": 1000,
                "db_falling_ns": 1000,
                "db_half_cycle": True,
            },
        )
        self.assertEqual(errors, [])
        self.assertIn("#define CSP_EPWM1_TBCLK_HZ (7500000U)", h_)
        self.assertIn("#define CSP_EPWM1_TBPRD (750U)", h_)
        self.assertIn(
            "EPWM_setRisingEdgeDelayCount(EPWM1_BASE, 15U);", c
        )  # 1 us x 15 MHz
        self.assertIn("EPWM_DB_COUNTER_CLOCK_HALF_CYCLE", c)

    def test_custom_action_qualifier(self):
        c, _h, errors = self.single(
            "custom",
            {
                "counter_mode": "up",
                "output_mode": "custom",
                "aqa_zro": "high",
                "aqa_cau": "low",
                "aqb_prd": "toggle",
                "cmpa_pct": 20,
            },
        )
        self.assertEqual(errors, [])
        self.assertIn(
            "(uint16_t)(EPWM_AQ_OUTPUT_HIGH_ZERO | EPWM_AQ_OUTPUT_LOW_UP_CMPA)", c
        )
        self.assertIn("EPWM_AQ_OUTPUT_B, (uint16_t)EPWM_AQ_OUTPUT_TOGGLE_PERIOD);", c)

    # ------------------------------------------------------------------ errors
    def assertError(self, errors: list[str], text: str):
        self.assertTrue(errors, "expected an #error")
        self.assertTrue(all(e.startswith("csp_epwm.") for e in errors), errors)
        self.assertTrue(any(text in e for e in errors), errors)

    def test_frequency_errors(self):
        # up count: 60 MHz / 1792 / 65536 = 0.51 Hz minimum
        _c, _h, errors = self.single(
            "too_low", {"frequency": 0.5, "counter_mode": "up"}
        )
        self.assertError(errors, "too low")
        _c, _h, errors = self.single(
            "too_high", {"frequency": 100000, "clock_div": "128", "hsp_div": "14"}
        )
        self.assertError(errors, "too high")
        _c, _h, errors = self.single(
            "inexact", {"frequency": 7000000, "counter_mode": "up"}
        )
        self.assertError(errors, "not reachable")
        _c, _h, errors = self.single(
            "manual_low", {"frequency": 100, "clock_div": "1", "hsp_div": "1"}
        )
        self.assertError(errors, "too low")

    def test_dead_band_errors(self):
        _c, _h, errors = self.single(
            "db_long", {"deadband": "ahc", "db_rising_ns": 400000}
        )
        self.assertError(errors, "dead-band counts")
        _c, _h, errors = self.single(
            "db_period",
            {"deadband": "ahc", "db_rising_ns": 30000, "db_falling_ns": 30000},
        )
        self.assertError(errors, "does not fit")

    def test_interrupt_without_nvic(self):
        _c, _h, errors = self.single("no_nvic", {"int_source": "zero"})
        self.assertError(errors, "EPWM1 vector enabled in NVIC")
        _c, _h, errors = self.single(
            "no_nvic_tz", {"trip_zone": True, "tz1": "ost", "tz_int_ost": True}
        )
        self.assertError(errors, "EPWM1_TZ vector")

    def test_impossible_events(self):
        _c, _h, errors = self.single(
            "event_dir", {"counter_mode": "up", "soca_source": "d_cmpa"}
        )
        self.assertError(errors, "never occurs")
        _c, _h, errors = self.single("no_source", {"sync_in": "epwm2"})
        self.assertError(errors, "EPWM2 is not configured")
        _c, _h, errors = self.single("no_trip", {"trip_zone": True})
        self.assertError(errors, "without a trip source")

    def test_error_keeps_other_instances(self):
        c, _h, errors = self.single(
            "partial",
            {"frequency": 0.5, "counter_mode": "up"},
            extra={"EPWM4": {"mode": "timer"}},
        )
        self.assertError(errors, "EPWM1")
        self.assertIn("csp_epwm4_init();", c)
        self.assertNotIn("csp_epwm1_init();", c)

    # ------------------------------------------------------------------ build
    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_demo(self):
        elf = h.build(self.demo_coder, self.demo_out)
        table = h.symbols(elf)
        for name in (
            "csp_epwm_init",
            "EPWM1_IRQHandler",
            "EPWM1_TZ_IRQHandler",
            "EPWM4_IRQHandler",
            "csp_epwm_trip_clear",
            "EPWM_setEmulationMode",
        ):
            self.assertIn(name, table)
        self.assertEqual(getattr(h.build, "warnings", {}), {})


if __name__ == "__main__":
    unittest.main()
