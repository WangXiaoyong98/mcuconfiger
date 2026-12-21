"""EWM: external watchdog monitor (Kinetis EWM style, RM chapter 26).

The 8-bit counter runs from the LPO 1 kHz clock divided by PSR + 1. A refresh
(0xB4, 0x2C) is valid while CMPL < counter < CMPH; otherwise, or when the
counter passes CMPH, EWM_OUT_b asserts (and the interrupt fires). Every
control register is write-once after reset.
"""

from __future__ import annotations

from ipdsl import IP, AND, Bool, Enum, Float, Ref, T, V, eq, ne

from .common import G_BASIC, G_INT, PERIPHERAL, Context

DEFINE = "sp28038_ewm"
ACTIVE = ne("mode", "disable")


def build(ctx: Context) -> IP:
    ip = IP("EWM")
    ip.add(
        Enum("mode", T("Mode", "模式"),
             [V("disable", "Disable", "禁用"),
              V("out", "Enable with EWM_OUT_b output", "使能，EWM_OUT_b 输出", signals={"OUT_B": PERIPHERAL}),
              V("in_out", "Enable with EWM_IN input and EWM_OUT_b output", "使能，EWM_IN 输入 + EWM_OUT_b 输出",
                signals={"IN": PERIPHERAL, "OUT_B": PERIPHERAL}),
              V("internal", "Enable without pins (interrupt only)", "使能，不使用引脚 (仅中断)")],
             default="disable",
             description=T("CTRL[EWMEN]/CTRL[INEN]. Pins: EWM_IN = GPIO24, EWM_OUT_b = GPIO39. The EWM cannot be "
                           "re-enabled after it was disabled (write-once).",
                           "CTRL[EWMEN]/CTRL[INEN]。引脚：EWM_IN = GPIO24，EWM_OUT_b = GPIO39。EWM 禁用后无法再次使能 "
                           "(只写一次)。")),
        Float("timeout_ms", T("Timeout (ms)", "超时时间 (ms)"), default=100.0, min=2.0, max=65024.0,
              description=T("Refresh deadline: csp_ewm_refresh() must be called within this time (CMPH ticks of "
                            "LPO / (PSR + 1)), otherwise EWM_OUT_b asserts.",
                            "刷新期限：须在该时间内调用 csp_ewm_refresh() (LPO / (PSR + 1) 的 CMPH 个节拍)，否则 "
                            "EWM_OUT_b 输出有效。"),
              group=G_BASIC),
        Float("window_ms", T("Earliest refresh (ms, 0 = none)", "最早刷新时间 (ms，0 为不限制)"), default=0.0, min=0.0,
              max=65024.0,
              description=T("CMPL + 1 ticks: a refresh before this time is illegal and asserts EWM_OUT_b.",
                            "CMPL + 1 个节拍：早于该时间的刷新为非法刷新，EWM_OUT_b 输出有效。"),
              group=G_BASIC),
        Enum("input_polarity", T("EWM_IN asserted level", "EWM_IN 有效电平"),
             [V("low", "Low (default)", "低电平 (默认)"), V("high", "High", "高电平")], default="low",
             description=T("CTRL[ASSIN]: an asserted EWM_IN asserts EWM_OUT_b.", "CTRL[ASSIN]：EWM_IN 有效时 EWM_OUT_b 输出有效。"),
             group=G_BASIC),
        Bool("interrupt", T("Interrupt when EWM_OUT_b asserts", "EWM_OUT_b 有效时产生中断"), default=False,
             description=T("CTRL[INTEN]; needs WWDT_EWM enabled in NVIC. The shared handler clears INTEN and calls "
                           "csp_ewm_callback().",
                           "CTRL[INTEN]；需要在 NVIC 中使能 WWDT_EWM。共享中断处理函数清除 INTEN 并调用 csp_ewm_callback()。"),
             group=G_INT),
    )
    ip.modes(["mode"])
    ip.configurations(
        {
            "timeout_ms": {},
            "window_ms": {},
            "input_polarity": Ref(condition=AND(ACTIVE, eq("mode", "in_out"))),
            "interrupt": {},
        },
        condition=ACTIVE,
    )
    ip.activated(ACTIVE)
    return ip
