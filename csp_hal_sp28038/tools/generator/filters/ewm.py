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
# @file        ewm.py
#
# EWM (RM chapter 26): 8-bit counter on LPO 1 kHz / (PSR + 1). The timeout
# (CMPH) and the earliest refresh (CMPL) are computed here. Every register is
# write-once after reset, so the prescaler (missing from ewm_config_t) is
# written right before EWM_Init(). EWM_Init() ungates ISP1CGC3 bit 0
# (sp28038.h) while the RM places the EWM gate at bit 1, so the clock is
# ungated with csp_sysctl_enable_peripheral() (sets both) first.
#
# The WWDT_EWM vector is shared with the WWDT: filters/wwdt.py emits the
# handler when the WWDT is part of the project, this module otherwise.
#

from __future__ import annotations

from csp.project import Project

from .common import (
    ConfigError,
    Function,
    Model,
    c_bool,
    cfg,
    cfg_bool,
    cfg_float,
    clock_enable,
    instances,
    irq_enabled,
    is_active,
)
from .ptim import fmt_time
from .sysctl import clock_hz
from .wwdt import shared_irq_handler

MAX_CMPH = 0xFE  # CMPH = 0xFF never times out (RM 26.4.2.4)


def ewm_settings(lpo_hz: float, timeout_s: float, window_s: float) -> tuple[int, int, int]:
    """(PSR, CMPL, CMPH) with the smallest prescaler (finest tick) that fits the timeout.

    A refresh is valid while CMPL < counter < CMPH (RM figure 26-1), so the
    refresh deadline is CMPH ticks and the earliest refresh CMPL + 1 ticks.
    """
    for psr in range(256):
        tick = (psr + 1) / lpo_hz
        cmph = int(round(timeout_s / tick))
        if cmph <= MAX_CMPH:
            break
    else:
        raise ConfigError(f"EWM: {fmt_time(timeout_s)} exceeds the maximum timeout "
                          f"({fmt_time(MAX_CMPH * 256 / lpo_hz)})")
    if cmph < 2:
        raise ConfigError(f"EWM: the timeout must be at least two LPO ticks ({fmt_time(2 / lpo_hz)})")
    error = abs(cmph * tick - timeout_s) / timeout_s
    if error > 0.02:
        raise ConfigError(f"EWM: {fmt_time(timeout_s)} is not reachable (closest {fmt_time(cmph * tick)})")
    cmpl = max(0, int(round(window_s / tick)) - 1) if window_s > 0 else 0
    if cmpl + 1 >= cmph:
        raise ConfigError(f"EWM: the earliest refresh ({fmt_time(window_s)}) must be at least one tick "
                          f"({fmt_time(tick)}) before the timeout ({fmt_time(cmph * tick)})")
    return psr, cmpl, cmph


def _model(project: Project, summary=None) -> Model:
    m = Model()
    if not instances(project, "EWM"):
        return m
    mode = str(cfg(project, "EWM.mode"))
    if mode == "disable":
        return m
    lpo = clock_hz(project, "lpo")
    psr, cmpl, cmph = ewm_settings(lpo, cfg_float(project, "EWM.timeout_ms") * 1e-3,
                                   cfg_float(project, "EWM.window_ms") * 1e-3)
    tick = (psr + 1) / lpo
    interrupt = cfg_bool(project, "EWM.interrupt")
    if interrupt and not irq_enabled(project, "WWDT_EWM"):
        raise ConfigError("EWM: the interrupt needs WWDT_EWM enabled in NVIC")
    use_input = mode == "in_out"

    m.defines += [
        f"#define CSP_EWM_PRESCALER ({psr}U) /* EWM clock = LPO / {psr + 1}: tick {fmt_time(tick)} */",
        f"#define CSP_EWM_COMPARE_LOW ({cmpl}U) /* "
        + (f"refresh not before {fmt_time((cmpl + 1) * tick)}" if cmpl else "no minimum refresh time") + " */",
        f"#define CSP_EWM_COMPARE_HIGH ({cmph}U) /* refresh within {fmt_time(cmph * tick)}, "
        f"EWM_OUT_b asserts after {fmt_time((cmph + 1) * tick)} */",
    ]
    body = [
        "ewm_config_t config;",
        "",
        "EWM_GetDefaultConfig(&config);",
        "config.enableEwm = true;",
        f"config.enableEwmInput = {c_bool(use_input)};",
        f"config.setInputAssertLogic = {c_bool(use_input and cfg(project, 'EWM.input_polarity') == 'high')};"
        + (" /* EWM_IN asserted when high */" if use_input and cfg(project, "EWM.input_polarity") == "high" else ""),
        f"config.enableInterrupt = {c_bool(interrupt)};",
        "config.compareLowValue = (uint8_t)CSP_EWM_COMPARE_LOW;",
        "config.compareHighValue = (uint8_t)CSP_EWM_COMPARE_HIGH;",
        "",
        "/* write-once registers: the prescaler is not part of ewm_config_t, program it before CTRL[EWMEN] */",
        "EWM->PSR = (uint8_t)CSP_EWM_PRESCALER; /* EWM_PRESC (offset 5) */",
        "EWM_Init(EWM, &config);",
    ]
    m.call(Function("csp_ewm_config", body, f"EWM: refresh within {fmt_time(cmph * tick)}", static=True))
    m.init[:0] = clock_enable("EWM")
    m.notes.append(f"call csp_ewm_refresh() within {fmt_time(cmph * tick)}"
                   + (f", not earlier than {fmt_time((cmpl + 1) * tick)} after the previous refresh" if cmpl else ""))
    m.functions.append(
        Function("csp_ewm_refresh", ["EWM_Refresh(EWM); /* 0xB4, 0x2C */"], "refresh (service) the EWM counter",
                 user_code=False))
    if interrupt:
        m.declarations.append("/* called from WWDT_EWM_IRQHandler when EWM_OUT_b asserts (weak, override it) */\n"
                              "void csp_ewm_callback(void);")
        m.globals += ["__attribute__((weak)) void csp_ewm_callback(void)", "{", "}"]
    if not is_active(project, "WWDT"):
        shared_irq_handler(project, m, False, interrupt)
    return m
