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
# @file        tc_sp28038_i2c.py
#
# SP28038 I2C1/I2C2 generator: generated content, configuration errors and a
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
MODULES = ["SYSCTL", "SYS", "GPIO", "NVIC", "I2C1", "I2C2"]
PINS = {
    "GPIO32": {"function": "I2C1:SDA"},
    "GPIO33": {"function": "I2C1:SCL"},
    "GPIO28": {"function": "I2C2:SDA"},
    "GPIO29": {"function": "I2C2:SCL"},
}
DEMO = {
    "SYSCTL": SYSCTL_60M,
    "I2C1": {"mode": "master", "speed": "fast"},
    "I2C2": {
        "mode": "slave",
        "transfer": "interrupt",
        "own_address": 0x42,
        "general_call": True,
        "address2_enable": True,
        "address2": 0x43,
    },
    "NVIC": {"I2C2_enable": True},
    "GPIO": {"GPIO32": {"pull": "pullup"}},
    "pins": PINS,
}


class SP28038I2cTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_i2c_"))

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

    def errors_of(self, name: str, configs: dict) -> str:
        _c, out = self.generate(name, configs)
        return "\n".join(h.core_errors(out))

    # ------------------------------------------------------------------ content
    def test_demo_content(self):
        _c, out = self.generate("i2cdemo")
        self.assertEqual(h.core_errors(out), [])
        header = self.text(out, "core/inc/csp_i2c.h")
        self.assertIn('#include "i2c.h"', header)
        self.assertIn("#define CSP_I2C1 ((I2C_TypeDef *)0x40066000UL)", header)
        self.assertIn("#define CSP_I2C2 ((I2C_TypeDef *)0x40067000UL)", header)
        self.assertIn(
            "#define CSP_I2C1_BITRATE (400000U) /* actual 400000 bit/s: bus 60 MHz / (2^0 * 15 * 10) */",
            header,
        )
        self.assertIn("} csp_i2c_slave_event_t;", header)
        self.assertIn(
            "bool csp_i2c2_slave_callback(csp_i2c_slave_event_t event, uint8_t *data);",
            header,
        )
        self.assertIn(
            "uint32_t csp_i2c_master_transfer(I2C_TypeDef *base, I2C_XFER_Type *xfer, uint32_t timeout);",
            header,
        )

        src = self.text(out, "core/src/csp_i2c.c")
        self.assertIn("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_I2CA);", src)
        self.assertIn("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_I2CB);", src)
        for gpio in (32, 33, 28, 29):  # open drain pads
            self.assertIn(f"GPIO_setPadConfig({gpio}U, GPIO_PIN_TYPE_OD);", src)
        self.assertIn("CSP_I2C1->CLK = ((uint32_t)0U << 4U) | 14U;", src)
        self.assertIn("CSP_I2C1->CONSET = I2C_CONSET_I2CEN;", src)
        self.assertIn("(void)I2C_Master_XferHandler(base, xfer);", src)
        self.assertIn("CSP_I2C2->ADR0 = ((uint32_t)0x42U << 1U) | 1U;", src)
        self.assertIn("CSP_I2C2->ADRMASK0 = (uint32_t)0x7FU << 1U;", src)
        self.assertIn("CSP_I2C2->ADR1 = (uint32_t)0x43U << 1U;", src)
        self.assertIn(
            "CSP_I2C2->CONSET = I2C_CONSET_I2CEN | I2C_CONSET_AA | I2C_CONSET_I2CINTEN;",
            src,
        )
        self.assertIn("void I2C2_IRQHandler(void)", src)
        self.assertIn("csp_i2c_slave_service(CSP_I2C2, csp_i2c2_slave_callback);", src)
        self.assertIn("__attribute__((weak)) bool csp_i2c2_slave_callback(", src)
        self.assertNotIn("I2C1_IRQHandler", src)
        nvic = self.text(out, "core/src/csp_nvic.c")
        self.assertIn("NVIC_EnableIRQ(I2C2_IRQn);", nvic)
        self.assertNotIn("I2C2_IRQHandler", nvic)  # generated by csp_i2c.c
        gpio = self.text(out, "core/src/csp_gpio.c")
        self.assertIn("GPIO_setPinConfig(CSP_PINMUX(32U, 1U));", gpio)  # I2C1:SDA

    def test_master_interrupt_and_slave_polling(self):
        configs = copy.deepcopy(DEMO)
        configs["SYSCTL"] = {}  # 8 MHz bus
        configs["I2C1"] = {"mode": "master", "transfer": "interrupt"}
        configs["I2C2"] = {
            "mode": "slave",
            "address_mode": "10bit",
            "own_address": 0x2A5,
        }
        configs["NVIC"] = {"I2C1_enable": True}
        _c, out = self.generate("i2c_it", configs)
        self.assertEqual(h.core_errors(out), [])
        header = self.text(out, "core/inc/csp_i2c.h")
        self.assertIn(
            "#define CSP_I2C1_BITRATE (100000U) /* actual 100000 bit/s: bus 8 MHz / (2^0 * 8 * 10) */",
            header,
        )
        self.assertIn("bool csp_i2c1_master_transfer_it(I2C_XFER_Type *xfer);", header)
        self.assertIn("void csp_i2c1_master_callback(I2C_XFER_Type *xfer);", header)
        self.assertIn("void csp_i2c2_slave_poll(void);", header)
        self.assertNotIn("csp_i2c_master_transfer(", header)  # no polling master
        src = self.text(out, "core/src/csp_i2c.c")
        self.assertIn("CSP_I2C1->CLK = ((uint32_t)0U << 4U) | 7U;", src)
        self.assertIn("CSP_I2C1->CONSET = I2C_CONSET_I2CEN | I2C_CONSET_I2CINTEN;", src)
        self.assertIn("void I2C1_IRQHandler(void)", src)
        self.assertIn(
            "else if (I2C_Master_XferHandler(CSP_I2C1, xfer) != I2CM_STATUS_BUSY)", src
        )
        self.assertIn("static I2C_XFER_Type *volatile csp_i2c1_xfer = NULL;", src)
        self.assertIn("CSP_I2C2->XADR0 = (uint32_t)0x2A5U << 1U;", src)
        self.assertIn("CSP_I2C2->CONSET = I2C_CONSET_I2CEN | I2C_CONSET_AA;", src)
        self.assertNotIn("I2C2_IRQHandler", src)

    def test_custom_bitrate(self):
        configs = copy.deepcopy(DEMO)
        configs["I2C1"] = {"mode": "master", "speed": "custom", "bitrate": 350000}
        _c, out = self.generate("i2c_custom", configs)
        self.assertEqual(h.core_errors(out), [])
        # 60 MHz / 350 kbit/s / 10 = 17.1 -> 18 = 2^1 * 9
        self.assertIn(
            "#define CSP_I2C1_BITRATE (350000U) /* actual 333333 bit/s: bus 60 MHz / (2^1 * 9 * 10) */",
            self.text(out, "core/inc/csp_i2c.h"),
        )

    def test_bitrate_maths(self):
        coder, _out = self.generate("i2c_import")
        i2c = importlib.import_module(f"{coder._package_name}.filters.i2c")
        self.assertEqual(
            i2c.bitrate_settings(60e6, 100000), (2, 14, 100000.0)
        )  # 60 MHz / (4 * 15 * 10)
        self.assertEqual(i2c.bitrate_settings(60e6, 400000), (0, 14, 400000.0))
        self.assertEqual(i2c.bitrate_settings(8e6, 400000), (0, 1, 400000.0))
        self.assertIsNone(i2c.bitrate_settings(60e6, 2000))  # below bus / 20480

    # ------------------------------------------------------------------ errors
    def test_bitrate_not_reachable(self):
        configs = copy.deepcopy(DEMO)
        configs["SYSCTL"] = {"busdiv": "/16"}  # 500 kHz bus: SCL <= 50 kHz
        self.assertIn(
            "I2C1: 400000 bit/s is not reachable from the 500 kHz bus clock",
            self.errors_of("i2c_e1", configs),
        )

    def test_bitrate_above_400k(self):
        configs = copy.deepcopy(DEMO)
        configs["I2C1"] = {"mode": "master", "speed": "custom", "bitrate": 1000000}
        self.assertIn(
            "I2C1: 1000000 bit/s is outside 1..400000 bit/s",
            self.errors_of("i2c_e2", configs),
        )

    def test_reserved_address(self):
        configs = copy.deepcopy(DEMO)
        configs["I2C2"]["own_address"] = 0x05
        self.assertIn(
            "I2C2: 7-bit own address 0x05 is reserved",
            self.errors_of("i2c_e3", configs),
        )

    def test_interrupt_needs_nvic(self):
        configs = copy.deepcopy(DEMO)
        configs["NVIC"] = {}
        self.assertIn(
            "I2C2: interrupt mode needs the I2C2 vector enabled in NVIC",
            self.errors_of("i2c_e4", configs),
        )

    def test_nvic_without_interrupt_mode(self):
        configs = copy.deepcopy(DEMO)
        configs["NVIC"]["I2C1_enable"] = True
        self.assertIn(
            "I2C1: the I2C1 vector is enabled in NVIC but the transfer mode is polling",
            self.errors_of("i2c_e5", configs),
        )

    def test_missing_pin(self):
        configs = copy.deepcopy(DEMO)
        del configs["pins"]["GPIO33"]
        self.assertIn(
            "I2C1: no pin assigned to I2C1:SCL", self.errors_of("i2c_e6", configs)
        )

    # ------------------------------------------------------------------ build
    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_demo(self):
        coder, out = self.generate("i2cbuild")
        self.assertEqual(h.core_errors(out), [])
        elf = h.build(coder, out)
        self.assertEqual(h.build.warnings, {})
        table = h.symbols(elf)
        self.assertNotEqual(table["I2C2_IRQHandler"], table["Default_Handler"])
        self.assertIn("csp_i2c_slave_service", table)  # reached from I2C2_IRQHandler

    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_master_interrupt(self):
        configs = copy.deepcopy(DEMO)
        configs["I2C1"] = {
            "mode": "master",
            "transfer": "interrupt",
            "speed": "standard",
        }
        configs["I2C2"] = {
            "mode": "slave",
            "address_mode": "10bit",
            "own_address": 0x155,
        }
        configs["NVIC"] = {"I2C1_enable": True}
        coder, out = self.generate("i2cbuild_it", configs)
        self.assertEqual(h.core_errors(out), [])
        elf = h.build(coder, out)
        self.assertEqual(h.build.warnings, {})
        table = h.symbols(elf)
        self.assertNotEqual(table["I2C1_IRQHandler"], table["Default_Handler"])


if __name__ == "__main__":
    unittest.main()
