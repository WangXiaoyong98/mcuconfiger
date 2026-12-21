"""PTIM: 4 channel periodic interrupt timer (Kinetis PIT style, RM chapter 23).

Every channel is a 32-bit down counter clocked by the bus clock
(LDVAL = ticks - 1). Channels 1..3 can be chained to the previous channel; a
chained channel counts expirations of the previous one. Channel n also
triggers DMA channel n (RM table 23-1) and can start ADC conversions
(ADCSOCxCTL[TRIGSEL]).
"""

from __future__ import annotations

from ipdsl import AND, IP, Bool, Enum, Float, Int, Ref, T, V, eq, ne

from .common import G_ADVANCED, Context

DEFINE = "sp28038_ptim"
ACTIVE = ne("mode", "disable")
CHANNELS = 4


def _group(ch: int) -> dict[str, str]:
    return T(f"Channel {ch}", f"通道 {ch}")


def build(ctx: Context) -> IP:
    ip = IP("PTIM")
    ip.add(
        Enum("mode", T("Mode", "模式"), [V("disable", "Disable", "禁用"), V("enable", "Periodic timer", "周期定时器")],
             default="disable",
             description=T("Enables the PTIM module (MCR[MDIS] = 0); the channels are configured below.",
                           "使能 PTIM 模块 (MCR[MDIS] = 0)，各通道在下方配置。")),
        Bool("run_in_debug", T("Run in debug mode", "调试模式下继续运行"), default=False,
             description=T("MCR[FRZ] = 0: the timers keep counting while the core is halted by the debugger.",
                           "MCR[FRZ] = 0：内核被调试器暂停时定时器继续计数。"), group=G_ADVANCED),
    )
    refs: dict[str, dict] = {"run_in_debug": {}}
    for ch in range(CHANNELS):
        p = f"ch{ch}_"
        on = f"configs.${{IP_INSTANCE}}.{p}enable"
        timed = AND(on, f"not configs.${{IP_INSTANCE}}.{p}chain") if ch else on
        ip.add(
            Bool(f"{p}enable", T(f"Channel {ch}", f"通道 {ch}"), default=ch == 0,
                 description=T(f"Use timer channel {ch} (TCTRL{ch}).", f"使用定时器通道 {ch} (TCTRL{ch})。"),
                 group=_group(ch)),
            Enum(f"{p}timing", T("Timing given as", "定时方式"),
                 [V("period", "Period (us)", "周期 (us)"), V("frequency", "Frequency (Hz)", "频率 (Hz)")],
                 default="period",
                 description=T("LDVAL is computed from the bus clock; the generated code shows the exact value.",
                               "LDVAL 由总线时钟计算，生成代码注释中给出实际值。"),
                 group=_group(ch), enabled=on),
            Float(f"{p}period_us", T("Period (us)", "周期 (us)"), default=1000.0, min=0.001, max=4.0e9,
                  description=T("Time between two timer expirations (interrupt / DMA / ADC trigger).",
                                "两次定时器到期 (中断 / DMA / ADC 触发) 之间的时间。"),
                  group=_group(ch), enabled=on),
            Float(f"{p}freq_hz", T("Frequency (Hz)", "频率 (Hz)"), default=1000.0, min=0.001, max=60.0e6,
                  description=T("Rate of the timer expirations.", "定时器到期的频率。"), group=_group(ch), enabled=on),
            Bool(f"{p}interrupt", T("Interrupt", "中断"), default=False,
                 description=T(f"TCTRL{ch}[TIE]. Needs PTIM_CH{ch} enabled in NVIC; the handler calls "
                               f"csp_ptim_ch{ch}_callback().",
                               f"TCTRL{ch}[TIE]。需要在 NVIC 中使能 PTIM_CH{ch}，中断处理函数调用 "
                               f"csp_ptim_ch{ch}_callback()。"),
                 group=_group(ch), enabled=on),
            Bool(f"{p}start", T("Start in csp_ptim_init()", "在 csp_ptim_init() 中启动"), default=True,
                 description=T("Otherwise start the channel with csp_ptim_start().",
                               "否则调用 csp_ptim_start() 启动该通道。"),
                 group=_group(ch), enabled=on),
        )
        refs[f"{p}enable"] = {}
        if ch:
            ip.add(
                Bool(f"{p}chain", T(f"Chain to channel {ch - 1}", f"级联到通道 {ch - 1}"), default=False,
                     description=T(f"TCTRL{ch}[CHN]: the channel counts expirations of channel {ch - 1} "
                                   "(longer periods, 64-bit lifetime timer with channels 0+1).",
                                   f"TCTRL{ch}[CHN]：本通道对通道 {ch - 1} 的到期次数计数 (更长周期，通道 0+1 组成 "
                                   "64 位 lifetime 定时器)。"),
                     group=_group(ch), enabled=on),
                Int(f"{p}chain_count", T(f"Channel {ch - 1} expirations per period", f"每周期通道 {ch - 1} 到期次数"),
                    default=10, min=1, max=4294967295,
                    description=T(f"Period = count x period of channel {ch - 1} (LDVAL{ch} = count - 1).",
                                  f"周期 = 次数 x 通道 {ch - 1} 的周期 (LDVAL{ch} = 次数 - 1)。"),
                    group=_group(ch), enabled=on),
            )
            refs[f"{p}chain"] = Ref(condition=on)
            refs[f"{p}chain_count"] = Ref(condition=AND(on, f"configs.${{IP_INSTANCE}}.{p}chain"))
        refs[f"{p}timing"] = Ref(condition=timed)
        refs[f"{p}period_us"] = Ref(condition=AND(timed, eq(f"{p}timing", "period")))
        refs[f"{p}freq_hz"] = Ref(condition=AND(timed, eq(f"{p}timing", "frequency")))
        refs[f"{p}interrupt"] = Ref(condition=on)
        refs[f"{p}start"] = Ref(condition=on)
    ip.modes(["mode"])
    ip.configurations(refs, condition=ACTIVE)
    ip.activated(ACTIVE)
    return ip
