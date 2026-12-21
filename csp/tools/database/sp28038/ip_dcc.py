"""DCC1/DCC2: dual clock comparator (TI DCC style, dcc.h).

Counter 0 counts the reference clock, counter 1 the clock under test; both
start together and must reach zero inside the valid window. Sources (dcc.h):

    DCC1: counter 0 = IOSC 8 MHz, counter 1 = XOSC | PLLRAWCLK | IOSC 30 kHz
    DCC2: counter 0 = XOSC,       counter 1 = IOSC 8 MHz | PLLRAWCLK | IOSC 30 kHz

The generator computes the seeds with the algorithm of DCC_verifyClockFrequency()
from the clock tree frequencies (see filters/dcc.py).
"""

from __future__ import annotations

from chipdata import irq
from ipdsl import IP, Bool, Enum, Float, Ref, T, V, AND, eq, ne

from .common import G_BASIC, G_INT, Context

DEFINE = "sp28038_dcc"
ACTIVE = ne("mode", "disable")
IS_DCC1 = "'${IP_INSTANCE}' == 'DCC1'"
IS_DCC2 = "'${IP_INSTANCE}' == 'DCC2'"
VECTORS = irq.by_name()
# DCC2_INTR/DCC2_ERR (IRQ 110/112 in sp28038.h) are not in the vector table of chipdata.irq yet
DCC2_VECTORS = "DCC2_INTR" in VECTORS and "DCC2_ERR" in VECTORS
VECTOR_OK = None if DCC2_VECTORS else IS_DCC1  # None: every instance has its vectors


def build(ctx: Context) -> IP:
    ip = IP("DCC")
    ip.add(
        Enum("mode", T("Mode", "模式"),
             [V("disable", "Disable", "禁用"),
              V("single", "Single shot (one measurement window)", "单次 (一个测量窗口)"),
              V("continuous", "Continuous monitoring", "连续监测")],
             default="disable",
             description=T("Reference (counter 0): DCC1 = IOSC 8 MHz, DCC2 = XOSC. GCTRL[SINGLESHOT].",
                           "参考时钟 (计数器 0)：DCC1 = 内部 8 MHz，DCC2 = 外部振荡器。GCTRL[SINGLESHOT]。")),
        Enum("clock1", T("Clock under test (counter 1)", "被测时钟 (计数器 1)"),
             [V("XOSC", "External oscillator (DCC1)", "外部振荡器 (DCC1)", enabled=IS_DCC1),
              V("IOSC8M", "IOSC 8 MHz (DCC2)", "内部 8 MHz 振荡器 (DCC2)", enabled=IS_DCC2),
              V("PLL", "PLLRAWCLK", "PLLRAWCLK"),
              V("IOSC30K", "IOSC 30 kHz", "内部 30 kHz 振荡器")],
             default="IOSC30K",
             description=T("CLKSRC1. The expected frequency comes from the clock tree (XOSC frequency, PLL output).",
                           "CLKSRC1。期望频率取自时钟树 (外部振荡器频率、PLL 输出)。"),
             group=G_BASIC),
        Float("allowed_error", T("Allowed frequency deviation (%)", "允许的频率偏差 (%)"), default=3.0, min=0.01,
              max=50.0,
              description=T("freqerr of the TI algorithm: must cover the accuracy of both clocks (the internal "
                            "oscillators are only a few % accurate).",
                            "TI 算法中的 freqerr：必须覆盖两个时钟的精度 (内部振荡器精度仅为几个 %)。"),
              group=G_BASIC),
        Float("tolerance", T("Measurement tolerance (%)", "测量容差 (%)"), default=1.0, min=0.01, max=50.0,
              description=T("DCC error tolerance: window = total counting error / tolerance. Smaller values give "
                            "longer windows.",
                            "DCC 误差容差：窗口 = 计数总误差 / 容差。数值越小窗口越长。"),
              group=G_BASIC),
        Bool("start", T("Start in csp_dcc_init()", "在 csp_dcc_init() 中启动"), default=True,
             description=T("Otherwise start the measurement with csp_dccN_start().", "否则调用 csp_dccN_start() 启动测量。"),
             group=G_BASIC),
        Bool("done_interrupt", T("Done interrupt", "完成中断"), default=False,
             description=T("GCTRL[DONEENA] (single shot): DCCn_INTR vector, calls csp_dccN_done_callback().",
                           "GCTRL[DONEENA] (单次模式)：DCCn_INTR 中断，调用 csp_dccN_done_callback()。"),
             group=G_INT, enabled=AND(VECTOR_OK, eq("mode", "single"))),
        Bool("error_interrupt", T("Error interrupt", "错误中断"), default=False,
             description=T("GCTRL[ERRENA]: DCCn_ERR vector, calls csp_dccN_error_callback().",
                           "GCTRL[ERRENA]：DCCn_ERR 中断，调用 csp_dccN_error_callback()。"),
             group=G_INT, enabled=VECTOR_OK),
    )
    ip.modes(["mode"])
    ip.configurations(
        {
            "clock1": {},
            "allowed_error": {},
            "tolerance": {},
            "start": {},
            "done_interrupt": Ref(condition=AND(ACTIVE, eq("mode", "single"))),
            "error_interrupt": {},
        },
        condition=ACTIVE,
    )
    ip.activated(ACTIVE)
    return ip
