"""Input X-BAR, Output X-BAR and ePWM X-BAR (RM chapter 9).

* Input X-BAR: INPUT1..16 select any GPIO (or a constant) and feed eCAP, the
  ePWM trip zones, XINT, ADC EXTSOC, EXTSYNCIN, EWM and DCC (RM table 9-1).
  INPUT4/5/6/13/14 belong to XINT1..5 while those are enabled.
* Output X-BAR: OUTPUT1..8 OR up to 16 mux outputs (one signal per mux, RM
  table 9-3), optional latch and inversion, pin signal OUTPUTXBAR:OUTn.
* ePWM X-BAR: TRIP4/5/7..12 OR up to 32 mux outputs (RM table 9-2), optional
  inversion; the ePWM digital compare selects the TRIPn input.

Mux tables keep only the cells the manual does not grey out (EXTSYNCOUT on
mux 14 and ERRORSTS on mux 19 are not available on this silicon). The keys are
shared with csp_hal_sp28038/tools/generator/filters/xbar.py.
"""

from __future__ import annotations

from chipdata import pinmux
from ipdsl import IP, Bool, Enum, Ref, T, V, eq, ne

from .common import G_ADVANCED, PERIPHERAL, Context

DEFINE = "sp28038_xbar"
ACTIVE = ne("mode", "disable")

# RM table 9-1 / figure 9-1: destinations of every Input X-BAR input
INPUT_DESTINATIONS = {
    1: ("eCAP, ePWM TZ1/TRIP1, ePWM X-BAR, Output X-BAR", "eCAP、ePWM TZ1/TRIP1、ePWM X-BAR、输出 X-BAR"),
    2: ("eCAP, ePWM TZ2/TRIP2, ePWM X-BAR, Output X-BAR", "eCAP、ePWM TZ2/TRIP2、ePWM X-BAR、输出 X-BAR"),
    3: ("eCAP, ePWM TZ3/TRIP3, ePWM X-BAR, Output X-BAR", "eCAP、ePWM TZ3/TRIP3、ePWM X-BAR、输出 X-BAR"),
    4: ("eCAP, XINT1, ePWM X-BAR, Output X-BAR", "eCAP、XINT1、ePWM X-BAR、输出 X-BAR"),
    5: ("eCAP, XINT2, ADC EXTSOC, EXTSYNCIN1, ePWM X-BAR, Output X-BAR",
        "eCAP、XINT2、ADC EXTSOC、EXTSYNCIN1、ePWM X-BAR、输出 X-BAR"),
    6: ("eCAP, XINT3, ePWM TRIP6, EXTSYNCIN2, ePWM X-BAR, Output X-BAR",
        "eCAP、XINT3、ePWM TRIP6、EXTSYNCIN2、ePWM X-BAR、输出 X-BAR"),
    **{i: ("eCAP, ePWM X-BAR", "eCAP、ePWM X-BAR") for i in range(7, 13)},
    13: ("eCAP, XINT4, ePWM X-BAR", "eCAP、XINT4、ePWM X-BAR"),
    14: ("eCAP, XINT5, ePWM X-BAR", "eCAP、XINT5、ePWM X-BAR"),
    15: ("eCAP, EWM_IN", "eCAP、EWM_IN"),
    16: ("eCAP, DCC clock source 0", "eCAP、DCC 时钟源 0"),
}
XINT_INPUTS = {4: "XINT1", 5: "XINT2", 6: "XINT3", 13: "XINT4", 14: "XINT5"}

# (mux, value, key, Output X-BAR label, ePWM X-BAR label); None = not on that X-BAR
_CMP = [
    (0, 0, "cmp1_h", "CMP1 CTRIPOUTH", "CMP1 CTRIPH"),
    (0, 1, "cmp1_h_or_l", "CMP1 CTRIPOUTH or CTRIPOUTL", "CMP1 CTRIPH or CTRIPL"),
    (1, 0, "cmp1_l", "CMP1 CTRIPOUTL", "CMP1 CTRIPL"),
    (2, 0, "cmp2_h", "CMP2 CTRIPOUTH", "CMP2 CTRIPH"),
    (2, 1, "cmp2_h_or_l", "CMP2 CTRIPOUTH or CTRIPOUTL", "CMP2 CTRIPH or CTRIPL"),
    (3, 0, "cmp2_l", "CMP2 CTRIPOUTL", "CMP2 CTRIPL"),
]
_COMMON = [
    (0, 2, "adcaevt1", "ADCA event 1"), (0, 3, "ecap1_out", "eCAP1 output"),
    (1, 1, "inputxbar1", "Input X-BAR INPUT1"), (1, 3, "adccevt1", "ADCC event 1"),
    (2, 2, "adcaevt2", "ADCA event 2"), (2, 3, "ecap2_out", "eCAP2 output"),
    (3, 1, "inputxbar2", "Input X-BAR INPUT2"), (3, 3, "adccevt2", "ADCC event 2"),
    (4, 2, "adcaevt3", "ADCA event 3"), (4, 3, "ecap3_out", "eCAP3 output"),
    (5, 1, "inputxbar3", "Input X-BAR INPUT3"), (5, 3, "adccevt3", "ADCC event 3"),
    (6, 2, "adcaevt4", "ADCA event 4"),
    (7, 1, "inputxbar4", "Input X-BAR INPUT4"), (7, 3, "adccevt4", "ADCC event 4"),
    (8, 2, "adcbevt1", "ADCB event 1"),
    (9, 1, "inputxbar5", "Input X-BAR INPUT5"),
    (10, 2, "adcbevt2", "ADCB event 2"),
    (11, 1, "inputxbar6", "Input X-BAR INPUT6"),
    (12, 2, "adcbevt3", "ADCB event 3"),
    (13, 1, "adcsoca", "ADC SOCA (ADCSOCAO)"),
    (14, 2, "adcbevt4", "ADCB event 4"),
    (15, 1, "adcsocb", "ADC SOCB (ADCSOCBO)"),
]
_EPWM_ONLY = [
    (17, 1, "inputxbar7", "Input X-BAR INPUT7"), (19, 1, "inputxbar8", "Input X-BAR INPUT8"),
    (21, 1, "inputxbar9", "Input X-BAR INPUT9"), (23, 1, "inputxbar10", "Input X-BAR INPUT10"),
    (25, 1, "inputxbar11", "Input X-BAR INPUT11"), (27, 1, "inputxbar12", "Input X-BAR INPUT12"),
    (29, 1, "inputxbar13", "Input X-BAR INPUT13"), (31, 1, "inputxbar14", "Input X-BAR INPUT14"),
    (31, 2, "errorsts", "Error status (ERRORSTS)"),
]
_ZH = (("Input X-BAR", "输入 X-BAR"), ("Error status", "错误状态"), (" event ", " 事件 "), (" output", " 输出"),
       (" or ", " 或 "))

OUTPUTS = tuple(range(1, 9))
TRIPS = (4, 5, 7, 8, 9, 10, 11, 12)


def _zh(label: str) -> str:
    for en, zh in _ZH:
        label = label.replace(en, zh)
    return label


def mux_table(xbar: str) -> dict[int, list[tuple[int, str, str]]]:
    """mux -> [(value, key, label)] of the Output ('output') or ePWM ('epwm') X-BAR."""
    table: dict[int, list[tuple[int, str, str]]] = {}
    rows = [(m, v, k, out if xbar == "output" else epwm) for m, v, k, out, epwm in _CMP]
    rows += list(_COMMON) + (list(_EPWM_ONLY) if xbar == "epwm" else [])
    for mux, value, key, label in sorted(rows):
        table.setdefault(mux, []).append((value, key, label))
    return table


def _mux_param(prefix: str, mux: int, entries, group, what: T) -> Enum:
    values = [V("none", "Not used", "不使用")] + [V(key, f"{label} ({mux}.{value})", f"{_zh(label)} ({mux}.{value})")
                                                 for value, key, label in entries]
    names = ", ".join(label for _, _, label in entries)
    return Enum(
        f"{prefix}_mux{mux}", T(f"MUX{mux}", f"MUX{mux}"), values, default="none",
        description=T(f"{what['en']}: signal of mux {mux} ({names}); all used muxes are ORed.",
                      f"{what['zh-cn']}：多路选择器 {mux} 的信号 ({_zh(names)})；所有使用的多路选择器做逻辑或。"),
        group=group,
    )


def gpio_values() -> list[V]:
    gpios = sorted(n for n in (pinmux.gpio_number(name) for _, name, _ in pinmux.LQFP80) if n is not None)
    return [V(f"GPIO{n}", f"GPIO{n}", f"GPIO{n}") for n in gpios]


def build(ctx: Context) -> IP:
    ip = IP("XBAR")
    ip.add(
        Enum("mode", T("Mode", "模式"), [V("disable", "Disable", "禁用"), V("enable", "Enable", "使能")],
             default="disable",
             description=T("Configures the Input, Output and ePWM X-BAR. XINT1..5 route their own inputs.",
                           "配置输入、输出与 ePWM X-BAR。XINT1..5 自行配置其输入。")),
    )
    refs: dict[str, dict] = {}

    # Input X-BAR --------------------------------------------------------------------------------------------------
    g_input = T("Input X-BAR", "输入 X-BAR")
    for i in range(1, 17):
        en, zh = INPUT_DESTINATIONS[i]
        owner = XINT_INPUTS.get(i)
        note_en = f" While {owner} is enabled it owns this input (leave 'Reset value' or select the same GPIO)." if owner else ""
        note_zh = f" {owner} 使能时由其占用该输入 (保持“复位值”或选择相同 GPIO)。" if owner else ""
        ip.add(Enum(
            f"input{i}_source", T(f"INPUT{i} source", f"INPUT{i} 信号源"),
            [V("default", "Reset value (logic 1)", "复位值 (逻辑 1)"), V("low", "Logic 0 (0xFFFF)", "逻辑 0 (0xFFFF)"),
             V("high", "Logic 1 (0xFFFD)", "逻辑 1 (0xFFFD)"), *gpio_values()],
            default="default",
            description=T(f"INPUT{i}SELECT. Feeds: {en}. A GPIO must be configured on the pin page (GPIO:Input or "
                          f"a peripheral function) because the input buffer is off after reset.{note_en}",
                          f"INPUT{i}SELECT。连接到：{zh}。所选 GPIO 必须在引脚页面配置 (GPIO:Input 或外设功能)，"
                          f"因为复位后输入缓冲关闭。{note_zh}"),
            group=g_input,
        ))
        refs[f"input{i}_source"] = {}
    ip.add(Bool("input_lock", T("Lock Input X-BAR selection", "锁定输入 X-BAR 选择"), default=False,
                description=T("INPUTSELECTLOCK: the configured INPUTxSELECT registers stay read-only until reset.",
                              "INPUTSELECTLOCK：已配置的 INPUTxSELECT 寄存器在复位前保持只读。"), group=g_input))
    refs["input_lock"] = {}

    # Output X-BAR -------------------------------------------------------------------------------------------------
    out_table = mux_table("output")
    for n in OUTPUTS:
        group = T(f"Output X-BAR OUTPUT{n}", f"输出 X-BAR OUTPUT{n}")
        used = eq(f"output{n}_mode", "enable")
        ip.add(
            Enum(f"output{n}_mode", T(f"OUTPUT{n}", f"OUTPUT{n}"),
                 [V("disable", "Disable", "禁用"),
                  V("enable", "Enable (pin OUTPUTXBAR:OUT{0})".format(n), "使能 (引脚 OUTPUTXBAR:OUT{0})".format(n),
                    signals={f"OUTPUTXBAR:OUT{n}": PERIPHERAL})],
                 default="disable",
                 description=T(f"Drives the pin signal OUTPUTXBAR:OUT{n} with the OR of the selected mux signals.",
                               f"以所选多路选择器信号的逻辑或驱动引脚信号 OUTPUTXBAR:OUT{n}。"), group=group),
            Bool(f"output{n}_invert", T("Invert output", "输出取反"), default=False,
                 description=T("OUTPUTINV", "OUTPUTINV"), group=group),
            Bool(f"output{n}_latch", T("Latch output", "输出锁存"), default=False,
                 description=T("OUTPUTLATCHENABLE: the output stays set after the first event until software clears "
                               "it with XBAR_clearOutputLatch().",
                               "OUTPUTLATCHENABLE：首次事件后输出保持置位，直到软件调用 XBAR_clearOutputLatch() 清除。"),
                 group=group),
        )
        refs[f"output{n}_mode"] = {}
        refs[f"output{n}_invert"] = Ref(condition=used)
        refs[f"output{n}_latch"] = Ref(condition=used)
        for mux, entries in out_table.items():
            ip.add(_mux_param(f"output{n}", mux, entries, group, T(f"OUTPUT{n}", f"OUTPUT{n}")))
            refs[f"output{n}_mux{mux}"] = Ref(condition=used)
    ip.add(Bool("output_lock", T("Lock Output X-BAR", "锁定输出 X-BAR"), default=False,
                description=T("OUTPUTLOCK: mux, enable, latch and inversion registers stay read-only until reset.",
                              "OUTPUTLOCK：多路选择、使能、锁存与取反寄存器在复位前保持只读。"), group=G_ADVANCED))
    refs["output_lock"] = {}

    # ePWM X-BAR ---------------------------------------------------------------------------------------------------
    epwm_table = mux_table("epwm")
    for n in TRIPS:
        group = T(f"ePWM X-BAR TRIP{n}", f"ePWM X-BAR TRIP{n}")
        used = eq(f"trip{n}_mode", "enable")
        ip.add(
            Enum(f"trip{n}_mode", T(f"TRIP{n}", f"TRIP{n}"),
                 [V("disable", "Disable", "禁用"), V("enable", "Enable", "使能")], default="disable",
                 description=T(f"ePWM TRIP{n} input of every ePWM (digital compare / trip zone) = OR of the selected "
                               f"mux signals.",
                               f"所有 ePWM 的 TRIP{n} 输入 (数字比较/错误联防) = 所选多路选择器信号的逻辑或。"),
                 group=group),
            Bool(f"trip{n}_invert", T("Invert output", "输出取反"), default=False,
                 description=T("TRIPOUTINV", "TRIPOUTINV"), group=group),
        )
        refs[f"trip{n}_mode"] = {}
        refs[f"trip{n}_invert"] = Ref(condition=used)
        for mux, entries in epwm_table.items():
            ip.add(_mux_param(f"trip{n}", mux, entries, group, T(f"TRIP{n}", f"TRIP{n}")))
            refs[f"trip{n}_mux{mux}"] = Ref(condition=used)
    ip.add(Bool("epwm_lock", T("Lock ePWM X-BAR", "锁定 ePWM X-BAR"), default=False,
                description=T("TRIPLOCK: mux, enable and inversion registers stay read-only until reset.",
                              "TRIPLOCK：多路选择、使能与取反寄存器在复位前保持只读。"), group=G_ADVANCED))
    refs["epwm_lock"] = {}

    ip.modes(["mode"])
    ip.configurations(refs, condition=ACTIVE)
    ip.activated(ACTIVE)
    return ip
