"""eDMA (16 channels) + DMAMUX (RM chapter 10).

Global settings (CR: arbitration, halt on error, debug) and, per channel, the
DMAMUX request source (RM table 10-11), the PTIM periodic trigger (channels
0..3), priority / pre-emption (DCHPRIn) and the transfer control descriptor:
source / destination address as C expressions, transfer sizes, address
offsets, minor loop bytes, major loop count, single or circular operation,
modulo, minor loop offset, channel linking and interrupts.

The peripheral side of a request (SCI/SPI DMA enable bits, ADC interrupt
selection, PORT PCR[IRQC] DMA modes, XINT edge) is configured by the
peripheral itself. Request keys are shared with
csp_hal_sp28038/tools/generator/filters/dma.py.
"""

from __future__ import annotations

from ipdsl import IP, Bool, Enum, Int, Ref, Str, T, V, eq, ne

from .common import G_BASIC, Context

DEFINE = "sp28038_dma"
ACTIVE = ne("mode", "disable")
CHANNELS = 16
PERIODIC_CHANNELS = 4  # RM 10.2.1.2 / table 23-1: PTIM channel n triggers DMA channel n (n = 0..3)

# RM table 10-11 (source number in brackets)
REQUESTS: list[tuple[str, str, str]] = [
    ("software", "Software (START bit / csp_dma_chN_start())", "软件触发 (START 位 / csp_dma_chN_start())"),
    ("always", "Always enabled (DMAMUX slot 62/63)", "常开 (DMAMUX 插槽 62/63)"),
    ("sci1_sci4_rx", "SCI1 or SCI4 RX (1)", "SCI1 或 SCI4 接收 (1)"),
    ("sci1_sci4_tx", "SCI1 or SCI4 TX (2)", "SCI1 或 SCI4 发送 (2)"),
    ("sci2_sci5_rx", "SCI2 or SCI5 RX (3)", "SCI2 或 SCI5 接收 (3)"),
    ("sci2_sci5_tx", "SCI2 or SCI5 TX (4)", "SCI2 或 SCI5 发送 (4)"),
    ("sci3_sci6_rx", "SCI3 or SCI6 RX (5)", "SCI3 或 SCI6 接收 (5)"),
    ("sci3_sci6_tx", "SCI3 or SCI6 TX (6)", "SCI3 或 SCI6 发送 (6)"),
    ("spi1_rx", "SPI1 RX (7)", "SPI1 接收 (7)"),
    ("spi1_tx", "SPI1 TX (8)", "SPI1 发送 (8)"),
    ("spi2_rx", "SPI2 RX (9)", "SPI2 接收 (9)"),
    ("spi2_tx", "SPI2 TX (10)", "SPI2 发送 (10)"),
    ("spi3_rx", "SPI3 RX (11)", "SPI3 接收 (11)"),
    ("spi3_tx", "SPI3 TX (12)", "SPI3 发送 (12)"),
    *[(f"xint{i}", f"XINT{i} ({14 + i})", f"XINT{i} ({14 + i})") for i in range(1, 6)],
    *[(f"adc{x.lower()}_{e}", f"ADC{x} {e.upper()} ({base + k})", f"ADC{x} {e.upper()} ({base + k})")
      for x, base in (("A", 20), ("B", 25), ("C", 30))
      for k, e in enumerate(("int1", "int2", "int3", "int4", "evt"))],
    ("porta", "PORTA pin DMA request (35)", "PORTA 引脚 DMA 请求 (35)"),
    ("portb", "PORTB pin DMA request (36)", "PORTB 引脚 DMA 请求 (36)"),
    ("spi4_rx", "SPI4 RX (38)", "SPI4 接收 (38)"),
    ("spi4_tx", "SPI4 TX (39)", "SPI4 发送 (39)"),
]

SIZES = [
    V("1", "8 bit", "8 位"),
    V("2", "16 bit", "16 位"),
    V("4", "32 bit", "32 位"),
    V("16", "16 byte burst", "16 字节突发"),
    V("32", "32 byte burst", "32 字节突发"),
]
STEPS = [
    V("increment", "Increment by the transfer size", "按传输宽度递增"),
    V("fixed", "Fixed (peripheral register)", "固定 (外设寄存器)"),
    V("decrement", "Decrement by the transfer size", "按传输宽度递减"),
    V("custom", "Custom offset", "自定义偏移"),
]
LINKS = [V("none", "None", "无")] + [V(f"ch{n}", f"Channel {n}", f"通道 {n}") for n in range(CHANNELS)]


def _c(name: str) -> str:
    return f"configs.${{IP_INSTANCE}}.{name}"


def _channel(ip: IP, refs: dict, n: int) -> None:
    p = f"ch{n}"
    g = T(f"Channel {n}", f"通道 {n}")
    ga = T(f"Channel {n} advanced", f"通道 {n} 高级")
    shown = _c(f"{p}_enable")
    cond = Ref(condition=shown)

    ip.add(Bool(f"{p}_enable", T(f"Channel {n}", f"通道 {n}"), default=False,
                description=T(f"Configure DMA channel {n} (TCD{n}, DMAMUX CHCFG{n}, DCHPRI{n}).",
                              f"配置 DMA 通道 {n} (TCD{n}、DMAMUX CHCFG{n}、DCHPRI{n})。"), group=g))
    refs[f"{p}_enable"] = {}

    ip.add(Enum(f"{p}_request", T("Request source", "请求源"),
                [V(k, en, zh) for k, en, zh in REQUESTS], default="software",
                description=T("DMAMUX CHCFG.SOURCE (RM table 10-11). Every source can be routed to one channel only; "
                              "the peripheral must enable its DMA request itself (SCI/SPI DMA enable, ADC interrupt, "
                              "PORT PCR[IRQC] DMA mode, XINT).",
                              "DMAMUX CHCFG.SOURCE (RM 表 10-11)。每个请求源只能路由到一个通道；外设需自行使能其 DMA 请求 "
                              "(SCI/SPI DMA 使能、ADC 中断、PORT PCR[IRQC] DMA 模式、XINT)。"), group=g))
    refs[f"{p}_request"] = cond
    names = [f"{p}_request"]
    if n < PERIODIC_CHANNELS:
        ip.add(Bool(f"{p}_periodic", T(f"Periodic trigger (PTIM channel {n})", f"周期触发 (PTIM 通道 {n})"),
                    default=False,
                    description=T(f"DMAMUX CHCFG.TRIG: the request is only passed on at the PTIM channel {n} period "
                                  "(usually with the always enabled source). Needs a DMAMUX source (not software); "
                                  "the PTIM period is set on the PTIM page.",
                                  f"DMAMUX CHCFG.TRIG：请求仅在 PTIM 通道 {n} 的周期到来时传递 (通常与常开源配合)。"
                                  "需要 DMAMUX 请求源 (非软件触发)；周期在 PTIM 页面设置。"), group=g))
        names.append(f"{p}_periodic")

    for side, zh_side, reg in (("src", "源", "SADDR"), ("dst", "目的", "DADDR")):
        cap = "Source" if side == "src" else "Destination"
        ip.add(
            Str(f"{p}_{side}", T(f"{cap} address", f"{zh_side}地址"), default="",
                description=T(f"TCD.{reg}: C expression of the address, e.g. &SCI1->SCIDATA, rx_buffer or 0x20001000U. "
                              "A plain identifier must be declared in a user code section of csp_dma.c unless "
                              "'Define buffer' is set.",
                              f"TCD.{reg}：地址的 C 表达式，例如 &SCI1->SCIDATA、rx_buffer 或 0x20001000U。"
                              "普通标识符需在 csp_dma.c 的用户代码段中声明，除非勾选“定义缓冲区”。"), group=g),
            Bool(f"{p}_{side}_buffer", T(f"Define {cap.lower()} buffer",
                                         f"定义{zh_side}缓冲区"), default=False,
                 description=T("Defines the identifier as an array in csp_dma.c (extern in csp_dma.h), sized for one "
                               "major loop and typed by the transfer size.",
                               "在 csp_dma.c 中把该标识符定义为数组 (csp_dma.h 中声明 extern)，大小为一个主循环，"
                               "元素类型取决于传输宽度。"), group=g),
            Enum(f"{p}_{side}_size", T(f"{cap} transfer size", f"{zh_side}传输宽度"), SIZES, default="1",
                 description=T(f"TCD.ATTR.{side == 'src' and 'SSIZE' or 'DSIZE'}; the address must be aligned to it.",
                               f"TCD.ATTR.{side == 'src' and 'SSIZE' or 'DSIZE'}；地址必须按此对齐。"), group=g),
            Enum(f"{p}_{side}_step", T(f"{cap} address step", f"{zh_side}地址步进"), STEPS,
                 default="increment",
                 description=T(f"TCD.{side == 'src' and 'SOFF' or 'DOFF'}: offset added after every "
                               f"{side == 'src' and 'read' or 'write'}.",
                               f"TCD.{side == 'src' and 'SOFF' or 'DOFF'}：每次{side == 'src' and '读' or '写'}后加到地址上的偏移。"),
                 group=g),
            Int(f"{p}_{side}_offset", T(f"{cap} custom offset (bytes)", f"{zh_side}自定义偏移 (字节)"), default=0,
                min=-32768, max=32767, description=T("Signed 16 bit offset.", "16 位有符号偏移。"), group=g,
                enabled=eq(f"{p}_{side}_step", "custom")),
        )
        names += [f"{p}_{side}", f"{p}_{side}_buffer", f"{p}_{side}_size", f"{p}_{side}_step", f"{p}_{side}_offset"]

    ip.add(
        Int(f"{p}_minor_bytes", T("Bytes per request (minor loop)", "每次请求字节数 (次循环)"), default=1, min=1,
            max=0x3FFFFFFF,
            description=T("TCD.NBYTES: bytes moved for every request; a multiple of both transfer sizes "
                          "(at most 1023 with a minor loop offset).",
                          "TCD.NBYTES：每次请求传输的字节数；必须是两个传输宽度的整数倍 (使用次循环偏移时最大 1023)。"),
            group=g),
        Int(f"{p}_major_count", T("Requests per transfer (major loop)", "每次传输的请求数 (主循环)"), default=1, min=1,
            max=32767,
            description=T("TCD.BITER/CITER: number of minor loops before the channel is done (at most 511 with "
                          "minor loop channel linking). Software requests: one START per minor loop.",
                          "TCD.BITER/CITER：通道完成前的次循环次数 (使用次循环通道链接时最大 511)。"
                          "软件触发：每个次循环需要一次 START。"), group=g),
        Enum(f"{p}_loop", T("Operation", "运行方式"),
             [V("single", "Single (request disabled when done)", "单次 (完成后关闭请求)"),
              V("circular", "Circular (request stays enabled)", "循环 (请求保持使能)")], default="single",
             description=T("TCD.CSR.DREQ. The start addresses are restored after every major loop (see advanced).",
                           "TCD.CSR.DREQ。每个主循环结束后恢复起始地址 (见高级设置)。"), group=g),
        Bool(f"{p}_start", T("Start at initialisation", "初始化时启动"), default=False,
             description=T("At the end of csp_dma_init(): hardware request -> enable the request (ERQ); "
                           "software -> one START. Otherwise call csp_dma_chN_start().",
                           "在 csp_dma_init() 结束时：硬件请求 -> 使能请求 (ERQ)；软件触发 -> 发出一次 START。"
                           "否则请调用 csp_dma_chN_start()。"), group=g),
        Bool(f"{p}_int_major", T("Interrupt when done (major loop)", "完成中断 (主循环)"), default=False,
             description=T(f"TCD.CSR.INTMAJOR. Needs the DMA{n} vector in NVIC; the vendor DMA{n}_IRQHandler calls the "
                           f"weak csp_dma_ch{n}_callback().",
                           f"TCD.CSR.INTMAJOR。需在 NVIC 中使能 DMA{n}；原厂 DMA{n}_IRQHandler 调用弱函数 "
                           f"csp_dma_ch{n}_callback()。"), group=g),
        Bool(f"{p}_int_half", T("Interrupt at half (major loop)", "半传输中断 (主循环)"), default=False,
             description=T("TCD.CSR.INTHALF (ping-pong buffers); needs a major loop count of at least 2.",
                           "TCD.CSR.INTHALF (乒乓缓冲)；主循环次数至少为 2。"), group=g),
        Bool(f"{p}_int_error", T("Error interrupt", "错误中断"), default=False,
             description=T("EEI: errors of this channel raise DMA_Error (enable it in NVIC); DMA_Error_IRQHandler "
                           "calls the weak csp_dma_error_callback().",
                           "EEI：该通道的错误产生 DMA_Error 中断 (需在 NVIC 中使能)；DMA_Error_IRQHandler 调用弱函数 "
                           "csp_dma_error_callback()。"), group=g),
    )
    names += [f"{p}_minor_bytes", f"{p}_major_count", f"{p}_loop", f"{p}_start", f"{p}_int_major", f"{p}_int_half",
              f"{p}_int_error"]

    # advanced
    fixed = ne("arbitration", "round_robin")
    offset_used = "(" + " or ".join(eq(f"{p}_minor_offset_apply", v) for v in ("src", "dst", "both")) + ")"
    ip.add(
        Int(f"{p}_priority", T("Priority (0 = lowest)", "优先级 (0 为最低)"), default=n, min=0, max=15,
            description=T("DCHPRIn.CHPRI for fixed arbitration; every enabled channel needs a unique value "
                          "(unused priorities go to the disabled channels).",
                          "固定仲裁时的 DCHPRIn.CHPRI；每个使能通道的值必须唯一 (剩余优先级分配给未使用的通道)。"),
            group=ga, enabled=fixed),
        Bool(f"{p}_preemptible", T("Can be pre-empted", "可被抢占"), default=False,
             description=T("DCHPRIn.ECP: a higher priority request may suspend this channel.",
                           "DCHPRIn.ECP：更高优先级的请求可挂起本通道。"), group=ga, enabled=fixed),
        Bool(f"{p}_preempt_others", T("Can pre-empt lower priorities", "可抢占低优先级通道"), default=True,
             description=T("DCHPRIn.DPA = 0.", "DCHPRIn.DPA = 0。"), group=ga, enabled=fixed),
        Enum(f"{p}_bandwidth", T("Bandwidth control", "带宽控制"),
             [V("none", "No stalls", "不暂停"), V("stall4", "Stall 4 cycles after each R/W", "每次读写后暂停 4 个周期"),
              V("stall8", "Stall 8 cycles after each R/W", "每次读写后暂停 8 个周期")], default="none",
             description=T("TCD.CSR.BWC", "TCD.CSR.BWC"), group=ga),
        Bool(f"{p}_src_restore", T("Restore source address after the major loop", "主循环后恢复源地址"), default=True,
             description=T("TCD.SLAST = -(source advance of one major loop); off: SLAST = 0, the address keeps going. "
                           "Ignored with a source modulo.",
                           "TCD.SLAST = -(一个主循环的源地址增量)；关闭时 SLAST = 0，地址继续前进。使用源取模时忽略。"),
             group=ga),
        Bool(f"{p}_dst_restore", T("Restore destination address after the major loop", "主循环后恢复目的地址"),
             default=True,
             description=T("TCD.DLASTSGA = -(destination advance of one major loop); off: 0. Ignored with a "
                           "destination modulo.",
                           "TCD.DLASTSGA = -(一个主循环的目的地址增量)；关闭时为 0。使用目的取模时忽略。"), group=ga),
        Int(f"{p}_src_modulo", T("Source modulo (address bits, 0 = off)", "源取模 (地址位数，0 为关闭)"), default=0,
            min=0, max=31,
            description=T("TCD.ATTR.SMOD: only the low SMOD address bits change (circular buffer of 2^SMOD bytes "
                          "aligned to its size).",
                          "TCD.ATTR.SMOD：仅低 SMOD 位地址变化 (2^SMOD 字节且按大小对齐的环形缓冲区)。"), group=ga),
        Int(f"{p}_dst_modulo", T("Destination modulo (address bits, 0 = off)", "目的取模 (地址位数，0 为关闭)"),
            default=0, min=0, max=31, description=T("TCD.ATTR.DMOD", "TCD.ATTR.DMOD"), group=ga),
        Enum(f"{p}_minor_offset_apply", T("Minor loop offset", "次循环偏移"),
             [V("none", "Off", "关闭"), V("src", "Apply to the source", "作用于源地址"),
              V("dst", "Apply to the destination", "作用于目的地址"), V("both", "Apply to both", "作用于两者")],
             default="none",
             description=T("NBYTES_MLOFFYES.SMLOE/DMLOE: MLOFF is added after every minor loop but the last one.",
                           "NBYTES_MLOFFYES.SMLOE/DMLOE：除最后一个次循环外，每个次循环结束后加上 MLOFF。"), group=ga),
        Int(f"{p}_minor_offset", T("Minor loop offset (bytes)", "次循环偏移 (字节)"), default=0, min=-524288,
            max=524287, description=T("NBYTES_MLOFFYES.MLOFF (signed 20 bit).", "NBYTES_MLOFFYES.MLOFF (20 位有符号)。"),
            group=ga, enabled=offset_used),
        Enum(f"{p}_minor_link", T("Link after each minor loop", "次循环后链接通道"), LINKS, default="none",
             description=T("CITER.ELINK/LINKCH: starts the linked channel after every minor loop but the last.",
                           "CITER.ELINK/LINKCH：除最后一个次循环外，每个次循环后启动被链接通道。"), group=ga),
        Enum(f"{p}_major_link", T("Link after the major loop", "主循环后链接通道"), LINKS, default="none",
             description=T("TCD.CSR.MAJORELINK/MAJORLINKCH: starts the linked channel when the major loop is done.",
                           "TCD.CSR.MAJORELINK/MAJORLINKCH：主循环完成时启动被链接通道。"), group=ga),
    )
    names += [f"{p}_priority", f"{p}_preemptible", f"{p}_preempt_others", f"{p}_bandwidth", f"{p}_src_restore",
              f"{p}_dst_restore", f"{p}_src_modulo", f"{p}_dst_modulo", f"{p}_minor_offset_apply",
              f"{p}_minor_offset", f"{p}_minor_link", f"{p}_major_link"]
    for name in names:
        refs.setdefault(name, cond)


def build(ctx: Context) -> IP:
    ip = IP("DMA")
    ip.add(
        Enum("mode", T("Mode", "模式"), [V("disable", "Disable", "禁用"), V("enable", "Enable", "使能")],
             default="disable",
             description=T("eDMA controller with 16 channels and the DMAMUX request router.",
                           "16 通道 eDMA 控制器与 DMAMUX 请求路由器。")),
        Enum("arbitration", T("Channel arbitration", "通道仲裁"),
             [V("fixed", "Fixed priority (DCHPRIn)", "固定优先级 (DCHPRIn)"),
              V("round_robin", "Round robin", "轮询")], default="fixed",
             description=T("CR.ERCA. Round robin ignores the channel priorities.", "CR.ERCA。轮询仲裁忽略通道优先级。"),
             group=G_BASIC),
        Bool("halt_on_error", T("Halt on error", "出错时暂停"), default=True,
             description=T("CR.HOE: an error sets CR.HALT and stops all further requests until software clears HALT.",
                           "CR.HOE：错误会置位 CR.HALT，在软件清除 HALT 前忽略所有请求。"), group=G_BASIC),
        Bool("debug_halt", T("Stall in debug mode", "调试模式下暂停"), default=False,
             description=T("CR.EDBG: no new channel starts while the core is halted by the debugger.",
                           "CR.EDBG：内核被调试器暂停时不启动新的通道。"), group=G_BASIC),
        Bool("continuous_link", T("Continuous link mode", "连续链接模式"), default=False,
             description=T("CR.CLM: a channel minor-linked to itself restarts without arbitration.",
                           "CR.CLM：次循环链接到自身的通道不经仲裁立即重新启动。"), group=G_BASIC),
    )
    refs: dict = {name: {} for name in ("arbitration", "halt_on_error", "debug_halt", "continuous_link")}
    for n in range(CHANNELS):
        _channel(ip, refs, n)
    ip.modes(["mode"])
    ip.configurations(refs, condition=ACTIVE)
    ip.activated(ACTIVE)
    return ip

