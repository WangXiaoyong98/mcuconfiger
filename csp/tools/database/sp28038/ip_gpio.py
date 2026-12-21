"""GPIO / PORT pin configuration (pin IP: configs.GPIO.<pin>.<param>).

Presets match the pin modes of the summary: GPIO:Input, GPIO:Output,
GPIO:Analog, and GPIO:Peripheral for alternate functions.
"""

from __future__ import annotations

from ipdsl import IP, Enum, Int, Ref, T, V

from .common import G_ADVANCED, G_BASIC, G_INT, Context

DEFINE = "sp28038_gpio"

PULL = [V("none", "No pull", "无上下拉"), V("pullup", "Pull-up", "上拉"), V("pulldown", "Pull-down", "下拉")]
IRQC = [
    V("none", "Disable", "禁用"),
    V("rising", "Interrupt on rising edge", "上升沿中断"),
    V("falling", "Interrupt on falling edge", "下降沿中断"),
    V("both", "Interrupt on both edges", "双边沿中断"),
    V("low", "Interrupt while low", "低电平中断"),
    V("high", "Interrupt while high", "高电平中断"),
    V("dma_rising", "DMA request on rising edge", "上升沿 DMA 请求"),
    V("dma_falling", "DMA request on falling edge", "下降沿 DMA 请求"),
    V("dma_both", "DMA request on both edges", "双边沿 DMA 请求"),
]


def build(ctx: Context) -> IP:
    ip = IP("GPIO")
    ip.add(
        Enum("level", T("Initial output level", "初始输出电平"),
             [V("low", "Low", "低电平"), V("high", "High", "高电平")], default="low",
             description=T("Level written to the output latch before the pin becomes an output.",
                           "引脚切换为输出前写入输出锁存器的电平。"), group=G_BASIC),
        Enum("output_type", T("Output type", "输出类型"),
             [V("push_pull", "Push-pull", "推挽"), V("open_drain", "Open-drain", "开漏")], default="push_pull",
             description=T("PCR.ODE", "PCR.ODE"), group=G_BASIC),
        Enum("pull", T("Pull-up / pull-down", "上拉/下拉"), PULL, default="none",
             description=T("PCR.PU / PCR.PD", "PCR.PU / PCR.PD"), group=G_BASIC),
        Enum("slew", T("Slew rate", "压摆率"),
             [V("fast", "Fast", "快"), V("slow", "Slow (PCR.SRE)", "慢 (PCR.SRE)")], default="fast",
             description=T("PCR.SRE slows the output edges to reduce EMI.", "PCR.SRE 降低输出边沿速度以减小 EMI。"),
             group=G_ADVANCED),
        Enum("filter", T("Digital filter", "数字滤波"),
             [V("disable", "Disable", "禁用"), V("enable", "Enable", "使能")], default="disable",
             description=T("PORTx DFER: glitch filter; the width is set per port in the GPIO configuration, the clock on the clock page.",
                           "PORTx DFER：毛刺滤波器；宽度在 GPIO 配置中按端口设置，时钟在时钟配置页选择。"), group=G_ADVANCED),
        Enum("interrupt", T("Pin interrupt (PCR.IRQC)", "引脚中断 (PCR.IRQC)"), IRQC, default="none",
             description=T("Raises the GPIOA/GPIOB interrupt (enable it in NVIC) or a DMA request.",
                           "产生 GPIOA/GPIOB 中断 (需在 NVIC 中使能) 或 DMA 请求。"), group=G_INT),
    )
    for port in ("A", "B"):
        ip.add(
            Int(f"port{port.lower()}_filter_width", T(f"PORT{port} filter width", f"PORT{port} 滤波宽度"),
                default=3, min=0, max=31,
                description=T("PORTx DFWR.FILT: glitches shorter than this many filter clocks are ignored. "
                              "The filter clock (bus clock or LPO) is selected on the clock configuration page.",
                              "PORTx DFWR.FILT：短于该数量滤波时钟周期的毛刺被忽略。"
                              "滤波时钟 (总线时钟或 LPO) 在时钟配置页选择。"),
                group=T(f"PORT{port} digital filter", f"PORT{port} 数字滤波")),
        )

    ip.preset("Input", ["pull", "filter", "interrupt"])
    ip.preset("Output", {"level": {}, "output_type": {}, "pull": {}, "slew": {}})
    ip.preset("Peripheral", ["output_type", "pull", "slew", "filter"])
    ip.preset("Analog", {})
    ip.overview({name: Ref() for name in ("level", "output_type", "pull", "slew", "filter", "interrupt")})
    ip.configurations(["porta_filter_width", "portb_filter_width"])
    return ip
