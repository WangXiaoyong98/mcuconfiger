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
# @file        crc.py
#
# CRC (RM chapter 11): 16/32-bit engine with transposition (TOT/TOTR) and
# complement (FXOR). The Rocksoft parameters of the selected algorithm are
# mapped to the engine here:
#
#   engine = 16 bits for width <= 16, else 32; shift = engine - width
#   GPOLY  = poly << shift, seed = init << shift   (x^shift * g(x) divides the
#            message like g(x), the CRC ends up in the top 'width' bits)
#   TOT    = 10 (bits + bytes) for refin, else 11 (bytes: data[0] first)
#   TOTR   = 10 for refout (the reflected CRC lands in the low 'width' bits)
#   FXOR   when xorout is all ones, other xorout values in software
#
# The seed is written with TOT = 00 (csp_crc_start): CRC_Init() writes it with
# the input transposition active, which only works for symmetric seeds when
# the transposition also applies to seed writes (RM figure 11-1 draws the TOT
# logic in front of the seed/data multiplexer).
#

from __future__ import annotations

from csp.project import Project

from .common import ConfigError, Function, Model, c_hex, cfg, cfg_bool, cfg_int, clock_enable, instances

# key -> (text, width, polynomial, seed, reflect in, reflect out, final xor, check value of "123456789")
# (same table as csp/tools/database/sp28038/ip_crc.py)
PRESETS: dict[str, tuple[str, int, int, int, bool, bool, int, int]] = {
    "crc8": ("CRC-8 (SMBus, poly 0x07)", 8, 0x07, 0x00, False, False, 0x00, 0xF4),
    "crc8_maxim": ("CRC-8/MAXIM (1-Wire, poly 0x31, reflected)", 8, 0x31, 0x00, True, True, 0x00, 0xA1),
    "crc16_ccitt_false": ("CRC-16/CCITT-FALSE (poly 0x1021, seed 0xFFFF)", 16, 0x1021, 0xFFFF, False, False, 0x0000,
                          0x29B1),
    "crc16_xmodem": ("CRC-16/XMODEM (poly 0x1021, seed 0)", 16, 0x1021, 0x0000, False, False, 0x0000, 0x31C3),
    "crc16_kermit": ("CRC-16/KERMIT (poly 0x1021, reflected)", 16, 0x1021, 0x0000, True, True, 0x0000, 0x2189),
    "crc16_modbus": ("CRC-16/MODBUS (poly 0x8005, seed 0xFFFF, reflected)", 16, 0x8005, 0xFFFF, True, True, 0x0000,
                     0x4B37),
    "crc16_arc": ("CRC-16/ARC (IBM, poly 0x8005, reflected)", 16, 0x8005, 0x0000, True, True, 0x0000, 0xBB3D),
    "crc32": ("CRC-32 (Ethernet, zlib)", 32, 0x04C11DB7, 0xFFFFFFFF, True, True, 0xFFFFFFFF, 0xCBF43926),
    "crc32_mpeg2": ("CRC-32/MPEG-2 (STM32 CRC unit default)", 32, 0x04C11DB7, 0xFFFFFFFF, False, False, 0x00000000,
                    0x0376E6E7),
    "crc32c": ("CRC-32C (Castagnoli)", 32, 0x1EDC6F41, 0xFFFFFFFF, True, True, 0xFFFFFFFF, 0xE3069283),
}
CHECK_INPUT = b"123456789"


def _reflect(value: int, bits: int) -> int:
    out = 0
    for i in range(bits):
        if value & (1 << i):
            out |= 1 << (bits - 1 - i)
    return out


def reference_crc(data: bytes, width: int, poly: int, init: int, refin: bool, refout: bool, xorout: int) -> int:
    """Bitwise Rocksoft model CRC (used for CSP_CRC_CHECK)."""
    mask = (1 << width) - 1
    top = 1 << (width - 1)
    reg = init & mask
    for byte in data:
        if refin:
            byte = _reflect(byte, 8)
        for bit in range(7, -1, -1):
            feedback = bool(reg & top) ^ bool(byte & (1 << bit))
            reg = (reg << 1) & mask
            if feedback:
                reg ^= poly
    if refout:
        reg = _reflect(reg, width)
    return (reg ^ xorout) & mask


def _hex(project: Project, path: str, width: int) -> int:
    text = str(cfg(project, path)).strip()
    try:
        value = int(text, 16)  # "0x1021" or "1021"
    except ValueError:
        raise ConfigError(f"{path}: {text!r} is not a hexadecimal number (e.g. 0x1021)")
    if not 0 <= value < (1 << width):
        raise ConfigError(f"{path}: {text} does not fit in {width} bits")
    return value


def crc_parameters(project: Project) -> tuple[str, int, int, int, bool, bool, int]:
    """(name, width, poly, init, refin, refout, xorout) of the configured algorithm."""
    preset = str(cfg(project, "CRC.preset"))
    if preset in PRESETS:
        text, width, poly, init, refin, refout, xorout, _check = PRESETS[preset]
        return text, width, poly, init, refin, refout, xorout
    if preset != "custom":
        raise ConfigError(f"CRC: unknown algorithm {preset!r}")
    width = cfg_int(project, "CRC.width")
    if not 3 <= width <= 32:
        raise ConfigError(f"CRC: width {width} is outside 3..32 bits")
    poly = _hex(project, "CRC.polynomial", width)
    if poly & 1 == 0:
        raise ConfigError(f"CRC: polynomial 0x{poly:X} must include the x^0 term (odd value)")
    return (f"custom CRC-{width}", width, poly, _hex(project, "CRC.seed", width),
            cfg_bool(project, "CRC.reflect_in"), cfg_bool(project, "CRC.reflect_out"),
            _hex(project, "CRC.xor_out", width))


def engine_settings(width: int, poly: int, init: int, refin: bool, refout: bool, xorout: int) -> dict:
    """Register values of the CRC engine for a Rocksoft parameter set."""
    engine = 16 if width <= 16 else 32
    shift = engine - width
    mask = (1 << width) - 1
    fxor = xorout == mask
    return {
        "engine": engine,
        "shift": shift,
        "mask": mask,
        "gpoly": poly << shift,
        "seed": init << shift,
        "tot": 2 if refin else 3,
        "totr": 2 if refout else 0,
        "fxor": fxor,
        "sw_xor": 0 if fxor else xorout,
    }


def _model(project: Project, summary=None) -> Model:
    m = Model()
    if not instances(project, "CRC") or str(cfg(project, "CRC.mode")) == "disable":
        return m
    name, width, poly, init, refin, refout, xorout = crc_parameters(project)
    e = engine_settings(width, poly, init, refin, refout, xorout)
    check = reference_crc(CHECK_INPUT, width, poly, init, refin, refout, xorout)
    digits = 4 if e["engine"] == 16 else 8
    m.defines += [
        f"/* {name}: width {width}, poly 0x{poly:X}, init 0x{init:X}, refin {str(refin).lower()}, "
        f"refout {str(refout).lower()}, xorout 0x{xorout:X} */",
        f"#define CSP_CRC_WIDTH ({width}U)",
        f"#define CSP_CRC_CHECK ({c_hex(check, digits)}) /* csp_crc_compute(\"123456789\", 9U) */",
        f"#define CSP_CRC_ENGINE_POLY ({c_hex(e['gpoly'], digits)}) /* GPOLY"
        + (f": poly << {e['shift']} on the {e['engine']}-bit engine" if e["shift"] else "") + " */",
        f"#define CSP_CRC_ENGINE_SEED ({c_hex(e['seed'], digits)})",
        f"#define CSP_CRC_CTRL_SEED (CRC_CTRL_TCRC_SET({1 if e['engine'] == 32 else 0}U) | "
        f"CRC_CTRL_TOTR_SET({e['totr']}U) | CRC_CTRL_FXOR_SET({1 if e['fxor'] else 0}U))",
        f"#define CSP_CRC_CTRL (CSP_CRC_CTRL_SEED | CRC_CTRL_TOT_SET({e['tot']}U)) /* input "
        + ("reflected: bits and bytes" if refin else "bytes transposed: data[0] first") + " */",
    ]
    read = "CRC_Get16bitResult(CRC)" if e["engine"] == 16 else "CRC_Get32bitResult(CRC)"
    if e["shift"] and not refout:
        extract = f"(raw >> {e['shift']}U)"
    elif e["shift"]:
        extract = f"(raw & {c_hex(e['mask'], digits)})"
    else:
        extract = "raw"
    result = extract if not e["sw_xor"] else f"{extract} ^ {c_hex(e['sw_xor'], digits)}"
    m.functions += [
        Function(
            "csp_crc_start",
            [
                "/* RM 11.2.1: protocol and polynomial first, then the seed with CTRL[WAS] = 1. The seed is",
                "   written with TOT = 00 so that it is never transposed. */",
                "CRC->CTRL = CSP_CRC_CTRL_SEED;",
                "CRC->GPOLY = CSP_CRC_ENGINE_POLY;",
                "CRC->CTRL = CSP_CRC_CTRL_SEED | CRC_CTRL_WAS_MASK;",
                "CRC->DATA = CSP_CRC_ENGINE_SEED;",
                "CRC->CTRL = CSP_CRC_CTRL; /* WAS = 0: data from now on */",
            ],
            "start a new checksum (loads the seed)",
            user_code=False,
        ),
        Function("csp_crc_update", ["CRC_WriteData(CRC, data, len);"], "add data to the running checksum",
                 signature="const uint8_t *data, size_t len", user_code=False),
        Function(
            "csp_crc_result",
            [f"uint32_t raw = {read};", "", f"return {result};"],
            f"{name} of the data written since csp_crc_start()",
            returns="uint32_t",
            user_code=False,
        ),
        Function(
            "csp_crc_compute",
            ["csp_crc_start();", "csp_crc_update(data, len);", "return csp_crc_result();"],
            f"{name} of a buffer (CSP_CRC_CHECK for \"123456789\")",
            signature="const uint8_t *data, size_t len",
            returns="uint32_t",
            user_code=False,
        ),
    ]
    m.init += clock_enable("CRC") + ["csp_crc_start();"]
    m.notes.append(f"{name}; engine {e['engine']} bits, check value 0x{check:X}")
    return m
