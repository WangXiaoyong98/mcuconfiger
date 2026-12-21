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
# @file        tc_sp28038_dma.py
#
# SP28038 eDMA + DMAMUX generator: generated content, request / option tables
# against the IP database and sp28038.h, configuration errors and a compile +
# link of the result with arm-none-eabi-gcc.
#

from __future__ import annotations

import copy
import importlib
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from ruamel.yaml import YAML

from . import sp28038_harness as h

YML = (
    h.ROOT
    / "csp"
    / "resources"
    / "database"
    / "ip"
    / "peripherals"
    / "StarPower"
    / "sp28038_dma.yml"
)
DEVICE_H = h.HAL / "libraries" / "cmsis" / "device" / "sp28038.h"

MODULES = ["SYSCTL", "SYS", "GPIO", "NVIC", "DMA", "SCI1"]
DMA = {
    "mode": "enable",
    # SCI1 RX -> rx_buf, circular, all interrupts, started by csp_dma_init()
    "ch0_enable": True,
    "ch0_request": "sci1_sci4_rx",
    "ch0_src": "&SCI1->SCIDATA",
    "ch0_src_step": "fixed",
    "ch0_dst": "rx_buf",
    "ch0_dst_buffer": True,
    "ch0_major_count": 16,
    "ch0_loop": "circular",
    "ch0_int_major": True,
    "ch0_int_half": True,
    "ch0_int_error": True,
    "ch0_start": True,
    # software memory copy, 32 bit, one request of 64 bytes
    "ch1_enable": True,
    "ch1_src": "tx_buf",
    "ch1_src_buffer": True,
    "ch1_src_size": "4",
    "ch1_dst": "0x20001000U",
    "ch1_dst_size": "4",
    "ch1_minor_bytes": 64,
    "ch1_start": True,
    "ch1_priority": 5,
    "ch1_preemptible": True,
    # always enabled + PTIM periodic trigger, 32 byte modulo table, linked to channel 3
    "ch2_enable": True,
    "ch2_request": "always",
    "ch2_periodic": True,
    "ch2_src": "table",
    "ch2_src_buffer": True,
    "ch2_src_size": "2",
    "ch2_src_modulo": 5,
    "ch2_dst": "&SCI1->SCIDATA",
    "ch2_dst_step": "fixed",
    "ch2_dst_size": "2",
    "ch2_minor_bytes": 2,
    "ch2_major_count": 16,
    "ch2_loop": "circular",
    "ch2_major_link": "ch3",
    "ch2_minor_link": "ch3",
    # XINT1 request, minor loop offset on the source, bandwidth control
    "ch3_enable": True,
    "ch3_request": "xint1",
    "ch3_src": "0x20002000U",
    "ch3_src_size": "4",
    "ch3_minor_offset_apply": "src",
    "ch3_minor_offset": -8,
    "ch3_dst": "log_buf",
    "ch3_dst_buffer": True,
    "ch3_dst_size": "4",
    "ch3_minor_bytes": 8,
    "ch3_major_count": 4,
    "ch3_bandwidth": "stall4",
    "ch3_src_restore": False,
}
DEMO = {
    "SCI1": {"mode": "async", "baudrate": 115200},
    "DMA": DMA,
    "NVIC": {"DMA0_enable": True, "DMA_Error_enable": True},
    "pins": {"GPIO9": {"function": "SCI1:TX"}, "GPIO7": {"function": "SCI1:RX"}},
}


class SP28038DmaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="csp_sp28038_dma_"))

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def generate(self, name: str, modules=None, configs=None):
        data = h.project_data(
            name, "CMake", modules or MODULES, copy.deepcopy(configs or DEMO)
        )
        out = self.tmp / name
        return h.generate(data, out), out

    @staticmethod
    def text(out: Path, rel: str) -> str:
        return (out / rel).read_text(encoding="utf-8")

    @staticmethod
    def changed(nvic=None, **dma) -> dict:
        configs = copy.deepcopy(DEMO)
        configs["DMA"].update(dma)
        if nvic is not None:
            configs["NVIC"] = nvic
        return configs

    def errors_of(self, name: str, configs: dict, modules=None) -> str:
        _c, out = self.generate(name, modules, configs)
        return "\n".join(h.core_errors(out))

    # ------------------------------------------------------------------ content
    def test_demo_content(self):
        _c, out = self.generate("dmademo")
        self.assertEqual(h.core_errors(out), [])
        header = self.text(out, "core/inc/csp_dma.h")
        self.assertNotIn(
            "dmamux.h", header
        )  # redefines the DMAMUX_* inline functions of dma.h
        self.assertIn("extern DMA_handle_t csp_dma_ch0_handle;", header)
        self.assertIn(
            "void csp_dma_ch0_callback(DMA_handle_t *handle, void *userData, bool transferDone, uint32_t tcds);",
            header,
        )
        self.assertIn("extern uint8_t rx_buf[16U];", header)
        self.assertIn("extern uint32_t tx_buf[16U];", header)
        self.assertIn("extern uint16_t table[16U];", header)
        self.assertIn("extern uint32_t log_buf[8U];", header)
        self.assertIn(
            "void csp_dma_error_callback(uint32_t channels, uint32_t status);", header
        )
        self.assertIn("void csp_dma_ch1_start(void);", header)
        self.assertNotIn("csp_dma_ch1_stop", header)  # software request
        self.assertIn("void csp_dma_ch3_stop(void);", header)

        src = self.text(out, "core/src/csp_dma.c")
        self.assertIn("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_DMA);", src)
        self.assertIn("csp_sysctl_enable_peripheral(SYSCTL_PERIPH_CLK_DMAMUX);", src)
        self.assertIn("config.enableHaltOnError = true;", src)
        self.assertIn("DMA_Init(DMA, &config);", src)
        # unique DCHPRIn for all channels: channel 1 takes 5, unused channel 4 gets 1, channel 5 gets 4
        self.assertIn("{true, true, 5U}, /* channel 1 */", src)
        self.assertIn("{false, true, 1U}, /* channel 4, unused */", src)
        self.assertIn("{false, true, 4U}, /* channel 5, unused */", src)
        self.assertIn(
            "DMA_SetChannelPreemptionConfig(DMA, channel, &priorities[channel]);", src
        )
        # channel 0
        self.assertIn("DMA_CreateHandle(&csp_dma_ch0_handle, DMA, 0U);", src)
        self.assertIn("NVIC_DisableIRQ(DMA0_IRQn);", src)
        self.assertIn(
            "DMA_SetCallback(&csp_dma_ch0_handle, csp_dma_ch0_callback, NULL);", src
        )
        self.assertIn(".srcAddr = (uint32_t)(&SCI1->SCIDATA),", src)
        self.assertIn(".destAddr = (uint32_t)(rx_buf),", src)
        self.assertIn(
            "DMA_TcdSetTransferConfig((DMA_tcd_t *)(uint32_t)&DMA->TCD[0], &transfer, NULL);",
            src,
        )
        self.assertIn("DMA->TCD[0].DLAST_SGA = -16;", src)
        self.assertNotIn("DMA->TCD[0].SLAST", src)
        self.assertIn("DMA_EnableAutoStopRequest(DMA, 0U, false);", src)
        self.assertIn(
            "DMA_EnableChannelInterrupts(DMA, 0U, DMA_MajorInterruptEnable | DMA_HalfInterruptEnable | "
            "DMA_ErrorInterruptEnable);",
            src,
        )
        self.assertIn(
            "DMAMUX_SetSource(DMAMUX, 0U, sDmaRequestMuxSCI1SCI4Rx); /* DMAMUX source 1 */",
            src,
        )
        self.assertIn("DMAMUX_EnableChannel(DMAMUX, 0U);", src)
        self.assertIn("__attribute__((weak)) void csp_dma_ch0_callback(", src)
        # channel 1: software, no DMAMUX source, both addresses restored
        self.assertNotIn("csp_dma_ch1_handle", src)
        self.assertIn("DMA->TCD[1].SLAST = -64;", src)
        self.assertIn("DMA->TCD[1].DLAST_SGA = -64;", src)
        self.assertIn("DMAMUX_SetSource(DMAMUX, 1U, sDmaRequestMuxDisable);", src)
        self.assertNotIn("DMAMUX_EnableChannel(DMAMUX, 1U);", src)
        self.assertIn("DMA_TriggerChannelStart(DMA, 1U);", src)
        # channel 2: always enabled slot, PTIM trigger, modulo, links
        self.assertIn("uint16_t table[16U] __attribute__((aligned(32)));", src)
        self.assertIn("DMA_SetModulo(DMA, 2U, 5U, 0U);", src)
        self.assertNotIn("DMA->TCD[2].SLAST", src)  # modulo wraps the source
        self.assertIn("DMA_SetChannelLink(DMA, 2U, DMAMinorLink, 3U);", src)
        self.assertIn("DMA_SetChannelLink(DMA, 2U, DMAMajorLink, 3U);", src)
        self.assertIn("DMAMUX_SetSource(DMAMUX, 2U, sDmaRequestMuxAlwaysOn62);", src)
        self.assertIn("DMAMUX_EnablePeriodTrigger(DMAMUX, 2U);", src)
        # channel 3: minor loop offset, no source restore, bandwidth
        self.assertIn(".minorOffset = (uint32_t)(-8),", src)
        self.assertIn(".enableSrcMinorOffset = true,", src)
        self.assertIn(".enableDestMinorOffset = false,", src)
        self.assertNotIn("DMA->TCD[3].SLAST", src)
        self.assertIn("DMA->TCD[3].DLAST_SGA = -32;", src)
        self.assertIn("DMA_SetBandWidth(DMA, 3U, 2U);", src)
        self.assertIn(
            "DMAMUX_SetSource(DMAMUX, 3U, sDmaRequestMuxXINT1); /* DMAMUX source 15 */",
            src,
        )
        # start order: after every channel is configured
        init = src[src.index("void csp_dma_init(void)") :]
        self.assertLess(
            init.index("csp_dma_ch3_init();"), init.index("csp_dma_ch0_start();")
        )
        self.assertNotIn("csp_dma_ch2_start();", init)
        # error vector (not owned by dma.c)
        self.assertIn("void DMA_Error_IRQHandler(void)", src)
        self.assertIn("DMA->ERR = channels;", src)
        for n in range(16):  # vendor dma.c handlers
            self.assertNotIn(f"void DMA{n}_IRQHandler(void)", src)
        nvic = self.text(out, "core/src/csp_nvic.c")
        self.assertIn("NVIC_EnableIRQ(DMA0_IRQn);", nvic)
        self.assertNotIn("DMA_Error_IRQHandler", nvic)

    def test_restore_with_minor_offset(self):
        _c, out = self.generate(
            "dma_mloff",
            None,
            self.changed(
                ch3_src_restore=True,
                ch1_src_step="decrement",
                ch1_src_buffer=False,
                ch1_src="0x20003000U",
            ),
        )
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_dma.c")
        # 4 minor loops of +8 bytes, MLOFF -8 after the first three: +8 in total
        self.assertIn("DMA->TCD[3].SLAST = -8;", src)
        self.assertIn(".srcOffset = -4, /* decrement */", src)
        self.assertIn("DMA->TCD[1].SLAST = 64;", src)

    def test_defaults(self):
        configs = {
            "DMA": {
                "mode": "enable",
                "ch4_enable": True,
                "ch4_src": "0x20000000U",
                "ch4_dst": "0x20000100U",
            }
        }
        _c, out = self.generate(
            "dma_defaults", ["SYSCTL", "SYS", "GPIO", "NVIC", "DMA"], configs
        )
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_dma.c")
        self.assertNotIn("DMA_SetChannelPreemptionConfig", src)  # reset priorities fit
        self.assertNotIn("DMA_CreateHandle", src)
        self.assertNotIn("DMA_Error_IRQHandler", src)
        self.assertIn(".minorLoopBytes = 1U,", src)
        self.assertIn(".majorLoopCounts = 1U,", src)
        self.assertIn("DMA_EnableAutoStopRequest(DMA, 4U, true);", src)
        self.assertIn("DMAMUX_SetSource(DMAMUX, 4U, sDmaRequestMuxDisable);", src)
        self.assertNotIn(
            "csp_dma_ch4_start();", src[src.index("void csp_dma_init(void)") :]
        )

    def test_round_robin_and_disabled(self):
        _c, out = self.generate(
            "dma_rr", None, self.changed(arbitration="round_robin", ch1_priority=0)
        )
        self.assertEqual(h.core_errors(out), [])
        src = self.text(out, "core/src/csp_dma.c")
        self.assertIn("config.enableRoundRobinArbitration = true;", src)
        self.assertNotIn("DMA_SetChannelPreemptionConfig", src)
        _c, out = self.generate(
            "dma_off",
            ["SYSCTL", "SYS", "GPIO", "NVIC", "DMA"],
            {"DMA": {"mode": "disable"}},
        )
        self.assertEqual(h.core_errors(out), [])
        self.assertNotIn("DMA_Init", self.text(out, "core/src/csp_dma.c"))

    def test_tables_match_the_database_and_header(self):
        coder, _out = self.generate("dma_tables")
        dma = importlib.import_module(f"{coder._package_name}.filters.dma")
        with open(YML, encoding="utf-8") as fp:
            params = YAML(typ="safe").load(fp)["parameters"]
        for n in range(16):
            p = f"ch{n}"
            self.assertEqual(
                set(params[f"{p}_request"]["values"]),
                set(dma.REQUEST) | set(dma.SPECIAL_REQUESTS),
                p,
            )
            self.assertEqual(f"{p}_periodic" in params, n < dma.PERIODIC_CHANNELS, p)
            for side in ("src", "dst"):
                self.assertEqual(
                    set(params[f"{p}_{side}_size"]["values"]), set(dma.SIZE), p
                )
                self.assertEqual(
                    set(params[f"{p}_{side}_step"]["values"]), set(dma.STEPS), p
                )
            self.assertEqual(
                set(params[f"{p}_bandwidth"]["values"]), set(dma.BANDWIDTH), p
            )
            self.assertEqual(
                set(params[f"{p}_minor_link"]["values"]), set(dma.LINKS), p
            )
            self.assertEqual(
                set(params[f"{p}_major_link"]["values"]), set(dma.LINKS), p
            )
            self.assertEqual(
                set(params[f"{p}_minor_offset_apply"]["values"]),
                set(dma.MINOR_OFFSET),
                p,
            )
            self.assertEqual(set(params[f"{p}_loop"]["values"]), set(dma.LOOPS), p)
        device = DEVICE_H.read_text(encoding="utf-8", errors="replace")
        for enumerator, number in list(dma.REQUEST.values()) + list(dma.ALWAYS_ON):
            self.assertRegex(
                device, rf"{enumerator}\s*=\s*{number}\|0x100U", enumerator
            )
        numbers = [number for _e, number in dma.REQUEST.values()]
        self.assertEqual(len(numbers), len(set(numbers)))
        self.assertIsNotNone(
            re.search(
                r"void DMA_SetBandWidth\(",
                (h.HAL / "libraries" / "std_drivers" / "src" / "dma.h").read_text(
                    encoding="utf-8"
                ),
            )
        )

    # ------------------------------------------------------------------ errors
    def assertError(self, text: str, name: str, configs: dict, modules=None):
        errors = self.errors_of(name, configs, modules)
        self.assertIn(text, errors)

    def test_duplicate_source(self):
        self.assertError(
            "channel 1: DMAMUX source 1 (sci1_sci4_rx) is already routed to channel 0",
            "dma_e1",
            self.changed(ch1_request="sci1_sci4_rx"),
        )

    def test_address_expressions(self):
        self.assertError(
            "channel 1: enter the source address",
            "dma_e2",
            self.changed(ch1_src="", ch1_src_buffer=False),
        )
        self.assertError(
            "channel 1: the destination address must be a single C expression",
            "dma_e3",
            self.changed(ch1_dst="a; b"),
        )
        self.assertError(
            "channel 1: dst address 0x20001002U is not aligned to the 4 byte transfer size",
            "dma_e4",
            self.changed(ch1_dst="0x20001002U"),
        )

    def test_minor_loop_limits(self):
        self.assertError(
            "channel 1: bytes per request (6) must be a multiple",
            "dma_e5",
            self.changed(ch1_minor_bytes=6),
        )
        self.assertError(
            "channel 3: bytes per request 2048 out of range 1..1023 with a minor loop offset",
            "dma_e6",
            self.changed(ch3_minor_bytes=2048),
        )
        self.assertError(
            "channel 2: minor loop linking leaves 9 bit for the major loop count (max 511, got 600)",
            "dma_e7",
            self.changed(ch2_major_count=600),
        )
        self.assertError(
            "channel 2: major loop link to channel 9, which is not enabled",
            "dma_e8",
            self.changed(ch2_major_link="ch9"),
        )

    def test_interrupts(self):
        self.assertError(
            "channel 1: the transfer interrupt needs the DMA1 vector enabled in NVIC",
            "dma_e9",
            self.changed(ch1_int_major=True),
        )
        self.assertError(
            "channel 1: the half interrupt needs a major loop count of at least 2",
            "dma_e10",
            self.changed(
                nvic={
                    "DMA0_enable": True,
                    "DMA1_enable": True,
                    "DMA_Error_enable": True,
                },
                ch1_int_half=True,
            ),
        )
        self.assertError(
            "channel 0: the error interrupt needs the DMA_Error vector enabled in NVIC",
            "dma_e11",
            self.changed(nvic={"DMA0_enable": True}),
        )
        self.assertError(
            "DMA5 is enabled in NVIC but channel 5 is not configured",
            "dma_e12",
            self.changed(
                nvic={
                    "DMA0_enable": True,
                    "DMA5_enable": True,
                    "DMA_Error_enable": True,
                }
            ),
        )

    def test_requests(self):
        self.assertError(
            "channel 1: the PTIM periodic trigger gates a DMAMUX source",
            "dma_e13",
            self.changed(ch1_periodic=True),
        )
        self.assertError(
            "channel 3: only 2 channels can use an always enabled DMAMUX slot (channels 1, 2 already do)",
            "dma_e14",
            self.changed(ch1_request="always", ch3_request="always"),
        )

    def test_duplicate_priority(self):
        self.assertError(
            "channels 0 and 1 have the same priority 0",
            "dma_e15",
            self.changed(ch1_priority=0),
        )

    def test_generated_buffers(self):
        self.assertError(
            "channel 0: Define destination buffer needs a plain identifier",
            "dma_e16",
            self.changed(ch0_dst="&rx_buf[0]"),
        )
        self.assertError(
            "channel 0: Define destination buffer supports increment or fixed steps only",
            "dma_e17",
            self.changed(ch0_dst_step="decrement"),
        )
        self.assertError(
            "channel 0: a generated destination buffer needs the destination address restore",
            "dma_e18",
            self.changed(ch0_dst_restore=False),
        )
        self.assertError(
            "buffer rx_buf is defined as uint8_t and uint32_t",
            "dma_e19",
            self.changed(ch3_dst="rx_buf"),
        )

    # ------------------------------------------------------------------ build
    @unittest.skipUnless(h.have_gcc(), "arm-none-eabi-gcc not found (set ARM_GCC_BIN)")
    def test_build_demo(self):
        coder, out = self.generate("dmabuild")
        self.assertEqual(h.core_errors(out), [])
        elf = h.build(coder, out)
        self.assertEqual(h.build.warnings, {})
        table = h.symbols(elf)
        for name in (
            "csp_dma_init",
            "DMA_Init",
            "DMA_CreateHandle",
            "DMA_TcdSetTransferConfig",
            "DMA_SetBandWidth",
            "csp_dma_ch0_callback",
            "csp_dma_error_callback",
            "rx_buf",
            "table",
        ):
            self.assertIn(name, table)
        self.assertEqual(table["table"] % 32, 0)
        for name in (
            "DMA0_IRQHandler",
            "DMA_Error_IRQHandler",
        ):  # vendor dma.c / generated
            self.assertNotEqual(table[name], table["Default_Handler"], name)


if __name__ == "__main__":
    unittest.main()
