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
# @file        spi.py
#
# SPI1..4 through the vendor DSPI style driver (SPI_MasterInit / SPI_SlaveInit,
# RM chapter 19). The module runs from the bus clock (RM 19.1.1). The vendor
# driver owns SPIx_IRQHandler (SPI_CommonIRQHandler dispatches to the handle
# registered by SPI_Master/SlaveCreateHandle), so interrupt mode creates the
# handle with a weak callback and polling mode leaves the vector disabled.
# DMA (spi_dma.c) needs three DMA channel handles of the DMA module and is not
# generated here.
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
    cfg_int,
    clock_enable,
    enum_value,
    hz,
    instances,
    irq_enabled,
)
from .gpio import pin_uses
from .sysctl import clock_hz

MASTER_MODES = ("master", "master_tx", "master_rx")
SLAVE_MODES = ("slave", "slave_tx", "slave_rx")
MODE_TEXT = {
    "master": "full-duplex master",
    "master_tx": "transmit-only master",
    "master_rx": "receive-only master",
    "slave": "full-duplex slave",
    "slave_tx": "transmit-only slave",
    "slave_rx": "receive-only slave",
}
# pin signals every mode needs (CS0 is the slave select input of a slave)
MODE_SIGNALS = {
    "master": ("CLK", "SOUT", "SIN"),
    "master_tx": ("CLK", "SOUT"),
    "master_rx": ("CLK", "SIN"),
    "slave": ("CLK", "SOUT", "SIN", "CS0"),
    "slave_tx": ("CLK", "SOUT", "CS0"),
    "slave_rx": ("CLK", "SIN", "CS0"),
}
CHIP_SELECTS = {"SPI1": 4, "SPI2": 1, "SPI3": 1, "SPI4": 1}  # RM table 19-3
CPOL = {"low": "sSPI_ClockPolarityActiveHigh", "high": "sSPI_ClockPolarityActiveLow"}
CPHA = {"first": "sSPI_ClockPhaseFirstEdge", "second": "sSPI_ClockPhaseSecondEdge"}
DIRECTION = {"msb": "sSPI_MsbFirst", "lsb": "sSPI_LsbFirst"}
SAMPLE_POINT = {"0": "sSPI_SckToSin0Clock", "1": "sSPI_SckToSin1Clock", "2": "sSPI_SckToSin2Clock"}

# CLKTAR encodings (RM 19.6.3, same tables as spi.c)
BAUD_PRESCALER = (2, 3, 5, 7)
BAUD_SCALER = (2, 4, 6, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096, 8192, 16384, 32768)
DELAY_PRESCALER = (1, 3, 5, 7)
DELAY_SCALER = tuple(2 << i for i in range(16))
U32 = 0xFFFFFFFF


def baud_settings(src_hz: float, baud: int) -> tuple[int, int, int, int]:
    """(BRP index, BR index, DBR, actual bit/s) chosen exactly like SPI_MasterSetBaudRate().

    The driver takes the fastest setting that does not exceed ``baud``; the
    actual rate is 0 when even the slowest setting is too fast.
    """
    src = int(src_hz)
    best = (0, 0, 1, 0)
    min_diff = U32
    for p, prescaler in enumerate(BAUD_PRESCALER):
        for s, scaler in enumerate(BAUD_SCALER):
            for dbr in (1, 2):
                real = ((src * dbr) & U32) // (prescaler * scaler)
                if baud >= real and min_diff > baud - real:
                    min_diff = baud - real
                    best = (p, s, dbr, real)
    return best


def delay_settings(src_hz: float, delay_ns: int) -> tuple[int, int, float]:
    """(prescaler index, scaler index, actual ns) chosen like SPI_MasterSetDelayTimes()."""
    src = int(src_hz)
    if (1000000000 // src) * 2 >= delay_ns:
        p, s = 0, 0
    else:
        p, s = 3, 15
        min_diff = U32
        for pi, prescaler in enumerate(DELAY_PRESCALER):
            for si, scaler in enumerate(DELAY_SCALER):
                real = (((4000000000 // src) * prescaler * scaler) & U32) // 4
                if real >= delay_ns and min_diff > real - delay_ns:
                    min_diff = real - delay_ns
                    p, s = pi, si
    return p, s, DELAY_PRESCALER[p] * DELAY_SCALER[s] * 1e9 / src_hz


def max_delay_ns(src_hz: float) -> int:
    return int(DELAY_PRESCALER[-1] * DELAY_SCALER[-1] * 1e9 / src_hz)


def _check_pins(project: Project, inst: str, signals: list[str]) -> None:
    assigned = {use.function for use in pin_uses(project)}
    missing = [f"{inst}:{s}" for s in signals if f"{inst}:{s}" not in assigned]
    if missing:
        raise ConfigError(f"{inst}: no pin assigned to {', '.join(missing)}")


def _master(project: Project, m: Model, inst: str, mode: str, bus: float) -> tuple[list[str], str]:
    """Body of the master init function and the transfer flags."""
    if bus < 1e6:
        raise ConfigError(f"{inst}: the bus clock ({hz(bus)}) is too slow for the SPI driver timing maths (>= 1 MHz)")
    baud = cfg_int(project, f"{inst}.baudrate")
    if baud <= 0:
        raise ConfigError(f"{inst}: baud rate must be positive")
    p, s, dbr, actual = baud_settings(bus, baud)
    if actual == 0:
        slowest = int(bus) // (BAUD_PRESCALER[-1] * BAUD_SCALER[-1])
        raise ConfigError(f"{inst}: {baud} bit/s is below the slowest SCK ({slowest} bit/s from the {hz(bus)} bus clock)")
    m.defines.append(
        f"#define CSP_{inst}_BAUDRATE ({baud}U) /* actual {actual} bit/s: bus {hz(bus)} / PBR {BAUD_PRESCALER[p]} "
        f"/ BR {BAUD_SCALER[s]} * {dbr} */"
    )

    delays = []
    for name, field in (("pcs_to_sck_ns", "pcsToSckDelayInNanoSec"), ("sck_to_pcs_ns", "lastSckToPcsDelayInNanoSec"),
                        ("frame_delay_ns", "betweenTransferDelayInNanoSec")):
        ns = cfg_int(project, f"{inst}.{name}")
        limit = max_delay_ns(bus)
        if not 0 <= ns <= limit:
            raise ConfigError(f"{inst}: {name} {ns} ns is outside 0..{limit} ns at the {hz(bus)} bus clock")
        _p, _s, real = delay_settings(bus, ns)
        delays.append(f"config.ctarConfig.{field} = {ns}U; /* {real:.0f} ns */")

    count = CHIP_SELECTS[inst]
    cs_pins = [i for i in range(count) if str(cfg(project, f"{inst}.cs{i}")) == "enable"]
    select = str(cfg(project, f"{inst}.cs_select")) if count > 1 else "cs0"
    if select not in {f"cs{i}" for i in range(count)}:
        raise ConfigError(f"{inst}: chip select {select} does not exist (CS0..CS{count - 1})")
    pcs = int(select[2:])
    if cs_pins and pcs not in cs_pins:
        raise ConfigError(f"{inst}: the transfers use CS{pcs} but its pin is disabled")
    _check_pins(project, inst, list(MODE_SIGNALS[mode]) + [f"CS{i}" for i in cs_pins])
    active_low = str(cfg(project, f"{inst}.cs_polarity")) == "low"
    cpha = str(cfg(project, f"{inst}.cpha"))
    modified = cfg_bool(project, f"{inst}.modified_format")
    sample = enum_value(project, f"{inst}.sample_point", SAMPLE_POINT) if modified and cpha == "first" else SAMPLE_POINT["0"]

    body = [
        "spi_master_config_t config;",
        "",
        *clock_enable(inst),
        "SPI_MasterGetDefaultConfig(&config);",
        "config.whichCtar = sSPI_Ctar0;",
        f"config.ctarConfig.baudRate = CSP_{inst}_BAUDRATE;",
        f"config.ctarConfig.bitsPerFrame = CSP_{inst}_FRAME_SIZE;",
        f"config.ctarConfig.cpol = {enum_value(project, f'{inst}.cpol', CPOL)};",
        f"config.ctarConfig.cpha = {enum_value(project, f'{inst}.cpha', CPHA)};",
        f"config.ctarConfig.direction = {enum_value(project, f'{inst}.bit_order', DIRECTION)};",
        *delays,
        f"config.whichPcs = sSPI_Pcs{pcs};",
        f"config.pcsActiveHighOrLow = {'sSPI_PcsActiveLow' if active_low else 'sSPI_PcsActiveHigh'};",
        f"config.enableContinuousSCK = {c_bool(cpha == 'second' and cfg_bool(project, f'{inst}.continuous_sck'))};",
        f"config.enableRxFifoOverWrite = {c_bool(cfg_bool(project, f'{inst}.rx_overwrite'))};",
        f"config.enableModifiedTimingFormat = {c_bool(modified)};",
        f"config.samplePoint = {sample};",
        f"SPI_MasterInit({inst}, &config, CSP_BUS_CLOCK_HZ);",
    ]
    extra = []
    if len(cs_pins) > 1:
        # SPI_MasterInit() sets the polarity of config.whichPcs only
        mask = " | ".join(f"sSPI_Pcs{i}ActiveLow" for i in cs_pins) if active_low else "0U"
        extra.append(f"SPI_SetAllPcsPolarity({inst}, {mask}); /* CS{', CS'.join(map(str, cs_pins))} */")
    if cfg_bool(project, f"{inst}.debug_freeze"):
        extra.append(f"{inst}->MCFGR |= SPI_MCFGR_FRZ_MASK; /* stop at the next frame boundary in debug halt */")
    if extra:
        body += ["", "/* MCFGR may only change while the module is halted (RM 19.6.1) */", f"SPI_StopTransfer({inst});",
                 *extra, f"SPI_StartTransfer({inst});"]

    flags = ["sSPI_MasterCtar0", f"sSPI_MasterPcs{pcs}"]
    if cfg_bool(project, f"{inst}.cs_continuous"):
        flags.append("sSPI_MasterPcsContinuous")
    return body, " | ".join(f"(uint32_t){f}" for f in flags)


def _slave(project: Project, inst: str, mode: str) -> tuple[list[str], str]:
    _check_pins(project, inst, list(MODE_SIGNALS[mode]))
    body = [
        "spi_slave_config_t config;",
        "",
        *clock_enable(inst),
        "SPI_SlaveGetDefaultConfig(&config);",
        "config.whichCtar = sSPI_Ctar0;",
        f"config.ctarConfig.bitsPerFrame = CSP_{inst}_FRAME_SIZE;",
        f"config.ctarConfig.cpol = {enum_value(project, f'{inst}.cpol', CPOL)};",
        f"config.ctarConfig.cpha = {enum_value(project, f'{inst}.cpha', CPHA)};",
        "config.enableContinuousSCK = false;",
        f"config.enableRxFifoOverWrite = {c_bool(cfg_bool(project, f'{inst}.rx_overwrite'))};",
        f"config.enableModifiedTimingFormat = {c_bool(cfg_bool(project, f'{inst}.modified_format'))};",
        "config.samplePoint = sSPI_SckToSin0Clock;",
        f"SPI_SlaveInit({inst}, &config); /* MSB first, slave select CS0 active low */",
    ]
    if cfg_bool(project, f"{inst}.debug_freeze"):
        body += ["", "/* MCFGR may only change while the module is halted (RM 19.6.1) */", f"SPI_StopTransfer({inst});",
                 f"{inst}->MCFGR |= SPI_MCFGR_FRZ_MASK; /* stop at the next frame boundary in debug halt */",
                 f"SPI_StartTransfer({inst});"]
    return body, "(uint32_t)sSPI_SlaveCtar0"


def _model(project: Project, summary=None) -> Model:
    m = Model(includes=["spi.h"])
    for inst in instances(project, "SPI"):
        mode = str(cfg(project, f"{inst}.mode"))
        if mode == "disable":
            continue
        if mode not in MODE_TEXT:
            raise ConfigError(f"{inst}: unknown mode {mode!r}")
        low = inst.lower()
        master = mode in MASTER_MODES
        frame = cfg_int(project, f"{inst}.frame_size")
        if not 4 <= frame <= 16:
            raise ConfigError(f"{inst}: frame size {frame} is outside 4..16 bits (RM 19.6.3)")
        m.defines.append(f"#define CSP_{inst}_FRAME_SIZE ({frame}U) /* bits per frame */")

        if master:
            bus = clock_hz(project, "bus")
            body, flags = _master(project, m, inst, mode, bus)
            brief = f"{inst}: {MODE_TEXT[mode]}, {cfg_int(project, f'{inst}.baudrate')} bit/s, {frame} bit frames"
        else:
            body, flags = _slave(project, inst, mode)
            brief = f"{inst}: {MODE_TEXT[mode]}, {frame} bit frames"
        m.defines.append(f"#define CSP_{inst}_TRANSFER_FLAGS ({flags}) /* spi_transfer_t.configFlags */")

        role = "master" if master else "slave"
        if str(cfg(project, f"{inst}.transfer")) == "interrupt":
            if not irq_enabled(project, inst):
                raise ConfigError(f"{inst}: interrupt transfer needs the {inst} vector enabled in NVIC")
            if not master and frame > 8:
                raise ConfigError(
                    f"{inst}: the vendor slave interrupt driver (SPI_SlaveHandleInterrupt) only handles frames up to "
                    "8 bits; use polling or a smaller frame size"
                )
            handle = f"spi_{role}_handle_t"
            m.declarations += [
                f"/* {inst}: SPI_{role.capitalize()}TransferNonBlocking({inst}, &csp_{low}_handle, &transfer) */",
                f"extern {handle} csp_{low}_handle;",
                f"/* called by the driver when a {inst} transfer completes (weak, override it) */",
                f"void csp_{low}_callback(SPI_Type *base, {handle} *handle, sstat_t status, void *userData);",
            ]
            m.globals += [
                f"{handle} csp_{low}_handle;",
                "",
                f"__attribute__((weak)) void csp_{low}_callback(SPI_Type *base, {handle} *handle, sstat_t status, void *userData)",
                "{",
                "    (void)base;",
                "    (void)handle;",
                "    (void)status;",
                "    (void)userData;",
                "}",
                "",
            ]
            body += ["", f"SPI_{role.capitalize()}CreateHandle({inst}, &csp_{low}_handle, csp_{low}_callback, NULL);"]
        elif irq_enabled(project, inst):
            raise ConfigError(
                f"{inst}: the vendor driver owns {inst}_IRQHandler and needs a transfer handle; "
                "select the interrupt transfer mode or disable the vector in NVIC"
            )
        m.call(Function(f"csp_{low}_init", body, brief, static=True))

    if m.functions:
        m.notes.append("SPIx_IRQHandler are implemented by the vendor driver (spi.c)")
    return m
