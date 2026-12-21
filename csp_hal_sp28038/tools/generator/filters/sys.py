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
# @file        sys.py
#
# SYS: debug port and the SysTick time base (csp_get_tick / csp_delay_ms).
# The debug pins themselves are claimed through the pin allocation (signals of
# SYS.debug) and configured by csp_gpio_init().
#

from __future__ import annotations

from csp.project import Project

from .common import ConfigError, Function, Model, cfg, cfg_int, irq_enabled, irq_handler
from .sysctl import clock_hz


def _model(project: Project, summary=None) -> Model:
    m = Model()
    debug = str(cfg(project, "SYS.debug"))
    m.notes.append(f"debug interface: {debug}")

    if str(cfg(project, "SYS.timebase")) == "systick":
        freq = cfg_int(project, "SYS.tick_freq")
        prio = cfg_int(project, "SYS.tick_priority")
        core = clock_hz(project, "core")
        if freq <= 0:
            raise ConfigError("tick frequency must be positive")
        reload = core / freq
        if reload < 1 or reload > 0x1000000:
            raise ConfigError(f"SysTick reload {reload:.0f} for {freq} Hz at {core:g} Hz is outside 1..2^24")
        if not 0 <= prio <= 15:
            raise ConfigError("SysTick priority must be 0..15")
        m.defines += [f"#define CSP_TICK_FREQ_HZ ({freq}U)"]
        m.declarations += ["extern volatile uint32_t csp_tick;"]
        m.globals += ["volatile uint32_t csp_tick = 0U;"]
        m.functions += [
            Function("csp_get_tick", ["return csp_tick;"], "ticks since csp_sys_init()", returns="uint32_t",
                     user_code=False),
            Function(
                "csp_delay_ms",
                [
                    "uint32_t start = csp_tick;",
                    "uint32_t ticks = (uint32_t)(((uint64_t)ms * CSP_TICK_FREQ_HZ + 999U) / 1000U);",
                    "",
                    "while ((uint32_t)(csp_tick - start) < ticks)",
                    "{",
                    "}",
                ],
                "busy wait on the SysTick counter (interrupts must be enabled)",
                signature="uint32_t ms",
                user_code=False,
            ),
            Function("SysTick_Handler", ["csp_tick++;"], "SysTick exception: time base"),
        ]
        m.init += [
            "(void)SysTick_Config(SystemCoreClock / CSP_TICK_FREQ_HZ);",
            f"NVIC_SetPriority(SysTick_IRQn, {prio}U);",
        ]

    if irq_enabled(project, "FLASH_ECCERR"):
        # RM 4.5.2.31/32: FESR[DFDIF] (write 1 to clear), FECR[DFDIE]; full ECC only on mass production silicon
        m.declarations += ["/* uncorrectable (double bit) flash ECC error (weak, override it) */",
                           "void csp_flash_ecc_error_callback(void);"]
        m.globals += ["__attribute__((weak)) void csp_flash_ecc_error_callback(void)", "{", "}"]
        m.init += [
            "SYSCTRL->FESR = SYSCTRL_FESR_DFDIF_MASK; /* clear a stale double bit fault flag */",
            "SYSCTRL->FECR |= SYSCTRL_FECR_DFDIE_MASK; /* flash ECC interrupt (vector enabled in csp_nvic_init) */",
        ]
        irq_handler(m, "FLASH_ECCERR", ["SYSCTRL->FESR = SYSCTRL_FESR_DFDIF_MASK;", "csp_flash_ecc_error_callback();"],
                    "uncorrectable flash ECC error")
    return m
