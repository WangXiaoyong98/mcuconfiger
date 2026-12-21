"""CMP1/CMP2: the two analog comparators of the ACMP module (RM chapter 15).

Both inputs of each comparator are pins (CMP1: COMP1A + / COMP1B -, CMP2:
COMP2A + / COMP2B -, RM figure 15-1); there is no input mux and no internal
DAC on this silicon. Per comparator: fast/slow mode, hysteresis, output
polarity, digital output filter, blanking from an EPWM, edge event / interrupt. The
output reaches the EPWM X-BAR / Output X-BAR (COMPx_TRIGH/TRIGL, selected on
the XBAR page) and optionally a pin (CMPx:OUT). No vendor driver exists: the
generator programs ACMPCON1/2, ACMPCFG, ACMPIMSC directly.
"""

from __future__ import annotations

from ipdsl import IP, Bool, C, Enum, Int, Ref, T, V, ne

from .common import ANALOG, G_BASIC, G_INT, PERIPHERAL, Context

DEFINE = "sp28038_cmp"
ACTIVE = ne("mode", "disable")
G_FILTER = T("Output filter", "输出滤波")
G_BLANK = T("Blanking", "消隐")
INPUTS = {"INP": ANALOG, "INN": ANALOG}


def build(ctx: Context) -> IP:
    ip = IP("CMP")
    ip.add(
        Enum(
            "mode",
            T("Mode", "模式"),
            [
                V("disable", "Disable", "禁用"),
                V("enable", "Enable (output to X-BAR only)", "使能 (输出仅送往 X-BAR)", signals=INPUTS),
                V("enable_out", "Enable + output pin", "使能 + 输出引脚", signals={**INPUTS, "OUT": PERIPHERAL}),
            ],
            default="disable",
            description=T(
                "Positive input COMPxA, negative input COMPxB (analog pins, assigned automatically). The output "
                "feeds the EPWM X-BAR / Output X-BAR (COMPx_TRIGH/TRIGL, selected on the XBAR page); 'output pin' "
                "also routes it to a CMPx:OUT pin.",
                "正输入 COMPxA，负输入 COMPxB (模拟引脚，自动分配)。输出送往 EPWM X-BAR / 输出 X-BAR "
                "(COMPx_TRIGH/TRIGL，在 XBAR 页面选择)；“输出引脚”模式另外将其连到 CMPx:OUT 引脚。"),
        ),
        Enum("speed", T("Speed", "速度"), [V("fast", "Fast", "快速"), V("slow", "Slow (low power)", "慢速 (低功耗)")],
             default="fast", group=G_BASIC, description=T("ACMPCONx.SPEED", "ACMPCONx.SPEED")),
        Enum("hysteresis", T("Hysteresis", "迟滞"),
             [V("none", "0 mV", "0 mV"),
              V("mid", "35 mV (fast) / 25 mV (slow)", "35 mV (快速) / 25 mV (慢速)"),
              V("high", "100 mV (fast) / 25 mV (slow)", "100 mV (快速) / 25 mV (慢速)")],
             default="none", group=G_BASIC,
             description=T("ACMPCONx.PROG (RM table 15-4).", "ACMPCONx.PROG (RM 表 15-4)。")),
        Bool("invert", T("Invert output (high when P < N)", "输出取反 (P < N 时为高)"), default=False, group=G_BASIC,
             description=T("ACMPCFG.ACMPxPOLAR (RM table 15-6).", "ACMPCFG.ACMPxPOLAR (RM 表 15-6)。")),
        Bool("filter_enable", T("Digital output filter", "数字输出滤波"), default=False, group=G_FILTER,
             description=T("ACMPCONx.FLTEN: the output follows the comparator only after it was stable for the "
                           "filter time.", "ACMPCONx.FLTEN：比较器输出稳定达到滤波时间后输出才跟随变化。")),
        Int("filter_ns", T("Filter time (ns)", "滤波时间 (ns)"), default=200, min=1, max=100000, group=G_FILTER,
            enabled=C("filter_enable"),
            description=T("ACMPCONx.FILTER: rounded up to 1..255 bus clock cycles.",
                          "ACMPCONx.FILTER：向上取整为 1..255 个总线时钟周期。")),
        Bool("blank_enable", T("Blanking", "消隐"), default=False, group=G_BLANK,
             description=T("ACMPCONx.BLANKEN: force the output inactive during a window started by an EPWM (e.g. "
                           "to ignore the switching current spike, RM 15.2.2).",
                           "ACMPCONx.BLANKEN：在 EPWM 启动的窗口内屏蔽输出 (例如忽略开关电流尖峰，RM 15.2.2)。")),
        Enum("blank_source", T("Blanking source", "消隐信号源"),
             [V(f"epwm{i}", f"EPWM{i}", f"EPWM{i}") for i in range(1, 8)], default="epwm1", group=G_BLANK,
             enabled=C("blank_enable"), description=T("ACMPCONx.BLANKSEL", "ACMPCONx.BLANKSEL")),
        Int("blank_ns", T("Blanking window (ns)", "消隐窗口 (ns)"), default=500, min=1, max=100000, group=G_BLANK,
            enabled=C("blank_enable"),
            description=T("ACMPCONx.BLANKW: rounded up to 1..255 bus clock cycles.",
                          "ACMPCONx.BLANKW：向上取整为 1..255 个总线时钟周期。")),
        Enum("blank_order", T("Blanking / filter order", "消隐/滤波顺序"),
             [V("filter_first", "Filter, then blank", "先滤波后消隐"), V("blank_first", "Blank, then filter", "先消隐后滤波")],
             default="filter_first", group=G_BLANK, enabled=C("blank_enable"),
             description=T("ACMPCFG.ACMPxPREBLANK", "ACMPCFG.ACMPxPREBLANK")),
        Enum("event_edge", T("Event edge", "事件边沿"),
             [V("rising", "Rising edge", "上升沿"), V("falling", "Falling edge", "下降沿"),
              V("both", "Both edges", "双边沿")],
             default="rising", group=G_INT,
             description=T("ACMPCONx.INTMODE: output edge that sets the event flag ACMPRIS (poll it with "
                           "CSP_<CMP>_EVENT()).",
                           "ACMPCONx.INTMODE：置位事件标志 ACMPRIS 的输出边沿 (可用 CSP_<CMP>_EVENT() 轮询)。")),
        Bool("interrupt", T("Interrupt", "中断"), default=False, group=G_INT,
             description=T("ACMPIMSC: the event raises the CMPx interrupt. Enable the CMPx vector in NVIC to get the "
                           "generated handler and csp_<cmp>_callback().",
                           "ACMPIMSC：事件产生 CMPx 中断。在 NVIC 中使能 CMPx 向量即生成中断处理函数和 "
                           "csp_<cmp>_callback()。")),
    )
    ip.modes(["mode"])
    ip.configurations(
        {
            "speed": {},
            "hysteresis": {},
            "invert": {},
            "filter_enable": {},
            "filter_ns": Ref(condition=C("filter_enable")),
            "blank_enable": {},
            "blank_source": Ref(condition=C("blank_enable")),
            "blank_ns": Ref(condition=C("blank_enable")),
            "blank_order": Ref(condition=C("blank_enable")),
            "event_edge": {},
            "interrupt": {},
        },
        condition=ACTIVE,
    )
    ip.activated(ACTIVE)
    return ip
