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
# @file        sci.py
#
# SCI1..6 through the vendor SCI driver (SCI_Init + SCI_config_t). The driver
# owns SCIx_IRQHandler (dispatches to the transactional handle), so interrupt
# mode creates the handle; polling mode leaves the vector disabled.
#

from __future__ import annotations

from csp.project import Project

from ..chipdata import clock
from .common import (
    ConfigError,
    Function,
    Model,
    c_bool,
    cfg,
    cfg_bool,
    cfg_int,
    enum_value,
    hz,
    instances,
    irq_enabled,
)
from .sysctl import clock_hz

PARITY = {"none": "sSCI_ParityDisabled", "even": "sSCI_ParityEven", "odd": "sSCI_ParityOdd"}
STOP = {"1": "sSCI_OneStopBit", "2": "sSCI_TwoStopBit"}
IDLE_TYPE = {"start": "sSCI_IdleTypeStartBit", "stop": "sSCI_IdleTypeStopBit"}
IDLE_CHARS = {str(1 << i): f"sSCI_IdleCharacter{1 << i}" for i in range(8)}
CLOCK_SOURCE = {"BUS": "kHAL_busClock", "IOSC8M": "kHAL_iosc8M", "XOSC": "kHAL_xosc16M", "BUS_UNGATED": "kHAL_ungatedBusClock"}
FIFO = {"SCI1": 8, "SCI2": 8, "SCI3": 8, "SCI4": 8, "SCI5": 1, "SCI6": 1}


def baud_settings(src_hz: float, baud: int) -> tuple[int, int, float]:
    """(osr, sbr, actual baud) chosen exactly like SCI_Init()."""
    src = int(src_hz)
    best = (0, 0, float("inf"), 0.0)
    for osr in range(4, 33):
        sbr = (src * 10 // (baud * osr) + 5) // 10
        sbr = max(1, min(sbr, 0x1FFF))
        actual = src // (osr * sbr)
        diff = abs(actual - baud)
        if diff <= best[2]:
            best = (osr, sbr, diff, actual)
    return best[0], best[1], best[3]


def _model(project: Project, summary=None) -> Model:
    m = Model()
    stdio = []
    for inst in instances(project, "SCI"):
        mode = str(cfg(project, f"{inst}.mode"))
        if mode == "disable":
            continue
        if inst == "SCI4" and mode in ("async", "tx", "hwfc"):
            raise ConfigError("SCI4 has no TX pin on this package (RM table 7-3)")
        low = inst.lower()
        baud = cfg_int(project, f"{inst}.baudrate")
        src = clock_hz(project, inst)
        if src <= 0:
            raise ConfigError(f"{inst}: clock source has no clock")
        osr, sbr, actual = baud_settings(src, baud)
        error = abs(actual - baud) / baud
        if error > 0.03:
            raise ConfigError(f"{inst}: {baud} bit/s is not reachable from {hz(src)} (closest {actual:.0f}, {error:.1%})")
        tx = mode in ("async", "tx", "hwfc")
        rx = mode in ("async", "rx", "hwfc")
        fifo = FIFO[inst]
        txw = cfg_int(project, f"{inst}.tx_watermark")
        rxw = cfg_int(project, f"{inst}.rx_watermark")
        if not (0 <= txw < fifo and 0 <= rxw < fifo):
            raise ConfigError(f"{inst}: FIFO watermarks must be below the FIFO size ({fifo})")
        source = str(cfg(project, f"SYSCTL.sci{inst[-1]}clksrc", clock.DEFAULTS[f"sci{inst[-1]}clksrc"]))

        m.defines += [
            f"#define CSP_{inst}_BAUDRATE ({baud}U) /* actual {actual:.0f} bit/s ({error:.2%}), OSR {osr}, SBR {sbr} */",
        ]
        body = [
            "SCI_config_t config;",
            "",
            "SCI_GetDefaultConfig(&config);",
            f"config.baudRate_Bps = CSP_{inst}_BAUDRATE;",
            f"config.parityMode = {enum_value(project, f'{inst}.parity', PARITY)};",
            f"config.stopBitCount = {enum_value(project, f'{inst}.stop_bits', STOP)};",
            f"config.isMsb = {c_bool(cfg(project, f'{inst}.bit_order') == 'msb')};",
            f"config.txFifoWatermark = {txw}U;",
            f"config.rxFifoWatermark = {rxw}U;",
            f"config.enableRxRTS = {c_bool(mode == 'hwfc')};",
            f"config.enableTxCTS = {c_bool(mode == 'hwfc')};",
            f"config.rxIdleType = {enum_value(project, f'{inst}.idle_type', IDLE_TYPE)};",
            f"config.rxIdleConfig = {enum_value(project, f'{inst}.idle_chars', IDLE_CHARS)};",
            f"config.loopMode = {c_bool(cfg_bool(project, f'{inst}.loopback'))};",
            f"config.enableTx = {c_bool(tx)};",
            f"config.enableRx = {c_bool(rx)};",
            f"config.clock_source = {CLOCK_SOURCE[source]}; /* must match SYSCTL SCICLKSEL ({source}) */",
            "",
            f"if (SCI_Init({inst}, &config, CSP_{inst}_CLOCK_HZ) != sStatus_Success)",
            "{",
            f"    csp_sci_error({inst});",
            "}",
        ]

        if str(cfg(project, f"{inst}.transfer")) == "interrupt":
            if not irq_enabled(project, inst):
                raise ConfigError(f"{inst}: interrupt transfer needs the {inst} vector enabled in NVIC")
            m.declarations += [
                f"extern SCI_handle_t csp_{low}_handle;",
                f"void csp_{low}_callback(SCI_TypeDef *base, SCI_handle_t *handle, sstat_t status, void *userData);",
            ]
            m.globals += [f"SCI_handle_t csp_{low}_handle;"]
            body += ["", f"SCI_TransferCreateHandle({inst}, &csp_{low}_handle, csp_{low}_callback, NULL);"]
            ring = cfg_int(project, f"{inst}.rx_ring_buffer")
            if ring and rx:
                m.globals += [f"static uint8_t csp_{low}_ring[{ring}U];"]
                body += [f"SCI_TransferStartRingBuffer({inst}, &csp_{low}_handle, csp_{low}_ring, sizeof(csp_{low}_ring));"]
            m.globals += [
                f"__attribute__((weak)) void csp_{low}_callback(SCI_TypeDef *base, SCI_handle_t *handle, sstat_t status, void *userData)",
                "{",
                "    (void)base;",
                "    (void)handle;",
                "    (void)status;",
                "    (void)userData;",
                "}",
            ]
        elif irq_enabled(project, inst):
            raise ConfigError(
                f"{inst}: the vendor driver owns {inst}_IRQHandler and needs a transfer handle; "
                "select the interrupt transfer mode or disable the vector in NVIC"
            )

        m.call(Function(f"csp_{low}_init", body, f"{inst}: {baud} bit/s, {mode}", static=True))
        if cfg_bool(project, f"{inst}.stdio"):
            stdio.append(inst)

    if m.functions:
        m.declarations.append("/* called when SCI_Init() rejects the configuration (weak, override it) */\n"
                              "void csp_sci_error(SCI_TypeDef *base);")
        m.globals += ["__attribute__((weak)) void csp_sci_error(SCI_TypeDef *base)", "{", "    (void)base;", "}"]

    if len(stdio) > 1:
        raise ConfigError(f"only one SCI can retarget stdio ({', '.join(stdio)})")
    if stdio:
        inst = stdio[0]
        m.notes.append(f"printf/scanf are retargeted to {inst}")
        m.globals += [
            "",
            "#include <stdio.h>",
            "#if defined(__GNUC__) && !defined(__ARMCC_VERSION)",
            "int _write(int file, char *ptr, int len);",
            "int _read(int file, char *ptr, int len);",
            "",
            "int _write(int file, char *ptr, int len)",
            "{",
            "    (void)file;",
            f"    (void)SCI_WriteBlocking({inst}, (const uint8_t *)ptr, (size_t)len);",
            "    return len;",
            "}",
            "",
            "int _read(int file, char *ptr, int len)",
            "{",
            "    (void)file;",
            "    if (len <= 0)",
            "    {",
            "        return 0;",
            "    }",
            f"    (void)SCI_ReadBlocking({inst}, (uint8_t *)ptr, 1U);",
            "    return 1;",
            "}",
            "#else",
            "int fputc(int ch, FILE *f)",
            "{",
            "    uint8_t c = (uint8_t)ch;",
            "    (void)f;",
            f"    (void)SCI_WriteBlocking({inst}, &c, 1U);",
            "    return ch;",
            "}",
            "",
            "int fgetc(FILE *f)",
            "{",
            "    uint8_t c = 0U;",
            "    (void)f;",
            f"    (void)SCI_ReadBlocking({inst}, &c, 1U);",
            "    return (int)c;",
            "}",
            "#endif",
        ]
    return m
