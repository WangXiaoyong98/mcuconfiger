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
# @file        dma.py
#
# eDMA (16 channels) + DMAMUX through the vendor dma.h API (RM chapter 10):
# DMA_Init() for CR, DCHPRIn for fixed priority arbitration, one transfer
# control descriptor per channel (DMA_TcdSetTransferConfig() + SLAST /
# DLASTSGA, minor loop offset, modulo, bandwidth, channel links, interrupts)
# and the DMAMUX request source / PTIM periodic trigger.
#
# DMA0..15_IRQHandler belong to dma.c: they call DMA_HandleIRQ() with the
# handle registered by DMA_CreateHandle() (a NULL handle faults), so a handle
# and a weak csp_dma_chN_callback() are generated for every channel whose
# vector is enabled in NVIC. DMA_Error_IRQHandler is not in the driver and is
# generated here. dmamux.h is not included: it redefines the DMAMUX_* inline
# functions of dma.h (and DMAMUX_Init() is empty).
#
# Request keys are shared with csp/tools/database/sp28038/ip_dma.py.
#

from __future__ import annotations

import re
from typing import TYPE_CHECKING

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
    irq_enabled,
    irq_handler,
)

if TYPE_CHECKING:  # pragma: no cover
    from csp.project import Project

CHANNELS = 16
PERIODIC_CHANNELS = 4  # PTIM channel n triggers DMAMUX channel n (n = 0..3)

# request key -> (sp28038.h dma_request_source_t enumerator, DMAMUX source number, RM table 10-11)
REQUEST: dict[str, tuple[str, int]] = {
    "sci1_sci4_rx": ("sDmaRequestMuxSCI1SCI4Rx", 1),
    "sci1_sci4_tx": ("sDmaRequestMuxSCI1SCI4Tx", 2),
    "sci2_sci5_rx": ("sDmaRequestMuxSCI2SCI5Rx", 3),
    "sci2_sci5_tx": ("sDmaRequestMuxSCI2SCI5Tx", 4),
    "sci3_sci6_rx": ("sDmaRequestMuxSCI3SCI6Rx", 5),
    "sci3_sci6_tx": ("sDmaRequestMuxSCI4SCI6Tx", 6),  # sp28038.h typo: source 6 is SCI3 / SCI6 TX
    "spi1_rx": ("sDmaRequestMuxSPI1Rx", 7),
    "spi1_tx": ("sDmaRequestMuxSPI1Tx", 8),
    "spi2_rx": ("sDmaRequestMuxSPI2Rx", 9),
    "spi2_tx": ("sDmaRequestMuxSPI2Tx", 10),
    "spi3_rx": ("sDmaRequestMuxSPI3Rx", 11),
    "spi3_tx": ("sDmaRequestMuxSPI3Tx", 12),
    **{f"xint{i}": (f"sDmaRequestMuxXINT{i}", 14 + i) for i in range(1, 6)},
    **{
        f"adc{x.lower()}_{e}": (f"sDmaRequestMuxADC{x}{e.upper()}", base + k)
        for x, base in (("A", 20), ("B", 25), ("C", 30))
        for k, e in enumerate(("int1", "int2", "int3", "int4", "evt"))
    },
    "porta": ("sDmaRequestMuxPORTA", 35),
    "portb": ("sDmaRequestMuxPORTB", 36),
    "spi4_rx": ("sDmaRequestMuxSPI4Rx", 38),
    "spi4_tx": ("sDmaRequestMuxSPI4Tx", 39),
}
ALWAYS_ON = (("sDmaRequestMuxAlwaysOn62", 62), ("sDmaRequestMuxAlwaysOn63", 63))
SPECIAL_REQUESTS = ("software", "always")

# transfer size key -> (bytes, DMA_transfer_size_t)
SIZE: dict[str, tuple[int, str]] = {
    "1": (1, "DMA_TransSize1Bytes"),
    "2": (2, "DMA_TransSize2Bytes"),
    "4": (4, "DMA_TransSize4Bytes"),
    "16": (16, "DMA_TransSize16Bytes"),
    "32": (32, "DMA_TransSize32Bytes"),
}
STEPS = ("increment", "fixed", "decrement", "custom")
BANDWIDTH = {"none": 0, "stall4": 2, "stall8": 3}  # TCD.CSR.BWC
LINKS = {"none": None, **{f"ch{n}": n for n in range(CHANNELS)}}
MINOR_OFFSET = {"none": (False, False), "src": (True, False), "dst": (False, True), "both": (True, True)}
LOOPS = ("single", "circular")

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\Z")
_NUMBER = re.compile(r"(0[xX][0-9a-fA-F]+|[1-9][0-9]*|0)[uUlL]*\Z")
_FORBIDDEN = (";", "{", "}", "\n", "\r", "/*", "*/", "//", "#", '"', "'", "\\")
_KEYWORDS = frozenset(
    "auto break case char const continue default do double else enum extern float for goto if inline int long "
    "register restrict return short signed sizeof static struct switch typedef union unsigned void volatile while "
    "_Bool".split()
)


def _ch(n: int, name: str) -> str:
    return f"DMA.ch{n}_{name}"


def enabled_channels(project: "Project") -> list[int]:
    if str(cfg(project, "DMA.mode")) == "disable":
        return []
    return [n for n in range(CHANNELS) if cfg_bool(project, _ch(n, "enable"))]


def _address(n: int, side: str, text: str) -> tuple[str, int | None]:
    """Validate an address expression; returns (expression, numeric value or None)."""
    what = "source" if side == "src" else "destination"
    expr = str(text or "").strip()
    if not expr:
        raise ConfigError(f"channel {n}: enter the {what} address (C expression, e.g. &SCI1->SCIDATA or a buffer)")
    if any(token in expr for token in _FORBIDDEN):
        raise ConfigError(f"channel {n}: the {what} address must be a single C expression (got: {expr})")
    if _IDENT.match(expr) and expr in _KEYWORDS:
        raise ConfigError(f"channel {n}: {expr} is not a valid {what} address")
    value = None
    if _NUMBER.match(expr):
        value = int(expr.rstrip("uUlL"), 0)
        if value > 0xFFFFFFFF:
            raise ConfigError(f"channel {n}: {what} address {expr} does not fit in 32 bit")
    return expr, value


def _side(project: "Project", n: int, side: str, nbytes: int, major: int, mloff: int | None) -> dict:
    """Address, size, offset and last adjustment of one side of channel ``n``."""
    expr, value = _address(n, side, cfg(project, _ch(n, side)))
    size, size_enum = enum_value(project, _ch(n, f"{side}_size"), SIZE)
    step = str(cfg(project, _ch(n, f"{side}_step")))
    if step not in STEPS:
        raise ConfigError(f"channel {n}: unsupported {side} step {step}")
    if step == "increment":
        offset = size
    elif step == "decrement":
        offset = -size
    elif step == "fixed":
        offset = 0
    else:
        offset = cfg_int(project, _ch(n, f"{side}_offset"))
        if not -32768 <= offset <= 32767:
            raise ConfigError(f"channel {n}: {side} offset {offset} does not fit in 16 bit")
    modulo = cfg_int(project, _ch(n, f"{side}_modulo"))
    if not 0 <= modulo <= 31:
        raise ConfigError(f"channel {n}: {side} modulo {modulo} out of range 0..31")
    if value is not None:
        if value % size:
            raise ConfigError(f"channel {n}: {side} address {expr} is not aligned to the {size} byte transfer size")
        if modulo and value % (1 << modulo):
            raise ConfigError(f"channel {n}: {side} address {expr} is not aligned to the 2^{modulo} byte modulo range")
    advance = major * (nbytes // size) * offset + (major - 1) * (mloff or 0)
    restore = cfg_bool(project, _ch(n, f"{side}_restore"))
    last = -advance if restore and not modulo else 0
    return {
        "expr": expr, "value": value, "size": size, "enum": size_enum, "step": step, "offset": offset,
        "modulo": modulo, "last": last, "restore": restore, "buffer": cfg_bool(project, _ch(n, f"{side}_buffer")),
    }


def _buffer(n: int, side: str, info: dict, nbytes: int, major: int, mloff: int | None) -> tuple[str, str, int, int]:
    """(name, C element type, element count, alignment) of a generated buffer."""
    what = "source" if side == "src" else "destination"
    name, size, modulo = info["expr"], info["size"], info["modulo"]
    if not _IDENT.match(name):
        raise ConfigError(f"channel {n}: Define {what} buffer needs a plain identifier as {what} address "
                          f"(got: {name})")
    if mloff is not None:
        raise ConfigError(f"channel {n}: cannot size the {what} buffer with a minor loop offset; declare {name} in a "
                          "user code section instead")
    if modulo:
        span = 1 << modulo
        if span < size:
            raise ConfigError(f"channel {n}: {what} modulo 2^{modulo} is smaller than the {size} byte transfer size")
    elif info["step"] == "increment":
        if not info["restore"]:
            raise ConfigError(f"channel {n}: a generated {what} buffer needs the {what} address restore after the "
                              "major loop (or a modulo); otherwise the next major loop runs past its end")
        span = major * nbytes
    elif info["step"] == "fixed":
        span = size
    else:
        raise ConfigError(f"channel {n}: Define {what} buffer supports increment or fixed steps only; declare "
                          f"{name} in a user code section instead")
    ctype = {1: "uint8_t", 2: "uint16_t"}.get(size, "uint32_t")
    elem = min(size, 4)
    align = max(size, 1 << modulo if modulo else 1)
    return name, ctype, -(-span // elem), align


def _channel(project: "Project", m: Model, n: int, enabled: set[int], buffers: dict, sources: dict,
             always: list[int]) -> tuple[list[str], str]:
    """Body of csp_dma_chN_init() and the request key of channel ``n``."""
    nbytes = cfg_int(project, _ch(n, "minor_bytes"))
    major = cfg_int(project, _ch(n, "major_count"))
    if not 1 <= major <= 32767:
        raise ConfigError(f"channel {n}: major loop count {major} out of range 1..32767")
    apply = str(cfg(project, _ch(n, "minor_offset_apply")))
    if apply not in MINOR_OFFSET:
        raise ConfigError(f"channel {n}: unsupported minor loop offset mode {apply}")
    src_mloe, dst_mloe = MINOR_OFFSET[apply]
    mloff = cfg_int(project, _ch(n, "minor_offset")) if apply != "none" else 0
    if not -524288 <= mloff <= 524287:
        raise ConfigError(f"channel {n}: minor loop offset {mloff} does not fit in 20 bit")
    if not 1 <= nbytes <= (1023 if apply != "none" else 0x3FFFFFFF):
        limit = "1..1023 with a minor loop offset" if apply != "none" else "1..0x3FFFFFFF"
        raise ConfigError(f"channel {n}: bytes per request {nbytes} out of range {limit}")
    src = _side(project, n, "src", nbytes, major, mloff if src_mloe else None)
    dst = _side(project, n, "dst", nbytes, major, mloff if dst_mloe else None)
    if nbytes % max(src["size"], dst["size"]):
        raise ConfigError(f"channel {n}: bytes per request ({nbytes}) must be a multiple of the source ({src['size']}) "
                          f"and destination ({dst['size']}) transfer sizes")

    minor_link = enum_value(project, _ch(n, "minor_link"), LINKS)
    major_link = enum_value(project, _ch(n, "major_link"), LINKS)
    for kind, link in (("minor", minor_link), ("major", major_link)):
        if link is not None and link not in enabled:
            raise ConfigError(f"channel {n}: {kind} loop link to channel {link}, which is not enabled")
    if minor_link is not None and major > 511:
        raise ConfigError(f"channel {n}: minor loop linking leaves 9 bit for the major loop count (max 511, got {major})")

    loop = str(cfg(project, _ch(n, "loop")))
    if loop not in LOOPS:
        raise ConfigError(f"channel {n}: unsupported operation {loop}")
    int_major = cfg_bool(project, _ch(n, "int_major"))
    int_half = cfg_bool(project, _ch(n, "int_half"))
    int_error = cfg_bool(project, _ch(n, "int_error"))
    vector = irq_enabled(project, f"DMA{n}")
    if (int_major or int_half) and not vector:
        raise ConfigError(f"channel {n}: the transfer interrupt needs the DMA{n} vector enabled in NVIC")
    if int_half and major < 2:
        raise ConfigError(f"channel {n}: the half interrupt needs a major loop count of at least 2 (RM: use the "
                          "major interrupt with BITER = 1)")
    if int_error and not irq_enabled(project, "DMA_Error"):
        raise ConfigError(f"channel {n}: the error interrupt needs the DMA_Error vector enabled in NVIC")

    request = str(cfg(project, _ch(n, "request")))
    if request not in REQUEST and request not in SPECIAL_REQUESTS:
        raise ConfigError(f"channel {n}: unsupported request source {request}")
    periodic = n < PERIODIC_CHANNELS and cfg_bool(project, _ch(n, "periodic"))
    if periodic and request == "software":
        raise ConfigError(f"channel {n}: the PTIM periodic trigger gates a DMAMUX source; select one (e.g. always "
                          "enabled) instead of software")
    if request == "always":
        if len(always) >= len(ALWAYS_ON):
            raise ConfigError(f"channel {n}: only {len(ALWAYS_ON)} channels can use an always enabled DMAMUX slot "
                              f"(channels {', '.join(map(str, always))} already do)")
        source, number = ALWAYS_ON[len(always)]
        always.append(n)
    elif request in REQUEST:
        source, number = REQUEST[request]
        if number in sources:
            raise ConfigError(f"channel {n}: DMAMUX source {number} ({request}) is already routed to channel "
                              f"{sources[number]}; a source may be selected by one channel only (RM 10.2)")
        sources[number] = n
    else:
        source, number = "sDmaRequestMuxDisable", 0

    for side, info, mloe in (("src", src, src_mloe), ("dst", dst, dst_mloe)):
        if info["buffer"]:
            name, ctype, count, align = _buffer(n, side, info, nbytes, major, mloff if mloe else None)
            previous = buffers.get(name)
            if previous is not None and previous[0] != ctype:
                raise ConfigError(f"buffer {name} is defined as {previous[0]} and {ctype} (different transfer sizes)")
            if previous is not None:
                count, align = max(count, previous[1]), max(align, previous[2])
            buffers[name] = (ctype, count, align)
        elif info["value"] is None and _IDENT.match(info["expr"]):
            m.notes.append(f"channel {n}: '{info['expr']}' must be declared in a user code section of this file")

    body = [f"/* {request} request, {nbytes} byte(s) x {major}, {loop} */", f"DMAMUX_DisableChannel(DMAMUX, {n}U);"]
    if vector:
        low = f"csp_dma_ch{n}"
        m.declarations += [
            f"extern DMA_handle_t {low}_handle;",
            f"/* called from the vendor DMA{n}_IRQHandler (weak, override it) */\n"
            f"void {low}_callback(DMA_handle_t *handle, void *userData, bool transferDone, uint32_t tcds);",
        ]
        m.globals += [
            f"DMA_handle_t {low}_handle;",
            f"__attribute__((weak)) void {low}_callback(DMA_handle_t *handle, void *userData, bool transferDone, "
            "uint32_t tcds)",
            "{",
            "    (void)handle;",
            "    (void)userData;",
            "    (void)transferDone;",
            "    (void)tcds;",
            "}",
        ]
        body += [
            f"DMA_CreateHandle(&{low}_handle, DMA, {n}U); /* the vendor DMA{n}_IRQHandler needs it */",
            f"NVIC_DisableIRQ(DMA{n}_IRQn); /* DMA_CreateHandle() enabled it; csp_nvic_init() sets the priority */",
            f"DMA_SetCallback(&{low}_handle, {low}_callback, NULL);",
        ]
    body += [
        f"DMA_ResetChannel(DMA, {n}U);",
        "",
        "{",
        "    const DMA_transfer_config_t transfer = {",
        f"        .srcAddr = (uint32_t)({src['expr']}),",
        f"        .destAddr = (uint32_t)({dst['expr']}),",
        f"        .srcTransferSize = {src['enum']},",
        f"        .destTransferSize = {dst['enum']},",
        f"        .srcOffset = {src['offset']}, /* {src['step']} */",
        f"        .destOffset = {dst['offset']}, /* {dst['step']} */",
        f"        .minorLoopBytes = {nbytes}U,",
        f"        .majorLoopCounts = {major}U,",
        "    };",
        f"    DMA_TcdSetTransferConfig((DMA_tcd_t *)(uint32_t)&DMA->TCD[{n}], &transfer, NULL);",
        "}",
    ]
    if src["last"]:
        body.append(f"DMA->TCD[{n}].SLAST = {src['last']}; /* restore the source address after the major loop */")
    if dst["last"]:
        body.append(f"DMA->TCD[{n}].DLAST_SGA = {dst['last']}; /* restore the destination address after the major "
                    "loop */")
    if apply != "none":
        body += [
            "{",
            "    const DMA_minor_offset_config_t offset = {",
            f"        .enableSrcMinorOffset = {c_bool(src_mloe)},",
            f"        .enableDestMinorOffset = {c_bool(dst_mloe)},",
            f"        .minorOffset = (uint32_t)({mloff}), /* MLOFF, signed 20 bit */",
            "    };",
            f"    DMA_SetMinorOffsetConfig(DMA, {n}U, &offset);",
            "}",
        ]
    if src["modulo"] or dst["modulo"]:
        body.append(f"DMA_SetModulo(DMA, {n}U, {src['modulo']}U, {dst['modulo']}U); /* SMOD, DMOD */")
    bandwidth = enum_value(project, _ch(n, "bandwidth"), BANDWIDTH)
    if bandwidth:
        body.append(f"DMA_SetBandWidth(DMA, {n}U, {bandwidth}U); /* BWC: stall {4 if bandwidth == 2 else 8} cycles */")
    if minor_link is not None:
        body.append(f"DMA_SetChannelLink(DMA, {n}U, DMAMinorLink, {minor_link}U);")
    if major_link is not None:
        body.append(f"DMA_SetChannelLink(DMA, {n}U, DMAMajorLink, {major_link}U);")
    if loop == "single":
        body.append(f"DMA_EnableAutoStopRequest(DMA, {n}U, true); /* DREQ: request disabled when the major loop is "
                    "done */")
    else:
        body.append(f"DMA_EnableAutoStopRequest(DMA, {n}U, false); /* circular: the request stays enabled */")
    mask = [flag for flag, on in (("DMA_MajorInterruptEnable", int_major), ("DMA_HalfInterruptEnable", int_half),
                                  ("DMA_ErrorInterruptEnable", int_error)) if on]
    if mask:
        body.append(f"DMA_EnableChannelInterrupts(DMA, {n}U, {' | '.join(mask)});")
    if request == "software":
        body.append(f"DMAMUX_SetSource(DMAMUX, {n}U, {source}); /* software request: DMAMUX channel stays off */")
    else:
        body.append(f"DMAMUX_SetSource(DMAMUX, {n}U, {source}); /* DMAMUX source {number} */")
        if periodic:
            body.append(f"DMAMUX_EnablePeriodTrigger(DMAMUX, {n}U); /* gated by PTIM channel {n} */")
        body.append(f"DMAMUX_EnableChannel(DMAMUX, {n}U);")
    return body, request


def _priorities(project: "Project", enabled: list[int]) -> list[str]:
    """DCHPRIn of all 16 channels (unique for fixed arbitration), empty when the reset values fit."""
    if str(cfg(project, "DMA.arbitration")) == "round_robin":
        return []
    config: dict[int, tuple[bool, bool, int]] = {}
    owner: dict[int, int] = {}
    for n in enabled:
        priority = cfg_int(project, _ch(n, "priority"))
        if not 0 <= priority < CHANNELS:
            raise ConfigError(f"channel {n}: priority {priority} out of range 0..15")
        if priority in owner:
            raise ConfigError(f"channels {owner[priority]} and {n} have the same priority {priority}; fixed "
                              "arbitration needs unique channel priorities (RM 10.3, CPE error)")
        owner[priority] = n
        config[n] = (cfg_bool(project, _ch(n, "preemptible")), cfg_bool(project, _ch(n, "preempt_others")), priority)
    spare = iter(sorted(set(range(CHANNELS)) - set(owner)))
    for n in range(CHANNELS):
        if n not in config:
            config[n] = (False, True, next(spare))
    if all(config[n] == (False, True, n) for n in range(CHANNELS)):
        return []
    lines = [
        "/* DCHPRIn: {ECP (can be pre-empted), !DPA (can pre-empt), CHPRI}; unique priorities for all 16 channels */",
        f"static const DMA_channel_Preemption_config_t priorities[{CHANNELS}U] = {{",
    ]
    for n in range(CHANNELS):
        ecp, dpa, priority = config[n]
        state = "" if n in enabled else ", unused"
        lines.append(f"    {{{c_bool(ecp)}, {c_bool(dpa)}, {priority}U}}, /* channel {n}{state} */")
    lines += [
        "};",
        f"for (uint32_t channel = 0U; channel < {CHANNELS}U; channel++)",
        "{",
        "    DMA_SetChannelPreemptionConfig(DMA, channel, &priorities[channel]);",
        "}",
    ]
    return lines


def _model(project: "Project", summary=None) -> Model:
    m = Model()
    if str(cfg(project, "DMA.mode")) == "disable":
        return m
    enabled = enabled_channels(project)
    for n in range(CHANNELS):
        if irq_enabled(project, f"DMA{n}") and n not in enabled:
            raise ConfigError(f"DMA{n} is enabled in NVIC but channel {n} is not configured; the vendor "
                              f"DMA{n}_IRQHandler would use a NULL handle")

    controller = [
        "DMA_config_t config;",
        "",
        "DMA_GetDefaultConfig(&config);",
        f"config.enableRoundRobinArbitration = {c_bool(str(cfg(project, 'DMA.arbitration')) == 'round_robin')};",
        f"config.enableHaltOnError = {c_bool(cfg_bool(project, 'DMA.halt_on_error'))};",
        f"config.enableDebugMode = {c_bool(cfg_bool(project, 'DMA.debug_halt'))};",
        f"config.enableContinuousLinkMode = {c_bool(cfg_bool(project, 'DMA.continuous_link'))};",
        "DMA_Init(DMA, &config); /* clears ERQ / INT / ERR, enables minor loop mapping (EMLM) */",
    ]
    priorities = _priorities(project, enabled)
    if priorities:
        controller += [""] + priorities

    m.init += clock_enable("DMA")
    m.call(Function("csp_dma_controller_init", controller, "DMA CR (arbitration, halt on error, debug) and DCHPRIn",
                    static=True))

    buffers: dict[str, tuple[str, int, int]] = {}
    sources: dict[int, int] = {}
    always: list[int] = []
    starts: list[str] = []
    enabled_set = set(enabled)
    for n in enabled:
        body, request = _channel(project, m, n, enabled_set, buffers, sources, always)
        m.call(Function(f"csp_dma_ch{n}_init", body, f"DMA channel {n}", static=True))
        if request == "software":
            start = [f"DMA_TriggerChannelStart(DMA, {n}U); /* START: one minor loop */"]
        else:
            start = [f"DMA_EnableChannelRequest(DMA, {n}U); /* ERQ: serve the DMAMUX requests */"]
        m.functions.append(Function(f"csp_dma_ch{n}_start", start, f"start DMA channel {n}", user_code=False))
        if request != "software":
            m.functions.append(Function(f"csp_dma_ch{n}_stop", [f"DMA_DisableChannelRequest(DMA, {n}U);"],
                                        f"stop serving the requests of DMA channel {n}", user_code=False))
        if cfg_bool(project, _ch(n, "start")):
            starts.append(f"csp_dma_ch{n}_start();")

    for name, (ctype, count, align) in buffers.items():
        natural = {"uint8_t": 1, "uint16_t": 2}.get(ctype, 4)
        attribute = f" __attribute__((aligned({align})))" if align > natural else ""
        m.declarations.append(f"extern {ctype} {name}[{count}U];")
        m.globals.append(f"{ctype} {name}[{count}U]{attribute};")

    if starts:
        m.init += ["", "/* start the channels after every TCD (and linked channel) is configured */"] + starts

    if irq_enabled(project, "DMA_Error"):
        m.declarations.append("/* called from DMA_Error_IRQHandler with the ERR bits and ES (weak, override it) */\n"
                              "void csp_dma_error_callback(uint32_t channels, uint32_t status);")
        m.globals += [
            "__attribute__((weak)) void csp_dma_error_callback(uint32_t channels, uint32_t status)",
            "{",
            "    (void)channels;",
            "    (void)status;",
            "}",
        ]
        irq_handler(m, "DMA_Error", [
            "uint32_t status = DMA->ES; /* last error: ERRCHN, cause bits, VLD */",
            "uint32_t channels = DMA->ERR & 0xFFFFU;",
            "",
            "DMA->ERR = channels; /* write 1 to clear */",
            "csp_dma_error_callback(channels, status); /* with halt on error, CR.HALT stays set until cleared */",
        ], "DMA error interrupt: clears ERR and calls csp_dma_error_callback()")
    return m
