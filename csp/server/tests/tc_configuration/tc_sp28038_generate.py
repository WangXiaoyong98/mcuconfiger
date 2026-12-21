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
# @file        tc_sp28038_generate.py
#
# End to end tests of the SP28038 code generator: project -> Coder -> files,
# and (when arm-none-eabi-gcc is available) compile + link of the result.
#

from __future__ import annotations

import copy
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from . import sp28038_harness as h

SCI_DEMO = {
    "modules": ["SYSCTL", "SYS", "GPIO", "NVIC", "SCI1", "SCI2"],
    "configs": {
        "SYSCTL": {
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
            "sci2clksrc": "IOSC8M",
            "clkout": "enable",
        },
        "SYS": {"timebase": "systick"},
        "SCI1": {"mode": "async", "baudrate": 115200, "stdio": True},
        "SCI2": {
            "mode": "async",
            "baudrate": 9600,
            "transfer": "interrupt",
            "rx_ring_buffer": 64,
        },
        "NVIC": {"SCI2_enable": True, "SCI2_preempt": 3, "GPIOA_enable": True},
        "GPIO": {
            "GPIO22": {"interrupt": "falling", "pull": "pullup"},
            "GPIO23": {"level": "high", "output_type": "open_drain"},
        },
        "pins": {
            "GPIO9": {"function": "SCI1:TX"},
            "GPIO7": {"function": "SCI1:RX"},
            "GPIO12": {"function": "SCI2:TX"},
            "GPIO11": {"function": "SCI2:RX"},
            "GPIO10": {"function": "SYSCTL:CLKOUT"},
            "GPIO36": {"function": "JTAG:TMS"},
            "GPIO38": {"function": "JTAG:TCK"},
            "GPIO22": {"function": "GPIO:Input", "label": "KEY"},
            "GPIO23": {"function": "GPIO:Output", "label": "LED"},
            "GPIO46": {"function": "ADCA:IN6"},
        },
    },
}


core_errors = h.core_errors


class SP28038GenerateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def generate(self, name: str, modules=None, configs=None, builder: str = "CMake"):
        data = h.project_data(
            name,
            builder,
            modules or ["SYSCTL", "SYS", "GPIO", "NVIC"],
            copy.deepcopy(configs or {}),
        )
        out = self.tmp / name
        coder = h.generate(data, out)
        return coder, out

    @staticmethod
    def text(out: Path, rel: str) -> str:
        return (out / rel).read_text(encoding="utf-8")

    # ------------------------------------------------------------------ files
    def test_default_project_files(self):
        _coder, out = self.generate("defaults")
        for rel in (
            "core/src/csp_main.c",
            "core/inc/csp_main.h",
            "core/src/csp_sysctl.c",
            "core/src/csp_sys.c",
            "core/src/csp_gpio.c",
            "core/src/csp_nvic.c",
            "core/src/csp_system_sp28038.c",
            "core/src/csp_syscalls.c",
            "startup_gcc.S",
            "SP28038.lds",
            "CMakeLists.txt",
        ):
            self.assertTrue((out / rel).is_file(), rel)
        self.assertEqual(core_errors(out), [])
        main = self.text(out, "core/src/csp_main.c")
        order = [m.group(1) for m in re.finditer(r"csp_(\w+)_init\(\);", main)]
        self.assertEqual(order, ["sysctl", "sys", "gpio", "nvic"])

    def test_default_clock(self):
        _coder, out = self.generate("default_clock")
        header = self.text(out, "core/inc/csp_sysctl.h")
        self.assertIn(
            "#define CSP_CORE_CLOCK_HZ  (8000000U)", header
        )  # INTOSC 8 MHz, no PLL
        system = self.text(out, "core/src/csp_system_sp28038.c")
        self.assertIn(
            "uint32_t SystemCoreClock = 4000000U", system
        )  # reset value: SYSDIV /2

    def test_builders(self):
        _c, out = self.generate("xm", builder="XMake")
        self.assertTrue((out / "xmake.lua").is_file())
        self.assertTrue((out / "SP28038.lds").is_file())
        _c, out = self.generate("mdk", builder="MDK-Arm")
        self.assertTrue((out / "mdk.uvprojx").is_file())
        self.assertTrue((out / "startup_arm.s").is_file())
        self.assertTrue((out / "SP28038_flash.sct").is_file())
        self.assertFalse(
            (out / "core/src/csp_syscalls.c").exists(),
            "newlib system calls are GCC only",
        )
        self.assertIn("0x00040000", self.text(out, "SP28038_flash.sct"))

    def test_vector_table_has_256_words(self):
        _c, out = self.generate("vectors")
        startup = self.text(out, "startup_gcc.S")
        self.assertRegex(startup, r"\.word\s+SCI1_IRQHandler\s")
        self.assertIn("0xFFFFFFFF", startup)  # user trim word at the end of the table

    # ------------------------------------------------------------------ content
    def test_sci_demo_content(self):
        _c, out = self.generate("scidemo", SCI_DEMO["modules"], SCI_DEMO["configs"])
        self.assertEqual(core_errors(out), [])
        sysctl_h = self.text(out, "core/inc/csp_sysctl.h")
        self.assertIn("#define CSP_CORE_CLOCK_HZ  (120000000U)", sysctl_h)
        self.assertIn("#define CSP_BUS_CLOCK_HZ   (60000000U)", sysctl_h)
        self.assertIn("#define CSP_SCI2_CLOCK_HZ (8000000U)", sysctl_h)
        gpio = self.text(out, "core/src/csp_gpio.c")
        self.assertIn("GPIO_setPinConfig(CSP_PINMUX(9U, 2U));", gpio)  # SCI1:TX
        self.assertIn(
            "GPIO_setPadConfig(23U, GPIO_PIN_TYPE_IE | GPIO_PIN_TYPE_OD);", gpio
        )
        self.assertIn("PORT_PCR_IRQC_SET(10U)", gpio)  # GPIO22 falling edge
        self.assertIn("GPIOA_IRQHandler", gpio)
        gpio_h = self.text(out, "core/inc/csp_gpio.h")
        self.assertIn("#define LED_PIN", gpio_h)
        self.assertIn("#define KEY_PIN", gpio_h)
        sci = self.text(out, "core/src/csp_sci.c")
        self.assertIn("SCI_Init(SCI1, &config, CSP_SCI1_CLOCK_HZ)", sci)
        self.assertIn(
            "SCI_TransferCreateHandle(SCI2, &csp_sci2_handle, csp_sci2_callback, NULL);",
            sci,
        )
        self.assertIn("config.clock_source = kHAL_iosc8M;", sci)
        self.assertIn("int _write(int file, char *ptr, int len)", sci)
        self.assertNotIn("SCI2_IRQHandler", sci)  # owned by the vendor driver
        nvic = self.text(out, "core/src/csp_nvic.c")
        self.assertIn("NVIC_EnableIRQ(SCI2_IRQn);", nvic)
        self.assertIn("NVIC_EnableIRQ(GPIOA_IRQn);", nvic)

    def test_nvic_stub_for_unhandled_vectors(self):
        configs = copy.deepcopy(SCI_DEMO["configs"])
        configs["NVIC"]["CORDIC_enable"] = True  # no driver owns this vector
        configs["NVIC"]["FLASH_ECCERR_enable"] = True  # handled by csp_sys.c
        _c, out = self.generate("nvic_stub", SCI_DEMO["modules"], configs)
        nvic = self.text(out, "core/src/csp_nvic.c")
        self.assertIn("void CORDIC_IRQHandler(void)", nvic)
        self.assertIn("user code begin CORDIC_IRQHandler", nvic)
        self.assertNotIn("GPIOA_IRQHandler", nvic)  # generated by csp_gpio.c
        self.assertNotIn("SCI2_IRQHandler", nvic)  # vendor driver
        self.assertNotIn("FLASH_ECCERR_IRQHandler", nvic)
        self.assertIn(
            "void FLASH_ECCERR_IRQHandler(void)", self.text(out, "core/src/csp_sys.c")
        )

    def test_config_errors_become_error_directives(self):
        configs = {
            "SCI4": {"mode": "async"},  # SCI4 has no TX pin
            "SCI1": {
                "mode": "rx",
                "transfer": "interrupt",
            },  # vector not enabled in NVIC
        }
        _c, out = self.generate(
            "errors", ["SYSCTL", "SYS", "GPIO", "NVIC", "SCI1", "SCI4"], configs
        )
        errors = core_errors(out)
        self.assertTrue(
            errors and all(e.startswith("csp_sci.") for e in errors), errors
        )

    def test_clock_errors(self):
        configs = {
            "SYSCTL": {
                "clksrcsel": "IOSC8M",
                "pll_imult": "*60",
                "pllclksel": "PLLCLK",
                "sysdiv": "/1",
            }
        }
        _c, out = self.generate("bad_clock", configs=configs)
        errors = core_errors(out)
        self.assertTrue(any(e.startswith("csp_sysctl.") for e in errors), errors)

    def test_user_code_is_preserved(self):
        _c, out = self.generate("usercode")
        main = out / "core" / "src" / "csp_main.c"
        text = main.read_text(encoding="utf-8")
        marker = "    /**< user code begin init.1, do not change this comment! */\n"
        self.assertIn(marker, text)
        main.write_text(
            text.replace(marker, marker + "    my_board_init();\n"), encoding="utf-8"
        )
        self.generate("usercode")
        self.assertIn("my_board_init();", main.read_text(encoding="utf-8"))

    def test_led_example(self):
        from ruamel.yaml import YAML

        with open(h.HAL / "examples" / "led" / "led.csp", encoding="utf-8") as fp:
            data = YAML(typ="safe").load(fp)
        data["gen"]["useToolchainsPackage"] = False
        out = self.tmp / "led_example"
        coder = h.generate(data, out)
        self.assertEqual(core_errors(out), [])
        self.assertIn("#define LED1_PIN  (23U)", self.text(out, "core/inc/csp_gpio.h"))
        self.assertIn("(120000000U)", self.text(out, "core/inc/csp_sysctl.h"))
        if h.have_gcc():
            h.build(coder, out)
            self.assertEqual(getattr(h.build, "warnings", {}), {})

    # ------------------------------------------------------------------ build
    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_default_project(self):
        coder, out = self.generate("build_defaults")
        elf = h.build(coder, out)
        table = h.symbols(elf)
        self.assertEqual(table.get("__StackTop"), 0x20008000)
        self.assertEqual(table.get("__isr_vector", table.get("__Vectors")), 0x08000000)
        for name in ("Reset_Handler", "SystemInit", "main", "csp_sysctl_init"):
            self.assertIn(name, table)
        # csp_syscalls.c keeps the nosys stubs (and their link warnings) out
        self.assertEqual(h.build.link_output.strip(), "")  # type: ignore[attr-defined]

    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_sci_demo(self):
        coder, out = self.generate(
            "build_sci", SCI_DEMO["modules"], SCI_DEMO["configs"]
        )
        elf = h.build(coder, out)
        table = h.symbols(elf)
        for name in ("csp_sci2_handle", "GPIOA_IRQHandler"):
            self.assertIn(name, table)
        self.assertEqual(getattr(h.build, "warnings", {}), {})
        # the SCI driver asserts its arguments: csp_syscalls.c handles that without stdio
        self.assertEqual(h.build.link_output.strip(), "")  # type: ignore[attr-defined]
        self.assertIn("__assert_func", table)
        # stdio retargeting: the _write of csp_sci.c replaces the weak fallback
        objects = out / "build_test"
        self.assertEqual(
            h.symbol_types(objects / "core_src_csp_sci.c.o").get("_write"), "T"
        )
        self.assertEqual(
            h.symbol_types(objects / "core_src_csp_syscalls.c.o").get("_write"), "W"
        )


if __name__ == "__main__":
    unittest.main()
