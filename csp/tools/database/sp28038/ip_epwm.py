"""EPWM1..7 (C2000 style ePWM: time base, counter compare, action qualifier,
dead band, chopper, trip zone, digital compare, event trigger).

Timing is entered in user units (Hz, %, degrees, ns); the generator
(csp_hal_sp28038/tools/generator/filters/epwm.py) derives TBPRD, the
CLKDIV/HSPCLKDIV prescalers, CMPx and the dead-band counts from the bus clock
(EPWMCLK, RM table 4-x) and rejects settings the hardware cannot produce.
"""

from __future__ import annotations

from ipdsl import AND, C, IP, OR, Bool, Enum, Float, Int, Ref, T, V, eq, ne

from .common import G_ADVANCED, G_INT, PERIPHERAL, Context

DEFINE = "sp28038_epwm"

ACTIVE = ne("mode", "disable")
G_TB = T("Time base", "时基")
G_CC = T("Duty / counter compare", "占空比 / 计数比较")
G_DB = T("Dead band", "死区")
G_SYNC = T("Synchronization / phase", "同步 / 相位")
G_ADC = T("ADC start of conversion", "ADC 转换触发")
G_TZ = T("Trip zone", "故障保护 (Trip Zone)")
G_DC = T("Digital compare", "数字比较")
G_CHOP = T("PWM chopper", "PWM 斩波")
G_AQ = T("Custom action qualifier", "自定义动作限定")

COMPARE_EVENTS = [
    ("u_cmpa", "Counter = CMPA while counting up", "递增计数时计数器 = CMPA"),
    ("d_cmpa", "Counter = CMPA while counting down", "递减计数时计数器 = CMPA"),
    ("u_cmpb", "Counter = CMPB while counting up", "递增计数时计数器 = CMPB"),
    ("d_cmpb", "Counter = CMPB while counting down", "递减计数时计数器 = CMPB"),
    ("u_cmpc", "Counter = CMPC while counting up", "递增计数时计数器 = CMPC"),
    ("d_cmpc", "Counter = CMPC while counting down", "递减计数时计数器 = CMPC"),
    ("u_cmpd", "Counter = CMPD while counting up", "递增计数时计数器 = CMPD"),
    ("d_cmpd", "Counter = CMPD while counting down", "递减计数时计数器 = CMPD"),
]
TB_EVENTS = [
    ("zero", "Counter = 0", "计数器 = 0"),
    ("period", "Counter = period (TBPRD)", "计数器 = 周期 (TBPRD)"),
    ("zero_period", "Counter = 0 or period", "计数器 = 0 或周期"),
]
AQ_ACTIONS = [V("none", "No change", "不变"), V("low", "Low (clear)", "低 (清零)"), V("high", "High (set)", "高 (置位)"),
              V("toggle", "Toggle", "翻转")]
AQ_EVENTS = [
    ("zro", "counter = 0", "计数器 = 0"),
    ("prd", "counter = period", "计数器 = 周期"),
    ("cau", "counter = CMPA up", "递增时计数器 = CMPA"),
    ("cad", "counter = CMPA down", "递减时计数器 = CMPA"),
    ("cbu", "counter = CMPB up", "递增时计数器 = CMPB"),
    ("cbd", "counter = CMPB down", "递减时计数器 = CMPB"),
]
TRIP_INPUTS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14, 15]  # DCTRIPSEL: 1100 is reserved
DC_CONDITIONS = [
    V("disable", "Disabled", "禁用"),
    V("h_low", "DCxH low (DCxL don't care)", "DCxH 为低 (DCxL 无关)"),
    V("h_high", "DCxH high (DCxL don't care)", "DCxH 为高 (DCxL 无关)"),
    V("l_low", "DCxL low (DCxH don't care)", "DCxL 为低 (DCxH 无关)"),
    V("l_high", "DCxL high (DCxH don't care)", "DCxL 为高 (DCxH 无关)"),
    V("l_high_h_low", "DCxL high and DCxH low", "DCxL 为高且 DCxH 为低"),
]
TZ_ACTIONS = [V("low", "Force low", "强制低"), V("high", "Force high", "强制高"), V("high_z", "High impedance", "高阻"),
              V("no_change", "No change", "不变")]


def _trip_hint(i: int) -> tuple[str, str]:
    """Source of TRIPINi (RM figures 17-50 / 17-56)."""
    if i <= 3:
        return f" (TZ{i}, Input X-BAR INPUT{i})", f" (TZ{i}，输入 X-BAR INPUT{i})"
    if i <= 12 and i != 6:
        return f" (ePWM X-BAR TRIP{i})", f" (ePWM X-BAR TRIP{i})"
    return "", ""


def _not_self(i: int) -> str:
    return f"'${{IP_INSTANCE}}' != 'EPWM{i}'"


def build(ctx: Context) -> IP:  # noqa: C901 - one flat list of parameters
    ip = IP("EPWM")
    pwm = ne("mode", "timer")
    trip = AND(pwm, C("trip_zone"))  # trip zone, chopper, dead band: outputs only
    custom = eq("output_mode", "custom")
    dca_used = OR(AND(trip, OR(C("trip_dcaevt1"), C("trip_dcaevt2"))), eq("soca_source", "dcxevt1"))
    dcb_used = OR(AND(trip, OR(C("trip_dcbevt1"), C("trip_dcbevt2"))), eq("socb_source", "dcxevt1"))
    synced = ne("sync_in", "disable")
    db_on = AND(ne("deadband", "disable"), ne("output_mode", "indep"))

    ip.add(
        Enum(
            "mode",
            T("Mode", "模式"),
            [
                V("disable", "Disable", "禁用"),
                V("ab", "PWM on EPWMxA and EPWMxB", "EPWMxA 与 EPWMxB 输出 PWM", signals={"A": PERIPHERAL, "B": PERIPHERAL}),
                V("a", "PWM on EPWMxA only", "仅 EPWMxA 输出 PWM", signals={"A": PERIPHERAL}),
                V("b", "PWM on EPWMxB only", "仅 EPWMxB 输出 PWM", signals={"B": PERIPHERAL}),
                V("timer", "Time base only (interrupts / ADC triggers, no pins)", "仅时基 (中断 / ADC 触发，无引脚)"),
            ],
            default="disable",
            description=T("Pins are assigned automatically (EPWMxA / EPWMxB, RM table 7-3). All time bases are "
                          "stopped with TBCLKSYNC while the modules are configured and start together.",
                          "引脚自动分配 (EPWMxA / EPWMxB，RM 表 7-3)。配置期间通过 TBCLKSYNC 停止所有时基，"
                          "配置完成后同时启动。"),
        ),
        # ---------------------------------------------------------------- time base
        Enum("counter_mode", T("Counter mode", "计数模式"),
             [V("updown", "Up-down (symmetric, center aligned)", "递增递减 (对称，中心对齐)"),
              V("up", "Up (asymmetric, edge aligned)", "递增 (非对称，边沿对齐)"),
              V("down", "Down (asymmetric)", "递减 (非对称)"),
              V("stop", "Stopped (frozen, start it later in software)", "停止 (冻结，稍后由软件启动)")],
             default="updown", group=G_TB,
             description=T("TBCTL.CTRMODE. Up/down: f = TBCLK / (TBPRD + 1); up-down: f = TBCLK / (2 x TBPRD). "
                           "'Stopped' configures the timing of up-count mode but leaves the counter frozen.",
                           "TBCTL.CTRMODE。递增/递减：f = TBCLK / (TBPRD + 1)；递增递减：f = TBCLK / (2 x TBPRD)。"
                           "“停止”按递增模式计算时序，但计数器保持冻结。")),
        Float("frequency", T("PWM frequency (Hz)", "PWM 频率 (Hz)"), default=20000.0, min=0.5, max=30000000.0,
              group=G_TB,
              description=T("EPWMCLK is the bus clock. The generator computes TBPRD (16 bit) and, in automatic "
                            "mode, the smallest prescaler (best resolution); more than 1 % frequency error is an "
                            "error. The achieved frequency is written into the generated code.",
                            "EPWMCLK 为总线时钟。生成器计算 TBPRD (16 位)，自动模式下选择最小的预分频 (分辨率最高)；"
                            "频率误差超过 1% 时报错。实际频率写入生成的代码注释。")),
        Enum("clock_div", T("Time base prescaler (CLKDIV)", "时基预分频 (CLKDIV)"),
             [V("auto", "Automatic", "自动")] + [V(str(1 << i), f"/{1 << i}", f"/{1 << i}") for i in range(8)],
             default="auto", group=G_TB,
             description=T("TBCLK = EPWMCLK / (CLKDIV x HSPCLKDIV). Synchronized modules need the same prescaler "
                           "for a perfectly aligned TBCLK (RM 17.4.4).",
                           "TBCLK = EPWMCLK / (CLKDIV x HSPCLKDIV)。相互同步的模块需使用相同预分频才能完全对齐 TBCLK "
                           "(RM 17.4.4)。")),
        Enum("hsp_div", T("High speed prescaler (HSPCLKDIV)", "高速预分频 (HSPCLKDIV)"),
             [V(str(n), f"/{n}", f"/{n}") for n in (1, 2, 4, 6, 8, 10, 12, 14)],
             default="1", group=G_TB, enabled=ne("clock_div", "auto"),
             description=T("TBCTL.HSPCLKDIV (only used with a manual CLKDIV).", "TBCTL.HSPCLKDIV (仅在手动 CLKDIV 时使用)。")),
        Enum("period_load", T("Period register load", "周期寄存器加载"),
             [V("shadow", "Shadow, load at counter = 0", "影子寄存器，计数器 = 0 时加载"),
              V("immediate", "Immediate", "立即")],
             default="shadow", group=G_TB,
             description=T("TBCTL.PRDLD: how run-time TBPRD writes take effect.", "TBCTL.PRDLD：运行时写 TBPRD 的生效方式。")),
        Enum("emulation", T("Debug halt behaviour", "调试暂停行为"),
             [V("free_run", "Free run", "继续运行"),
              V("stop_cycle", "Stop at the end of the PWM cycle", "在 PWM 周期结束时停止"),
              V("stop_next", "Stop after the next count", "下一次计数后停止")],
             default="free_run", group=G_TB,
             description=T("TBCTL.FREE_SOFT: counter behaviour while the CPU is halted by the debugger.",
                           "TBCTL.FREE_SOFT：调试器暂停 CPU 时计数器的行为。")),
        # ---------------------------------------------------------------- outputs / compare
        Enum("output_mode", T("Output waveform", "输出波形"),
             [V("compl", "EPWMxA active high with duty A, EPWMxB complementary", "EPWMxA 高有效 (占空比 A)，EPWMxB 互补"),
              V("indep", "Independent: EPWMxA duty A, EPWMxB duty B (active high)", "独立：EPWMxA 占空比 A，EPWMxB 占空比 B (高有效)"),
              V("custom", "Custom action qualifier (per-event actions)", "自定义动作限定 (逐事件动作)")],
             default="compl", group=G_CC,
             description=T("Action qualifier preset. Up count: set at 0, clear at CMPx; down count: set at 0, clear "
                           "at CMPx; up-down: set at CMPx up, clear at CMPx down (center aligned pulse). With the "
                           "dead band enabled EPWMxB is generated from EPWMxA by the dead-band module.",
                           "动作限定预设。递增：0 时置位，CMPx 时清零；递减：0 时置位，CMPx 时清零；递增递减："
                           "递增到 CMPx 置位，递减到 CMPx 清零 (中心对齐)。使能死区时 EPWMxB 由死区模块根据 EPWMxA 生成。")),
        Float("duty_a", T("Duty A (%)", "占空比 A (%)"), default=50.0, min=0.0, max=100.0, group=G_CC,
              enabled=ne("output_mode", "custom"),
              description=T("High time of EPWMxA in % of the period, converted to CMPA.",
                            "EPWMxA 高电平时间占周期的百分比，转换为 CMPA。")),
        Float("duty_b", T("Duty B (%)", "占空比 B (%)"), default=50.0, min=0.0, max=100.0, group=G_CC,
              enabled=eq("output_mode", "indep"),
              description=T("High time of EPWMxB in % of the period (independent mode), converted to CMPB.",
                            "EPWMxB 高电平时间占周期的百分比 (独立模式)，转换为 CMPB。")),
        Float("cmpa_pct", T("CMPA position (% of TBPRD)", "CMPA 位置 (TBPRD 的 %)"), default=50.0, min=0.0, max=100.0,
              group=G_CC,
              description=T("Custom waveform: CMPA = TBPRD x value / 100.", "自定义波形：CMPA = TBPRD x 值 / 100。")),
        Float("cmpb_pct", T("CMPB position (% of TBPRD)", "CMPB 位置 (TBPRD 的 %)"), default=50.0, min=0.0, max=100.0,
              group=G_CC,
              description=T("Custom waveform / complementary mode event: CMPB = TBPRD x value / 100.",
                            "自定义波形 / 互补模式下的事件：CMPB = TBPRD x 值 / 100。")),
        Float("cmpc_pct", T("CMPC position (% of TBPRD)", "CMPC 位置 (TBPRD 的 %)"), default=0.0, min=0.0, max=100.0,
              group=G_CC,
              description=T("CMPC = TBPRD x value / 100: event for ADC SOC, interrupts and sync out.",
                            "CMPC = TBPRD x 值 / 100：用于 ADC 触发、中断和同步输出的事件。")),
        Float("cmpd_pct", T("CMPD position (% of TBPRD)", "CMPD 位置 (TBPRD 的 %)"), default=0.0, min=0.0, max=100.0,
              group=G_CC,
              description=T("CMPD = TBPRD x value / 100: event for ADC SOC, interrupts and sync out.",
                            "CMPD = TBPRD x 值 / 100：用于 ADC 触发、中断和同步输出的事件。")),
        Enum("cmp_load", T("Compare register load", "比较寄存器加载"),
             [V("zero", "Shadow, load at counter = 0", "影子寄存器，计数器 = 0 时加载"),
              V("period", "Shadow, load at counter = period", "影子寄存器，计数器 = 周期时加载"),
              V("zero_period", "Shadow, load at counter = 0 or period", "影子寄存器，计数器 = 0 或周期时加载"),
              V("immediate", "Immediate", "立即")],
             default="zero", group=G_CC,
             description=T("CMPCTL/CMPCTL2: when run-time CMPA..CMPD writes take effect.",
                           "CMPCTL/CMPCTL2：运行时写 CMPA..CMPD 的生效时刻。")),
        Enum("aq_load", T("Action qualifier load", "动作限定寄存器加载"),
             [V("immediate", "Immediate", "立即"),
              V("zero", "Shadow, load at counter = 0", "影子寄存器，计数器 = 0 时加载"),
              V("period", "Shadow, load at counter = period", "影子寄存器，计数器 = 周期时加载"),
              V("zero_period", "Shadow, load at counter = 0 or period", "影子寄存器，计数器 = 0 或周期时加载")],
             default="immediate", group=G_ADVANCED,
             description=T("AQCTL: when run-time AQCTLA/AQCTLB writes take effect.", "AQCTL：运行时写 AQCTLA/AQCTLB 的生效时刻。")),
        Bool("swap_ab", T("Swap EPWMxA / EPWMxB", "交换 EPWMxA / EPWMxB"), default=False, group=G_ADVANCED,
             description=T("DBCTL.OUTSWAP = 11: EPWMxA outputs the B path and EPWMxB the A path.",
                           "DBCTL.OUTSWAP = 11：EPWMxA 输出 B 通道，EPWMxB 输出 A 通道。")),
        # ---------------------------------------------------------------- dead band
        Enum("deadband", T("Dead band", "死区"),
             [V("disable", "Disabled (bypass)", "禁用 (旁路)"),
              V("ahc", "Active high complementary (B inverted)", "高有效互补 (B 反相)"),
              V("alc", "Active low complementary (A inverted)", "低有效互补 (A 反相)"),
              V("ah", "Active high (A rising delay, B falling delay)", "高有效 (A 上升沿延时，B 下降沿延时)"),
              V("al", "Active low (both inverted)", "低有效 (均反相)")],
             default="disable", group=G_DB, enabled=ne("output_mode", "indep"),
             description=T("DBCTL: EPWMxA from the action qualifier feeds both delays (IN_MODE = 00, OUT_MODE = 11, "
                           "POLSEL by this choice). Not available (ignored) with independent A/B outputs.",
                           "DBCTL：动作限定输出的 EPWMxA 同时作为两个延时的输入 (IN_MODE = 00，OUT_MODE = 11，"
                           "POLSEL 由该选项决定)。独立 A/B 输出时不可用 (忽略)。")),
        Float("db_rising_ns", T("Rising edge delay (ns)", "上升沿延时 (ns)"), default=500.0, min=0.0, max=10000000.0,
              group=G_DB, enabled=db_on,
              description=T("DBRED = delay x TBCLK (x 2 with half-cycle clocking), 14 bit.",
                            "DBRED = 延时 x TBCLK (半周期时钟时 x 2)，14 位。")),
        Float("db_falling_ns", T("Falling edge delay (ns)", "下降沿延时 (ns)"), default=500.0, min=0.0, max=10000000.0,
              group=G_DB, enabled=db_on,
              description=T("DBFED = delay x TBCLK (x 2 with half-cycle clocking), 14 bit.",
                            "DBFED = 延时 x TBCLK (半周期时钟时 x 2)，14 位。")),
        Bool("db_half_cycle", T("Half-cycle clocking", "半周期时钟"), default=False, group=G_DB,
             enabled=db_on,
             description=T("DBCTL.HALFCYCLE: the dead-band counters run at 2 x TBCLK (double resolution).",
                           "DBCTL.HALFCYCLE：死区计数器以 2 x TBCLK 运行 (分辨率加倍)。")),
        # ---------------------------------------------------------------- sync / phase
        Enum("sync_in", T("Sync input (phase load)", "同步输入 (相位加载)"),
             [V("disable", "Disabled (ignore sync input)", "禁用 (忽略同步输入)")]
             + [V(f"epwm{i}", f"EPWM{i} SYNCOUT", f"EPWM{i} SYNCOUT", enabled=_not_self(i)) for i in range(1, 8)]
             + [V(f"ecap{i}", f"ECAP{i} SYNCOUT", f"ECAP{i} SYNCOUT") for i in range(1, 4)]
             + [V("inputxbar5", "Input X-BAR INPUT5", "输入 X-BAR INPUT5"),
                V("inputxbar6", "Input X-BAR INPUT6", "输入 X-BAR INPUT6")],
             default="disable", group=G_SYNC,
             description=T("EPWMSYNCINSEL (RM table 17-3). When selected, TBCTL.PHSEN loads the phase into the "
                           "counter at every sync pulse.",
                           "EPWMSYNCINSEL (RM 表 17-3)。选择后 TBCTL.PHSEN 在每个同步脉冲时把相位装入计数器。")),
        Float("phase_deg", T("Phase shift (degrees)", "相移 (度)"), default=0.0, min=0.0, max=360.0, group=G_SYNC,
              enabled=synced,
              description=T("At each sync pulse the counter jumps to this point of its period, so this PWM leads "
                            "the sync source by the angle (enter 360 - x for a lag of x). Converted to TBPHS (and "
                            "PHSDIR in up-down mode); the 2 EPWMCLK sync delay is not compensated.",
                            "每个同步脉冲时计数器跳到周期中的该位置，即本 PWM 超前同步源该角度 (滞后 x 度请输入 360 - x)。"
                            "转换为 TBPHS (递增递减模式下还有 PHSDIR)；未补偿 2 个 EPWMCLK 的同步延时。")),
        Enum("sync_out", T("Sync output event", "同步输出事件"),
             [V("none", "None", "无"), V("zero", "Counter = 0", "计数器 = 0"), V("cmpb", "Counter = CMPB", "计数器 = CMPB"),
              V("cmpc", "Counter = CMPC", "计数器 = CMPC"), V("cmpd", "Counter = CMPD", "计数器 = CMPD")],
             default="none", group=G_SYNC,
             description=T("EPWMSYNCOUTEN: event that generates EPWMxSYNCOUT for other EPWM / ECAP modules.",
                           "EPWMSYNCOUTEN：产生 EPWMxSYNCOUT (供其他 EPWM / ECAP 使用) 的事件。")),
        Bool("sync_out_sw", T("Software sync passes to SYNCOUT", "软件同步输出到 SYNCOUT"), default=True, group=G_SYNC,
             description=T("EPWMSYNCOUTEN.SWEN (reset value 1): EPWM_forceSyncPulse() also drives EPWMxSYNCOUT.",
                           "EPWMSYNCOUTEN.SWEN (复位值 1)：EPWM_forceSyncPulse() 同时产生 EPWMxSYNCOUT。")),
        # ---------------------------------------------------------------- event trigger interrupt
        Enum("int_source", T("Interrupt event", "中断事件"),
             [V("disable", "Disabled", "禁用")] + [V(k, en, zh) for k, en, zh in TB_EVENTS + COMPARE_EVENTS],
             default="disable", group=G_INT,
             description=T("ETSEL.INTSEL: EPWMxINT event; enable the EPWMx vector in NVIC. The handler clears "
                           "ETFLG.INT and calls csp_epwmN_callback().",
                           "ETSEL.INTSEL：EPWMxINT 事件；需要在 NVIC 中使能 EPWMx 中断。中断处理函数清除 ETFLG.INT "
                           "并调用 csp_epwmN_callback()。")),
        Int("int_prescale", T("Interrupt every n events", "每 n 个事件中断一次"), default=1, min=1, max=15, group=G_INT,
            enabled=ne("int_source", "disable"),
            description=T("ETINTPS.INTPRD2 (1..15).", "ETINTPS.INTPRD2 (1..15)。")),
        # ---------------------------------------------------------------- ADC SOC
        Enum("soca_source", T("SOCA event", "SOCA 事件"),
             [V("disable", "Disabled", "禁用"), V("dcxevt1", "DCAEVT1 (digital compare A event 1)", "DCAEVT1 (数字比较 A 事件 1)")]
             + [V(k, en, zh) for k, en, zh in TB_EVENTS + COMPARE_EVENTS],
             default="disable", group=G_ADC,
             description=T("ETSEL.SOCASEL: EPWMxSOCA pulse, select 'EPWMx SOCA' as trigger of the ADC SOC.",
                           "ETSEL.SOCASEL：EPWMxSOCA 脉冲，在 ADC SOC 中选择 “EPWMx SOCA” 作为触发源。")),
        Int("soca_prescale", T("SOCA every n events", "每 n 个事件产生 SOCA"), default=1, min=1, max=15, group=G_ADC,
            enabled=ne("soca_source", "disable"),
            description=T("ETSOCPS.SOCAPRD2 (1..15).", "ETSOCPS.SOCAPRD2 (1..15)。")),
        Enum("socb_source", T("SOCB event", "SOCB 事件"),
             [V("disable", "Disabled", "禁用"), V("dcxevt1", "DCBEVT1 (digital compare B event 1)", "DCBEVT1 (数字比较 B 事件 1)")]
             + [V(k, en, zh) for k, en, zh in TB_EVENTS + COMPARE_EVENTS],
             default="disable", group=G_ADC,
             description=T("ETSEL.SOCBSEL: EPWMxSOCB pulse, select 'EPWMx SOCB' as trigger of the ADC SOC.",
                           "ETSEL.SOCBSEL：EPWMxSOCB 脉冲，在 ADC SOC 中选择 “EPWMx SOCB” 作为触发源。")),
        Int("socb_prescale", T("SOCB every n events", "每 n 个事件产生 SOCB"), default=1, min=1, max=15, group=G_ADC,
            enabled=ne("socb_source", "disable"),
            description=T("ETSOCPS.SOCBPRD2 (1..15).", "ETSOCPS.SOCBPRD2 (1..15)。")),
        # ---------------------------------------------------------------- trip zone
        Bool("trip_zone", T("Trip zone protection", "故障保护"), default=False, group=G_TZ,
             description=T("TZSEL/TZCTL: force the outputs to a safe state on a trip. TZ1..TZ3 are Input X-BAR "
                           "INPUT1..3 (assign the GPIO on the XBAR page).",
                           "TZSEL/TZCTL：故障时把输出强制到安全状态。TZ1..TZ3 来自输入 X-BAR INPUT1..3 (在 XBAR 页面分配 GPIO)。")),
    )
    for n in (1, 2, 3):
        ip.add(Enum(f"tz{n}", T(f"TZ{n} (Input X-BAR INPUT{n})", f"TZ{n} (输入 X-BAR INPUT{n})"),
                    [V("disable", "Not used", "不使用"), V("ost", "One-shot trip (latched)", "单次故障 (锁存)"),
                     V("cbc", "Cycle-by-cycle trip", "逐周期故障")],
                    default="disable", group=G_TZ, enabled=trip,
                    description=T(f"TZSEL.OSHT{n} / TZSEL.CBC{n}: low active trip input TZ{n}.",
                                  f"TZSEL.OSHT{n} / TZSEL.CBC{n}：低电平有效的故障输入 TZ{n}。")))
    ip.add(
        Bool("trip_dcaevt1", T("DCAEVT1 one-shot trip", "DCAEVT1 单次故障"), default=False, group=G_TZ, enabled=trip,
             description=T("TZSEL.DCAEVT1 (configure the event in the digital compare group).",
                           "TZSEL.DCAEVT1 (在数字比较组中配置事件)。")),
        Bool("trip_dcbevt1", T("DCBEVT1 one-shot trip", "DCBEVT1 单次故障"), default=False, group=G_TZ, enabled=trip,
             description=T("TZSEL.DCBEVT1 (configure the event in the digital compare group).",
                           "TZSEL.DCBEVT1 (在数字比较组中配置事件)。")),
        Bool("trip_dcaevt2", T("DCAEVT2 cycle-by-cycle trip", "DCAEVT2 逐周期故障"), default=False, group=G_TZ,
             enabled=trip, description=T("TZSEL.DCAEVT2.", "TZSEL.DCAEVT2。")),
        Bool("trip_dcbevt2", T("DCBEVT2 cycle-by-cycle trip", "DCBEVT2 逐周期故障"), default=False, group=G_TZ,
             enabled=trip, description=T("TZSEL.DCBEVT2.", "TZSEL.DCBEVT2。")),
        Enum("tz_action_a", T("EPWMxA on trip", "故障时 EPWMxA"), TZ_ACTIONS, default="low", group=G_TZ, enabled=trip,
             description=T("TZCTL.TZA (digital compare events use the same action through TZSEL).",
                           "TZCTL.TZA (数字比较事件通过 TZSEL 使用相同动作)。")),
        Enum("tz_action_b", T("EPWMxB on trip", "故障时 EPWMxB"), TZ_ACTIONS, default="low", group=G_TZ, enabled=trip,
             description=T("TZCTL.TZB (digital compare events use the same action through TZSEL).",
                           "TZCTL.TZB (数字比较事件通过 TZSEL 使用相同动作)。")),
        Enum("cbc_clear", T("Cycle-by-cycle trip released at", "逐周期故障释放时刻"),
             [V("zero", "Counter = 0", "计数器 = 0"), V("period", "Counter = period", "计数器 = 周期"),
              V("zero_period", "Counter = 0 or period", "计数器 = 0 或周期")],
             default="zero", group=G_TZ, enabled=trip,
             description=T("TZCLR.CBCPULSE: when a cleared cycle-by-cycle condition releases the outputs.",
                           "TZCLR.CBCPULSE：逐周期故障条件消失后输出恢复的时刻。")),
        Bool("tz_int_ost", T("Interrupt on one-shot trip", "单次故障中断"), default=False, group=G_TZ, enabled=trip,
             description=T("TZEINT.OST: EPWMx_TZ vector (enable it in NVIC). The handler calls "
                           "csp_epwmN_tz_callback(); a latched one-shot trip stays active until "
                           "csp_epwm_trip_clear() is called.",
                           "TZEINT.OST：EPWMx_TZ 中断 (需在 NVIC 中使能)。处理函数调用 csp_epwmN_tz_callback()；"
                           "锁存的单次故障在调用 csp_epwm_trip_clear() 前一直有效。")),
        Bool("tz_int_cbc", T("Interrupt on cycle-by-cycle trip", "逐周期故障中断"), default=False, group=G_TZ,
             enabled=trip,
             description=T("TZEINT.CBC: EPWMx_TZ vector (enable it in NVIC); fires every cycle while the trip "
                           "condition is present.",
                           "TZEINT.CBC：EPWMx_TZ 中断 (需在 NVIC 中使能)；故障条件存在期间每个周期触发。")),
    )
    # ---------------------------------------------------------------- digital compare
    for unit, used in (("a", dca_used), ("b", dcb_used)):
        U = unit.upper()
        for side, side_zh in (("high", "高"), ("low", "低")):
            ip.add(Enum(f"dc{unit}_{side}", T(f"DC{U}{side[0].upper()} input", f"DC{U}{side[0].upper()} 输入"),
                        [V(f"tripin{i}", f"TRIPIN{i}{_trip_hint(i)[0]}", f"TRIPIN{i}{_trip_hint(i)[1]}")
                         for i in TRIP_INPUTS],
                        default="tripin1", group=G_DC, enabled=used,
                        description=T(f"DCTRIPSEL.DC{U}{side[0].upper()}COMPSEL: source of the DC{U} {side} signal "
                                      "(comparator trips reach TRIPIN4..12 through the ePWM X-BAR).",
                                      f"DCTRIPSEL.DC{U}{side[0].upper()}COMPSEL：DC{U}{side_zh}信号的来源 "
                                      "(比较器故障经 ePWM X-BAR 送到 TRIPIN4..12)。")))
        for evt in (1, 2):
            ip.add(Enum(f"dc{unit}evt{evt}_cond", T(f"DC{U}EVT{evt} condition", f"DC{U}EVT{evt} 条件"),
                        DC_CONDITIONS, default="disable", group=G_DC, enabled=used,
                        description=T(f"TZDCSEL.DC{U}EVT{evt}: combination of DC{U}H / DC{U}L that raises the event.",
                                      f"TZDCSEL.DC{U}EVT{evt}：产生事件的 DC{U}H / DC{U}L 组合。")))
    # ---------------------------------------------------------------- chopper
    ip.add(
        Bool("chopper", T("PWM chopper", "PWM 斩波"), default=False, group=G_CHOP,
             description=T("PCCTL.CHPEN: modulate both outputs with a high frequency carrier (pulse transformer "
                           "gate drives).", "PCCTL.CHPEN：用高频载波调制两路输出 (脉冲变压器栅极驱动)。")),
        Float("chopper_freq_hz", T("Carrier frequency (Hz)", "载波频率 (Hz)"), default=1000000.0, min=1000.0,
              max=20000000.0, group=G_CHOP, enabled=C("chopper"),
              description=T("PCCTL.CHPFREQ: carrier = EPWMCLK / 8 / (CHPFREQ + 1); the closest value is used.",
                            "PCCTL.CHPFREQ：载波 = EPWMCLK / 8 / (CHPFREQ + 1)；使用最接近的值。")),
        Enum("chopper_duty", T("Carrier duty", "载波占空比"),
             [V(str(n), f"{n}/8 ({n * 12.5:g} %)", f"{n}/8 ({n * 12.5:g} %)") for n in range(1, 8)],
             default="4", group=G_CHOP, enabled=C("chopper"),
             description=T("PCCTL.CHPDUTY.", "PCCTL.CHPDUTY。")),
        Float("chopper_first_ns", T("First pulse width (ns)", "首脉冲宽度 (ns)"), default=500.0, min=0.0,
              max=100000.0, group=G_CHOP, enabled=C("chopper"),
              description=T("PCCTL.OSHTWTH: one-shot pulse = (OSHTWTH + 1) x 8 / EPWMCLK, 1..16 steps.",
                            "PCCTL.OSHTWTH：首脉冲 = (OSHTWTH + 1) x 8 / EPWMCLK，1..16 档。")),
    )
    # ---------------------------------------------------------------- custom action qualifier
    for out in ("a", "b"):
        for key, en, zh in AQ_EVENTS:
            ip.add(Enum(f"aq{out}_{key}", T(f"EPWMx{out.upper()} at {en}", f"EPWMx{out.upper()}：{zh}"), AQ_ACTIONS,
                        default="none", group=G_AQ, enabled=custom,
                        description=T(f"AQCTL{out.upper()}.{key.upper()}", f"AQCTL{out.upper()}.{key.upper()}")))

    ip.modes(["mode"])
    refs: dict[str, dict] = {
        "counter_mode": Ref(), "frequency": Ref(), "clock_div": Ref(), "hsp_div": Ref(), "period_load": Ref(),
        "emulation": Ref(),
        "output_mode": Ref(condition=ne("mode", "timer")),
        "duty_a": Ref(condition=AND(ne("mode", "timer"), ne("output_mode", "custom"))),
        "duty_b": Ref(condition=AND(pwm, eq("output_mode", "indep"))),
        "cmpa_pct": Ref(condition=OR(custom, eq("mode", "timer"))),
        "cmpb_pct": Ref(condition=OR(custom, eq("mode", "timer"), eq("output_mode", "compl"))),
        "cmpc_pct": Ref(), "cmpd_pct": Ref(), "cmp_load": Ref(),
        "deadband": Ref(condition=ne("mode", "timer")),
        "db_rising_ns": Ref(condition=AND(pwm, ne("deadband", "disable"))),
        "db_falling_ns": Ref(condition=AND(pwm, ne("deadband", "disable"))),
        "db_half_cycle": Ref(condition=AND(pwm, ne("deadband", "disable"))),
        "sync_in": Ref(), "phase_deg": Ref(condition=synced), "sync_out": Ref(), "sync_out_sw": Ref(),
        "int_source": Ref(), "int_prescale": Ref(condition=ne("int_source", "disable")),
        "soca_source": Ref(), "soca_prescale": Ref(condition=ne("soca_source", "disable")),
        "socb_source": Ref(), "socb_prescale": Ref(condition=ne("socb_source", "disable")),
        "trip_zone": Ref(condition=ne("mode", "timer")),
    }
    for name in ("tz1", "tz2", "tz3", "trip_dcaevt1", "trip_dcbevt1", "trip_dcaevt2", "trip_dcbevt2", "tz_action_a",
                 "tz_action_b", "cbc_clear", "tz_int_ost", "tz_int_cbc"):
        refs[name] = Ref(condition=trip)
    for unit, used in (("a", dca_used), ("b", dcb_used)):
        for name in (f"dc{unit}_high", f"dc{unit}_low", f"dc{unit}evt1_cond", f"dc{unit}evt2_cond"):
            refs[name] = Ref(condition=used)
    refs["chopper"] = Ref(condition=ne("mode", "timer"))
    for name in ("chopper_freq_hz", "chopper_duty", "chopper_first_ns"):
        refs[name] = Ref(condition=AND(pwm, C("chopper")))
    for out in ("a", "b"):
        for key, _en, _zh in AQ_EVENTS:
            refs[f"aq{out}_{key}"] = Ref(condition=AND(pwm, custom))
    refs["aq_load"] = Ref()
    refs["swap_ab"] = Ref(condition=ne("mode", "timer"))
    ip.configurations(refs, condition=ACTIVE)
    ip.activated(ACTIVE)
    return ip
