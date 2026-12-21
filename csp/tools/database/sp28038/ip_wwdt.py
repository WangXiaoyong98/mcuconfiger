"""WWDT: windowed watchdog (Kinetis WDOG style, RM chapter 25).

SystemInit() disables the watchdog right after reset (ALLOWUPDATE stays set);
csp_wwdt_init() unlocks it again and programs the user settings through
WWDT_Init(). The 32-bit timer counts WWDT_CLK = (LPO 1 kHz | bus clock) /
(PRESC + 1); the timeout and the refresh window are given in ms. The clock
source is SYSCTL.wwdt_clksrc (clock configuration page).
"""

from __future__ import annotations

from ipdsl import AND, IP, Bool, Enum, Float, Ref, T, V, ne

from .common import G_ADVANCED, G_BASIC, G_CLOCK, Context

DEFINE = "sp28038_wwdt"
ACTIVE = ne("mode", "disable")


def build(ctx: Context) -> IP:
    ip = IP("WWDT")
    ip.add(
        Enum("mode", T("Mode", "模式"),
             [V("disable", "Disable (stopped by SystemInit)", "禁用 (由 SystemInit 停止)"),
              V("reset", "Reset on timeout", "超时复位"),
              V("interrupt", "Interrupt, then reset after 256 bus clocks", "先中断，256 个总线时钟后复位")],
             default="disable",
             description=T("STCTRLH[IRQRSTEN]. In interrupt mode the reset still follows (WCT = 256 bus clocks "
                           "later): the handler can only save diagnostics. Needs WWDT_EWM enabled in NVIC.",
                           "STCTRLH[IRQRSTEN]。中断模式下复位仍会发生 (WCT = 256 个总线时钟之后)，中断中只能保存诊断"
                           "信息。需要在 NVIC 中使能 WWDT_EWM。")),
        Enum("prescaler", T("Prescaler", "预分频"),
             [V("auto", "Automatic", "自动"), *[V(f"div{n}", f"/{n}", f"/{n}") for n in range(1, 9)]],
             default="auto",
             description=T("PRESC[PRESCVAL] + 1. Automatic picks the smallest divider for which the timeout fits "
                           "the 32-bit counter. The WWDT clock (LPO 1 kHz or bus clock, STCTRLH[CLKSRC], RM 4.2.5.2) "
                           "is selected on the clock configuration page.",
                           "PRESC[PRESCVAL] + 1。自动选择使超时值能放入 32 位计数器的最小分频。WWDT 时钟 (LPO 1 kHz "
                           "或总线时钟，STCTRLH[CLKSRC]，RM 4.2.5.2) 在时钟配置页面选择。"),
             group=G_CLOCK),
        Float("timeout_ms", T("Timeout (ms)", "超时时间 (ms)"), default=1000.0, min=0.01, max=4.0e9,
              description=T("TOVAL: call csp_wwdt_refresh() before this time elapses.",
                            "TOVAL：须在该时间内调用 csp_wwdt_refresh()。"),
              group=G_BASIC),
        Bool("window", T("Window mode", "窗口模式"), default=False,
             description=T("STCTRLH[WINEN]: a refresh before the window opens resets the device.",
                           "STCTRLH[WINEN]：窗口打开之前刷新会导致复位。"),
             group=G_BASIC),
        Float("window_ms", T("Window opens after (ms)", "窗口打开时间 (ms)"), default=500.0, min=0.0, max=4.0e9,
              description=T("WIN: refreshes are only accepted once the counter reached this time.",
                            "WIN：计数器达到该时间后才接受刷新。"),
              group=G_BASIC, enabled=f"configs.${{IP_INSTANCE}}.window"),
        Bool("run_in_wait", T("Run in wait (sleep) mode", "等待 (睡眠) 模式下运行"), default=True,
             description=T("STCTRLH[WAITEN]", "STCTRLH[WAITEN]"), group=G_ADVANCED),
        Bool("run_in_stop", T("Run in stop (deep sleep) mode", "停止 (深睡眠) 模式下运行"), default=False,
             description=T("STCTRLH[STOPEN]", "STCTRLH[STOPEN]"), group=G_ADVANCED),
        Bool("run_in_debug", T("Run in debug mode", "调试模式下运行"), default=False,
             description=T("STCTRLH[DBGEN]: keep the watchdog counting while the debugger halts the core.",
                           "STCTRLH[DBGEN]：调试器暂停内核时看门狗继续计数。"),
             group=G_ADVANCED),
        Bool("allow_update", T("Allow later reconfiguration", "允许之后重新配置"), default=True,
             description=T("STCTRLH[ALLOWUPDATE]: when cleared the configuration is locked until the next reset.",
                           "STCTRLH[ALLOWUPDATE]：清除后配置将锁定到下次复位。"),
             group=G_ADVANCED),
    )
    ip.modes(["mode"])
    ip.configurations(
        {
            "prescaler": {},
            "timeout_ms": {},
            "window": {},
            "window_ms": Ref(condition=AND(ACTIVE, "configs.${IP_INSTANCE}.window")),
            "run_in_wait": {},
            "run_in_stop": {},
            "run_in_debug": {},
            "allow_update": {},
        },
        condition=ACTIVE,
    )
    ip.activated(ACTIVE)
    return ip
