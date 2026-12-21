"""CRC: programmable 16/32-bit CRC engine (Kinetis CRC style, RM chapter 11).

The hardware computes 16- and 32-bit CRCs with any polynomial and seed,
transposes input (reflect in) and output (reflect out) and complements the
result (final XOR 0xFFFF / 0xFFFFFFFF). Narrower CRCs (CRC-8, ...) run on the
16/32-bit engine with the polynomial and the seed shifted to the top bits;
other final XOR values are applied in software by csp_crc_compute().
"""

from __future__ import annotations

from ipdsl import IP, Bool, Enum, Int, Ref, Str, T, V, eq, ne, AND

from .common import G_BASIC, Context

DEFINE = "sp28038_crc"
ACTIVE = ne("mode", "disable")
CUSTOM = AND(ACTIVE, eq("preset", "custom"))

# name -> (text, width, polynomial, seed, reflect in, reflect out, final xor, check value of "123456789")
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


def build(ctx: Context) -> IP:
    ip = IP("CRC")
    ip.add(
        Enum("mode", T("Mode", "模式"), [V("disable", "Disable", "禁用"), V("enable", "Enable", "使能")],
             default="disable",
             description=T("Generates csp_crc_compute() / csp_crc_start() / csp_crc_update() / csp_crc_result().",
                           "生成 csp_crc_compute() / csp_crc_start() / csp_crc_update() / csp_crc_result()。")),
        Enum("preset", T("Algorithm", "算法"),
             [*[V(key, text, text) for key, (text, *_rest) in PRESETS.items()],
              V("custom", "Custom", "自定义")],
             default="crc16_ccitt_false",
             description=T("Rocksoft model parameters (width, poly, init, refin, refout, xorout).",
                           "Rocksoft 模型参数 (宽度、多项式、初值、输入反转、输出反转、结果异或)。"),
             group=G_BASIC),
        Int("width", T("Width (bits)", "宽度 (位)"), default=16, min=3, max=32,
            description=T("16 and 32 bits run natively; other widths use the next engine size with shifted "
                          "polynomial/seed.",
                          "16 和 32 位由硬件直接计算；其他宽度使用更大的引擎并移位多项式/初值。"),
            group=G_BASIC),
        Str("polynomial", T("Polynomial (hex, without the x^width term)", "多项式 (十六进制，不含最高次项)"),
            default="0x1021", description=T("GPOLY, normal (MSB first) notation, e.g. 0x04C11DB7.",
                                            "GPOLY，常规 (高位在前) 表示，例如 0x04C11DB7。"),
            group=G_BASIC),
        Str("seed", T("Initial value (hex)", "初始值 (十六进制)"), default="0xFFFF",
            description=T("Seed written with CTRL[WAS] = 1 (unreflected notation).", "CTRL[WAS] = 1 时写入的种子 (不反转表示)。"),
            group=G_BASIC),
        Bool("reflect_in", T("Reflect input bytes", "输入字节反转"), default=False,
             description=T("CTRL[TOT] = 10 (bits and bytes) instead of 11 (bytes).", "CTRL[TOT] = 10 (位与字节)，否则为 11 (字节)。"),
             group=G_BASIC),
        Bool("reflect_out", T("Reflect result", "结果反转"), default=False,
             description=T("CTRL[TOTR] = 10.", "CTRL[TOTR] = 10。"), group=G_BASIC),
        Str("xor_out", T("Final XOR (hex)", "结果异或值 (十六进制)"), default="0x0000",
            description=T("All ones uses CTRL[FXOR]; other values are applied in software.",
                          "全 1 时使用 CTRL[FXOR]，其他值由软件异或。"),
            group=G_BASIC),
    )
    ip.modes(["mode"])
    ip.configurations(
        {
            "preset": {},
            "width": Ref(condition=CUSTOM),
            "polynomial": Ref(condition=CUSTOM),
            "seed": Ref(condition=CUSTOM),
            "reflect_in": Ref(condition=CUSTOM),
            "reflect_out": Ref(condition=CUSTOM),
            "xor_out": Ref(condition=CUSTOM),
        },
        condition=ACTIVE,
    )
    ip.activated(ACTIVE)
    return ip
