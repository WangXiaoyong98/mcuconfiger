"""ADCA/ADCB/ADCC: 12-bit SAR ADCs (RM chapter 14, vendor driver adc.h).

Each ADC has 16 SOCs (trigger + channel + sample window), 4 interrupts
(ADCINT1..4), round robin / high priority arbitration, burst mode and 4
post-processing blocks (PPB). Resolution (12 bit), signal mode (single
ended) and the reference (VREFHI/VREFLO pins) are not configurable (RM table
14-1). Selecting a SOC channel assigns the analog pin (signal ADCx:INn).

ADCA/ADCB have 8 inputs (ADCINA0..7 / ADCINB0..7), ADCC has 16 (ADCINC0..15,
sharing the pads of ADCINA/ADCINB, RM figure 13-1 / table 13-1).
"""

from __future__ import annotations

from ipdsl import IP, Bool, C, Enum, Float, Int, Ref, T, V, eq, ne

from .common import ANALOG, G_BASIC, G_CLOCK, Context

DEFINE = "sp28038_adc"
ACTIVE = ne("mode", "disable")
IS_ADCC = "'${IP_INSTANCE}' == 'ADCC'"

SOCS = 16
INTS = 4
PPBS = 4

# ADCSOCxCTL.TRIGSEL / ADCBURSTCTL.BURSTTRIGSEL (RM 14.12.2.19 / 14.12.2.5)
TRIGGERS = [
    V("sw", "Software only (ADCSOCFRC1)", "仅软件 (ADCSOCFRC1)"),
    V("ptim0", "PTIM channel 0 (TINT0)", "PTIM 通道 0 (TINT0)"),
    V("ptim1", "PTIM channel 1 (TINT1)", "PTIM 通道 1 (TINT1)"),
    V("ptim2", "PTIM channel 2 (TINT2)", "PTIM 通道 2 (TINT2)"),
    V("gpio", "GPIO: Input X-BAR INPUT5 (ADCEXTSOC)", "GPIO：输入 X-BAR INPUT5 (ADCEXTSOC)"),
    *[V(f"epwm{i}_soc{ab.lower()}", f"EPWM{i} SOC{ab}", f"EPWM{i} SOC{ab}") for i in range(1, 8) for ab in "AB"],
]

G_PRIO = T("Priority and burst mode", "优先级与突发模式")


def _soc_group(n: int) -> dict[str, str]:
    return T(f"SOC{n}", f"SOC{n}")


def _int_group(k: int) -> dict[str, str]:
    return T(f"Interrupt ADCINT{k}", f"中断 ADCINT{k}")


def _ppb_group(p: int) -> dict[str, str]:
    return T(f"Post-processing block PPB{p}", f"后处理模块 PPB{p}")


def _priority_values() -> list[V]:
    values = [V("0", "Round robin for all SOCs", "所有 SOC 轮询")]
    values.append(V("1", "SOC0 high priority, others round robin", "SOC0 高优先级，其余轮询"))
    for n in range(2, 16):
        values.append(V(str(n), f"SOC0..SOC{n - 1} high priority, others round robin",
                        f"SOC0..SOC{n - 1} 高优先级，其余轮询"))
    values.append(V("16", "All SOCs high priority (by SOC number)", "所有 SOC 高优先级 (按 SOC 编号)"))
    return values


def _channels() -> list[V]:
    values = []
    for n in range(16):
        enabled = IS_ADCC if n >= 8 else None
        values.append(V(f"IN{n}", f"ADCIN{n}", f"ADCIN{n}", signals={f"IN{n}": ANALOG}, enabled=enabled))
    return values


def build(ctx: Context) -> IP:
    ip = IP("ADC")
    ip.add(
        Enum(
            "mode",
            T("Mode", "模式"),
            [V("disable", "Disable", "禁用"), V("enable", "Enable (12-bit, single ended)", "使能 (12 位，单端)")],
            default="disable",
            description=T(
                "Analog pins are assigned by the channels of the enabled SOCs. ADCA/ADCB convert ADCIN0..7, "
                "ADCC ADCIN0..15 (ADCINC shares the pads of ADCINA/ADCINB).",
                "模拟引脚由已使能 SOC 的通道自动分配。ADCA/ADCB 可转换 ADCIN0..7，ADCC 可转换 ADCIN0..15 "
                "(ADCINC 与 ADCINA/ADCINB 共用引脚)。"),
        ),
        Float("clock_mhz", T("ADC clock ADCCLK (max, MHz)", "ADC 时钟 ADCCLK (最大值, MHz)"), default=30.0,
              min=0.01, max=50.0, group=G_CLOCK,
              description=T("ADCCLK = SYSCLK (core clock) / PRESCALE (1..16). The generator picks the smallest "
                            "divider that does not exceed this frequency; sample windows are counted in ADCCLK.",
                            "ADCCLK = SYSCLK (内核时钟) / PRESCALE (1..16)。生成器选择不超过该频率的最小分频；"
                            "采样窗口以 ADCCLK 周期计数。")),
        Float("vref", T("VREFHI voltage (V)", "VREFHI 电压 (V)"), default=3.3, min=1.0, max=3.6, group=G_BASIC,
              description=T("The reference is the VREFHI/VREFLO pin pair (not configurable, RM table 14-1). Only "
                            "used for the CSP_<ADC>_TO_MV() conversion macro.",
                            "参考电压为 VREFHI/VREFLO 引脚 (不可配置，RM 表 14-1)。仅用于 CSP_<ADC>_TO_MV() 换算宏。")),
        Enum("int_pulse", T("Interrupt pulse position", "中断脉冲位置"),
             [V("end_of_conv", "End of conversion (result ready)", "转换结束 (结果已就绪)"),
              V("end_of_acq", "End of acquisition window + delay (early interrupt)", "采样窗口结束 + 延迟 (早期中断)")],
             default="end_of_conv", group=G_BASIC,
             description=T("ADCCTL1.INTPULSEPOS: when the EOC pulse sets ADCINTx.", "ADCCTL1.INTPULSEPOS：EOC 脉冲置位 ADCINTx 的时刻。")),
        Int("int_delay_ns", T("Early interrupt delay (ns)", "早期中断延迟 (ns)"), default=0, min=0, max=100000,
            group=G_BASIC, enabled=eq("int_pulse", "end_of_acq"),
            description=T("ADCINTCYCLE.DELAY: extra SYSCLK cycles after the end of the acquisition window before "
                          "ADCINTx is set (rounded up).",
                          "ADCINTCYCLE.DELAY：采样窗口结束后再经过的 SYSCLK 周期数才置位 ADCINTx (向上取整)。")),
        Enum("priority", T("SOC priority", "SOC 优先级"), _priority_values(), default="0", group=G_PRIO,
             description=T("ADCSOCPRICTL.SOCPRIORITY: high priority SOCs interrupt the round robin wheel.",
                           "ADCSOCPRICTL.SOCPRIORITY：高优先级 SOC 会打断轮询。")),
        Bool("burst_enable", T("Burst mode", "突发模式"), default=False, group=G_PRIO,
             description=T("ADCBURSTCTL.BURSTEN: one burst trigger converts the next N round robin SOCs; their own "
                           "trigger selection is ignored.",
                           "ADCBURSTCTL.BURSTEN：一次突发触发转换接下来 N 个轮询 SOC，其自身触发源被忽略。")),
        Enum("burst_trigger", T("Burst trigger", "突发触发源"), TRIGGERS, default="sw", group=G_PRIO,
             enabled=C("burst_enable"),
             description=T("ADCBURSTCTL.BURSTTRIGSEL", "ADCBURSTCTL.BURSTTRIGSEL")),
        Int("burst_size", T("Burst size (SOCs per trigger)", "突发大小 (每次触发的 SOC 数)"), default=1, min=1, max=16,
            group=G_PRIO, enabled=C("burst_enable"),
            description=T("ADCBURSTCTL.BURSTSIZE + 1; must not exceed the number of round robin SOCs.",
                          "ADCBURSTCTL.BURSTSIZE + 1；不得超过轮询 SOC 的个数。")),
    )
    refs: dict[str, dict] = {name: {} for name in ("clock_mhz", "vref", "int_pulse", "int_delay_ns", "priority",
                                                   "burst_enable", "burst_trigger", "burst_size")}

    for n in range(SOCS):
        group = _soc_group(n)
        on = C(f"soc{n}_enable")
        ip.add(
            Bool(f"soc{n}_enable", T(f"SOC{n} enable", f"SOC{n} 使能"), default=(n == 0), group=group,
                 description=T(f"Configure start-of-conversion {n} (ADCSOC{n}CTL); its result is ADCRESULT{n}.",
                               f"配置转换启动 {n} (ADCSOC{n}CTL)；结果位于 ADCRESULT{n}。")),
            Enum(f"soc{n}_channel", T(f"SOC{n} channel", f"SOC{n} 通道"), _channels(), default="IN0", group=group,
                 description=T("ADCSOCxCTL.CHSEL; the analog pin is assigned automatically.",
                               "ADCSOCxCTL.CHSEL；模拟引脚自动分配。")),
            Enum(f"soc{n}_trigger", T(f"SOC{n} trigger", f"SOC{n} 触发源"), TRIGGERS, default="sw", group=group,
                 description=T("ADCSOCxCTL.TRIGSEL. EPWM SOCA/SOCB are generated by the EPWM event trigger; GPIO "
                               "uses Input X-BAR INPUT5 (XBAR page).",
                               "ADCSOCxCTL.TRIGSEL。EPWM SOCA/SOCB 由 EPWM 事件触发模块产生；GPIO 使用输入 X-BAR "
                               "INPUT5 (在 XBAR 页面配置)。")),
            Enum(f"soc{n}_int_trigger", T(f"SOC{n} re-trigger from ADCINT", f"SOC{n} 由 ADCINT 再触发"),
                 [V("none", "None", "无"), V("adcint1", "ADCINT1", "ADCINT1"), V("adcint2", "ADCINT2", "ADCINT2")],
                 default="none", group=group,
                 description=T("ADCINTSOCSELx: ADCINT1/2 also start this SOC (continuous conversion chains).",
                               "ADCINTSOCSELx：ADCINT1/2 也会启动该 SOC (连续转换链)。")),
            Int(f"soc{n}_sample_ns", T(f"SOC{n} sample window (ns)", f"SOC{n} 采样窗口 (ns)"), default=500, min=1,
                max=10000000, group=group,
                description=T("Acquisition (S+H) time, rounded up to ADCCLK cycles; 4..511 ADCCLK (ACQPS, RM "
                              "14.12.2.19). Shorter or longer windows are rejected by the generator.",
                              "采样保持时间，向上取整到 ADCCLK 周期；范围 4..511 个 ADCCLK (ACQPS，RM 14.12.2.19)。"
                              "超出范围时生成器报错。")),
        )
        refs[f"soc{n}_enable"] = {}
        for name in ("channel", "trigger", "int_trigger", "sample_ns"):
            refs[f"soc{n}_{name}"] = Ref(condition=on)

    eoc = [V(f"soc{n}", f"EOC{n}", f"EOC{n}") for n in range(SOCS)]
    for k in range(1, INTS + 1):
        group = _int_group(k)
        on = C(f"int{k}_enable")
        ip.add(
            Bool(f"int{k}_enable", T(f"ADCINT{k} enable", f"ADCINT{k} 使能"), default=False, group=group,
                 description=T(f"ADCINTSELxNy.INT{k}E. Enable the <ADC>_INT{k} vector in NVIC to get the generated "
                               f"handler and csp_<adc>_int{k}_callback(); without it the flag can be polled.",
                               f"ADCINTSELxNy.INT{k}E。在 NVIC 中使能 <ADC>_INT{k} 向量即生成中断处理函数和 "
                               f"csp_<adc>_int{k}_callback()；否则可轮询标志位。")),
            Enum(f"int{k}_source", T(f"ADCINT{k} source", f"ADCINT{k} 中断源"), eoc, default="soc0", group=group,
                 description=T("ADCINTSELxNy.INTxSEL: end of conversion that sets the flag (use the last SOC of a "
                               "sequence).", "ADCINTSELxNy.INTxSEL：置位标志的转换结束信号 (通常选序列中最后一个 SOC)。")),
            Bool(f"int{k}_continuous", T(f"ADCINT{k} continuous mode", f"ADCINT{k} 连续模式"), default=False,
                 group=group,
                 description=T("ADCINTSELxNy.INTxCONT: pulse on every EOC even if the flag is still set.",
                               "ADCINTSELxNy.INTxCONT：即使标志未清除，每次 EOC 都产生中断脉冲。")),
            Bool(f"int{k}_dma", T(f"ADCINT{k} DMA request", f"ADCINT{k} DMA 请求"), default=False, group=group,
                 description=T(f"ADCCTL1.INT{k}DMA: ADCINT{k} triggers the DMAMUX request (configure the channel on the "
                               "DMA page).", f"ADCCTL1.INT{k}DMA：ADCINT{k} 触发 DMAMUX 请求 (在 DMA 页面配置通道)。")),
        )
        refs[f"int{k}_enable"] = {}
        for name in ("source", "continuous", "dma"):
            refs[f"int{k}_{name}"] = Ref(condition=on)

    for p in range(1, PPBS + 1):
        group = _ppb_group(p)
        on = C(f"ppb{p}_enable")
        ip.add(
            Bool(f"ppb{p}_enable", T(f"PPB{p} enable", f"PPB{p} 使能"), default=False, group=group,
                 description=T("Post-processing block: offset correction, error calculation and limit / zero "
                               "crossing detection of one SOC result (RM 14.8).",
                               "后处理模块：对一个 SOC 结果做偏移校正、误差计算以及限值/过零检测 (RM 14.8)。")),
            Enum(f"ppb{p}_soc", T(f"PPB{p} SOC", f"PPB{p} 关联 SOC"), eoc, default="soc0", group=group,
                 description=T("ADCPPBxCONFIG.CONFIG", "ADCPPBxCONFIG.CONFIG")),
            Int(f"ppb{p}_offcal", T(f"PPB{p} offset calibration (LSB)", f"PPB{p} 偏移校正 (LSB)"), default=0,
                min=-512, max=511, group=group,
                description=T("ADCPPBxOFFCAL: subtracted from the raw conversion before ADCRESULT (saturating). "
                              "With several PPBs on one SOC only the highest numbered one applies.",
                              "ADCPPBxOFFCAL：在写入 ADCRESULT 前从原始结果中减去 (饱和)。多个 PPB 指向同一 SOC 时仅编号"
                              "最大者生效。")),
            Int(f"ppb{p}_offref", T(f"PPB{p} reference (LSB)", f"PPB{p} 参考值 (LSB)"), default=0, min=0, max=4095,
                group=group,
                description=T("ADCPPBxOFFREF: ADCPPBxRESULT = ADCRESULT - reference (signed).",
                              "ADCPPBxOFFREF：ADCPPBxRESULT = ADCRESULT - 参考值 (有符号)。")),
            Bool(f"ppb{p}_invert", T(f"PPB{p} invert (reference - result)", f"PPB{p} 取反 (参考值 - 结果)"),
                 default=False, group=group,
                 description=T("ADCPPBxCONFIG.TWOSCOMPEN", "ADCPPBxCONFIG.TWOSCOMPEN")),
            Int(f"ppb{p}_limit_hi", T(f"PPB{p} high limit (LSB)", f"PPB{p} 上限 (LSB)"), default=4095, min=-4096,
                max=4095, group=group,
                description=T("ADCPPBxTRIPHI: TRIPHI event when the PPB result exceeds this value.",
                              "ADCPPBxTRIPHI：PPB 结果超过该值时产生 TRIPHI 事件。")),
            Int(f"ppb{p}_limit_lo", T(f"PPB{p} low limit (LSB)", f"PPB{p} 下限 (LSB)"), default=-4096, min=-4096,
                max=4095, group=group,
                description=T("ADCPPBxTRIPLO: TRIPLO event when the PPB result is below this value.",
                              "ADCPPBxTRIPLO：PPB 结果低于该值时产生 TRIPLO 事件。")),
            Enum(f"ppb{p}_epwm", T(f"PPB{p} events to EPWM X-BAR", f"PPB{p} 事件送往 EPWM X-BAR"),
                 [V("none", "None", "无"), V("hi", "TRIPHI", "TRIPHI"), V("lo", "TRIPLO", "TRIPLO"),
                  V("hi_lo", "TRIPHI + TRIPLO", "TRIPHI + TRIPLO"), V("zero", "Zero crossing", "过零"),
                  V("all", "TRIPHI + TRIPLO + zero crossing", "TRIPHI + TRIPLO + 过零")],
                 default="none", group=group,
                 description=T("ADCEVTSEL: ADCxEVTy signals for the EPWM X-BAR (trip / digital compare).",
                               "ADCEVTSEL：送往 EPWM X-BAR 的 ADCxEVTy 信号 (跳闸/数字比较)。")),
            Enum(f"ppb{p}_interrupt", T(f"PPB{p} events to interrupt", f"PPB{p} 事件中断"),
                 [V("none", "None", "无"), V("hi", "TRIPHI", "TRIPHI"), V("lo", "TRIPLO", "TRIPLO"),
                  V("hi_lo", "TRIPHI + TRIPLO", "TRIPHI + TRIPLO"), V("zero", "Zero crossing", "过零"),
                  V("all", "TRIPHI + TRIPLO + zero crossing", "TRIPHI + TRIPLO + 过零")],
                 default="none", group=group,
                 description=T("ADCEVTINTSEL: raise the <ADC>_EVT interrupt (enable it in NVIC to get "
                               "csp_<adc>_evt_callback()).",
                               "ADCEVTINTSEL：产生 <ADC>_EVT 中断 (在 NVIC 中使能后调用 csp_<adc>_evt_callback())。")),
            Bool(f"ppb{p}_cbc", T(f"PPB{p} cycle-by-cycle flag clear", f"PPB{p} 逐周期清除标志"), default=False,
                 group=group,
                 description=T("ADCPPBxCONFIG.CBCEN: the event flags clear automatically when the condition is gone.",
                               "ADCPPBxCONFIG.CBCEN：条件消失后事件标志在下一次转换时自动清除。")),
        )
        refs[f"ppb{p}_enable"] = {}
        for name in ("soc", "offcal", "offref", "invert", "limit_hi", "limit_lo", "epwm", "interrupt", "cbc"):
            refs[f"ppb{p}_{name}"] = Ref(condition=on)

    ip.modes(["mode"])
    ip.configurations(refs, condition=ACTIVE)
    ip.activated(ACTIVE)
    return ip

