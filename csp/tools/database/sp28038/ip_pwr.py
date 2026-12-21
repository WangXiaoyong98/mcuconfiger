"""PWR: voltage detectors VDT1/VDT2 (RM 4.5), temperature alarm TDT (RM 4.6)
and the wait / stop low power modes (RM 4.1).

VDTxCON (RM table 4-29/4-30): EN and HSYTEN are active low (0 = enabled),
RSTEN resets the device below the threshold, POSINTEN/NEGINTEN select the
interrupt edges. The trip point is set by VDTxTRIM (1.5 V .. 3.0 V, 0.1 V
steps; the useful range is 2.7 .. 3.0 V). TDTALARM: fixed thresholds
(> 105 degC high alarm, < -40 degC low alarm) with edge interrupts and a
self test.
"""

from __future__ import annotations

from ipdsl import IP, OR, Bool, Enum, Float, Ref, T, V, eq, ne

from .common import G_INT, Context

DEFINE = "sp28038_pwr"
THRESHOLDS = {"2v7": 2.7, "2v8": 2.8, "2v9": 2.9, "3v0": 3.0}
EDGES = [V("falling", "Supply falls below the threshold", "电源电压低于阈值"),
         V("rising", "Supply rises above the threshold", "电源电压恢复到阈值以上"),
         V("both", "Both", "两者")]
ALARM_EDGES = [V("none", "None", "无"), V("enter", "Alarm asserts", "进入报警"),
               V("leave", "Alarm clears", "退出报警"), V("both", "Both", "两者")]
ACTIVE = OR(ne("vdt1_mode", "disable"), ne("vdt2_mode", "disable"), ne("tdt_mode", "disable"),
            ne("lowpower", "disable"))


def _vdt(ip: IP, n: int) -> dict[str, dict]:
    group = T(f"Voltage detector VDT{n}", f"电压检测 VDT{n}")
    p = f"vdt{n}_"
    on = ne(f"{p}mode", "disable")
    ip.add(
        Enum(f"{p}mode", T(f"VDT{n} voltage detector", f"VDT{n} 电压检测"),
             [V("disable", "Not configured (reset state)", "不配置 (复位状态)"),
              V("interrupt", "Interrupt (VDT" + str(n) + " vector)", "中断 (VDT" + str(n) + " 中断)"),
              V("reset", "Reset below the threshold", "低于阈值时复位")],
             default="disable",
             description=T(f"VDT{n}CON. Interrupt mode needs VDT{n} enabled in NVIC and calls "
                           f"csp_pwr_vdt{n}_callback(); reset mode sets RSTEN (RCM_SRS[VDT] after the reset).",
                           f"VDT{n}CON。中断模式需要在 NVIC 中使能 VDT{n}，并调用 csp_pwr_vdt{n}_callback()；复位模式置位 "
                           "RSTEN (复位后 RCM_SRS[VDT] 置位)。")),
        Enum(f"{p}threshold", T("Threshold", "阈值"),
             [V("factory", "Factory trim (keep VDTxTRIM)", "出厂校准 (保持 VDTxTRIM)"),
              *[V(k, f"{v:.1f} V", f"{v:.1f} V") for k, v in THRESHOLDS.items()]],
             default="factory",
             description=T("VDTxTRIM = (V - 1.5 V) / 0.1 V (RM 4.5: 1.5 .. 3.0 V, modules need >= 2.7 V). The boot "
                           "code writes a factory value; only change it when the trim encoding is confirmed for "
                           "your silicon.",
                           "VDTxTRIM = (V - 1.5 V) / 0.1 V (RM 4.5：1.5 .. 3.0 V，模块需要 >= 2.7 V)。上电时写入出厂值，"
                           "仅在确认芯片的校准编码后修改。"),
             group=group),
        Enum(f"{p}edge", T("Interrupt on", "中断条件"), EDGES, default="falling",
             description=T("NEGINTEN (falling supply) / POSINTEN (recovering supply).",
                           "NEGINTEN (电压下降) / POSINTEN (电压恢复)。"),
             group=group),
        Bool(f"{p}hysteresis", T("Hysteresis", "迟滞"), default=True,
             description=T("HSYTEN = 0 enables the hysteresis (RM table 4-29).", "HSYTEN = 0 使能迟滞 (RM 表 4-29)。"),
             group=group),
    )
    return {
        f"{p}threshold": Ref(condition=on),
        f"{p}edge": Ref(condition=eq(f"{p}mode", "interrupt")),
        f"{p}hysteresis": Ref(condition=on),
    }


def build(ctx: Context) -> IP:
    ip = IP("PWR")
    refs: dict[str, dict] = {}
    refs.update(_vdt(ip, 1))
    refs.update(_vdt(ip, 2))
    tdt_group = T("Temperature alarm TDT", "温度报警 TDT")
    lp_group = T("Low power modes", "低功耗模式")
    tdt_on = ne("tdt_mode", "disable")
    ip.add(
        Enum("tdt_mode", T("Temperature alarm", "温度报警"),
             [V("disable", "Disable", "禁用"), V("enable", "Enable", "使能")], default="disable",
             description=T("TDTALARM[TDEN]: high alarm above 105 degC, low alarm below -40 degC.",
                           "TDTALARM[TDEN]：高于 105 摄氏度高温报警，低于 -40 摄氏度低温报警。")),
        Float("tdt_high_c", T("High alarm threshold (degC)", "高温报警阈值 (摄氏度)"), default=105.0, readonly=True,
              description=T("Fixed in silicon (RM 4.6).", "由硬件固定 (RM 4.6)。"), group=tdt_group),
        Float("tdt_low_c", T("Low alarm threshold (degC)", "低温报警阈值 (摄氏度)"), default=-40.0, readonly=True,
              description=T("Fixed in silicon (RM 4.6).", "由硬件固定 (RM 4.6)。"), group=tdt_group),
        Enum("tdt_high_irq", T("High alarm interrupt", "高温报警中断"), ALARM_EDGES, default="enter",
             description=T("HTREIE / HTFEIE; TDTHT vector, calls csp_pwr_tdt_callback().",
                           "HTREIE / HTFEIE；TDTHT 中断，调用 csp_pwr_tdt_callback()。"),
             group=G_INT),
        Enum("tdt_low_irq", T("Low alarm interrupt", "低温报警中断"), ALARM_EDGES, default="none",
             description=T("LTREIE / LTFEIE; TDTLT vector, calls csp_pwr_tdt_callback().",
                           "LTREIE / LTFEIE；TDTLT 中断，调用 csp_pwr_tdt_callback()。"),
             group=G_INT),
        Bool("tdt_wakeup", T("Wake up from stop mode", "从停止模式唤醒"), default=False,
             description=T("ASHTIE / ASLTIE: asynchronous alarm interrupts that work in stop mode.",
                           "ASHTIE / ASLTIE：停止模式下有效的异步报警中断。"),
             group=G_INT),
        Enum("tdt_self_test", T("Self test", "自检"),
             [V("none", "None", "无"), V("function", "Generate csp_pwr_tdt_self_test()", "生成 csp_pwr_tdt_self_test()"),
              V("init", "Run in csp_pwr_init()", "在 csp_pwr_init() 中运行")],
             default="none",
             description=T("TSTEN then TSTIN force both alarms (RM 4.6); returns true when both flags were set.",
                           "先置 TSTEN 再置 TSTIN 强制产生两个报警 (RM 4.6)；两个标志都置位时返回 true。"),
             group=tdt_group),
        Enum("lowpower", T("Low power helpers", "低功耗辅助函数"),
             [V("disable", "None", "无"),
              V("enable", "csp_pwr_enter_sleep() / csp_pwr_enter_deep_sleep()",
                "csp_pwr_enter_sleep() / csp_pwr_enter_deep_sleep()")],
             default="disable",
             description=T("Wait mode (WFI, SLEEPDEEP = 0: peripherals keep running) and stop mode (SLEEPDEEP = 1: "
                           "clocks stop, wake up through AWIC).",
                           "等待模式 (WFI，SLEEPDEEP = 0：外设继续运行) 与停止模式 (SLEEPDEEP = 1：时钟停止，通过 AWIC 唤醒)。")),
        Enum("wait_instruction", T("Enter with", "进入指令"),
             [V("wfi", "WFI (wake on interrupt)", "WFI (中断唤醒)"), V("wfe", "WFE (wake on event)", "WFE (事件唤醒)")],
             default="wfi", description=T("Instruction used by the helpers.", "辅助函数使用的指令。"), group=lp_group),
        Bool("sleep_on_exit", T("Sleep on exit", "退出中断后睡眠"), default=False,
             description=T("SCB->SCR[SLEEPONEXIT]: return to sleep after every interrupt handler.",
                           "SCB->SCR[SLEEPONEXIT]：每次中断处理结束后重新进入睡眠。"),
             group=lp_group),
        Bool("flash_fast_wakeup", T("Flash fast wake-up", "Flash 快速唤醒"), default=False,
             description=T("FLSFASTWKUP: flash leaves deep standby in 5 us instead of 20 us after stop mode "
                           "(higher wake-up current, RM 6.5).",
                           "FLSFASTWKUP：停止模式唤醒时 Flash 恢复时间由 20 us 缩短为 5 us (唤醒电流更大，RM 6.5)。"),
             group=lp_group),
    )
    refs.update({
        "tdt_high_c": Ref(condition=tdt_on),
        "tdt_low_c": Ref(condition=tdt_on),
        "tdt_high_irq": Ref(condition=tdt_on),
        "tdt_low_irq": Ref(condition=tdt_on),
        "tdt_wakeup": Ref(condition=tdt_on),
        "tdt_self_test": Ref(condition=tdt_on),
        "wait_instruction": Ref(condition=ne("lowpower", "disable")),
        "sleep_on_exit": Ref(condition=ne("lowpower", "disable")),
        "flash_fast_wakeup": Ref(condition=ne("lowpower", "disable")),
    })
    ip.modes(["vdt1_mode", "vdt2_mode", "tdt_mode", "lowpower"])
    ip.configurations(refs, condition=ACTIVE)
    ip.activated(ACTIVE)
    return ip
