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
# @file        tc_sp28038_all.py
#
# Every SP28038 peripheral type in one project (the demo configurations of the
# per-peripheral tests, pins re-allocated so that they fit the package):
# catches clashes between modules (symbols, handlers, pins, clock gates) that
# the single-peripheral tests cannot see.
#

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from . import sp28038_harness as h

PROJECT = (
    Path(__file__).resolve().parents[1]
    / "resources"
    / "sp28038"
    / "all_peripherals.json"
)


class SP28038AllPeripheralsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_all_"))
        with open(PROJECT, encoding="utf-8") as fp:
            project = json.load(fp)
        cls.data = h.project_data(
            "allperiph", modules=project["modules"], configs=project["configs"]
        )
        cls.out = cls.tmp / "allperiph"
        cls.coder = h.generate(cls.data, cls.out)

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def test_every_peripheral_type_is_generated_without_errors(self):
        device = sys.modules[f"{self.coder._package_name}.chipdata.device"]
        modules = set(self.data["modules"])
        missing = {
            p.name
            for p in device.PERIPHERALS
            if not p.always and not modules & set(p.instances)
        }
        self.assertEqual(missing, set(), "the project should use every peripheral type")
        self.assertEqual(h.core_errors(self.out), [])
        for p in device.PERIPHERALS:
            if p.always or modules & set(p.instances):
                self.assertTrue(
                    (self.out / "core" / "src" / f"csp_{p.file}.c").is_file(), p.file
                )

    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build(self):
        elf = h.build(self.coder, self.out)
        self.assertEqual(h.build.warnings, {})
        table = h.symbols(elf)
        for name in (
            "main",
            "csp_sysctl_init",
            "csp_nvic_init",
            "csp_dma_init",
            "csp_xbar_init",
            "csp_adc_init",
            "csp_epwm_init",
            "csp_mcan_init",
            "DMA_Error_IRQHandler",
            "XINT1_IRQHandler",
        ):
            self.assertIn(name, table)


if __name__ == "__main__":
    unittest.main()
