"""XINT1..5 external interrupts (GPIO -> Input X-BAR -> XINTn -> NVIC / DMAMUX).

Each XINT reads a fixed Input X-BAR input (RM table 9-1): XINT1 = INPUT4,
XINT2 = INPUT5, XINT3 = INPUT6, XINT4 = INPUT13, XINT5 = INPUT14. The XINT
module owns those inputs; the XBAR page must not route them elsewhere.
"""

from __future__ import annotations

from chipdata import pinmux
from ipdsl import IP, Bool, Enum, T, V, ne

from .common import G_BASIC, G_INT, G_PINS, Context

DEFINE = "sp28038_xint"
ACTIVE = ne("mode", "disable")


def gpio_values() -> list[V]:
    gpios = sorted(n for n in (pinmux.gpio_number(name) for _, name, _ in pinmux.LQFP80) if n is not None)
    return [V("none", "Select a pin", "请选择引脚")] + [V(f"GPIO{n}", f"GPIO{n}", f"GPIO{n}") for n in gpios]


def build(ctx: Context) -> IP:
    ip = IP("XINT")
    ip.add(
        Enum(
            "mode",
            T("Mode", "模式"),
            [V("disable", "Disable", "禁用"), V("enable", "External interrupt", "外部中断")],
            default="disable",
            description=T(
                "GPIO -> Input X-BAR -> XINT. XINT1/2/3 use INPUT4/5/6, XINT4/5 use INPUT13/14 (RM table 9-1). "
                "The edge raises the XINTn vector (enable it in NVIC) and the DMAMUX request XINTn.",
                "GPIO -> 输入 X-BAR -> XINT。XINT1/2/3 使用 INPUT4/5/6，XINT4/5 使用 INPUT13/14 (RM 表 9-1)。"
                "有效边沿产生 XINTn 中断 (需在 NVIC 中使能) 以及 DMAMUX 请求 XINTn。",
            ),
        ),
        Enum(
            "gpio",
            T("Input pin", "输入引脚"),
            gpio_values(),
            default="none",
            description=T(
                "Any GPIO can drive the XINT through the Input X-BAR. Set the pin to GPIO:Input on the pin page "
                "(the input buffer is off after reset); pull-up/down and the digital filter come from the GPIO "
                "configuration of that pin.",
                "任意 GPIO 均可经输入 X-BAR 驱动 XINT。请在引脚页面将该引脚设为 GPIO:Input (复位后输入缓冲关闭)；"
                "上下拉与数字滤波取自该引脚的 GPIO 配置。",
            ),
            group=G_PINS,
        ),
        Enum(
            "polarity",
            T("Trigger edge", "触发边沿"),
            [
                V("falling", "Falling edge", "下降沿"),
                V("rising", "Rising edge", "上升沿"),
                V("both", "Both edges", "双边沿"),
            ],
            default="falling",
            description=T("XINTnCR.POLARITY", "XINTnCR.POLARITY"),
            group=G_BASIC,
        ),
        Bool(
            "enable_at_init",
            T("Enable at initialisation", "初始化时使能"),
            default=True,
            description=T(
                "XINTnCR.ENABLE gates the interrupt and the DMA request; XINT1..3 also stop their edge counter "
                "(csp_xintN_get_counter()) while disabled. Off: call csp_xintN_enable() later. Handler: "
                "XINTn_IRQHandler calls the weak csp_xintN_callback() when the vector is enabled in NVIC.",
                "XINTnCR.ENABLE 控制中断与 DMA 请求；禁用时 XINT1..3 的边沿计数器 (csp_xintN_get_counter()) 停止。"
                "关闭时请稍后调用 csp_xintN_enable()。在 NVIC 中使能中断后，XINTn_IRQHandler 调用弱函数 "
                "csp_xintN_callback()。",
            ),
            group=G_INT,
        ),
    )
    ip.modes(["mode"])
    ip.configurations(["gpio", "polarity", "enable_at_init"], condition=ACTIVE)
    ip.activated(ACTIVE)
    return ip
