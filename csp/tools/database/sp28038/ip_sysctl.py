"""SYSCTL: oscillators, PLL, clock dividers, peripheral clock muxes (SCI, WWDT, LPTIM, PORT filters),
CLKOUT, flash wait states.

The clock tree page edits the clockTree container; the configuration page
holds the oscillator mode and the options that are not part of the graph.
"""

from __future__ import annotations

from chipdata import clock, device
from ipdsl import IP, Bool, ClockTree, Enum, Float, Int, T, V, ne

from .common import G_ADVANCED, G_CLOCK, PERIPHERAL, Context, divider_values

DEFINE = "sp28038_sysctl"
D = clock.DEFAULTS
L = device.CLOCK_LIMITS
XOSC_ON = ne("xosc_mode", "off", "SYSCTL")


def build(ctx: Context) -> IP:
    ip = IP("SYSCTL")

    # -- configuration page -------------------------------------------------
    ip.add(
        Enum(
            "xosc_mode",
            T("External oscillator (X1/X2)", "外部振荡器 (X1/X2)"),
            [
                V("off", "Disable", "禁用"),
                V("crystal", "Crystal / ceramic resonator", "晶体/陶瓷谐振器"),
                V("external", "External clock on X1 (bypass)", "X1 外部时钟输入 (旁路)"),
            ],
            default=D["xosc_mode"],
            description=T(
                "POWERCFG.XOSC_PD and XOSCBYPASS. CAN needs the external oscillator: the INTOSC tolerance is too wide.",
                "POWERCFG.XOSC_PD 与 XOSCBYPASS。CAN 必须使用外部振荡器：内部振荡器精度不满足要求。",
            ),
            group=G_CLOCK,
        ),
        Int(
            "xosc_startup_us",
            T("Oscillator start-up delay (us)", "振荡器起振等待 (us)"),
            default=D["xosc_startup_us"],
            min=0,
            max=100000,
            description=T(
                "The SP28038 has no oscillator ready flag: time to wait after powering the oscillator up.",
                "SP28038 没有振荡器就绪标志：上电后等待起振的时间。",
            ),
            group=G_CLOCK,
            enabled=XOSC_ON,
        ),
        Enum(
            "clkout",
            T("Clock output (CLKOUT)", "时钟输出 (CLKOUT)"),
            [
                V("disable", "Disable", "禁用"),
                V("enable", "Enable", "使能", signals={"SYSCTL:CLKOUT": PERIPHERAL}),
            ],
            default=D["clkout"],
            description=T("Output the CLKOUTSEL clock on the CLKOUT pin.", "在 CLKOUT 引脚输出 CLKOUTSEL 选择的时钟。"),
            group=G_CLOCK,
        ),
        Enum(
            "flash_rdcycle",
            T("Flash read cycles (RDCYC)", "Flash 读周期 (RDCYC)"),
            [V("auto", "Automatic (flash reads <= 33 MHz)", "自动 (Flash 读取 <= 33 MHz)")]
            + [V(str(n), str(n), str(n)) for n in range(0, 4)],
            default=D["flash_rdcycle"],
            description=T(
                "Flash access cycles. Automatic uses the vendor formula 3 * flash_clk / 100 MHz + 1.",
                "Flash 访问周期。自动模式使用原厂公式 3 * flash_clk / 100 MHz + 1。",
            ),
            group=G_ADVANCED,
        ),
    )

    # -- clock tree nodes ---------------------------------------------------
    hz = T("Frequency", "频率")
    ip.add(
        Float("iosc8m_freq", T("INTOSC 8 MHz", "内部 8 MHz 振荡器"), default=D["iosc8m_freq"], readonly=True,
              description=T("Internal main oscillator, default clock after reset.", "内部主振荡器，复位后的默认时钟。")),
        Float("iosc30k_freq", T("INTOSC 30 kHz", "内部 30 kHz 振荡器"), default=D["iosc30k_freq"], readonly=True,
              description=T("Low power oscillator for the watchdog and STOP mode.", "低功耗振荡器，用于看门狗和 STOP 模式。")),
        Float("lpo_freq", T("LPO 1 kHz", "LPO 1 kHz"), default=D["lpo_freq"], readonly=True,
              description=T("INTOSC 30 kHz divided down to 1 kHz.", "内部 30 kHz 振荡器分频得到的 1 kHz 时钟。")),
        Float("xtal_freq", T("XTAL", "外部晶振"), default=D["xtal_freq"], min=L["xtal_min_hz"], max=L["xtal_max_hz"],
              description=T("External crystal or clock frequency (4..16 MHz).", "外部晶振或外部时钟频率 (4..16 MHz)。"),
              enabled=XOSC_ON),
        Enum("clksrcsel", T("OSCCLK source (CLKSW.CLKSRCSEL)", "OSCCLK 时钟源 (CLKSW.CLKSRCSEL)"),
             [V("IOSC8M", "INTOSC 8 MHz", "内部 8 MHz"), V("XTAL", "XTAL", "外部晶振", enabled=XOSC_ON)],
             default=D["clksrcsel"], description=T("mux1", "mux1")),
        Float("oscclk", T("OSCCLK", "OSCCLK"), default=0.0, readonly=True, description=hz),
        Enum("prediv", T("PREDIV (PREPLLDIV.SDIV)", "预分频 (PREPLLDIV.SDIV)"), divider_values("/", range(1, 33)),
             default=D["prediv"], description=T("Divider in front of mux2 and the PLL.", "mux2 与 PLL 之前的分频器。")),
        Float("preplclk", T("PREPLLCLK", "PREPLLCLK"), default=0.0, readonly=True, description=hz),
        Enum("pll_refdiv", T("PLL REFDIV", "PLL 参考分频 REFDIV"), divider_values("/", range(1, 64)),
             default=D["pll_refdiv"], description=T("PLLCFG.REFDIV: PREPLLCLK / REFDIV must be 4..16 MHz.",
                                                     "PLLCFG.REFDIV：PREPLLCLK / REFDIV 必须在 4..16 MHz。")),
        Float("pll_clkin", T("PLL reference", "PLL 参考时钟"), default=8e6, readonly=True,
              min=L["pll_ref_min_hz"], max=L["pll_ref_max_hz"], description=hz),
        Enum("pll_imult", T("PLL IMULT", "PLL 倍频 IMULT"), divider_values("*", range(2, 256)),
             default=D["pll_imult"], description=T("PLLCFG.IMULT (2..255).", "PLLCFG.IMULT (2..255)。")),
        Enum("pll_odiv", T("PLL ODIV", "PLL 输出分频 ODIV"), divider_values("/", (1, 2, 4, 8)),
             default=D["pll_odiv"], description=T("PLLCFG.ODIV output divider.", "PLLCFG.ODIV 输出分频。")),
        Float("pllclk", T("PLLCLK", "PLLCLK"), default=0.0, readonly=True, max=L["pllsysclk_max_hz"], description=hz),
        Enum("pllclksel", T("PLL select (CLKSW.PLLCLKSEL)", "PLL 选择 (CLKSW.PLLCLKSEL)"),
             [V("PREPLLCLK", "PREPLLCLK", "PREPLLCLK"), V("PLLCLK", "PLLCLK", "PLLCLK")],
             default=D["pllclksel"], description=T("mux2", "mux2")),
        Enum("scgclksel", T("System clock source (CLKSW.SCGCLKSEL)", "系统时钟源 (CLKSW.SCGCLKSEL)"),
             [V("MAIN", "mux2 output", "mux2 输出"), V("IOSC30K", "INTOSC 30 kHz", "内部 30 kHz")],
             default=D["scgclksel"], description=T("mux3", "mux3")),
        Float("pllsysclk", T("PLLSYSCLK", "PLLSYSCLK"), default=0.0, readonly=True, max=L["pllsysclk_max_hz"],
              description=hz),
        Enum("sysdiv", T("Core divider (CLKDIV.SYSDIV)", "内核分频 (CLKDIV.SYSDIV)"), divider_values("/", range(1, 17)),
             default=D["sysdiv"], description=T("OUTDIV1: core and system clock.", "OUTDIV1：内核与系统时钟。")),
        Float("core_clk", T("Core / system clock", "内核/系统时钟"), default=0.0, readonly=True,
              max=L["core_max_hz"], description=T("SystemCoreClock (CPU, DMA, ADC SYSCLK).", "SystemCoreClock (CPU、DMA、ADC SYSCLK)。")),
        Enum("busdiv", T("Bus divider (CLKDIV.BUSDIV)", "总线分频 (CLKDIV.BUSDIV)"), divider_values("/", range(1, 17)),
             default=D["busdiv"], description=T("OUTDIV2: must be an integer fraction of the core clock.",
                                                 "OUTDIV2：必须是内核时钟的整数分频。")),
        Float("bus_clk", T("Bus clock", "总线时钟"), default=0.0, readonly=True, max=L["bus_max_hz"],
              description=T("SPI, I2C, SCI, PTIM, eCAP, ePWM, eQEP, CAN.", "SPI、I2C、SCI、PTIM、eCAP、ePWM、eQEP、CAN。")),
        Enum("ftfdiv", T("Flash divider (CLKDIV.FTFDIV)", "Flash 分频 (CLKDIV.FTFDIV)"), divider_values("/", range(1, 17)),
             default=D["ftfdiv"], description=T("OUTDIV4: flash interface clock, best equal to the bus clock.",
                                                 "OUTDIV4：Flash 接口时钟，最好与总线时钟相同。")),
        Float("flash_clk", T("Flash clock", "Flash 时钟"), default=0.0, readonly=True, max=L["flash_max_hz"],
              description=hz),
        Enum("clkoutsel", T("CLKOUT source (CLKOUTSEL)", "CLKOUT 时钟源 (CLKOUTSEL)"),
             [V("LPO", "LPO 1 kHz", "LPO 1 kHz"), V("IOSC30K", "INTOSC 30 kHz", "内部 30 kHz"),
              V("IOSC8M", "INTOSC 8 MHz", "内部 8 MHz")],
             default=D["clkoutsel"], description=T("Clock routed to the CLKOUT pin.", "输出到 CLKOUT 引脚的时钟。"),
             enabled=ne("clkout", "disable", "SYSCTL")),
        Float("clkout_clk", T("CLKOUT", "CLKOUT"), default=0.0, readonly=True, description=hz),
    )
    for i in range(1, 7):
        ip.add(
            Enum(f"sci{i}clksrc", T(f"SCI{i} clock (SCICLKSEL)", f"SCI{i} 时钟 (SCICLKSEL)"),
                 [V("BUS", "Bus clock", "总线时钟"), V("IOSC8M", "INTOSC 8 MHz", "内部 8 MHz"),
                  V("XOSC", "XTAL", "外部晶振", enabled=XOSC_ON), V("BUS_UNGATED", "Ungated bus clock", "不门控总线时钟")],
                 default=D[f"sci{i}clksrc"], description=T("SCI baud rate clock.", "SCI 波特率时钟。")),
            Float(f"sci{i}_clk", T(f"SCI{i} clock", f"SCI{i} 时钟"), default=0.0, readonly=True, description=hz),
        )

    # peripheral clock muxes of RM 4.2.5 and the derived module clocks
    ip.add(
        Enum("wwdt_clksrc", T("WWDT clock (WWDT_STCTRLH.CLKSRC)", "WWDT 时钟 (WWDT_STCTRLH.CLKSRC)"),
             [V("LPO", "LPO 1 kHz", "LPO 1 kHz"), V("BUS", "Bus clock", "总线时钟")],
             default=D["wwdt_clksrc"], description=T("RM 4.2.5.2. LPO keeps the watchdog independent of the system clock.",
                                                     "RM 4.2.5.2。LPO 使看门狗独立于系统时钟。")),
        Float("wwdt_clk", T("WWDT clock", "WWDT 时钟"), default=0.0, readonly=True, description=hz),
        Enum("lptim_clksrc", T("LPTIM clock (LPTIM_PSR.PCS)", "LPTIM 时钟 (LPTIM_PSR.PCS)"),
             [V("LPO", "LPO 1 kHz", "LPO 1 kHz"), V("IOSC30K", "INTOSC 30 kHz", "内部 30 kHz"),
              V("IOSC8M", "INTOSC 8 MHz (OSCCLK)", "内部 8 MHz (OSCCLK)"), V("XOSC", "XTAL (SOSC_CLK)", "外部晶振 (SOSC_CLK)", enabled=XOSC_ON)],
             default=D["lptim_clksrc"], description=T("RM 4.2.5.4. LPO and INTOSC 30 kHz keep running in stop mode.",
                                                      "RM 4.2.5.4。LPO 与内部 30 kHz 在停止模式下继续运行。")),
        Float("lptim_clk", T("LPTIM clock", "LPTIM 时钟"), default=0.0, readonly=True, description=hz),
    )
    for port in ("A", "B"):
        ip.add(
            Enum(f"port{port.lower()}_filtclk", T(f"PORT{port} digital filter clock (DFCR.CS)", f"PORT{port} 数字滤波时钟 (DFCR.CS)"),
                 [V("BUS", "Bus clock", "总线时钟"), V("LPO", "LPO 1 kHz", "LPO 1 kHz")],
                 default=D[f"port{port.lower()}_filtclk"],
                 description=T("RM 4.2.5.3. In stop mode the filter is bypassed unless LPO is selected.",
                               "RM 4.2.5.3。停止模式下除非选择 LPO，否则滤波器被旁路。")),
            Float(f"port{port.lower()}_filter_clk", T(f"PORT{port} filter clock", f"PORT{port} 滤波时钟"), default=0.0,
                  readonly=True, description=hz),
        )
    ip.add(
        Float("mcan_clk", T("MCAN1/2 bit clock (SOSC_CLK)", "MCAN1/2 位时钟 (SOSC_CLK)"), default=0.0, readonly=True,
              description=T("RM 4.2.1.1: CAN needs the external oscillator.", "RM 4.2.1.1：CAN 必须使用外部振荡器。")),
        Float("adc_clk", T("ADC SYSCLK", "ADC SYSCLK"), default=0.0, readonly=True,
              description=T("RM 14.2.1: the ADC prescaler divides SYSCLK.", "RM 14.2.1：ADC 预分频器对 SYSCLK 分频。")),
        Float("timer_clk", T("ePWM / eCAP / eQEP / PTIM clock", "ePWM / eCAP / eQEP / PTIM 时钟"), default=0.0,
              readonly=True, description=T("Bus clock (RM fig. 4-1, OUTDIV2).", "总线时钟 (RM 图 4-1，OUTDIV2)。")),
        Float("comm_clk", T("SPI / I2C clock", "SPI / I2C 时钟"), default=0.0, readonly=True,
              description=T("Bus clock (RM fig. 4-1, OUTDIV2).", "总线时钟 (RM 图 4-1，OUTDIV2)。")),
    )

    # The tree is edited through the clockTree container; outputs/probes are
    # written back by the frontend solver (read only).
    tree_refs = {}
    for name in (
        "iosc8m_freq", "iosc30k_freq", "lpo_freq", "xtal_freq", "clksrcsel", "oscclk", "prediv", "preplclk",
        "pll_refdiv", "pll_clkin", "pll_imult", "pll_odiv", "pllclk", "pllclksel", "scgclksel", "pllsysclk",
        "sysdiv", "core_clk", "busdiv", "bus_clk", "ftfdiv", "flash_clk", "clkoutsel", "clkout_clk",
        "wwdt_clksrc", "wwdt_clk", "lptim_clksrc", "lptim_clk", "porta_filtclk", "porta_filter_clk",
        "portb_filtclk", "portb_filter_clk", "mcan_clk", "adc_clk", "timer_clk", "comm_clk",
    ) + tuple(f"sci{i}clksrc" for i in range(1, 7)) + tuple(f"sci{i}_clk" for i in range(1, 7)):
        tree_refs[name] = {}
    for name in ("iosc8m_freq", "iosc30k_freq", "lpo_freq"):
        tree_refs[name] = {"readonly": True}
    ip.clock_tree(tree_refs)
    ip.configurations(["xosc_mode", "xosc_startup_us", "xtal_freq", "clkout", "clkoutsel", "flash_rdcycle"])
    return ip


def clock_tree() -> ClockTree:
    t = ClockTree("SYSCTL")
    # column x positions
    t.node("iosc8m_freq", "ct-number-label", 0, 0, "M")
    t.node("xtal_freq", "ct-input-number", 0, 160, "M")
    t.node("iosc30k_freq", "ct-number-label", 0, 520, "K")
    t.node("lpo_freq", "ct-number-label", 0, 640, "K")
    t.node("clksrcsel", "ct-radio", 300, 40)
    t.node("oscclk", "ct-probe", 560, 80, "M")
    t.node("prediv", "ct-select", 800, 80)
    t.node("preplclk", "ct-probe", 1040, 80, "M")
    t.node("pll_refdiv", "ct-select", 1040, 300)
    t.node("pll_clkin", "ct-probe", 1280, 300, "M")
    t.node("pll_imult", "ct-select", 1520, 300)
    t.node("pll_odiv", "ct-select", 1760, 300)
    t.node("pllclk", "ct-probe", 2000, 300, "M")
    t.node("pllclksel", "ct-radio", 2260, 60)
    t.node("scgclksel", "ct-radio", 2520, 120)
    t.node("pllsysclk", "ct-probe", 2780, 160, "M")
    t.node("sysdiv", "ct-select", 3040, 0)
    t.node("core_clk", "ct-output", 3300, 0, "M")
    t.node("busdiv", "ct-select", 3040, 200)
    t.node("bus_clk", "ct-probe", 3300, 200, "M")
    t.node("ftfdiv", "ct-select", 3040, 400)
    t.node("flash_clk", "ct-output", 3300, 400, "M")
    t.node("clkoutsel", "ct-radio", 300, 560)
    t.node("clkout_clk", "ct-output", 560, 600, "M")
    for i in range(1, 7):
        y = -200 + (i - 1) * 220
        t.node(f"sci{i}clksrc", "ct-radio", 3600, y)
        t.node(f"sci{i}_clk", "ct-output", 3880, y + 60, "M")
    # RM 4.2.5 module clocks
    t.node("adc_clk", "ct-output", 3300, -200, "M")
    t.node("mcan_clk", "ct-output", 560, 300, "M")
    t.node("lptim_clksrc", "ct-radio", 300, 820)
    t.node("lptim_clk", "ct-output", 560, 900, "K")
    t.node("timer_clk", "ct-output", 3880, 1140, "M")
    t.node("comm_clk", "ct-output", 3880, 1260, "M")
    t.node("wwdt_clksrc", "ct-radio", 3600, 1400)
    t.node("wwdt_clk", "ct-output", 3880, 1460, "K")
    t.node("porta_filtclk", "ct-radio", 3600, 1620)
    t.node("porta_filter_clk", "ct-output", 3880, 1680, "K")
    t.node("portb_filtclk", "ct-radio", 3600, 1840)
    t.node("portb_filter_clk", "ct-output", 3880, 1900, "K")

    t.edge("iosc8m_freq", "clksrcsel", "IOSC8M")
    t.edge("xtal_freq", "clksrcsel", "XTAL")
    t.edge("clksrcsel", "oscclk")
    t.edge("oscclk", "prediv")
    t.edge("prediv", "preplclk")
    t.edge("preplclk", "pll_refdiv")
    t.edge("pll_refdiv", "pll_clkin")
    t.edge("pll_clkin", "pll_imult")
    t.edge("pll_imult", "pll_odiv")
    t.edge("pll_odiv", "pllclk")
    t.edge("preplclk", "pllclksel", "PREPLLCLK")
    t.edge("pllclk", "pllclksel", "PLLCLK")
    t.edge("pllclksel", "scgclksel", "MAIN")
    t.edge("iosc30k_freq", "scgclksel", "IOSC30K")
    t.edge("scgclksel", "pllsysclk")
    t.edge("pllsysclk", "sysdiv")
    t.edge("sysdiv", "core_clk")
    t.edge("pllsysclk", "busdiv")
    t.edge("busdiv", "bus_clk")
    t.edge("pllsysclk", "ftfdiv")
    t.edge("ftfdiv", "flash_clk")
    t.edge("lpo_freq", "clkoutsel", "LPO")
    t.edge("iosc30k_freq", "clkoutsel", "IOSC30K")
    t.edge("iosc8m_freq", "clkoutsel", "IOSC8M")
    t.edge("clkoutsel", "clkout_clk")
    for i in range(1, 7):
        t.edge("bus_clk", f"sci{i}clksrc", "BUS")
        t.edge("iosc8m_freq", f"sci{i}clksrc", "IOSC8M")
        t.edge("xtal_freq", f"sci{i}clksrc", "XOSC")
        t.edge("bus_clk", f"sci{i}clksrc", "BUS_UNGATED")
        t.edge(f"sci{i}clksrc", f"sci{i}_clk")
    t.edge("sysdiv", "adc_clk")
    t.edge("xtal_freq", "mcan_clk")
    t.edge("lpo_freq", "lptim_clksrc", "LPO")
    t.edge("iosc30k_freq", "lptim_clksrc", "IOSC30K")
    t.edge("iosc8m_freq", "lptim_clksrc", "IOSC8M")
    t.edge("xtal_freq", "lptim_clksrc", "XOSC")
    t.edge("lptim_clksrc", "lptim_clk")
    t.edge("bus_clk", "timer_clk")
    t.edge("bus_clk", "comm_clk")
    t.edge("lpo_freq", "wwdt_clksrc", "LPO")
    t.edge("bus_clk", "wwdt_clksrc", "BUS")
    t.edge("wwdt_clksrc", "wwdt_clk")
    for port in ("a", "b"):
        t.edge("bus_clk", f"port{port}_filtclk", "BUS")
        t.edge("lpo_freq", f"port{port}_filtclk", "LPO")
        t.edge(f"port{port}_filtclk", f"port{port}_filter_clk")
    return t
