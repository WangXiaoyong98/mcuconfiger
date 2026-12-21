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
# @file        tc_sp28038_system.py
#
# SP28038 system peripherals (PTIM, LPTIM, WWDT, EWM, CRC, DCC1/DCC2, PWR): generated
# content, configuration errors, the CRC engine mapping and a compile + link of the
# result with arm-none-eabi-gcc.
#

from __future__ import annotations

import ast
import copy
import importlib
import shutil
import tempfile
import unittest
from pathlib import Path

from . import sp28038_harness as h

SYSCTL_60M = {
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
}  # core 120 MHz, bus 60 MHz

MODULES = [
    "SYSCTL",
    "SYS",
    "GPIO",
    "NVIC",
    "PTIM",
    "LPTIM",
    "WWDT",
    "EWM",
    "CRC",
    "DCC1",
    "DCC2",
    "PWR",
]
JTAG = {"GPIO36": {"function": "JTAG:TMS"}, "GPIO38": {"function": "JTAG:TCK"}}

DEMO = {
    "SYSCTL": dict(
        SYSCTL_60M, lptim_clksrc="IOSC30K"
    ),  # module clocks: clock configuration page
    "PTIM": {"mode": "enable", "ch0_period_us": 1000, "ch0_interrupt": True},
    "LPTIM": {
        "mode": "pulse2",
        "glitch_filter": "f4",
        "pulse_count": 100,
        "polarity": "falling",
    },
    "WWDT": {"mode": "interrupt", "timeout_ms": 2000, "window": True, "window_ms": 500},
    "EWM": {
        "mode": "in_out",
        "timeout_ms": 1000,
        "window_ms": 100,
        "interrupt": True,
        "input_polarity": "high",
    },
    "CRC": {"mode": "enable", "preset": "crc8_maxim"},
    "DCC1": {"mode": "continuous", "clock1": "PLL", "error_interrupt": True},
    "DCC2": {"mode": "single", "clock1": "IOSC8M", "start": False},
    "PWR": {
        "vdt1_mode": "interrupt",
        "vdt1_edge": "both",
        "vdt2_mode": "reset",
        "vdt2_threshold": "2v8",
        "tdt_mode": "enable",
        "tdt_high_irq": "both",
        "tdt_self_test": "init",
        "lowpower": "enable",
        "flash_fast_wakeup": True,
    },
    "NVIC": {
        "PTIM_CH0_enable": True,
        "WWDT_EWM_enable": True,
        "DCC1_ERR_enable": True,
        "VDT1_enable": True,
        "TDTHT_enable": True,
    },
    "pins": dict(
        JTAG,
        GPIO24={"function": "EWM:IN"},
        GPIO39={"function": "EWM:OUT_B"},
        GPIO1={"function": "LPTIM:ALT2"},
    ),
}

# the other branch of every option
VARIANT = {
    "SYSCTL": dict(SYSCTL_60M, wwdt_clksrc="BUS", lptim_clksrc="LPO"),
    "PTIM": {
        "mode": "enable",
        "run_in_debug": True,
        "ch0_period_us": 1000000,
        "ch1_enable": True,
        "ch1_chain": True,
        "ch1_chain_count": 10,
        "ch1_interrupt": True,
        "ch2_enable": True,
        "ch2_timing": "frequency",
        "ch2_freq_hz": 44100,
        "ch2_start": False,
    },
    "LPTIM": {"mode": "timer", "period_ms": 1000},
    "WWDT": {
        "mode": "reset",
        "timeout_ms": 100,
        "run_in_wait": False,
        "allow_update": False,
    },
    "EWM": {"mode": "internal", "timeout_ms": 500, "window_ms": 0, "interrupt": True},
    "CRC": {
        "mode": "enable",
        "preset": "custom",
        "width": 16,
        "polynomial": "0x8005",
        "seed": "0xFFFF",
        "reflect_in": True,
        "reflect_out": True,
        "xor_out": "0x0000",
    },
    "DCC1": {
        "mode": "single",
        "clock1": "XOSC",
        "done_interrupt": True,
        "error_interrupt": False,
    },
    "DCC2": {"mode": "continuous", "clock1": "IOSC30K"},
    "PWR": {
        "vdt1_mode": "reset",
        "vdt1_threshold": "3v0",
        "vdt1_edge": "falling",
        "vdt2_mode": "interrupt",
        "vdt2_edge": "rising",
        "vdt2_hysteresis": False,
        "tdt_mode": "enable",
        "tdt_high_irq": "none",
        "tdt_low_irq": "enter",
        "lowpower": "enable",
        "wait_instruction": "wfe",
        "sleep_on_exit": True,
    },
    "NVIC": {
        "PTIM_CH1_enable": True,
        "WWDT_EWM_enable": True,
        "DCC1_INTR_enable": True,
        "VDT2_enable": True,
        "TDTLT_enable": True,
    },
    "pins": JTAG,
}

# catalogue CRCs beyond the presets (reveng.sourceforge.io): name, width, poly, init, refin, refout, xorout, check
CATALOGUE = [
    ("CRC-3/ROHC", 3, 0x3, 0x7, True, True, 0x0, 0x6),
    ("CRC-5/USB", 5, 0x05, 0x1F, True, True, 0x1F, 0x19),
    ("CRC-7/MMC", 7, 0x09, 0x00, False, False, 0x00, 0x75),
    ("CRC-8/ROHC", 8, 0x07, 0xFF, True, True, 0x00, 0xD0),
    ("CRC-10/ATM", 10, 0x233, 0x000, False, False, 0x000, 0x199),
    ("CRC-12/UMTS", 12, 0x80F, 0x000, False, True, 0x000, 0xDAF),
    ("CRC-16/AUG-CCITT", 16, 0x1021, 0x1D0F, False, False, 0x0000, 0xE5CC),
    ("CRC-16/RIELLO", 16, 0x1021, 0xB2AA, True, True, 0x0000, 0x63D0),
    ("CRC-16/DNP", 16, 0x3D65, 0x0000, True, True, 0xFFFF, 0xEA82),
    ("CRC-24/OPENPGP", 24, 0x864CFB, 0xB704CE, False, False, 0x000000, 0x21CF02),
    ("CRC-32/BZIP2", 32, 0x04C11DB7, 0xFFFFFFFF, False, False, 0xFFFFFFFF, 0xFC891918),
]

SPEC_DIR = h.ROOT / "csp" / "tools" / "database" / "sp28038"


def reflect(value: int, bits: int) -> int:
    return int(f"{value:0{bits}b}"[::-1], 2)


def hardware_crc(crc, data: bytes, width, poly, init, refin, refout, xorout) -> int:
    """What the generated csp_crc_compute() returns, modelled on the CRC unit (RM 11)."""
    e = crc.engine_settings(width, poly, init, refin, refout, xorout)
    # the engine computes MSB first on its 16/32-bit register; TOT reflects the input bits
    value = crc.reference_crc(
        data, e["engine"], e["gpoly"], e["seed"], e["tot"] == 2, False, 0
    )
    if e["totr"] == 2:  # TOTR = 10: bits and bytes of the 32-bit read value reversed
        value = reflect(value, 32)
    if e["fxor"]:
        value ^= 0xFFFFFFFF
    if e["engine"] == 16:  # CRC_Get16bitResult(): upper half when transposed
        value = (value >> 16) & 0xFFFF if e["totr"] else value & 0xFFFF
    if e["shift"]:
        value = value & e["mask"] if refout else value >> e["shift"]
    return value ^ e["sw_xor"]


def literal(path: Path, name: str):
    """A module level literal of a spec file (the database specs are not importable from the server)."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    for node in tree.body:
        targets = (
            [node.target]
            if isinstance(node, ast.AnnAssign)
            else getattr(node, "targets", [])
        )
        if any(isinstance(t, ast.Name) and t.id == name for t in targets):
            return ast.literal_eval(node.value)
    raise KeyError(name)


class SP28038SystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_system_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def generate(self, name: str, configs=None, modules=None):
        data = h.project_data(
            name, "CMake", modules or MODULES, copy.deepcopy(configs or DEMO)
        )
        out = self.tmp / name
        coder = h.generate(data, out)
        return coder, out

    @staticmethod
    def text(out: Path, rel: str) -> str:
        return (out / rel).read_text(encoding="utf-8")

    @staticmethod
    def module(coder, name: str):
        return importlib.import_module(f"{coder._package_name}.{name}")

    @staticmethod
    def configs(base=None, nvic=None, **instances) -> dict:
        configs = copy.deepcopy(base or DEMO)
        for inst, values in instances.items():
            configs[inst] = dict(configs.get(inst, {}), **values)
        if nvic is not None:
            configs["NVIC"] = nvic
        return configs

    def errors_of(self, name: str, configs: dict, modules=None) -> str:
        _c, out = self.generate(name, configs, modules)
        return "\n".join(h.core_errors(out))

    # ------------------------------------------------------------------ content
    def test_demo_content(self):
        _c, out = self.generate("sysdemo")
        self.assertEqual(h.core_errors(out), [])
        ptim_h, ptim = self.text(out, "core/inc/csp_ptim.h"), self.text(
            out, "core/src/csp_ptim.c"
        )
        self.assertIn(
            "#define CSP_PTIM_CH0_TICKS (60000U) /* LDVAL0 + 1: 60000 bus clocks = 1 ms (1000 Hz) */",
            ptim_h,
        )
        self.assertIn("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_PTIM);", ptim)
        self.assertIn(
            "PTIM_SetTimerPeriod(PTIM, PTIM_Chnl_0, CSP_PTIM_CH0_TICKS);", ptim
        )
        self.assertIn(
            "PTIM_EnableInterrupts(PTIM, PTIM_Chnl_0, (uint32_t)PTIM_TimerInterruptEnable);",
            ptim,
        )
        self.assertIn("void PTIM_CH0_IRQHandler(void)", ptim)
        self.assertIn("__attribute__((weak)) void csp_ptim_ch0_callback(void)", ptim)
        self.assertNotIn("csp_ptim_get_lifetime", ptim)

        lptim = self.text(out, "core/src/csp_lptim.c")
        self.assertIn(
            "#define CSP_LPTIM_COMPARE_COUNTS (100U) /* CMR + 1: 100 pulse(s) on LPTIM_2 */",
            self.text(out, "core/inc/csp_lptim.h"),
        )
        self.assertIn("config.timerMode = LPTIM_TimerModePulseCounter;", lptim)
        self.assertIn(
            "config.pinSelect = LPTIM_PinSelectInput_2; /* LPTIM_2 pin (LPTIM:ALT2) */",
            lptim,
        )
        self.assertIn("config.pinPolarity = LPTIM_PinPolarityActiveLow;", lptim)
        self.assertIn(
            "config.value = LPTIM_Prescale_Glitch_2; /* input stable for 4 edges of IOSC 30 kHz */",
            lptim,
        )
        self.assertIn("config.prescalerClockSource = LPTIM_PrescalerClock_2;", lptim)
        # the 30 kHz oscillator is powered up after the declaration, before the driver runs
        self.assertLess(
            lptim.index("lptim_config_t config;"),
            lptim.index("SYSCTRL_POWERCFG_IOSC32K_PD_MASK"),
        )
        self.assertLess(
            lptim.index("SYSCTRL_POWERCFG_IOSC32K_PD_MASK"),
            lptim.index("LPTIM_GetDefaultConfig"),
        )

        wwdt_h, wwdt = self.text(out, "core/inc/csp_wwdt.h"), self.text(
            out, "core/src/csp_wwdt.c"
        )
        self.assertIn(
            "#define CSP_WWDT_TIMEOUT_COUNTS (2000U) /* 2 s at 1 kHz */", wwdt_h
        )
        self.assertIn(
            "#define CSP_WWDT_WINDOW_COUNTS (500U) /* refresh accepted after 500 ms */",
            wwdt_h,
        )
        self.assertIn("config.clockSource = WWDT_LpoClockSource;", wwdt)
        self.assertIn("config.enableInterrupt = true;", wwdt)
        self.assertIn("config.enableWindowMode = true;", wwdt)
        self.assertIn("WWDT_Init(WWDT, &config);", wwdt)
        # one shared vector: WWDT branch first, EWM by elimination
        self.assertIn("void WWDT_EWM_IRQHandler(void)", wwdt)
        self.assertIn("csp_wwdt_timeout_callback();", wwdt)
        self.assertIn("else if ((EWM->CTRL & EWM_CTRL_INTEN_MASK) != 0U)", wwdt)
        self.assertIn("csp_ewm_callback();", wwdt)

        ewm_h, ewm = self.text(out, "core/inc/csp_ewm.h"), self.text(
            out, "core/src/csp_ewm.c"
        )
        self.assertIn(
            "#define CSP_EWM_PRESCALER (3U) /* EWM clock = LPO / 4: tick 4 ms */", ewm_h
        )
        self.assertIn("#define CSP_EWM_COMPARE_LOW (24U)", ewm_h)
        self.assertIn("#define CSP_EWM_COMPARE_HIGH (250U)", ewm_h)
        self.assertIn("config.enableEwmInput = true;", ewm)
        self.assertIn(
            "config.setInputAssertLogic = true; /* EWM_IN asserted when high */", ewm
        )
        self.assertLess(
            ewm.index("EWM->PSR = (uint8_t)CSP_EWM_PRESCALER;"),
            ewm.index("EWM_Init(EWM, &config);"),
        )
        self.assertIn("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_EWM);", ewm)
        self.assertNotIn("WWDT_EWM_IRQHandler", ewm)  # emitted once, by csp_wwdt.c

        crc_h, crc = self.text(out, "core/inc/csp_crc.h"), self.text(
            out, "core/src/csp_crc.c"
        )
        self.assertIn("#define CSP_CRC_CHECK (0x00A1U)", crc_h)
        self.assertIn(
            "#define CSP_CRC_ENGINE_POLY (0x3100U) /* GPOLY: poly << 8 on the 16-bit engine */",
            crc_h,
        )
        self.assertIn(
            "#define CSP_CRC_CTRL_SEED (CRC_CTRL_TCRC_SET(0U) | CRC_CTRL_TOTR_SET(2U) | "
            "CRC_CTRL_FXOR_SET(0U))",
            crc_h,
        )
        self.assertIn(
            "#define CSP_CRC_CTRL (CSP_CRC_CTRL_SEED | CRC_CTRL_TOT_SET(2U))", crc_h
        )
        self.assertIn("return (raw & 0x00FFU);", crc)
        self.assertIn("CRC->CTRL = CSP_CRC_CTRL_SEED | CRC_CTRL_WAS_MASK;", crc)
        self.assertIn("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_CRC);", crc)

        dcc_h, dcc = self.text(out, "core/inc/csp_dcc.h"), self.text(
            out, "core/src/csp_dcc.c"
        )
        # DCC1: PLLRAWCLK 120 MHz against IOSC 8 MHz, 1 % tolerance, 3 % allowed, bus 60 MHz
        self.assertIn("#define CSP_DCC1_COUNTSEED0 (2400U)", dcc_h)
        self.assertIn("#define CSP_DCC1_VALIDSEED0 (200U)", dcc_h)
        self.assertIn("#define CSP_DCC1_COUNTSEED1 (37500U)", dcc_h)
        self.assertIn("#define CSP_DCC2_COUNTSEED1 (975U)", dcc_h)
        self.assertIn("DCC_setCounter1ClkSource(DCC1_BASE, DCC_COUNT1SRC_PLL);", dcc)
        self.assertIn("DCC_disableSingleShotMode(DCC1_BASE);", dcc)
        self.assertIn("DCC_enableErrorSignal(DCC1_BASE);", dcc)
        self.assertIn("void DCC1_ERR_IRQHandler(void)", dcc)
        self.assertIn(
            "DCC_enableSingleShotMode(DCC2_BASE, DCC_MODE_COUNTER_ZERO);", dcc
        )
        self.assertEqual(dcc.count("csp_dcc2_start();"), 0)  # DCC2: start = false
        self.assertNotIn("DCC1_INTR_IRQHandler", dcc)

        pwr_h, pwr = self.text(out, "core/inc/csp_pwr.h"), self.text(
            out, "core/src/csp_pwr.c"
        )
        self.assertIn(
            "#define CSP_PWR_TDTALARM (SYSCTRL_TDTALARM_TDEN_MASK | SYSCTRL_TDTALARM_HTREIE_MASK | "
            "SYSCTRL_TDTALARM_HTFEIE_MASK)",
            pwr_h,
        )
        self.assertIn(
            "SYSCTRL->VDT1CON = SYSCTRL_VDTCON_NIE_MASK | SYSCTRL_VDTCON_PIE_MASK | "
            "(SYSCTRL_VDTCON_PIF_MASK | SYSCTRL_VDTCON_NIF_MASK);",
            pwr,
        )
        self.assertNotIn("VDT1TRIM", pwr)  # factory threshold
        self.assertIn("SYSCTRL->VDT2TRIM = 13U; /* 2.8 V", pwr)
        self.assertIn("SYSCTRL->VDT2CON = SYSCTRL_VDTCON_RSTEN_MASK |", pwr)
        self.assertEqual(
            pwr.count("SYSCTRL->UNLOCK = 0x5A5AU;"), 4
        )  # every protected write, + handler
        self.assertIn("void VDT1_IRQHandler(void)", pwr)
        self.assertIn("void TDTHT_IRQHandler(void)", pwr)
        self.assertNotIn("TDTLT_IRQHandler", pwr)
        self.assertIn("(void)csp_pwr_tdt_self_test();", pwr)
        self.assertIn("SCB->SCR &= ~SCB_SCR_SLEEPDEEP_Msk;", pwr)
        self.assertIn("SYSCTRL->FLSFASTWKUP = 1U;", pwr)

        main = self.text(out, "core/src/csp_main.c")
        for name in ("pwr", "crc", "ptim", "lptim", "dcc", "wwdt", "ewm"):
            self.assertIn(f"csp_{name}_init();", main)

    def test_variant_content(self):
        _c, out = self.generate("sysvar", VARIANT)
        self.assertEqual(h.core_errors(out), [])
        ptim_h, ptim = self.text(out, "core/inc/csp_ptim.h"), self.text(
            out, "core/src/csp_ptim.c"
        )
        self.assertIn("#define CSP_PTIM_CH0_TICKS (60000000U)", ptim_h)
        self.assertIn(
            "#define CSP_PTIM_CH1_TICKS (10U) /* LDVAL1 + 1: 10 x channel 0 = 10 s */",
            ptim_h,
        )
        self.assertIn(
            "#define CSP_PTIM_CH2_TICKS (1361U) /* LDVAL2 + 1: 1361 bus clocks = 22.6833 us (44085.2 Hz) */",
            ptim_h,
        )
        self.assertIn("config.enableRunInDebug = true;", ptim)
        self.assertIn("PTIM_SetTimerChainMode(PTIM, PTIM_Chnl_1, true);", ptim)
        self.assertNotIn("PTIM_StartTimer(PTIM, PTIM_Chnl_2);", ptim)
        self.assertLess(
            ptim.index("PTIM_StartTimer(PTIM, PTIM_Chnl_1);"),
            ptim.index("PTIM_StartTimer(PTIM, PTIM_Chnl_0);"),
        )
        self.assertIn("uint64_t csp_ptim_get_lifetime(void)", ptim)
        self.assertIn("void PTIM_CH1_IRQHandler(void)", ptim)

        lptim = self.text(out, "core/src/csp_lptim.c")
        self.assertIn(
            "#define CSP_LPTIM_COMPARE_COUNTS (1000U) /* CMR + 1: 1000 x 1 ms = 1 s */",
            self.text(out, "core/inc/csp_lptim.h"),
        )
        self.assertIn("config.timerMode = LPTIM_TimerModeTimeCounter;", lptim)
        self.assertIn("config.bypassPrescaler = true;", lptim)
        self.assertIn("config.prescalerClockSource = LPTIM_PrescalerClock_1;", lptim)
        self.assertNotIn("POWERCFG", lptim)

        wwdt_h, wwdt = self.text(out, "core/inc/csp_wwdt.h"), self.text(
            out, "core/src/csp_wwdt.c"
        )
        self.assertIn(
            "#define CSP_WWDT_TIMEOUT_COUNTS (6000000U) /* 100 ms at 60 MHz */", wwdt_h
        )
        self.assertIn(
            "config.clockSource = WWDT_AlternateClockSource; /* bus clock */", wwdt
        )
        self.assertIn("config.enableInterrupt = false; /* reset on timeout */", wwdt)
        self.assertIn("config.workMode.enableWait = false;", wwdt)
        self.assertIn("config.enableUpdate = false;", wwdt)
        self.assertNotIn("csp_wwdt_timeout_callback", wwdt)
        # reset mode: the shared vector only serves the EWM (no "else")
        self.assertIn("    if ((EWM->CTRL & EWM_CTRL_INTEN_MASK) != 0U)", wwdt)
        self.assertNotIn("else if", wwdt)

        ewm_h, ewm = self.text(out, "core/inc/csp_ewm.h"), self.text(
            out, "core/src/csp_ewm.c"
        )
        self.assertIn(
            "#define CSP_EWM_PRESCALER (1U) /* EWM clock = LPO / 2: tick 2 ms */", ewm_h
        )
        self.assertIn(
            "#define CSP_EWM_COMPARE_LOW (0U) /* no minimum refresh time */", ewm_h
        )
        self.assertIn("config.enableEwmInput = false;", ewm)

        crc_h, crc = self.text(out, "core/inc/csp_crc.h"), self.text(
            out, "core/src/csp_crc.c"
        )
        self.assertIn("#define CSP_CRC_CHECK (0x4B37U)", crc_h)  # = CRC-16/MODBUS
        self.assertIn("#define CSP_CRC_ENGINE_POLY (0x8005U) /* GPOLY */", crc_h)
        self.assertIn("#define CSP_CRC_ENGINE_SEED (0xFFFFU)", crc_h)
        self.assertIn("return raw;", crc)

        dcc_h, dcc = self.text(out, "core/inc/csp_dcc.h"), self.text(
            out, "core/src/csp_dcc.c"
        )
        self.assertIn(
            "#define CSP_DCC1_COUNTSEED1 (5000U)", dcc_h
        )  # XOSC 16 MHz against IOSC 8 MHz
        self.assertIn(
            "#define CSP_DCC2_COUNTSEED0 (103888U)", dcc_h
        )  # > 16 bits: needs the dcc.h CSP fix
        self.assertIn(
            "DCC_setCounter1ClkSource(DCC1_BASE, DCC_COUNT1SRC_XOSC_INTOSC1); /* XOSC */",
            dcc,
        )
        self.assertIn("DCC_enableDoneSignal(DCC1_BASE);", dcc)
        self.assertIn("void DCC1_INTR_IRQHandler(void)", dcc)
        self.assertIn(
            "DCC_setCounter1ClkSource(DCC2_BASE, DCC_COUNT1SRC_INTOSC2); /* IOSC 30 kHz */",
            dcc,
        )
        self.assertIn(
            "SYSCTRL->POWERCFG &= ~SYSCTRL_POWERCFG_IOSC32K_PD_MASK; /* IOSC 30 kHz on: DCC2 counter 1 */",
            dcc,
        )

        pwr_h, pwr = self.text(out, "core/inc/csp_pwr.h"), self.text(
            out, "core/src/csp_pwr.c"
        )
        self.assertIn("SYSCTRL->VDT1TRIM = 15U; /* 3.0 V", pwr)
        self.assertIn(
            "SYSCTRL->VDT2CON = SYSCTRL_VDTCON_HSYTEN_MASK | SYSCTRL_VDTCON_PIE_MASK |",
            pwr,
        )
        self.assertIn("void VDT2_IRQHandler(void)", pwr)
        self.assertIn("void TDTLT_IRQHandler(void)", pwr)
        self.assertIn(
            "#define CSP_PWR_TDTALARM (SYSCTRL_TDTALARM_TDEN_MASK | SYSCTRL_TDTALARM_LTREIE_MASK)",
            pwr_h,
        )
        self.assertNotIn("(void)csp_pwr_tdt_self_test();", pwr)
        self.assertIn("__WFE();", pwr)
        self.assertIn("SCB_SCR_SLEEPONEXIT_Msk", pwr)

    def test_ewm_alone_owns_the_shared_vector(self):
        configs = self.configs(
            EWM={"mode": "internal", "timeout_ms": 200, "interrupt": True},
            nvic={"WWDT_EWM_enable": True},
        )
        _c, out = self.generate(
            "ewmonly", configs, ["SYSCTL", "SYS", "GPIO", "NVIC", "EWM"]
        )
        self.assertEqual(h.core_errors(out), [])
        ewm = self.text(out, "core/src/csp_ewm.c")
        self.assertIn("void WWDT_EWM_IRQHandler(void)", ewm)
        self.assertIn("    if ((EWM->CTRL & EWM_CTRL_INTEN_MASK) != 0U)", ewm)
        self.assertFalse((out / "core/src/csp_wwdt.c").exists())

    def test_disabled_modules_generate_nothing(self):
        configs = {"SYSCTL": SYSCTL_60M, "pins": JTAG}
        _c, out = self.generate("sysoff", configs)
        self.assertEqual(h.core_errors(out), [])
        for name in ("ptim", "lptim", "wwdt", "ewm", "crc", "dcc"):
            path = out / f"core/src/csp_{name}.c"
            if path.exists():
                self.assertNotIn(
                    "_config(void)", path.read_text(encoding="utf-8"), name
                )

    # ------------------------------------------------------------------ errors
    def test_configuration_errors(self):
        no_pll = dict(SYSCTL_60M, pllclksel="PREPLLCLK")
        cases = [
            (
                "ptim_nvic",
                self.configs(nvic={}),
                "PTIM channel 0: the interrupt needs PTIM_CH0 enabled in NVIC",
            ),
            (
                "ptim_long",
                self.configs(PTIM={"ch0_period_us": 100e6}),
                "exceeds the 32-bit counter",
            ),
            (
                "ptim_chain",
                self.configs(
                    PTIM={
                        "ch0_enable": False,
                        "ch0_interrupt": False,
                        "ch1_enable": True,
                        "ch1_chain": True,
                    }
                ),
                "PTIM channel 1 is chained to channel 0, which is not enabled",
            ),
            (
                "lptim_long",
                self.configs(
                    SYSCTL={"lptim_clksrc": "LPO"},
                    LPTIM={"mode": "timer", "prescaler": "bypass", "period_ms": 100000},
                ),
                "exceeds the 16-bit counter",
            ),
            (
                "lptim_xosc",
                self.configs(
                    SYSCTL={
                        "xosc_mode": "off",
                        "clksrcsel": "IOSC8M",
                        "pllclksel": "PREPLLCLK",
                        "lptim_clksrc": "XOSC",
                    },
                    DCC1={"mode": "disable"},
                    DCC2={"mode": "disable"},
                ),
                "LPTIM: the LPTIM clock external oscillator is not running",
            ),
            (
                "wwdt_nvic",
                self.configs(
                    nvic={
                        "PTIM_CH0_enable": True,
                        "DCC1_ERR_enable": True,
                        "VDT1_enable": True,
                        "TDTHT_enable": True,
                    }
                ),
                "WWDT: interrupt mode needs WWDT_EWM enabled in NVIC",
            ),
            (
                "wwdt_window",
                self.configs(WWDT={"timeout_ms": 1000, "window_ms": 1000}),
                "WWDT: the window must open before the timeout",
            ),
            (
                "ewm_long",
                self.configs(EWM={"timeout_ms": 70000}),
                "exceeds the maximum timeout",
            ),
            (
                "crc_hex",
                self.configs(CRC={"preset": "custom", "polynomial": "0xZZ"}),
                "is not a hexadecimal number",
            ),
            (
                "crc_even",
                self.configs(CRC={"preset": "custom", "polynomial": "0x1020"}),
                "must include the x^0 term",
            ),
            (
                "crc_fit",
                self.configs(CRC={"preset": "custom", "width": 8, "seed": "0x1FF"}),
                "does not fit in 8 bits",
            ),
            (
                "dcc_pll",
                self.configs(SYSCTL=no_pll),
                "DCC1: the clock under test PLLRAWCLK is not running",
            ),
            (
                "dcc_nvic",
                self.configs(DCC1={"mode": "single", "done_interrupt": True}),
                "DCC1: the done interrupt needs DCC1_INTR enabled in NVIC",
            ),
            (
                "dcc_source",
                self.configs(DCC2={"clock1": "XOSC"}),
                "DCC2: counter 1 cannot count XOSC",
            ),
            (
                "vdt_nvic",
                self.configs(PWR={"vdt2_mode": "interrupt"}),
                "PWR: VDT2 interrupt mode needs VDT2 enabled in NVIC",
            ),
            (
                "tdt_nvic",
                self.configs(PWR={"tdt_low_irq": "leave"}),
                "PWR: the low temperature alarm interrupt needs TDTLT enabled in NVIC",
            ),
        ]
        for name, configs, expected in cases:
            with self.subTest(name):
                self.assertIn(expected, self.errors_of(name, configs))

    def test_lptim_and_dcc2_vectors(self):
        """LPTIM (IRQ 108) and DCC2 (110/112) interrupts need their NVIC vectors."""
        configs = self.configs(
            LPTIM={"interrupt": True},
            DCC2={"mode": "continuous", "error_interrupt": True},
        )
        _coder, out = self.generate("vectors_off", configs)
        errors = "\n".join(h.core_errors(out))
        self.assertIn("LPTIM enabled in NVIC", errors)
        self.assertIn("DCC2_ERR enabled in NVIC", errors)
        configs = self.configs(
            LPTIM={"interrupt": True},
            DCC2={"mode": "continuous", "error_interrupt": True},
            NVIC={"LPTIM_enable": True, "DCC2_ERR_enable": True},
        )
        _coder, out = self.generate("vectors_on", configs)
        self.assertEqual(h.core_errors(out), [])
        self.assertIn(
            "void LPTIM_IRQHandler(void)",
            (out / "core/src/csp_lptim.c").read_text(encoding="utf-8"),
        )
        self.assertIn(
            "void DCC2_ERR_IRQHandler(void)",
            (out / "core/src/csp_dcc.c").read_text(encoding="utf-8"),
        )

    # ------------------------------------------------------------------ algorithms
    def test_crc_presets_match_spec(self):
        coder, _out = self.generate("crcspec")
        crc = self.module(coder, "filters.crc")
        self.assertEqual(literal(SPEC_DIR / "ip_crc.py", "PRESETS"), crc.PRESETS)

    def test_crc_engine_mapping(self):
        coder, _out = self.generate("crcmodel")
        crc = self.module(coder, "filters.crc")
        table = [(text, *rest) for text, *rest in crc.PRESETS.values()] + CATALOGUE
        for name, width, poly, init, refin, refout, xorout, check in table:
            with self.subTest(name):
                self.assertEqual(
                    crc.reference_crc(
                        b"123456789", width, poly, init, refin, refout, xorout
                    ),
                    check,
                )
                self.assertEqual(
                    hardware_crc(
                        crc, b"123456789", width, poly, init, refin, refout, xorout
                    ),
                    check,
                )

    def test_timing_helpers(self):
        coder, _out = self.generate("helpers")
        dcc = self.module(coder, "filters.dcc")
        ewm = self.module(coder, "filters.ewm")
        ptim = self.module(coder, "filters.ptim")
        pwr = self.module(coder, "filters.pwr")
        self.assertEqual(dcc.dcc_seeds(8e6, 120e6, 60e6, 1.0, 3.0), (2400, 200, 37500))
        self.assertEqual(ewm.ewm_settings(1000.0, 1.0, 0.1), (3, 24, 250))
        self.assertEqual(ptim.channel_ticks(60e6, 1e-3, "PTIM"), 60000)
        self.assertEqual(pwr.vdt_trim(2.7), 12)
        self.assertEqual(pwr.vdt_trim(3.0), 15)
        err = self.module(coder, "filters.common").ConfigError
        with self.assertRaises(err):
            ewm.ewm_settings(1000.0, 0.1, 0.1)  # window not before the timeout

    # ------------------------------------------------------------------ build
    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_demo(self):
        coder, out = self.generate("sysbuild")
        self.assertEqual(h.core_errors(out), [])
        elf = h.build(coder, out)
        self.assertEqual(h.build.warnings, {})
        table = h.symbols(elf)
        for name in (
            "csp_ptim_init",
            "csp_lptim_init",
            "csp_wwdt_init",
            "csp_ewm_init",
            "csp_crc_init",
            "csp_dcc_init",
            "csp_pwr_init",
            "PTIM_Init",
            "LPTIM_Init",
            "WWDT_Init",
            "EWM_Init",
        ):
            self.assertIn(name, table)
        for name in (
            "PTIM_CH0_IRQHandler",
            "WWDT_EWM_IRQHandler",
            "DCC1_ERR_IRQHandler",
            "VDT1_IRQHandler",
            "TDTHT_IRQHandler",
        ):
            self.assertNotEqual(table[name], table["Default_Handler"], name)

    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_variant(self):
        coder, out = self.generate("sysvarbuild", VARIANT)
        self.assertEqual(h.core_errors(out), [])
        elf = h.build(coder, out)
        self.assertEqual(h.build.warnings, {})
        table = h.symbols(elf)
        for name in (
            "PTIM_CH1_IRQHandler",
            "WWDT_EWM_IRQHandler",
            "DCC1_INTR_IRQHandler",
            "VDT2_IRQHandler",
            "TDTLT_IRQHandler",
        ):
            self.assertNotEqual(table[name], table["Default_Handler"], name)


if __name__ == "__main__":
    unittest.main()
