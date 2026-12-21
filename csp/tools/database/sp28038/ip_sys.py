"""SYS: debug port and SysTick time base."""

from __future__ import annotations

from ipdsl import IP, Enum, Int, T, V, ne

from .common import G_BASIC, PERIPHERAL, Context

DEFINE = "sp28038_sys"


def build(ctx: Context) -> IP:
    ip = IP("SYS")
    ip.add(
        Enum(
            "debug",
            T("Debug interface", "调试接口"),
            [
                V("swd", "Serial wire (SWDIO/SWCLK)", "串行线 (SWDIO/SWCLK)",
                  signals={"JTAG:TMS": PERIPHERAL, "JTAG:TCK": PERIPHERAL}),
                V("jtag4", "JTAG (4 pins)", "JTAG (4 线)",
                  signals={"JTAG:TDI": PERIPHERAL, "JTAG:TMS": PERIPHERAL, "JTAG:TDO": PERIPHERAL, "JTAG:TCK": PERIPHERAL}),
                V("jtag5", "JTAG (5 pins, with TRST)", "JTAG (5 线, 含 TRST)",
                  signals={"JTAG:TDI": PERIPHERAL, "JTAG:TMS": PERIPHERAL, "JTAG:TDO": PERIPHERAL,
                           "JTAG:TCK": PERIPHERAL, "JTAG:TRST": PERIPHERAL}),
                V("disable", "No debug (pins free, debugger cannot attach after init)",
                  "不使用 (引脚可作他用，初始化后无法连接调试器)"),
            ],
            default="swd",
            description=T(
                "GPIO35..38 are TDI/TMS/TDO/TCK after reset. SWD uses TMS (SWDIO) and TCK (SWCLK); the other JTAG pins become free.",
                "复位后 GPIO35..38 为 TDI/TMS/TDO/TCK。SWD 使用 TMS (SWDIO) 和 TCK (SWCLK)，其余 JTAG 引脚可另作他用。",
            ),
            group=G_BASIC,
        ),
        Enum(
            "timebase",
            T("Time base", "时基"),
            [V("systick", "SysTick", "SysTick"), V("none", "None (for an RTOS)", "无 (由 RTOS 管理)")],
            default="systick",
            description=T("SysTick tick counter used by csp_delay_ms() / csp_get_tick().",
                          "csp_delay_ms() / csp_get_tick() 使用的 SysTick 计数器。"),
            group=G_BASIC,
        ),
        Int("tick_freq", T("Tick frequency (Hz)", "节拍频率 (Hz)"), default=1000, min=1, max=100000,
            description=T("SysTick interrupt rate.", "SysTick 中断频率。"), group=G_BASIC,
            enabled=ne("timebase", "none", "SYS")),
        Int("tick_priority", T("SysTick priority", "SysTick 优先级"), default=15, min=0, max=15,
            description=T("NVIC priority of the SysTick exception (0 = highest).", "SysTick 异常的 NVIC 优先级 (0 最高)。"),
            group=G_BASIC, enabled=ne("timebase", "none", "SYS")),
    )
    ip.modes(["debug", "timebase"])
    ip.configurations(["tick_freq", "tick_priority"], )
    return ip
