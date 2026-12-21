"""LPTIM: 16-bit low power timer / pulse counter (Kinetis LPTMR style, RM chapter 24).

PSR[PCS] clock sources (RM table 24-1): 0 = IOSC 8 MHz, 1 = LPO 1 kHz,
2 = IOSC 30 kHz, 3 = external oscillator, selected by SYSCTL.lptim_clksrc
(clock configuration page). Pulse counter inputs
LPTIM_INPUT0..3 (CSR[TPS], RM table 24-2) are the LPTIM_0..3 pins
(LPTIM:ALT0..3).
"""

from __future__ import annotations

from chipdata import irq
from ipdsl import AND, IP, Bool, Enum, Float, Int, Ref, T, V, eq, ne

from .common import G_BASIC, G_CLOCK, G_INT, PERIPHERAL, Context

DEFINE = "sp28038_lptim"
ACTIVE = ne("mode", "disable")
TIMER = eq("mode", "timer")
PULSE = AND(ACTIVE, ne("mode", "timer"))
# RM table 2-x lists vector 108 (LPTIM_IRQn in sp28038.h); usable once chipdata.irq has it
HAS_VECTOR = "LPTIM" in irq.by_name()


def build(ctx: Context) -> IP:
    ip = IP("LPTIM")
    pulse_values = [
        V(f"pulse{n}", f"Pulse counter on LPTIM_{n} (input {n})", f"脉冲计数，输入 LPTIM_{n} (输入 {n})",
          signals={f"ALT{n}": PERIPHERAL})
        for n in range(4)
    ]
    ip.add(
        Enum("mode", T("Mode", "模式"),
             [V("disable", "Disable", "禁用"), V("timer", "Time counter", "定时计数"), *pulse_values],
             default="disable",
             description=T("CSR[TMS]/CSR[TPS]. Pulse counter modes assign the LPTIM_n pin automatically.",
                           "CSR[TMS]/CSR[TPS]。脉冲计数模式自动分配 LPTIM_n 引脚。")),
        Enum("prescaler", T("Prescaler", "预分频"),
             [V("auto", "Automatic (finest resolution)", "自动 (最高分辨率)"), V("bypass", "Bypass (/1)", "旁路 (/1)"),
              *[V(f"div{1 << (i + 1)}", f"/{1 << (i + 1)}", f"/{1 << (i + 1)}") for i in range(16)]],
             default="auto",
             description=T("PSR[PBYP]/PSR[PRESCALE]: counter clock = source / 2^(PRESCALE + 1). The LPTIM clock "
                           "(PSR[PCS], RM 4.2.5.4 / table 24-1: LPO, OSCCLK_30K, OSCCLK 8 MHz, SOSC_CLK) is selected "
                           "on the clock configuration page; it must keep running in the low power modes the timer "
                           "is used in (LPO and IOSC 30 kHz run in stop mode).",
                           "PSR[PBYP]/PSR[PRESCALE]：计数时钟 = 时钟源 / 2^(PRESCALE + 1)。LPTIM 时钟 (PSR[PCS]，"
                           "RM 4.2.5.4 / 表 24-1：LPO、OSCCLK_30K、OSCCLK 8 MHz、SOSC_CLK) 在时钟配置页面选择；"
                           "所选时钟必须在定时器工作的低功耗模式下保持运行 (LPO 与 30 kHz 振荡器在停止模式下运行)。"),
             group=G_CLOCK),
        Enum("glitch_filter", T("Glitch filter", "毛刺滤波"),
             [V("bypass", "Off", "关闭"),
              *[V(f"f{1 << i}", f"{1 << i} clock edges", f"{1 << i} 个时钟沿") for i in range(1, 16)]],
             default="bypass",
             description=T("PSR[PRESCALE] in pulse counter mode: the input must be stable for this many rising edges "
                           "of the selected clock.",
                           "脉冲计数模式下的 PSR[PRESCALE]：输入需在所选时钟的这么多个上升沿内保持稳定。"),
             group=G_CLOCK),
        Float("period_ms", T("Period (ms)", "周期 (ms)"), default=1000.0, min=0.0001, max=4.3e9,
              description=T("Compare period: CMR = ticks - 1; TCF (interrupt, hardware trigger) is set every period.",
                            "比较周期：CMR = 计数 - 1；每个周期置位 TCF (中断、硬件触发)。"),
              group=G_BASIC),
        Int("pulse_count", T("Pulses per compare event", "每次比较事件的脉冲数"), default=1, min=1, max=65536,
            description=T("TCF is set after this many pulses (CMR = count - 1).", "计满该脉冲数后置位 TCF (CMR = 数量 - 1)。"),
            group=G_BASIC),
        Enum("polarity", T("Count on", "计数边沿"),
             [V("rising", "Rising edge (active high)", "上升沿 (高有效)"),
              V("falling", "Falling edge (active low)", "下降沿 (低有效)")],
             default="rising", description=T("CSR[TPP]", "CSR[TPP]"), group=G_BASIC),
        Bool("free_running", T("Free running counter", "自由运行计数器"), default=False,
             description=T("CSR[TFC] = 1: CNR wraps at 0xFFFF instead of resetting on the compare match.",
                           "CSR[TFC] = 1：CNR 在 0xFFFF 溢出时复位，而不是在比较匹配时复位。"),
             group=G_BASIC),
        Bool("start", T("Start in csp_lptim_init()", "在 csp_lptim_init() 中启动"), default=True,
             description=T("Otherwise start the timer with csp_lptim_start().", "否则调用 csp_lptim_start() 启动。"),
             group=G_BASIC),
        Bool("interrupt", T("Compare interrupt", "比较中断"), default=False,
             description=T("CSR[TIE]; needs the LPTIM vector (IRQ 108) enabled in NVIC; the handler calls "
                           "csp_lptim_callback(). Wakes the core from low power modes.",
                           "CSR[TIE]；需要在 NVIC 中使能 LPTIM 中断 (IRQ 108)，中断处理函数调用 csp_lptim_callback()。"
                           "可将内核从低功耗模式唤醒。"),
             group=G_INT, enabled=HAS_VECTOR),
    )
    ip.modes(["mode"])
    ip.configurations(
        {
            "prescaler": Ref(condition=TIMER),
            "glitch_filter": Ref(condition=PULSE),
            "period_ms": Ref(condition=TIMER),
            "pulse_count": Ref(condition=PULSE),
            "polarity": Ref(condition=PULSE),
            "free_running": {},
            "start": {},
            "interrupt": {},
        },
        condition=ACTIVE,
    )
    ip.activated(ACTIVE)
    return ip
