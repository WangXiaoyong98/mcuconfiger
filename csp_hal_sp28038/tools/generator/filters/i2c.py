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
# @file        i2c.py
#
# I2C1/I2C2 (RM chapter 21, LPC style CONSET/CONCLR/STAT state machine).
#
# The vendor driver is incomplete: I2C_Init() never ungates I2C2 (case 2
# instead of a base address), I2C_initController() is empty, I2C_Master_Xfer /
# I2C_Master_XferBlocking / I2C_Master_Write / I2C_Master_Read are declared
# but not implemented, and I2C_Slave_XferHandler() writes the buffers without
# bounds. The init is therefore done at register level (sp28038.h I2C_TypeDef
# + i2c.h bit names); master transfers use the vendor state machine step
# I2C_Master_XferHandler() from a generated blocking helper or from the
# generated I2Cx_IRQHandler; the slave gets a bounded event callback.
#
# The I2C function does not override the pad configuration (RM 7.x: "if the
# I2C function is enabled on a pin, the pull-up / open-drain configuration is
# not overridden"), so the init switches the SDA/SCL pads to open drain.
#

from __future__ import annotations

from csp.project import Project

from .common import (
    ConfigError,
    Function,
    Model,
    cfg,
    cfg_bool,
    cfg_int,
    clock_enable,
    hz,
    instances,
    irq_enabled,
    irq_handler,
)
from .gpio import pin_uses
from .sysctl import clock_hz

SPEEDS = {"standard": 100_000, "fast": 400_000}
MAX_BITRATE = 400_000  # RM 21.1: up to 400 kbit/s
RESERVED_7BIT = set(range(0x00, 0x08)) | set(range(0x78, 0x80))
# RM table 21-4. The vendor headers have no I2C pointers: hw_i2c.h defines I2C1_BASE
# only and the I2C1/I2C2_BASE lines of hw_memmap.h are inside #if 0.
BASES = {"I2C1": 0x40066000, "I2C2": 0x40067000}


def bitrate_settings(bus_hz: float, target: int) -> tuple[int, int, float] | None:
    """(M, N, actual) of CLK: the fastest SCL = bus / (2^M * (N + 1) * 10) not above ``target``.

    Among settings with the same rate the smallest M (highest sampling clock
    FSAMP = bus / 2^M) wins. None when even the slowest setting is too fast.
    """
    best = None
    for m in range(8):
        for n in range(16):
            actual = bus_hz / ((1 << m) * (n + 1) * 10)
            if actual <= target * (1 + 1e-9) and (best is None or actual > best[2] * (1 + 1e-9)):
                best = (m, n, actual)
    return best


def _pads(project: Project, inst: str) -> list[str]:
    lines = []
    uses = {use.function: use for use in pin_uses(project)}
    missing = [s for s in ("SDA", "SCL") if f"{inst}:{s}" not in uses]
    if missing:
        raise ConfigError(f"{inst}: no pin assigned to {', '.join(f'{inst}:{s}' for s in missing)}")
    for signal in ("SDA", "SCL"):
        use = uses[f"{inst}:{signal}"]
        lines.append(f"GPIO_setPadConfig({use.gpio}U, GPIO_PIN_TYPE_OD); /* {use.name}: {inst}:{signal} */")
    return lines


SLAVE_TYPES = [
    "/* events passed to csp_<i2c>_slave_callback() (slave mode) */",
    "typedef enum",
    "{",
    "    CSP_I2C_SLAVE_WRITE_REQUESTED, /*!< addressed with SLA+W or general call; return false to NACK the data */",
    "    CSP_I2C_SLAVE_WRITE_RECEIVED,  /*!< *data holds the received byte; return false to NACK the next byte */",
    "    CSP_I2C_SLAVE_READ_REQUESTED,  /*!< addressed with SLA+R: store the first byte in *data; false = last byte */",
    "    CSP_I2C_SLAVE_READ_PROCESSED,  /*!< byte ACKed by the master: store the next byte in *data; false = last byte */",
    "    CSP_I2C_SLAVE_STOP,            /*!< STOP, repeated START or NACK: the transfer is over */",
    "} csp_i2c_slave_event_t;",
]

SLAVE_SERVICE = Function(
    "csp_i2c_slave_service",
    [
        "uint8_t data = 0U;",
        "bool ack = true;",
        "",
        "switch (base->STAT & I2C_STAT_CODE_BITMASK)",
        "{",
        "case I2C_STAT_S_RX_SLAW_ACK:          /* own SLA+W received, ACK returned */",
        "case I2C_STAT_S_RX_ARB_LOST_M_SLA:",
        "case I2C_STAT_S_RX_GENCALL_ACK:       /* general call received, ACK returned */",
        "case I2C_STAT_S_RX_ARB_LOST_M_GENCALL:",
        "    ack = callback(CSP_I2C_SLAVE_WRITE_REQUESTED, &data);",
        "    break;",
        "case I2C_STAT_S_RX_PRE_SLA_DAT_ACK:    /* data received, ACK returned */",
        "case I2C_STAT_S_RX_PRE_GENCALL_DAT_ACK:",
        "    data = (uint8_t)base->DAT;",
        "    ack = callback(CSP_I2C_SLAVE_WRITE_RECEIVED, &data);",
        "    break;",
        "case I2C_STAT_S_RX_PRE_SLA_DAT_NACK:   /* data received, NACK returned: no longer addressed */",
        "case I2C_STAT_S_RX_PRE_GENCALL_DAT_NACK:",
        "    data = (uint8_t)base->DAT;",
        "    (void)callback(CSP_I2C_SLAVE_WRITE_RECEIVED, &data);",
        "    (void)callback(CSP_I2C_SLAVE_STOP, &data);",
        "    break;",
        "case I2C_STAT_S_TX_SLAR_ACK:           /* own SLA+R received, ACK returned */",
        "case I2C_STAT_S_TX_ARB_LOST_M_SLA:",
        "    ack = callback(CSP_I2C_SLAVE_READ_REQUESTED, &data);",
        "    base->DAT = data;",
        "    break;",
        "case I2C_STAT_S_TX_DAT_ACK:            /* data sent, ACK received */",
        "    ack = callback(CSP_I2C_SLAVE_READ_PROCESSED, &data);",
        "    base->DAT = data;",
        "    break;",
        "case I2C_STAT_S_TX_DAT_NACK:           /* data sent, NACK received: the master ends the read */",
        "case I2C_STAT_S_TX_LAST_DAT_ACK:       /* last byte (AA = 0) sent */",
        "case I2C_STAT_S_TX_LAST_DAT_NACK:",
        "case I2C_STAT_S_RX_STA_STO_SLVREC_SLVTRX: /* STOP or repeated START */",
        "    (void)callback(CSP_I2C_SLAVE_STOP, &data);",
        "    break;",
        "case I2C_BUS_ERROR:                    /* illegal START/STOP: release the bus (RM 21.2.5) */",
        "case 0xF8U:                            /* SI with \"no information\" (bus error code FFh, RM 21.2.5) */",
        "    base->CONSET = I2C_CONSET_STO;",
        "    break;",
        "default:",
        "    break;",
        "}",
        "",
        "/* AA decides the ACK of the next byte; leaving the addressed states re-arms address recognition */",
        "if (ack)",
        "{",
        "    base->CONSET = I2C_CONSET_AA;",
        "}",
        "else",
        "{",
        "    base->CONCLR = I2C_CONCLR_AAC;",
        "}",
        "base->CONCLR = I2C_CONCLR_SIC;",
    ],
    "one step of the slave state machine (RM table 21-10); call it when CONSET.SI is set",
    static=True,
    signature="I2C_TypeDef *base, bool (*callback)(csp_i2c_slave_event_t event, uint8_t *data)",
    user_code=False,
)

MASTER_TRANSFER = Function(
    "csp_i2c_master_transfer",
    [
        "uint32_t count = timeout;",
        "",
        "xfer->status = I2CM_STATUS_BUSY;",
        "I2C_Master_ResetControl(base);",
        "I2C_Master_SendStart(base);",
        "while (xfer->status == I2CM_STATUS_BUSY)",
        "{",
        "    if ((base->CONSET & I2C_CONSET_SI) != 0U)",
        "    {",
        "        (void)I2C_Master_XferHandler(base, xfer);",
        "        count = timeout;",
        "    }",
        "    else if ((timeout != 0U) && (--count == 0U))",
        "    {",
        "        /* no bus event in time (bus stuck): drop the transfer and force the bus free (RM 21.2.6.3) */",
        "        base->CONSET = I2C_CONSET_STO;",
        "        base->CONCLR = I2C_CONCLR_STAC | I2C_CONCLR_SIC;",
        "        xfer->status = I2CM_STATUS_ERROR;",
        "    }",
        "    else",
        "    {",
        "        /* wait for the next bus event */",
        "    }",
        "}",
        "return xfer->status;",
    ],
    "blocking master transfer (polling): write xfer->txSz bytes, then read xfer->rxSz bytes from the 7-bit "
    "xfer->slaveAddr; timeout = polls per bus event (0 = wait forever); returns I2CM_STATUS_*",
    signature="I2C_TypeDef *base, I2C_XFER_Type *xfer, uint32_t timeout",
    returns="uint32_t",
    user_code=False,
)


def _master(project: Project, m: Model, inst: str) -> tuple[list[str], str]:
    speed = str(cfg(project, f"{inst}.speed"))
    if speed == "custom":
        target = cfg_int(project, f"{inst}.bitrate")
    elif speed in SPEEDS:
        target = SPEEDS[speed]
    else:
        raise ConfigError(f"{inst}: unknown speed mode {speed!r}")
    if not 0 < target <= MAX_BITRATE:
        raise ConfigError(f"{inst}: {target} bit/s is outside 1..{MAX_BITRATE} bit/s (RM 21.1)")
    bus = clock_hz(project, "bus")
    setting = bitrate_settings(bus, target)
    if setting is None:
        slowest = bus / (128 * 16 * 10)
        raise ConfigError(f"{inst}: {target} bit/s is below the slowest SCL ({slowest:.0f} bit/s from the {hz(bus)} bus clock)")
    mm, nn, actual = setting
    error = (target - actual) / target
    if error > 0.1:
        raise ConfigError(
            f"{inst}: {target} bit/s is not reachable from the {hz(bus)} bus clock (SCL <= bus / 10, closest {actual:.0f})"
        )
    m.defines.append(
        f"#define CSP_{inst}_BITRATE ({target}U) /* actual {actual:.0f} bit/s: bus {hz(bus)} / (2^{mm} * {nn + 1} * 10) */"
    )
    lines = [f"CSP_{inst}->CLK = ((uint32_t){mm}U << 4U) | {nn}U; /* M = {mm}, N = {nn} (RM 21.3.2.6) */"]
    return lines, f"master, {actual:.0f} bit/s"


def _slave(project: Project, inst: str) -> tuple[list[str], str]:
    ten_bit = str(cfg(project, f"{inst}.address_mode")) == "10bit"
    address = cfg_int(project, f"{inst}.own_address")
    gc = "1U" if cfg_bool(project, f"{inst}.general_call") else "0U"
    gc_text = "on" if gc == "1U" else "off"
    lines = []
    if ten_bit:
        if not 0 <= address <= 0x3FF:
            raise ConfigError(f"{inst}: 10-bit own address 0x{address:X} is outside 0x000..0x3FF")
        lines += [
            f"CSP_{inst}->ADR0 = {gc}; /* 7-bit address unused, general call {gc_text} */",
            f"CSP_{inst}->XADR0 = (uint32_t)0x{address:03X}U << 1U; /* 10-bit own address 0x{address:03X} */",
            f"CSP_{inst}->XADRMASK0 = 0x7FEU; /* compare every address bit */",
        ]
        text = f"slave, 10-bit address 0x{address:03X}"
    else:
        if not 0 <= address <= 0x7F or address in RESERVED_7BIT:
            raise ConfigError(f"{inst}: 7-bit own address 0x{address:02X} is reserved or out of range (0x08..0x77)")
        mask = cfg_int(project, f"{inst}.address_mask")
        if not 0 <= mask <= 0x7F:
            raise ConfigError(f"{inst}: address mask 0x{mask:X} is outside 0x00..0x7F")
        lines += [
            f"CSP_{inst}->ADR0 = ((uint32_t)0x{address:02X}U << 1U) | {gc}; /* own address 0x{address:02X}, "
            f"general call {gc_text} */",
            f"CSP_{inst}->ADRMASK0 = (uint32_t)0x{mask:02X}U << 1U; /* address bits compared */",
        ]
        text = f"slave, address 0x{address:02X}"
    if cfg_bool(project, f"{inst}.address2_enable"):
        second = cfg_int(project, f"{inst}.address2")
        if not 0 <= second <= 0x7F or second in RESERVED_7BIT:
            raise ConfigError(f"{inst}: second address 0x{second:02X} is reserved or out of range (0x08..0x77)")
        lines += [
            f"CSP_{inst}->ADR1 = (uint32_t)0x{second:02X}U << 1U; /* second own address */",
            f"CSP_{inst}->ADRMASK1 = 0xFEU;",
        ]
        text += f" + 0x{second:02X}"
    return lines, text


def _model(project: Project, summary=None) -> Model:
    m = Model(includes=["i2c.h"])
    slaves = []
    polling_master = False
    for inst in instances(project, "I2C"):
        mode = str(cfg(project, f"{inst}.mode"))
        if mode == "disable":
            continue
        if mode not in ("master", "slave"):
            raise ConfigError(f"{inst}: unknown mode {mode!r}")
        low = inst.lower()
        interrupt = str(cfg(project, f"{inst}.transfer")) == "interrupt"
        if interrupt and not irq_enabled(project, inst):
            raise ConfigError(f"{inst}: interrupt mode needs the {inst} vector enabled in NVIC")
        if not interrupt and irq_enabled(project, inst):
            raise ConfigError(f"{inst}: the {inst} vector is enabled in NVIC but the transfer mode is polling")
        m.defines.append(f"#define CSP_{inst} ((I2C_TypeDef *)0x{BASES[inst]:08X}UL) /* {inst} registers (RM table 21-4) */")

        body = [*clock_enable(inst), "", "/* SDA/SCL open drain: the I2C function does not override the pads */"]
        body += _pads(project, inst)
        body += [
            "",
            f"CSP_{inst}->CONCLR = I2C_CONCLR_I2CIEC_M | I2C_CONCLR_I2ENC | I2C_CONCLR_STAC | I2C_CONCLR_SIC | "
            "I2C_CONCLR_AAC;",
        ]
        if mode == "master":
            lines, text = _master(project, m, inst)
            enable = ["I2C_CONSET_I2CEN"]
        else:
            lines, text = _slave(project, inst)
            enable = ["I2C_CONSET_I2CEN", "I2C_CONSET_AA"]
        body += lines
        if interrupt:
            enable.append("I2C_CONSET_I2CINTEN")
        body.append(f"CSP_{inst}->CONSET = {' | '.join(enable)};")

        if mode == "master" and interrupt:
            m.globals += [f"static I2C_XFER_Type *volatile csp_{low}_xfer = NULL;", ""]
            m.declarations += [
                f"/* called from {inst}_IRQHandler when a csp_{low}_master_transfer_it() transfer ends; "
                "xfer->status = I2CM_STATUS_* (weak, override it) */",
                f"void csp_{low}_master_callback(I2C_XFER_Type *xfer);",
            ]
            m.globals += [
                f"__attribute__((weak)) void csp_{low}_master_callback(I2C_XFER_Type *xfer)",
                "{",
                "    (void)xfer;",
                "}",
                "",
            ]
            m.functions.append(Function(
                f"csp_{low}_master_transfer_it",
                [
                    "bool started = false;",
                    "",
                    f"if (csp_{low}_xfer == NULL)",
                    "{",
                    f"    csp_{low}_xfer = xfer;",
                    "    xfer->status = I2CM_STATUS_BUSY;",
                    f"    I2C_Master_ResetControl(CSP_{inst});",
                    f"    I2C_Master_SendStart(CSP_{inst});",
                    "    started = true;",
                    "}",
                    "return started;",
                ],
                f"start a {inst} master transfer in interrupt mode (7-bit xfer->slaveAddr, txSz bytes then rxSz bytes); "
                f"returns false while busy, csp_{low}_master_callback() reports the end",
                signature="I2C_XFER_Type *xfer",
                returns="bool",
                user_code=False,
            ))
            irq_handler(m, inst, [
                f"I2C_XFER_Type *xfer = csp_{low}_xfer;",
                "",
                "if (xfer == NULL)",
                "{",
                "    /* no transfer in progress: acknowledge the event */",
                f"    CSP_{inst}->CONCLR = I2C_CONCLR_SIC | I2C_CONCLR_STAC | I2C_CONCLR_AAC;",
                "}",
                f"else if (I2C_Master_XferHandler(CSP_{inst}, xfer) != I2CM_STATUS_BUSY)",
                "{",
                f"    csp_{low}_xfer = NULL;",
                f"    csp_{low}_master_callback(xfer);",
                "}",
                "else",
                "{",
                "    /* transfer continues */",
                "}",
            ])
        elif mode == "master":
            polling_master = True
        else:
            slaves.append(inst)
            m.declarations += [
                f"/* {inst} slave events (weak, override it): return value = ACK, see csp_i2c_slave_event_t */",
                f"bool csp_{low}_slave_callback(csp_i2c_slave_event_t event, uint8_t *data);",
            ]
            m.globals += [
                f"__attribute__((weak)) bool csp_{low}_slave_callback(csp_i2c_slave_event_t event, uint8_t *data)",
                "{",
                "    if ((event == CSP_I2C_SLAVE_READ_REQUESTED) || (event == CSP_I2C_SLAVE_READ_PROCESSED))",
                "    {",
                "        *data = 0xFFU;",
                "    }",
                "    return true;",
                "}",
                "",
            ]
            service = f"csp_i2c_slave_service(CSP_{inst}, csp_{low}_slave_callback);"
            if interrupt:
                irq_handler(m, inst, [service])
            else:
                m.functions.append(Function(
                    f"csp_{low}_slave_poll",
                    [f"if ((CSP_{inst}->CONSET & I2C_CONSET_SI) != 0U)", "{", f"    {service}", "}"],
                    f"{inst} slave in polling mode: call it from the main loop, it runs csp_{low}_slave_callback()",
                    user_code=False,
                ))
        m.call(Function(f"csp_{low}_init", body, f"{inst}: {text}", static=True))

    if slaves:
        m.declarations[:0] = SLAVE_TYPES
        m.functions.insert(0, SLAVE_SERVICE)
    if polling_master:
        m.functions.insert(0, MASTER_TRANSFER)
    return m
