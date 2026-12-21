"""EQEP1..2 enhanced quadrature encoder pulse (RM chapter 16, vendor eqep.h).

The ``mode`` enum selects the pins (EQEPx:A/B/I/S, RM table 7-3); QEPA, QEPB
and QEPI can also come from the comparators or the PWM X-BAR (QEPSRCSEL,
RM table 16-1). Timing parameters are in microseconds and converted from the
bus clock (RM figure 4-1) by the generator.
"""

from __future__ import annotations

from ipdsl import IP, AND, OR, Bool, C, Enum, Float, Int, T, V, any_of, eq, ne

from .common import G_ADVANCED, G_BASIC, G_INT, PERIPHERAL, Context

DEFINE = "sp28038_eqep"

G_INPUT = T("Inputs", "输入")
G_EVENTS = T("Index / strobe events", "Index / Strobe 事件")
G_UNIT = T("Unit timer (speed measurement)", "单元定时器 (速度测量)")
G_CAPTURE = T("Edge capture (low speed measurement)", "边沿捕获 (低速测量)")
G_WATCHDOG = T("Watchdog", "看门狗")
G_COMPARE = T("Position compare", "位置比较")

P = PERIPHERAL
ACTIVE = ne("mode", "disable")
HAS_I = any_of("mode", ["abi", "abis"])
HAS_S = any_of("mode", ["abs", "abis"])
INDEX = OR(HAS_I, ne("qepi_source", "pin"))  # an index signal exists (pin or internal source)

SOURCES = (
    [V("pin", "Device pin (see mode)", "器件引脚 (见模式)"), V("cmp1", "CMP1OUT", "CMP1OUT"), V("cmp2", "CMP2OUT", "CMP2OUT")]
    + [V(f"pwmxbar{i}", f"PWM X-BAR {i}", f"PWM X-BAR {i}") for i in range(1, 8)]
)
CAPCLK_DIV = [str(1 << i) for i in range(8)]
UPEVNT_DIV = [str(1 << i) for i in range(12)]


def build(ctx: Context) -> IP:
    ip = IP("EQEP")
    ip.add(
        Enum(
            "mode",
            T("Mode", "模式"),
            [
                V("disable", "Disable", "禁用"),
                V("ab", "A + B (quadrature or clock / direction)", "A + B (正交或时钟/方向)", signals={"A": P, "B": P}),
                V("abi", "A + B + Index", "A + B + Index", signals={"A": P, "B": P, "I": P}),
                V("abs", "A + B + Strobe", "A + B + Strobe", signals={"A": P, "B": P, "S": P}),
                V("abis", "A + B + Index + Strobe", "A + B + Index + Strobe", signals={"A": P, "B": P, "I": P, "S": P}),
                V("a", "A only (up / down count, frequency measurement)", "仅 A (递增/递减计数，频率测量)", signals={"A": P}),
                V("internal", "No pins (inputs from comparators / PWM X-BAR)", "无引脚 (输入来自比较器 / PWM X-BAR)"),
            ],
            default="disable",
            description=T("Pins are assigned automatically (EQEP1: GPIO20..23, EQEP2: GPIO40/41/44/45).",
                          "引脚自动分配 (EQEP1：GPIO20..23，EQEP2：GPIO40/41/44/45)。"),
        ),
        # ---------------------------------------------------------------- basic
        Enum("count_mode", T("Position counter mode", "位置计数模式"),
             [V("quadrature", "Quadrature (A/B, 4x)", "正交 (A/B，4 倍频)"),
              V("direction", "Clock / direction (A = clock, B = direction)", "时钟/方向 (A 为时钟，B 为方向)"),
              V("up", "Up count (A = clock)", "递增计数 (A 为时钟)"),
              V("down", "Down count (A = clock)", "递减计数 (A 为时钟)")],
             default="quadrature", description=T("QDECCTL.QSRC", "QDECCTL.QSRC"), group=G_BASIC),
        Enum("resolution", T("Clock input edges", "时钟输入边沿"),
             [V("both", "Rising and falling edges (2x)", "上升沿和下降沿 (2 倍)"),
              V("rising", "Rising edges only (1x)", "仅上升沿 (1 倍)")],
             default="both",
             description=T("QDECCTL.XCR (clock/direction, up and down count). Quadrature mode always counts the four "
                           "edges of A and B.",
                           "QDECCTL.XCR (时钟/方向、递增、递减计数)。正交模式始终对 A、B 的四个边沿计数。"),
             group=G_BASIC, enabled=ne("count_mode", "quadrature")),
        Bool("swap", T("Swap A and B (reverse direction)", "交换 A 和 B (反转方向)"), default=False,
             description=T("QDECCTL.SWAP", "QDECCTL.SWAP"), group=G_BASIC),
        Int("max_position", T("Maximum position", "最大位置值"), default=4294967295, min=1, max=4294967295,
            description=T("QPOSMAX: the counter wraps to 0 after this value (and to it below 0). For an N line encoder "
                          "in quadrature mode with reset on index use 4 x N - 1.",
                          "QPOSMAX：计数超过该值后回到 0 (低于 0 时回到该值)。N 线编码器在正交模式且 index 复位时取 4 x N - 1。"),
            group=G_BASIC),
        Enum("reset_mode", T("Position counter reset", "位置计数器复位"),
             [V("max", "On maximum position", "达到最大位置时"),
              V("index", "On every index event", "每个 index 事件", enabled=INDEX),
              V("first_index", "On the first index event", "第一个 index 事件", enabled=INDEX),
              V("unit_time", "On unit time-out (frequency measurement)", "单元超时 (频率测量)", enabled=C("unit_timer"))],
             default="max", description=T("QEPCTL.PCRM", "QEPCTL.PCRM"), group=G_BASIC),
        Int("init_position", T("Initial position", "初始位置"), default=0, min=0, max=4294967295,
            description=T("QPOSINIT: loaded at initialisation (software init) and on the index / strobe init events.",
                          "QPOSINIT：初始化时 (软件初始化) 以及 index / strobe 初始化事件时装载。"), group=G_BASIC),
        Bool("start", T("Enable at initialisation", "初始化时使能"), default=True,
             description=T("QEPCTL.QPEN at the end of csp_eqep_init(); otherwise call EQEP_enableModule() later.",
                           "在 csp_eqep_init() 末尾置位 QEPCTL.QPEN；否则稍后调用 EQEP_enableModule()。"), group=G_BASIC),
        # ---------------------------------------------------------------- inputs
        Enum("qepa_source", T("QEPA source", "QEPA 信号源"), SOURCES, default="pin",
             description=T("QEPSRCSEL.QEPASEL (RM table 16-1).", "QEPSRCSEL.QEPASEL (RM 表 16-1)。"), group=G_INPUT),
        Enum("qepb_source", T("QEPB source", "QEPB 信号源"), SOURCES, default="pin",
             description=T("QEPSRCSEL.QEPBSEL", "QEPSRCSEL.QEPBSEL"), group=G_INPUT),
        Enum("qepi_source", T("Index source", "Index 信号源"), SOURCES, default="pin",
             description=T("QEPSRCSEL.QEPISEL. The strobe always comes from its pin.",
                           "QEPSRCSEL.QEPISEL。Strobe 始终来自其引脚。"), group=G_INPUT),
        Bool("invert_a", T("Invert QEPA", "QEPA 取反"), default=False, description=T("QDECCTL.QAP", "QDECCTL.QAP"),
             group=G_INPUT),
        Bool("invert_b", T("Invert QEPB", "QEPB 取反"), default=False, description=T("QDECCTL.QBP", "QDECCTL.QBP"),
             group=G_INPUT),
        Bool("invert_i", T("Invert index", "Index 取反"), default=False, description=T("QDECCTL.QIP", "QDECCTL.QIP"),
             group=G_INPUT, enabled=INDEX),
        Bool("invert_s", T("Invert strobe", "Strobe 取反"), default=False, description=T("QDECCTL.QSP", "QDECCTL.QSP"),
             group=G_INPUT, enabled=HAS_S),
        Bool("index_gate", T("Gate index with strobe", "用 strobe 门控 index"), default=False,
             description=T("QDECCTL.IGATE", "QDECCTL.IGATE"), group=G_INPUT, enabled=HAS_S),
        Bool("index_dir_enhance", T("Index direction-change enhancement", "Index 期间方向变化增强"), default=False,
             description=T("QDECCTL.QIDIRE: only needed when the direction changes while the index is active.",
                           "QDECCTL.QIDIRE：仅当 index 有效期间方向发生变化时需要。"), group=G_INPUT, enabled=INDEX),
        # ---------------------------------------------------------------- index / strobe
        Enum("index_init", T("Initialise position on index", "Index 初始化位置"),
             [V("none", "No", "否"), V("rising", "Rising edge", "上升沿"), V("falling", "Falling edge", "下降沿")],
             default="none", description=T("QEPCTL.IEI: QPOSCNT = QPOSINIT.", "QEPCTL.IEI：QPOSCNT = QPOSINIT。"),
             group=G_EVENTS, enabled=INDEX),
        Enum("index_latch", T("Index event latch", "Index 事件锁存"),
             [V("rising", "Rising edge", "上升沿"), V("falling", "Falling edge", "下降沿"),
              V("marker", "Software index marker", "软件 index 标记")],
             default="rising",
             description=T("QEPCTL.IEL: QPOSCNT -> QPOSILAT (ignored when the counter resets on every index).",
                           "QEPCTL.IEL：QPOSCNT -> QPOSILAT (每个 index 复位时忽略)。"), group=G_EVENTS, enabled=INDEX),
        Enum("strobe_init", T("Initialise position on strobe", "Strobe 初始化位置"),
             [V("none", "No", "否"), V("rising", "Rising edge", "上升沿"),
              V("direction", "Rising edge forward, falling edge reverse", "正向上升沿，反向下降沿")],
             default="none", description=T("QEPCTL.SEI", "QEPCTL.SEI"), group=G_EVENTS, enabled=HAS_S),
        Enum("strobe_latch", T("Strobe event latch", "Strobe 事件锁存"),
             [V("rising", "Rising edge", "上升沿"),
              V("direction", "Rising edge forward, falling edge reverse", "正向上升沿，反向下降沿")],
             default="rising", description=T("QEPCTL.SEL: QPOSCNT -> QPOSSLAT.", "QEPCTL.SEL：QPOSCNT -> QPOSSLAT。"),
             group=G_EVENTS, enabled=HAS_S),
        # ---------------------------------------------------------------- unit timer
        Bool("unit_timer", T("Enable unit timer", "使能单元定时器"), default=False,
             description=T("QEPCTL.UTE: periodic unit time-out event for speed calculation.",
                           "QEPCTL.UTE：用于速度计算的周期性单元超时事件。"), group=G_UNIT),
        Float("unit_period_us", T("Unit period (us)", "单元周期 (us)"), default=1000.0, min=0.1,
              description=T("QUPRD = period x bus clock - 1 (32 bit).", "QUPRD = 周期 x 总线时钟 - 1 (32 位)。"),
              group=G_UNIT, enabled=C("unit_timer")),
        Enum("latch_mode", T("Capture latch", "捕获锁存"),
             [V("cpu_read", "When the CPU reads QPOSCNT", "CPU 读取 QPOSCNT 时"),
              V("unit_timeout", "On unit time-out (QPOSLAT too)", "单元超时时 (同时锁存 QPOSLAT)", enabled=C("unit_timer"))],
             default="cpu_read",
             description=T("QEPCTL.QCLM: when QCTMR/QCPRD are latched into QCTMRLAT/QCPRDLAT.",
                           "QEPCTL.QCLM：QCTMR/QCPRD 锁存到 QCTMRLAT/QCPRDLAT 的时机。"), group=G_UNIT),
        # ---------------------------------------------------------------- capture
        Bool("capture", T("Enable edge capture", "使能边沿捕获"), default=False,
             description=T("QCAPCTL.CEN: QCPRD = time between unit position events (16 bit).",
                           "QCAPCTL.CEN：QCPRD 为单元位置事件之间的时间 (16 位)。"), group=G_CAPTURE),
        Enum("capture_prescaler", T("Capture timer clock", "捕获定时器时钟"),
             [V(d, f"Bus clock / {d}", f"总线时钟 / {d}") for d in CAPCLK_DIV], default="64",
             description=T("QCAPCTL.CCPS: CAPCLK; the longest measurable time is 65535 / CAPCLK.",
                           "QCAPCTL.CCPS：CAPCLK；可测最长时间为 65535 / CAPCLK。"), group=G_CAPTURE, enabled=C("capture")),
        Enum("upevnt_prescaler", T("Unit position event", "单元位置事件"),
             [V(d, f"QCLK / {d}", f"QCLK / {d}") for d in UPEVNT_DIV], default="32",
             description=T("QCAPCTL.UPPS: number of counted edges per unit position event.",
                           "QCAPCTL.UPPS：每个单元位置事件对应的计数边沿数。"), group=G_CAPTURE, enabled=C("capture")),
        # ---------------------------------------------------------------- watchdog
        Bool("watchdog", T("Enable watchdog", "使能看门狗"), default=False,
             description=T("QEPCTL.WDE: time-out when no quadrature clock edge arrives (motor stall).",
                           "QEPCTL.WDE：没有正交时钟边沿时超时 (电机堵转)。"), group=G_WATCHDOG),
        Float("watchdog_us", T("Watchdog time-out (us)", "看门狗超时 (us)"), default=10000.0, min=1.0,
              description=T("QWDPRD = time-out x bus clock / 64 (16 bit).", "QWDPRD = 超时 x 总线时钟 / 64 (16 位)。"),
              group=G_WATCHDOG, enabled=C("watchdog")),
        # ---------------------------------------------------------------- compare
        Bool("compare", T("Enable position compare", "使能位置比较"), default=False,
             description=T("QPOSCTL.PCE: match event / sync pulse when QPOSCNT = QPOSCMP.",
                           "QPOSCTL.PCE：QPOSCNT = QPOSCMP 时产生匹配事件 / 同步脉冲。"), group=G_COMPARE),
        Int("compare_value", T("Compare position", "比较位置"), default=0, min=0, max=4294967295,
            description=T("QPOSCMP", "QPOSCMP"), group=G_COMPARE, enabled=C("compare")),
        Enum("compare_shadow", T("Compare shadow load", "比较值影子装载"),
             [V("none", "Immediate (no shadow)", "立即 (无影子)"), V("zero", "When QPOSCNT = 0", "QPOSCNT = 0 时"),
              V("match", "When QPOSCNT = QPOSCMP", "QPOSCNT = QPOSCMP 时")],
             default="none", description=T("QPOSCTL.PCSHDW / PCLOAD", "QPOSCTL.PCSHDW / PCLOAD"), group=G_COMPARE,
             enabled=C("compare")),
        Enum("compare_sync_out", T("Sync pulse output", "同步脉冲输出"),
             [V("none", "Disabled", "禁用"), V("index", "On the index pin", "Index 引脚", enabled=HAS_I),
              V("strobe", "On the strobe pin", "Strobe 引脚", enabled=HAS_S)],
             default="none", description=T("QDECCTL.SOEN / SPSEL: the pin becomes the PCSOUT output.",
                                           "QDECCTL.SOEN / SPSEL：该引脚变为 PCSOUT 输出。"), group=G_COMPARE,
             enabled=C("compare")),
        Float("compare_pulse_us", T("Sync pulse width (us)", "同步脉冲宽度 (us)"), default=1.0, min=0.01,
              description=T("QPOSCTL.PCSPW: multiples of 4 bus clocks, 1..4096.", "QPOSCTL.PCSPW：4 个总线时钟的倍数，1..4096。"),
              group=G_COMPARE, enabled=AND(C("compare"), ne("compare_sync_out", "none"))),
        Enum("compare_polarity", T("Sync pulse polarity", "同步脉冲极性"),
             [V("high", "Active high", "高有效"), V("low", "Active low", "低有效")], default="high",
             description=T("QPOSCTL.PCPOL", "QPOSCTL.PCPOL"), group=G_COMPARE,
             enabled=AND(C("compare"), ne("compare_sync_out", "none"))),
        # ---------------------------------------------------------------- interrupts
        Bool("int_pce", T("Position counter error", "位置计数器错误"), default=False,
             description=T("QEINT.PCE (reset on index mode). Interrupts need the EQEPx vector enabled in NVIC; the "
                           "handler calls csp_eqepx_callback().",
                           "QEINT.PCE (index 复位模式)。中断需在 NVIC 中使能 EQEPx；中断处理函数调用 csp_eqepx_callback()。"),
             group=G_INT, enabled=eq("reset_mode", "index")),
        Bool("int_phe", T("Quadrature phase error", "正交相位错误"), default=False,
             description=T("QEINT.QPE: A and B changed at the same time.", "QEINT.QPE：A 与 B 同时变化。"), group=G_INT),
        Bool("int_qdc", T("Direction change", "方向改变"), default=False, description=T("QEINT.QDC", "QEINT.QDC"),
             group=G_INT),
        Bool("int_wto", T("Watchdog time-out", "看门狗超时"), default=False, description=T("QEINT.WTO", "QEINT.WTO"),
             group=G_INT, enabled=C("watchdog")),
        Bool("int_pcu", T("Position counter underflow", "位置计数器下溢"), default=False,
             description=T("QEINT.PCU", "QEINT.PCU"), group=G_INT),
        Bool("int_pco", T("Position counter overflow", "位置计数器上溢"), default=False,
             description=T("QEINT.PCO", "QEINT.PCO"), group=G_INT),
        Bool("int_pcr", T("Position compare ready (shadow loaded)", "位置比较就绪 (影子已装载)"), default=False,
             description=T("QEINT.PCR", "QEINT.PCR"), group=G_INT,
             enabled=AND(C("compare"), ne("compare_shadow", "none"))),
        Bool("int_pcm", T("Position compare match", "位置比较匹配"), default=False,
             description=T("QEINT.PCM", "QEINT.PCM"), group=G_INT, enabled=C("compare")),
        Bool("int_sel", T("Strobe event latch", "Strobe 事件锁存"), default=False,
             description=T("QEINT.SEL", "QEINT.SEL"), group=G_INT, enabled=HAS_S),
        Bool("int_iel", T("Index event latch", "Index 事件锁存"), default=False,
             description=T("QEINT.IEL", "QEINT.IEL"), group=G_INT, enabled=INDEX),
        Bool("int_uto", T("Unit time-out", "单元超时"), default=False, description=T("QEINT.UTO", "QEINT.UTO"),
             group=G_INT, enabled=C("unit_timer")),
        # ---------------------------------------------------------------- advanced
        Enum("emulation", T("Debug halt behaviour", "调试暂停行为"),
             [V("stop", "Stop immediately", "立即停止"), V("rollover", "Stop at rollover", "翻转时停止"),
              V("free", "Free run", "自由运行")],
             default="free", description=T("QEPCTL.FREE_SOFT", "QEPCTL.FREE_SOFT"), group=G_ADVANCED),
    )
    ip.modes(["mode"])
    ip.configurations(
        ["count_mode", "resolution", "swap", "max_position", "reset_mode", "init_position", "start",
         "qepa_source", "qepb_source", "qepi_source", "invert_a", "invert_b", "invert_i", "invert_s", "index_gate",
         "index_dir_enhance", "index_init", "index_latch", "strobe_init", "strobe_latch",
         "unit_timer", "unit_period_us", "latch_mode", "capture", "capture_prescaler", "upevnt_prescaler",
         "watchdog", "watchdog_us", "compare", "compare_value", "compare_shadow", "compare_sync_out",
         "compare_pulse_us", "compare_polarity",
         "int_pce", "int_phe", "int_qdc", "int_wto", "int_pcu", "int_pco", "int_pcr", "int_pcm", "int_sel", "int_iel",
         "int_uto", "emulation"],
        condition=ACTIVE,
    )
    ip.activated(ACTIVE)
    return ip

