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
# @file        mcan.py
#
# MCAN1/2 (RM chapter 22): an SJA1000 (PeliCAN) compatible classic CAN 2.0B
# controller - one transmit buffer, a 64 byte receive FIFO and one 32 bit
# acceptance filter; no CAN FD. The bit timing clock (XTAL1) is the external
# oscillator. Bit timing is searched here (BRP/TSEG1/TSEG2/SJW) and handed to
# MCAN_Init(); acceptance filter, OCR and CDR are written at register level
# (see _acceptance / the init comment). In interrupt mode MCANx_IRQHandler
# reads IR (acknowledge), empties the receive FIFO and calls weak callbacks.
#

from __future__ import annotations

from dataclasses import dataclass

from csp.project import Project

from .common import (
    ConfigError,
    Function,
    Model,
    c_bool,
    cfg,
    cfg_bool,
    cfg_float,
    cfg_int,
    clock_enable,
    flags,
    hz,
    instances,
    irq_enabled,
    irq_handler,
)
from .sysctl import clock_hz

MODES = ("normal", "listen_only", "self_test")
TQ_MIN, TQ_MAX = 8, 25  # RM 22.3.1: Bosch standard bit time
TSEG1_MAX, TSEG2_MAX = 16, 8
TSEG2_MIN = 2  # phase segment 2 >= information processing time (2 TQ)
PRESCALER_MAX = 64  # BTR0.BRP[5:0] + 1; TQ = 2 x prescaler / f(XTAL1)
STD_MAX, EXT_MAX = 0x7FF, 0x1FFFFFFF
CLKOUT_CD = {1: 7, 2: 0, 4: 1, 6: 2, 8: 3, 10: 4, 12: 5, 14: 6}  # XTAL divider -> CDR[2:0] (RM table 22-102)
CLKOUT = {"off": None, **{f"div{d}": d for d in CLKOUT_CD}}  # clkout parameter -> divider
RTR = {"any": (0, 1), "data": (0, 0), "remote": (1, 0)}  # (ACR bit, AMR bit)
RTR_TEXT = {"any": "data + remote frames", "data": "data frames", "remote": "remote frames"}

# interrupt source parameter -> (IER enable, IR flag)
SOURCES = {
    "int_rx": ("MCAN_RIE_InterruptEnable", "MCAN_IR_RI_MASK"),
    "int_tx": ("MCAN_TIE_InterruptEnable", "MCAN_IR_TI_MASK"),
    "int_error_warning": ("MCAN_EIE_InterruptEnable", "MCAN_IR_EI_MASK"),
    "int_overrun": ("MCAN_DOIE_InterruptEnable", "MCAN_IR_DOI_MASK"),
    "int_wakeup": ("MCAN_WUIE_InterruptEnable", "MCAN_IR_WUI_MASK"),
    "int_error_passive": ("MCAN_EPIE_InterruptEnable", "MCAN_IR_EPI_MASK"),
    "int_arbitration_lost": ("MCAN_ALIE_InterruptEnable", "MCAN_IR_ALI_MASK"),
    "int_bus_error": ("MCAN_BEIE_InterruptEnable", "MCAN_IR_BEI_MASK"),
}
ERROR_SOURCES = ("int_error_warning", "int_overrun", "int_error_passive", "int_arbitration_lost", "int_bus_error")

ERROR_TYPE = [
    "/* error event passed to csp_mcanX_error_callback() */",
    "typedef struct",
    "{",
    "    uint8_t flags;     /*!< IR flags of the event: MCAN_IR_EI/DOI/EPI/ALI/BEI_MASK */",
    "    uint8_t status;    /*!< SR: MCAN_SR_BS_MASK (bus-off), MCAN_SR_ES_MASK (error warning), ... */",
    "    uint8_t ecc;       /*!< error code capture (with MCAN_IR_BEI_MASK, else 0) */",
    "    uint8_t alc;       /*!< arbitration lost bit (with MCAN_IR_ALI_MASK, else 0) */",
    "    uint8_t rx_errors; /*!< RXERR */",
    "    uint8_t tx_errors; /*!< TXERR */",
    "} csp_mcan_error_t;",
]


@dataclass(frozen=True)
class BitTiming:
    prescaler: int  # BRP + 1
    tseg1: int  # TQ
    tseg2: int  # TQ
    sjw: int  # TQ
    actual: float  # bit/s
    error: float  # relative bit rate error

    @property
    def tq(self) -> int:
        return 1 + self.tseg1 + self.tseg2

    @property
    def sample_point(self) -> float:
        return 100.0 * (1 + self.tseg1) / self.tq


def bit_timing(src_hz: float, bitrate: int, sample_point: float, tolerance: float, sjw: str = "auto") -> BitTiming | None:
    """Best BTR0/BTR1 setting: smallest bit rate error, then closest sample point, then most TQ."""
    target = sample_point / 100.0
    best: BitTiming | None = None
    best_key = None
    for prescaler in range(1, PRESCALER_MAX + 1):
        tq_hz = src_hz / (2 * prescaler)
        for n in range(TQ_MIN, TQ_MAX + 1):
            actual = tq_hz / n
            error = abs(actual - bitrate) / bitrate
            if error > tolerance + 1e-12:
                continue
            for tseg2 in range(TSEG2_MIN, TSEG2_MAX + 1):
                tseg1 = n - 1 - tseg2
                if not 1 <= tseg1 <= TSEG1_MAX:
                    continue
                width = min(4, tseg1, tseg2) if sjw == "auto" else int(sjw)
                if width > tseg1 or width > tseg2:
                    continue
                candidate = BitTiming(prescaler, tseg1, tseg2, width, actual, error)
                key = (round(error, 9), round(abs(candidate.sample_point / 100.0 - target), 9), -n)
                if best_key is None or key < best_key:
                    best, best_key = candidate, key
    return best


def _closest_rate(src_hz: float, bitrate: int) -> float:
    rates = [src_hz / (2 * p * n) for p in range(1, PRESCALER_MAX + 1) for n in range(TQ_MIN, TQ_MAX + 1)]
    return min(rates, key=lambda r: abs(r - bitrate))


def _id(project: Project, path: str, limit: int) -> int:
    value = cfg_int(project, path)
    if not 0 <= value <= limit:
        raise ConfigError(f"{path}: {value} is outside 0..0x{limit:X}")
    return value


def _rtr(project: Project, path: str) -> str:
    value = str(cfg(project, path))
    if value not in RTR:
        raise ConfigError(f"{path}: unsupported value {value!r}")
    return value


def _acceptance(project: Project, inst: str) -> tuple[bool, int, int, list[str]]:
    """(single filter mode, ACR0..3, AMR0..3 as 32 bit words, description) of RM 22.3.2.

    The user mask has "1 = bit must match" (CubeMX/SysConfig convention); AMR
    uses 1 = don't care. Register bits that a layout leaves unused (SFF single:
    AMR1[3:0]; EFF single: AMR3[1:0]; SFF dual: the data byte nibbles) are set
    to don't care, because the hardware applies the same registers to frames
    of the other format.
    """
    mode = str(cfg(project, f"{inst}.filter_mode"))
    if mode == "accept_all":
        return True, 0, 0xFFFFFFFF, ["accept every frame"]
    if mode in ("std_single", "std_dual"):
        # 16 bit (ACR, AMR) halves: ID28..18 in bits 15..5, RTR in bit 4, bits 3..0 don't care
        halves, texts = [], []
        for n in (1, 2) if mode == "std_dual" else (1,):
            ident = _id(project, f"{inst}.std_id{n}", STD_MAX)
            mask = _id(project, f"{inst}.std_mask{n}", STD_MAX)
            rtr = _rtr(project, f"{inst}.std_rtr{n}")
            code, dont_care = RTR[rtr]
            halves.append(((ident & mask) << 5 | code << 4, (~mask & STD_MAX) << 5 | dont_care << 4 | 0xF))
            texts.append(f"{'filter %d: ' % n if mode == 'std_dual' else ''}standard ID 0x{ident:03X}, "
                         f"compare mask 0x{mask:03X}, {RTR_TEXT[rtr]}")
        if mode == "std_single":
            # ACR1[3:0] (unused for SFF, ID16..13 of EFF) and the data bytes ACR2/ACR3: don't care
            (acr, amr), = halves
            return True, acr << 16, amr << 16 | 0xFFFF, texts
        # filter 1: ACR0/ACR1 (+ data byte 1 nibbles in ACR1[3:0] / ACR3[3:0]), filter 2: ACR2/ACR3[7:4]
        (acr1, amr1), (acr2, amr2) = halves
        return False, acr1 << 16 | acr2, amr1 << 16 | amr2, texts
    if mode == "ext_single":
        ident = _id(project, f"{inst}.ext_id1", EXT_MAX)
        mask = _id(project, f"{inst}.ext_mask1", EXT_MAX)
        rtr = _rtr(project, f"{inst}.ext_rtr1")
        code, dc = RTR[rtr]
        acr = (ident & mask) << 3 | code << 2
        amr = (~mask & EXT_MAX) << 3 | dc << 2 | 0x3
        return True, acr, amr, [f"extended ID 0x{ident:08X}, compare mask 0x{mask:08X}, {RTR_TEXT[rtr]}"]
    if mode == "ext_dual":
        acr = amr = 0
        texts = []
        for n, shift in ((1, 16), (2, 0)):
            ident = _id(project, f"{inst}.ext_id{n}", EXT_MAX)
            mask = _id(project, f"{inst}.ext_mask{n}", EXT_MAX)
            acr |= (((ident & mask) >> 13) & 0xFFFF) << shift
            amr |= (((~mask & EXT_MAX) >> 13) & 0xFFFF) << shift
            texts.append(f"filter {n}: extended ID 0x{ident:08X}, compare mask 0x{mask & 0x1FFFE000:08X} "
                         "(dual mode compares ID28..13 only)")
        return False, acr, amr, texts
    raise ConfigError(f"{inst}.filter_mode: unsupported value {mode!r}")


def _sources(project: Project, inst: str) -> list[str]:
    if str(cfg(project, f"{inst}.transfer")) != "interrupt":
        return []
    return [name for name in SOURCES if cfg_bool(project, f"{inst}.{name}")]


def _handler(inst: str, low: str, sources: list[str], recovery: bool) -> list[str]:
    error_sources = [s for s in ERROR_SOURCES if s in sources]
    needs_status = "int_tx" in sources or bool(error_sources)
    body = [f"uint8_t flags = MCAN_GetItStatusFlags({inst}); /* reading IR acknowledges every flag except RI */"]
    if needs_status:
        body.append(f"uint8_t status = MCAN_GetStatusFlags({inst});")
    if "int_rx" in sources:
        body += [
            "",
            "if ((flags & MCAN_IR_RI_MASK) != 0U)",
            "{",
            "    mcan_frame_t frame;",
            "",
            "    /* RI stays set until the receive FIFO is empty: MCAN_ReadRxBuffer() releases each message */",
            f"    while (MCAN_GetRBStatusFlags({inst}) != 0U)",
            "    {",
            f"        sstat_t result = MCAN_ReadRxBuffer({inst}, &frame);",
            "",
            f"        csp_{low}_rx_callback(&frame, result);",
            "    }",
            "}",
        ]
    if "int_rx" in sources or "int_overrun" in sources:
        body += [
            f"if ((MCAN_GetStatusFlags({inst}) & MCAN_SR_DOS_MASK) != 0U)",
            "{",
            f"    {inst}->CMR = MCAN_CMR_CDO_MASK; /* clear data overrun: no further DOI while SR.DOS is set */",
            "}",
        ]
    if "int_tx" in sources:
        body += [
            "",
            "if ((flags & MCAN_IR_TI_MASK) != 0U)",
            "{",
            "    /* transmit buffer released: SR.TCS tells a completed from an aborted transmission */",
            f"    csp_{low}_tx_callback((status & MCAN_SR_TCS_MASK) != 0U);",
            "}",
        ]
    if "int_wakeup" in sources:
        body += ["", "if ((flags & MCAN_IR_WUI_MASK) != 0U)", "{", f"    csp_{low}_wakeup_callback();", "}"]
    if error_sources:
        mask = " | ".join(SOURCES[s][1] for s in error_sources)
        mask = f"({mask})" if len(error_sources) > 1 else mask
        body += [
            "",
            f"if ((flags & {mask}) != 0U)",
            "{",
            "    csp_mcan_error_t error;",
            "",
            f"    error.flags = (uint8_t)(flags & {mask});",
            "    error.status = status;",
            "    /* reading ECC / ALC re-arms the error code / arbitration lost capture */",
            f"    error.ecc = ((flags & MCAN_IR_BEI_MASK) != 0U) ? {inst}->ECC : 0U;"
            if "int_bus_error" in sources else "    error.ecc = 0U;",
            f"    error.alc = ((flags & MCAN_IR_ALI_MASK) != 0U) ? (uint8_t)({inst}->ALC & MCAN_ALC_FIELD_MASK) : 0U;"
            if "int_arbitration_lost" in sources else "    error.alc = 0U;",
            f"    MCAN_Get_Rx_Tx_Counter({inst}, &error.rx_errors, &error.tx_errors);",
        ]
        if "int_error_warning" in sources:
            body += [
                "    if (((flags & MCAN_IR_EI_MASK) != 0U) && ((status & MCAN_SR_BS_MASK) != 0U))",
                "    {",
                "        /* bus-off: the controller switched itself to reset mode */",
            ]
            if recovery:
                body.append(f"        MCAN_Enter_Operating_Mode({inst}); /* automatic recovery: bus-on after 128 x 11 recessive bits */")
            body += [f"        csp_{low}_bus_off_callback();", "    }"]
        body += [f"    csp_{low}_error_callback(&error);", "}"]
    return body


def _callbacks(m: Model, inst: str, low: str, sources: list[str]) -> None:
    protos: list[tuple[str, str, list[str]]] = []  # (prototype, comment, body)
    if "int_rx" in sources:
        protos.append((f"void csp_{low}_rx_callback(const mcan_frame_t *frame, sstat_t status)",
                       "one received frame (status: sStatus_Success or sStatus_MCAN_RxOverflow)",
                       ["(void)frame;", "(void)status;"]))
    if "int_tx" in sources:
        protos.append((f"void csp_{low}_tx_callback(bool completed)",
                       "transmit buffer free again (completed = false: transmission aborted)", ["(void)completed;"]))
    if "int_wakeup" in sources:
        protos.append((f"void csp_{low}_wakeup_callback(void)", "woken up from sleep mode", []))
    if "int_error_warning" in sources:
        protos.append((f"void csp_{low}_bus_off_callback(void)", "bus-off detected (TXERR > 255)", []))
    if any(s in sources for s in ERROR_SOURCES):
        protos.append((f"void csp_{low}_error_callback(const csp_mcan_error_t *error)",
                       "error / status event", ["(void)error;"]))
    for proto, comment, body in protos:
        m.declarations += [f"/* {inst}: {comment} (weak, override it) */", f"{proto};"]
        m.globals += [f"__attribute__((weak)) {proto}", "{", *[f"    {line}" for line in body], "}", ""]


def _model(project: Project, summary=None) -> Model:
    m = Model()
    error_type = False
    for inst in instances(project, "MCAN"):
        mode = str(cfg(project, f"{inst}.mode"))
        if mode == "disable":
            continue
        if mode not in MODES:
            raise ConfigError(f"{inst}.mode: unsupported value {mode!r}")
        low = inst.lower()
        xtal = clock_hz(project, "xtal")
        if xtal <= 0:
            raise ConfigError(f"{inst}: the CAN bit clock is the external oscillator; enable it (SYSCTL xosc_mode)")

        # -- bit timing --------------------------------------------------------
        bitrate = cfg_int(project, f"{inst}.bitrate")
        if not 10_000 <= bitrate <= 1_000_000:
            raise ConfigError(f"{inst}: bit rate {bitrate} bit/s is outside 10 kbit/s..1 Mbit/s")
        sample_point = cfg_float(project, f"{inst}.sample_point")
        tolerance = cfg_float(project, f"{inst}.bitrate_tolerance") / 100.0
        sjw = str(cfg(project, f"{inst}.sjw"))
        if sjw not in ("auto", "1", "2", "3", "4"):
            raise ConfigError(f"{inst}.sjw: unsupported value {sjw!r}")
        t = bit_timing(xtal, bitrate, sample_point, tolerance, sjw)
        if t is None:
            closest = _closest_rate(xtal, bitrate)
            raise ConfigError(
                f"{inst}: {bitrate} bit/s is not reachable from XTAL {hz(xtal)} with 8..25 TQ per bit"
                f"{'' if sjw == 'auto' else f' and SJW {sjw} TQ'} (closest {closest:.0f} bit/s, "
                f"{abs(closest - bitrate) / bitrate:.2%}; tolerance {tolerance:.2%})"
            )
        triple = str(cfg(project, f"{inst}.sampling")) == "triple"
        timing_text = (
            f"{bitrate} bit/s from XTAL {hz(xtal)}: BRP {t.prescaler - 1} (TQ = {2 * t.prescaler} clocks = "
            f"{2e9 * t.prescaler / xtal:g} ns), bit = 1 + {t.tseg1} + {t.tseg2} = {t.tq} TQ, sample point "
            f"{t.sample_point:.1f} %, SJW {t.sjw} TQ, actual {t.actual:.0f} bit/s (error {t.error:.2%})"
        )
        m.defines.append(f"#define CSP_{inst}_BITRATE ({bitrate}U) /* {timing_text} */")

        # -- options -----------------------------------------------------------
        tx1 = str(cfg(project, f"{inst}.tx1_output"))
        if tx1 not in ("off", "inverted", "clock"):
            raise ConfigError(f"{inst}.tx1_output: unsupported value {tx1!r}")
        if tx1 != "off" and inst != "MCAN1":
            raise ConfigError(f"{inst} has no TX1 pin (RM table 7-3/7-4): set the TX1 output to 'not used'")
        clkout = str(cfg(project, f"{inst}.clkout"))
        if clkout not in CLKOUT:
            raise ConfigError(f"{inst}.clkout: unsupported value {clkout!r}")
        divider = CLKOUT[clkout]
        ewl = cfg_int(project, f"{inst}.error_warning_limit")
        if not 1 <= ewl <= 255:
            raise ConfigError(f"{inst}: error warning limit {ewl} is outside 1..255")
        single, acr, amr, filter_text = _acceptance(project, inst)

        sources = _sources(project, inst)
        transfer = str(cfg(project, f"{inst}.transfer"))
        if transfer == "interrupt":
            if not irq_enabled(project, inst):
                raise ConfigError(f"{inst}: interrupt handling needs the {inst} vector enabled in NVIC")
            if not sources:
                raise ConfigError(f"{inst}: interrupt handling without interrupt source (select at least one)")
        elif irq_enabled(project, inst):
            raise ConfigError(f"{inst}: the {inst} vector is enabled in NVIC but the interrupt handling is 'polling'")
        recovery = "int_error_warning" in sources and cfg_bool(project, f"{inst}.bus_off_recovery")

        # -- init --------------------------------------------------------------
        body = ["mcan_config_t config;", "", *clock_enable(inst), "", f"/* {timing_text} */"]
        body += [
            "MCAN_GetDefaultConfig(&config);",
            f"config.bitRate = CSP_{inst}_BITRATE;",
            f"config.enableListenOnlyMode = {c_bool(mode == 'listen_only')};",
            f"config.enableSelfTestMode = {c_bool(mode == 'self_test')};",
            f"config.enableFilterdMode = {c_bool(single)}; /* MOD.AFM: {'single' if single else 'dual'} filter mode */",
            f"config.timingConfig.brp = {t.prescaler - 1};",
            f"config.timingConfig.tseg1 = {t.tseg1 - 1}U;",
            f"config.timingConfig.tseg2 = {t.tseg2 - 1}U;",
            f"config.timingConfig.rJumpwidth = {t.sjw - 1}U;",
            f"config.timingConfig.sam = {'THREE_SAMPLING' if triple else 'SINGLE_SAMPLING'};",
            f"MCAN_Init({inst}, &config); /* MOD, BTR0/BTR1; leaves reset mode */",
            f"MCAN_Set_Error_Warning_Value({inst}, {ewl}U);",
            "",
            "/* Acceptance filter, output control and clock divider at register level (reset mode):",
            "   MCAN_SetRxFifoConfig() cannot accept every frame and forces the bits a layout leaves unused",
            "   (AMR1[3:0], AMR3[1:0]) to 'must match', which also filters frames of the other format;",
            "   OCR / CDR have no driver API. */",
            f"MCAN_Enter_Reset_Mode({inst});",
        ]
        body += [f"/* {text} */" for text in filter_text]
        for i in range(4):
            shift = 24 - 8 * i
            body.append(f"{inst}->ACCEPT.ACR[{i}] = 0x{(acr >> shift) & 0xFF:02X}U;")
        for i in range(4):
            shift = 24 - 8 * i
            body.append(f"{inst}->ACCEPT.AMR[{i}] = 0x{(amr >> shift) & 0xFF:02X}U; /* 1 = don't care */")
        if tx1 == "clock":
            body.append(f"{inst}->OCR = MCAN_OCR_OCMODE_SET(3U); /* clock output mode: TX0 = bit stream, TX1 = bit clock */")
        else:
            body.append(f"{inst}->OCR = MCAN_OCR_OCMODE_SET(2U); /* normal output mode: TX0 = bit stream, "
                        "TX1 = inverted (OCR resets to the reserved 00b) */")
        if divider is None:
            body.append(f"{inst}->CDR = MCAN_CDR_CLKOFF_MASK; /* CLKOUT off (reset default: XTAL / 2) */")
        else:
            # literal value: MCAN_CDR_FIELD_SET() of sp28038.h misses a closing parenthesis
            body.append(f"{inst}->CDR = {CLKOUT_CD[divider]}U; /* CDR.CD = {CLKOUT_CD[divider]:03b}b: CLKOUT = "
                        f"XTAL / {divider} = {hz(xtal / divider)} */")
        body.append(f"MCAN_Enter_Operating_Mode({inst});")
        if sources:
            body += ["", f"MCAN_EnableInterrupts({inst}, {flags(SOURCES[s][0] for s in sources)});"]

        m.call(Function(f"csp_{low}_init", body, f"{inst}: {bitrate} bit/s, {mode.replace('_', ' ')} mode", static=True))

        # -- transmit helper ---------------------------------------------------
        if mode != "listen_only":
            if mode == "self_test" or cfg_bool(project, f"{inst}.self_reception"):
                request, what = "MCAN_CMR_SRR_MASK", "self reception request"
            else:
                request, what = "MCAN_CMR_TR_MASK", "transmission request"
            if not cfg_bool(project, f"{inst}.auto_retransmission"):
                request, what = f"{request} | MCAN_CMR_AT_MASK", f"single shot {what} (no retransmission)"
            m.functions.append(Function(
                f"csp_{low}_send",
                [
                    f"if (MCAN_WriteTxMb({inst}, frame) != sStatus_Success)",
                    "{",
                    "    return sStatus_Fail; /* transmit buffer locked: the previous frame is still pending */",
                    "}",
                    f"{inst}->CMR = {request}; /* {what} */",
                    "return sStatus_Success;",
                ],
                f"{inst}: start the transmission of one frame (does not wait for its completion)",
                signature="const mcan_frame_t *frame",
                returns="sstat_t",
                user_code=False,
            ))

        # -- interrupt ---------------------------------------------------------
        if sources:
            if any(s in sources for s in ERROR_SOURCES) and not error_type:
                m.declarations[:0] = ERROR_TYPE
                error_type = True
            _callbacks(m, inst, low, sources)
            irq_handler(m, inst, _handler(inst, low, sources, recovery),
                        f"{inst} interrupt: {', '.join(s[4:].replace('_', ' ') for s in sources)}")
        m.notes.append(f"{inst}: {mode.replace('_', ' ')} mode, {timing_text}; acceptance {'; '.join(filter_text)}")
    return m
