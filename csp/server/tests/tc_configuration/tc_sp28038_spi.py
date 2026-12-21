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
# @file        tc_sp28038_spi.py
#
# SP28038 SPI1..4 generator: generated content, configuration errors and a
# compile + link of the result with arm-none-eabi-gcc.
#

from __future__ import annotations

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

PINS = {
    "GPIO18": {"function": "SPI1:CLK"},
    "GPIO17": {"function": "SPI1:SOUT"},
    "GPIO16": {"function": "SPI1:SIN"},
    "GPIO19": {"function": "SPI1:CS0"},
    "GPIO22": {"function": "SPI1:CS1"},
    "GPIO26": {"function": "SPI2:CLK"},
    "GPIO24": {"function": "SPI2:SOUT"},
    "GPIO25": {"function": "SPI2:SIN"},
    "GPIO27": {"function": "SPI2:CS0"},
    "GPIO44": {"function": "SPI3:CLK"},
    "GPIO35": {"function": "SPI3:SOUT"},
    "GPIO37": {"function": "SPI3:SIN"},
    "GPIO39": {"function": "SPI3:CS0"},
    "GPIO31": {"function": "SPI4:CLK"},
    "GPIO30": {"function": "SPI4:SOUT"},
    "GPIO32": {"function": "SPI4:CS0"},
}

DEMO = {
    "modules": ["SYSCTL", "SYS", "GPIO", "NVIC", "SPI1", "SPI2", "SPI3", "SPI4"],
    "configs": {
        "SYSCTL": SYSCTL_60M,
        "SPI1": {
            "mode": "master",
            "baudrate": 10000000,
            "cs1": "enable",
            "cs_select": "cs1",
            "cs_continuous": True,
            "pcs_to_sck_ns": 100,
            "debug_freeze": True,
        },
        "SPI2": {
            "mode": "slave",
            "transfer": "interrupt",
            "cpha": "second",
            "cpol": "high",
        },
        "SPI3": {
            "mode": "master",
            "transfer": "interrupt",
            "frame_size": 16,
            "baudrate": 1000000,
            "bit_order": "lsb",
        },
        "SPI4": {
            "mode": "master_tx",
            "baudrate": 400000,
            "cs_polarity": "high",
            "modified_format": True,
            "sample_point": "1",
        },
        "NVIC": {"SPI2_enable": True, "SPI3_enable": True},
        "pins": PINS,
    },
}


def generator_module(coder, name: str):
    """filters/<name>.py of the generator package the Coder loaded."""
    return importlib.import_module(f"{coder._package_name}.filters.{name}")


class SP28038SpiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_spi_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def generate(self, name: str, modules=None, configs=None):
        data = h.project_data(
            name,
            "CMake",
            modules or DEMO["modules"],
            copy.deepcopy(configs or DEMO["configs"]),
        )
        out = self.tmp / name
        coder = h.generate(data, out)
        return coder, out

    @staticmethod
    def text(out: Path, rel: str) -> str:
        return (out / rel).read_text(encoding="utf-8")

    def configs(self, **instances) -> dict:
        configs = copy.deepcopy(DEMO["configs"])
        for inst, values in instances.items():
            configs[inst] = values
        return configs

    def errors_of(self, name: str, configs: dict, modules=None) -> str:
        _c, out = self.generate(name, modules, configs)
        return "\n".join(h.core_errors(out))

    # ------------------------------------------------------------------ content
    def test_demo_content(self):
        _c, out = self.generate("spidemo")
        self.assertEqual(h.core_errors(out), [])
        header = self.text(out, "core/inc/csp_spi.h")
        self.assertIn('#include "spi.h"', header)
        self.assertIn(
            "#define CSP_SPI1_BAUDRATE (10000000U) /* actual 10000000 bit/s", header
        )
        self.assertIn(
            "#define CSP_SPI3_BAUDRATE (1000000U) /* actual 937500 bit/s", header
        )
        self.assertIn(
            "#define CSP_SPI4_BAUDRATE (400000U) /* actual 375000 bit/s", header
        )
        self.assertIn(
            "#define CSP_SPI1_TRANSFER_FLAGS ((uint32_t)sSPI_MasterCtar0 | (uint32_t)sSPI_MasterPcs1 | "
            "(uint32_t)sSPI_MasterPcsContinuous)",
            header,
        )
        self.assertIn(
            "#define CSP_SPI2_TRANSFER_FLAGS ((uint32_t)sSPI_SlaveCtar0)", header
        )
        self.assertIn("#define CSP_SPI3_FRAME_SIZE (16U)", header)
        self.assertIn("extern spi_slave_handle_t csp_spi2_handle;", header)
        self.assertIn("extern spi_master_handle_t csp_spi3_handle;", header)
        self.assertIn(
            "void csp_spi3_callback(SPI_Type *base, spi_master_handle_t *handle, sstat_t status, void *userData);",
            header,
        )

        src = self.text(out, "core/src/csp_spi.c")
        self.assertIn("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_SPIA);", src)
        self.assertIn("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_SPID);", src)
        self.assertIn("SPI_MasterInit(SPI1, &config, CSP_BUS_CLOCK_HZ);", src)
        self.assertIn("config.whichPcs = sSPI_Pcs1;", src)
        self.assertIn(
            "config.ctarConfig.pcsToSckDelayInNanoSec = 100U; /* 133 ns */", src
        )
        self.assertIn(
            "SPI_SetAllPcsPolarity(SPI1, sSPI_Pcs0ActiveLow | sSPI_Pcs1ActiveLow);", src
        )
        self.assertIn("SPI1->MCFGR |= SPI_MCFGR_FRZ_MASK;", src)
        self.assertIn("SPI_SlaveInit(SPI2, &config);", src)
        self.assertIn("config.ctarConfig.cpol = sSPI_ClockPolarityActiveLow;", src)
        self.assertIn("config.ctarConfig.cpha = sSPI_ClockPhaseSecondEdge;", src)
        self.assertIn(
            "SPI_SlaveCreateHandle(SPI2, &csp_spi2_handle, csp_spi2_callback, NULL);",
            src,
        )
        self.assertIn(
            "SPI_MasterCreateHandle(SPI3, &csp_spi3_handle, csp_spi3_callback, NULL);",
            src,
        )
        self.assertIn("config.ctarConfig.direction = sSPI_LsbFirst;", src)
        self.assertIn("config.pcsActiveHighOrLow = sSPI_PcsActiveHigh;", src)
        self.assertIn("config.enableModifiedTimingFormat = true;", src)
        self.assertIn("config.samplePoint = sSPI_SckToSin1Clock;", src)
        self.assertIn("__attribute__((weak)) void csp_spi2_callback(", src)
        for i in range(1, 5):  # vendor driver handlers (spi.c)
            self.assertNotIn(f"SPI{i}_IRQHandler(void)", src)
        nvic = self.text(out, "core/src/csp_nvic.c")
        self.assertIn("NVIC_EnableIRQ(SPI2_IRQn);", nvic)
        self.assertNotIn("SPI2_IRQHandler", nvic)
        main = self.text(out, "core/src/csp_main.c")
        self.assertIn("csp_spi_init();", main)

    def test_defaults_master(self):
        configs = {
            "SPI2": {"mode": "master"},
            "pins": {
                "GPIO26": {"function": "SPI2:CLK"},
                "GPIO24": {"function": "SPI2:SOUT"},
                "GPIO25": {"function": "SPI2:SIN"},
                "GPIO27": {"function": "SPI2:CS0"},
            },
        }
        _c, out = self.generate(
            "spi_defaults", ["SYSCTL", "SYS", "GPIO", "NVIC", "SPI2"], configs
        )
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_spi.c")
        header = self.text(out, "core/inc/csp_spi.h")
        # 8 MHz bus (INTOSC, no PLL): 1 MHz = 8 MHz * 2 / (2 * 8)
        self.assertIn(
            "#define CSP_SPI2_BAUDRATE (1000000U) /* actual 1000000 bit/s", header
        )
        self.assertIn("config.ctarConfig.cpol = sSPI_ClockPolarityActiveHigh;", src)
        self.assertIn("config.ctarConfig.direction = sSPI_MsbFirst;", src)
        self.assertIn("config.pcsActiveHighOrLow = sSPI_PcsActiveLow;", src)
        self.assertNotIn("SPI_SetAllPcsPolarity", src)
        self.assertNotIn("CreateHandle", src)

    def test_no_hardware_chip_select(self):
        configs = {
            "SPI3": {"mode": "master_rx", "cs0": "disable"},
            "pins": {
                "GPIO44": {"function": "SPI3:CLK"},
                "GPIO37": {"function": "SPI3:SIN"},
            },
        }
        _c, out = self.generate(
            "spi_nocs", ["SYSCTL", "SYS", "GPIO", "NVIC", "SPI3"], configs
        )
        self.assertEqual(h.core_errors(out), [])
        self.assertIn("receive-only master", self.text(out, "core/src/csp_spi.c"))

    def test_baud_and_delay_maths_match_the_driver(self):
        coder = h.generate(
            h.project_data("spi_import", "CMake", ["SYSCTL", "SYS", "GPIO", "NVIC"]),
            self.tmp / "spi_import",
        )
        spi = generator_module(coder, "spi")
        self.assertEqual(spi.baud_settings(60e6, 10_000_000)[3], 10_000_000)
        self.assertEqual(spi.baud_settings(60e6, 1_000_000)[3], 937_500)
        self.assertEqual(
            spi.baud_settings(60e6, 30_000_000)[3], 30_000_000
        )  # bus / 2: PBR 2, BR 2, DBR
        self.assertEqual(
            spi.baud_settings(60e6, 50_000_000)[3], 30_000_000
        )  # never faster than bus / 2
        self.assertEqual(spi.baud_settings(60e6, 100)[3], 0)  # below bus / (7 * 32768)
        self.assertEqual(
            spi.delay_settings(60e6, 0)[:2], (0, 0)
        )  # minimum: 2 bus clocks
        _p, _s, ns = spi.delay_settings(60e6, 1000)
        self.assertGreaterEqual(ns, 1000)
        self.assertLess(ns, 1100)
        self.assertEqual(spi.max_delay_ns(60e6), 7645866)

    # ------------------------------------------------------------------ errors
    def test_interrupt_needs_nvic(self):
        configs = self.configs()
        configs["NVIC"] = {"SPI3_enable": True}
        self.assertIn(
            "SPI2: interrupt transfer needs the SPI2 vector enabled in NVIC",
            self.errors_of("spi_e1", configs),
        )

    def test_nvic_without_interrupt_mode(self):
        configs = self.configs()
        configs["NVIC"]["SPI1_enable"] = True
        self.assertIn(
            "SPI1: the vendor driver owns SPI1_IRQHandler",
            self.errors_of("spi_e2", configs),
        )

    def test_slave_interrupt_frame_size(self):
        configs = self.configs()
        configs["SPI2"]["frame_size"] = 12
        self.assertIn(
            "only handles frames up to 8 bits", self.errors_of("spi_e3", configs)
        )

    def test_baud_rate_too_low(self):
        configs = self.configs()
        configs["SPI1"]["baudrate"] = 100
        self.assertIn(
            "SPI1: 100 bit/s is below the slowest SCK",
            self.errors_of("spi_e4", configs),
        )

    def test_delay_too_long(self):
        configs = self.configs()
        configs["SPI4"]["frame_delay_ns"] = 10_000_000
        self.assertIn(
            "SPI4: frame_delay_ns 10000000 ns is outside 0..7645866 ns",
            self.errors_of("spi_e5", configs),
        )

    def test_missing_pin(self):
        configs = self.configs()
        del configs["pins"]["GPIO22"]  # SPI1:CS1
        self.assertIn(
            "SPI1: no pin assigned to SPI1:CS1", self.errors_of("spi_e6", configs)
        )

    def test_transfer_chip_select_without_pin(self):
        configs = self.configs()
        configs["SPI1"]["cs1"] = "disable"
        self.assertIn(
            "SPI1: the transfers use CS1 but its pin is disabled",
            self.errors_of("spi_e7", configs),
        )

    def test_slow_bus_clock(self):
        configs = self.configs()
        configs["SYSCTL"] = {"busdiv": "/16"}  # 500 kHz bus
        self.assertIn(
            "SPI1: the bus clock (500 kHz) is too slow",
            self.errors_of("spi_e8", configs),
        )

    # ------------------------------------------------------------------ build
    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_demo(self):
        coder, out = self.generate("spibuild")
        self.assertEqual(h.core_errors(out), [])
        elf = h.build(coder, out)
        self.assertEqual(h.build.warnings, {})
        table = h.symbols(elf)
        for name in (
            "csp_spi_init",
            "SPI_MasterInit",
            "SPI_SlaveInit",
            "SPI_MasterCreateHandle",
            "SPI_SlaveCreateHandle",
        ):
            self.assertIn(name, table)
        # the vendor handlers (spi.c, incl. the re-enabled SPI1/SPI2 ones) replace the weak Default_Handler alias
        for i in range(1, 5):
            self.assertNotEqual(
                table[f"SPI{i}_IRQHandler"],
                table["Default_Handler"],
                f"SPI{i}_IRQHandler",
            )


if __name__ == "__main__":
    unittest.main()
