"""MCAN1/2: SJA1000 (PeliCAN) compatible CAN 2.0B controller (RM chapter 22).

Despite its name the SP28038 MCAN is not a Bosch M_CAN: it is a classic CAN
2.0A/2.0B controller (8 data bytes, no CAN FD, no message RAM) with one transmit
buffer, a 64 byte receive FIFO and one 32 bit acceptance filter (single or dual
mode). Its bit timing clock XTAL1 is the external oscillator (RM 4.2.1.1, table 4-5
"MCAN: external osc", figure 4-1 SOSC_CLK -> CAN1/2); the INTOSC is not accurate
enough for CAN.
"""

from __future__ import annotations

from ipdsl import IP, AND, Bool, Enum, Float, Int, Ref, T, V, eq, ne

from .common import G_ADVANCED, G_BASIC, G_INT, G_PINS, PERIPHERAL, Context

DEFINE = "sp28038_mcan"
ACTIVE = ne("mode", "disable")
TX_CAPABLE = ne("mode", "listen_only")
INTERRUPT = eq("transfer", "interrupt")
ONLY_MCAN1 = "'${IP_INSTANCE}' == 'MCAN1'"  # RM table 7-3: only MCAN1 has a TX1 pin (GPIO34)

G_TIMING = T("Bit timing", "位时序")
G_FILTER = T("Acceptance filter", "验收滤波器")

STD_ID_MAX = 0x7FF
EXT_ID_MAX = 0x1FFFFFFF
FILTER_STD = "(configs.${IP_INSTANCE}.filter_mode == 'std_single' or configs.${IP_INSTANCE}.filter_mode == 'std_dual')"
FILTER_EXT = "(configs.${IP_INSTANCE}.filter_mode == 'ext_single' or configs.${IP_INSTANCE}.filter_mode == 'ext_dual')"

# CDR[2:0] divider of the CLKOUT pin (RM table 22-102)
CLKOUT_DIVIDERS = (1, 2, 4, 6, 8, 10, 12, 14)


def _rtr(name: str, en: str, zh: str) -> Enum:
    return Enum(
        name,
        T(en, zh),
        [V("any", "Data and remote frames", "数据帧和远程帧"), V("data", "Data frames only", "仅数据帧"),
         V("remote", "Remote frames only", "仅远程帧")],
        default="any",
        description=T("Compares the RTR bit of the received frame.", "比较接收帧的 RTR 位。"),
        group=G_FILTER,
    )


def build(ctx: Context) -> IP:
    ip = IP("MCAN")
    ip.add(
        Enum(
            "mode",
            T("Mode", "模式"),
            [
                V("disable", "Disable", "禁用"),
                V("normal", "Normal (TX0 + RX)", "正常 (TX0 + RX)", signals={"TX0": PERIPHERAL, "RX": PERIPHERAL}),
                V("listen_only", "Listen only / bus monitoring (MOD.LOM)", "仅听 / 总线监控 (MOD.LOM)",
                  signals={"TX0": PERIPHERAL, "RX": PERIPHERAL}),
                V("self_test", "Self test, no acknowledge needed (MOD.STM)", "自测，无需应答 (MOD.STM)",
                  signals={"TX0": PERIPHERAL, "RX": PERIPHERAL}),
            ],
            default="disable",
            description=T(
                "Classic CAN 2.0A/B controller (SJA1000 compatible, no CAN FD) clocked by the external oscillator. "
                "Listen only receives without acknowledging and never transmits. Self test transmits without "
                "acknowledge and receives its own frames; it still uses the transceiver (RX must see TX0).",
                "经典 CAN 2.0A/B 控制器 (兼容 SJA1000，不支持 CAN FD)，时钟来自外部振荡器。仅听模式只接收、不应答、不发送。"
                "自测模式发送无需应答并接收自己的帧；仍需收发器 (RX 必须能收到 TX0)。",
            ),
        ),
        # -- bit timing ---------------------------------------------------------
        Int("bitrate", T("Bit rate (bit/s)", "波特率 (bit/s)"), default=500000, min=10000, max=1000000,
            description=T("Nominal bit rate. TQ = 2 x (BRP + 1) / XTAL, 8..25 TQ per bit; 1 Mbit/s needs a 16 MHz "
                          "oscillator. The RM specifies 125 kbit/s..1 Mbit/s.",
                          "标称波特率。TQ = 2 x (BRP + 1) / XTAL，每位 8..25 个 TQ；1 Mbit/s 需要 16 MHz 振荡器。"
                          "参考手册规定 125 kbit/s..1 Mbit/s。"), group=G_TIMING),
        Float("sample_point", T("Sample point (%)", "采样点 (%)"), default=87.5, min=50, max=95,
              description=T("(1 + TSEG1) / (1 + TSEG1 + TSEG2). CiA 301 recommends 87.5 % (75 % at 1 Mbit/s). "
                            "The generator picks the closest reachable value and prints it in csp_mcan.c.",
                            "(1 + TSEG1) / (1 + TSEG1 + TSEG2)。CiA 301 推荐 87.5% (1 Mbit/s 时 75%)。"
                            "生成器选择最接近的可实现值并写入 csp_mcan.c 注释。"), group=G_TIMING),
        Enum("sjw", T("Synchronization jump width", "同步跳转宽度"),
             [V("auto", "Automatic (min(4, TSEG2) TQ)", "自动 (min(4, TSEG2) TQ)")]
             + [V(str(n), f"{n} TQ", f"{n} TQ") for n in range(1, 5)],
             default="auto",
             description=T("BTR0.SJW. Must not exceed TSEG1 and TSEG2.", "BTR0.SJW。不能大于 TSEG1 和 TSEG2。"),
             group=G_TIMING),
        Enum("sampling", T("Sampling", "采样次数"),
             [V("single", "Once per bit (high speed)", "每位一次 (高速总线)"),
              V("triple", "Three times per bit (low / medium speed)", "每位三次 (低/中速总线)")],
             default="single", description=T("BTR1.SAM.", "BTR1.SAM。"), group=G_TIMING),
        Float("bitrate_tolerance", T("Bit rate tolerance (%)", "波特率容差 (%)"), default=0.5, min=0, max=5,
              description=T("Largest accepted deviation of the achieved bit rate; larger errors stop the build.",
                            "允许的实际波特率最大偏差；超出时生成 #error。"), group=G_TIMING),
        # -- basic --------------------------------------------------------------
        Bool("auto_retransmission", T("Automatic retransmission", "自动重发"), default=True,
             description=T("Off: csp_mcanX_send() requests single-shot transmissions (CMR.TR + CMR.AT, no retry "
                           "after an error or a lost arbitration).",
                           "关闭时 csp_mcanX_send() 使用单次发送 (CMR.TR + CMR.AT，出错或仲裁丢失后不重发)。"),
             group=G_BASIC, enabled=TX_CAPABLE),
        Bool("self_reception", T("Receive own frames (self reception)", "接收自己发送的帧 (自接收)"), default=False,
             description=T("csp_mcanX_send() uses the self reception request (CMR.SRR). Always used in self test mode.",
                           "csp_mcanX_send() 使用自接收请求 (CMR.SRR)。自测模式下始终使用。"),
             group=G_BASIC, enabled=eq("mode", "normal")),
        Int("error_warning_limit", T("Error warning limit", "错误警告限制"), default=96, min=1, max=255,
            description=T("EWLR: SR.ES (and the error warning interrupt) sets when RXERR or TXERR reaches it.",
                          "EWLR：RXERR 或 TXERR 达到该值时置位 SR.ES (并产生错误警告中断)。"), group=G_BASIC),
        # -- acceptance filter --------------------------------------------------
        Enum(
            "filter_mode",
            T("Acceptance filter", "验收滤波器"),
            [
                V("accept_all", "Accept every frame", "接收所有帧"),
                V("std_single", "One standard ID filter (single filter mode)", "一个标准帧 ID 滤波器 (单滤波器模式)"),
                V("std_dual", "Two standard ID filters (dual filter mode)", "两个标准帧 ID 滤波器 (双滤波器模式)"),
                V("ext_single", "One extended ID filter (single filter mode)", "一个扩展帧 ID 滤波器 (单滤波器模式)"),
                V("ext_dual", "Two extended ID filters, ID28..13 (dual filter mode)",
                  "两个扩展帧 ID 滤波器，ID28..13 (双滤波器模式)"),
            ],
            default="accept_all",
            description=T(
                "ACR0..3 / AMR0..3 and MOD.AFM. Non matching frames are discarded. The hardware applies the same "
                "registers to frames of the other format (e.g. extended frames whose ID28..18 match a standard "
                "filter pass): check frame.format in software.",
                "ACR0..3 / AMR0..3 与 MOD.AFM。不匹配的帧被丢弃。硬件对另一种格式的帧使用同一组寄存器 "
                "(例如 ID28..18 匹配标准帧滤波器的扩展帧也会通过)：请在软件中检查 frame.format。",
            ),
            group=G_FILTER,
        ),
    )
    mask_text = T("Compare mask (1 = bit must match)", "比较掩码 (1 = 该位必须匹配)")
    mask_desc = T("Bits set here must equal the filter ID; the generator writes the inverted value to AMR "
                  "(AMR: 1 = don't care). Enter decimal values.",
                  "置 1 的位必须与滤波器 ID 相同；生成器将取反后的值写入 AMR (AMR 中 1 表示不关心)。请输入十进制值。")
    for n in (1, 2):
        ip.add(
            Int(f"std_id{n}", T(f"Standard filter {n}: ID", f"标准帧滤波器 {n}：ID"), default=0, min=0,
                max=STD_ID_MAX, description=T("11 bit identifier (decimal).", "11 位标识符 (十进制)。"), group=G_FILTER),
            Int(f"std_mask{n}", T(f"Standard filter {n}: {mask_text['en']}", f"标准帧滤波器 {n}：{mask_text['zh-cn']}"),
                default=STD_ID_MAX, min=0, max=STD_ID_MAX, description=mask_desc, group=G_FILTER),
            _rtr(f"std_rtr{n}", f"Standard filter {n}: frame type", f"标准帧滤波器 {n}：帧类型"),
            Int(f"ext_id{n}", T(f"Extended filter {n}: ID", f"扩展帧滤波器 {n}：ID"), default=0, min=0,
                max=EXT_ID_MAX,
                description=T("29 bit identifier (decimal). Dual filter mode compares ID28..13 only.",
                              "29 位标识符 (十进制)。双滤波器模式只比较 ID28..13。"), group=G_FILTER),
            Int(f"ext_mask{n}", T(f"Extended filter {n}: {mask_text['en']}", f"扩展帧滤波器 {n}：{mask_text['zh-cn']}"),
                default=EXT_ID_MAX, min=0, max=EXT_ID_MAX, description=mask_desc, group=G_FILTER),
        )
    ip.add(_rtr("ext_rtr1", "Extended filter 1: frame type", "扩展帧滤波器 1：帧类型"))
    # -- interrupts -------------------------------------------------------------
    ip.add(
        Enum("transfer", T("Interrupt handling", "中断处理"),
             [V("polling", "Polling (MCAN_ReadRxBuffer / csp_mcanX_send)", "轮询 (MCAN_ReadRxBuffer / csp_mcanX_send)"),
              V("interrupt", "Interrupt (generated MCANx_IRQHandler + callbacks)", "中断 (生成 MCANx_IRQHandler + 回调)")],
             default="polling",
             description=T("Interrupt mode enables the selected IER sources and needs the MCANx vector enabled in NVIC. "
                           "The handler reads IR (acknowledge), empties the receive FIFO and calls weak "
                           "csp_mcanX_*_callback() functions.",
                           "中断方式使能所选 IER 中断源，需要在 NVIC 中使能 MCANx 中断。中断处理函数读取 IR (清除标志)、"
                           "读空接收 FIFO 并调用弱定义的 csp_mcanX_*_callback()。"), group=G_INT),
    )
    sources = [
        ("int_rx", "Receive (RIE)", "接收 (RIE)", True,
         "The handler reads every frame of the receive FIFO and calls csp_mcanX_rx_callback(frame, status).",
         "中断处理函数读出接收 FIFO 中的所有帧并逐帧调用 csp_mcanX_rx_callback(frame, status)。"),
        ("int_tx", "Transmit buffer released (TIE)", "发送缓冲区释放 (TIE)", False,
         "csp_mcanX_tx_callback(completed): completed is false when the transmission was aborted.",
         "csp_mcanX_tx_callback(completed)：发送被中止时 completed 为 false。"),
        ("int_error_warning", "Error warning / bus-off (EIE)", "错误警告 / 总线关闭 (EIE)", True,
         "SR.ES or SR.BS changed: csp_mcanX_error_callback(), plus csp_mcanX_bus_off_callback() on bus-off.",
         "SR.ES 或 SR.BS 变化：调用 csp_mcanX_error_callback()，总线关闭时另调用 csp_mcanX_bus_off_callback()。"),
        ("int_overrun", "Receive FIFO overrun (DOIE)", "接收 FIFO 溢出 (DOIE)", True,
         "A frame was lost: csp_mcanX_error_callback(); the handler clears SR.DOS (CMR.CDO).",
         "有帧丢失：调用 csp_mcanX_error_callback()；中断处理函数清除 SR.DOS (CMR.CDO)。"),
        ("int_error_passive", "Error passive (EPIE)", "错误被动 (EPIE)", False,
         "Entering or leaving the error passive state: csp_mcanX_error_callback().",
         "进入或退出错误被动状态：调用 csp_mcanX_error_callback()。"),
        ("int_arbitration_lost", "Arbitration lost (ALIE)", "仲裁丢失 (ALIE)", False,
         "csp_mcanX_error_callback() with the lost bit position (ALC); the controller retries by itself.",
         "调用 csp_mcanX_error_callback()，附带仲裁丢失位置 (ALC)；控制器会自动重发。"),
        ("int_bus_error", "Bus error (BEIE)", "总线错误 (BEIE)", False,
         "csp_mcanX_error_callback() with the error code capture (ECC); one interrupt per bus error.",
         "调用 csp_mcanX_error_callback()，附带错误代码捕获 (ECC)；每个总线错误一次中断。"),
        ("int_wakeup", "Wake-up (WUIE)", "唤醒 (WUIE)", False,
         "Bus activity woke the controller up from sleep mode: csp_mcanX_wakeup_callback().",
         "总线活动将控制器从睡眠模式唤醒：调用 csp_mcanX_wakeup_callback()。"),
    ]
    for name, en, zh, default, desc_en, desc_zh in sources:
        ip.add(Bool(name, T(en, zh), default=default, description=T(desc_en, desc_zh), group=G_INT,
                    enabled=INTERRUPT))
    ip.add(
        Bool("bus_off_recovery", T("Automatic bus-off recovery", "自动总线关闭恢复"), default=False,
             description=T("On bus-off the controller enters reset mode. When set, the handler leaves reset mode again "
                           "(bus-on after 128 x 11 recessive bits); otherwise the application calls "
                           "MCAN_Enter_Operating_Mode().",
                           "总线关闭时控制器进入复位模式。使能后中断处理函数自动退出复位模式 (128 x 11 个隐性位后恢复总线)；"
                           "否则由应用调用 MCAN_Enter_Operating_Mode()。"),
             group=G_INT, enabled=AND(INTERRUPT, "configs.${IP_INSTANCE}.int_error_warning")),
        # -- output pins ----------------------------------------------------------
        Enum("tx1_output", T("TX1 output (OCR)", "TX1 输出 (OCR)"),
             [V("off", "Not used", "不使用"),
              V("inverted", "Inverted TX0 (normal output mode)", "TX0 取反 (正常输出模式)",
                signals={"TX1": PERIPHERAL}, enabled=ONLY_MCAN1),
              V("clock", "Transmit bit clock (clock output mode)", "发送位时钟 (时钟输出模式)",
                signals={"TX1": PERIPHERAL}, enabled=ONLY_MCAN1)],
             default="off",
             description=T("OCR.OCMODE. Only MCAN1 has a TX1 pin (GPIO34).", "OCR.OCMODE。只有 MCAN1 有 TX1 引脚 (GPIO34)。"),
             group=G_PINS),
        Enum("clkout", T("Clock output (CLKOUT pin)", "时钟输出 (CLKOUT 引脚)"),
             [V("off", "Disable", "禁用")]
             + [V(f"div{d}", f"XTAL / {d}", f"XTAL / {d}", signals={"CLK": PERIPHERAL}) for d in CLKOUT_DIVIDERS],
             default="off",
             description=T("CDR: XTAL divided on the MCANx_CLK pin (MCAN1: GPIO13/GPIO18, MCAN2: GPIO47). "
                           "Disable switches the output off (CDR.CLKOFF; the reset default is XTAL / 2).",
                           "CDR：MCANx_CLK 引脚输出 XTAL 分频 (MCAN1：GPIO13/GPIO18，MCAN2：GPIO47)。"
                           "禁用时关闭输出 (CDR.CLKOFF；复位默认 XTAL / 2)。"),
             group=G_PINS),
    )
    ip.modes(["mode"])
    filters = {
        "filter_mode": {},
        "std_id1": Ref(condition=FILTER_STD),
        "std_mask1": Ref(condition=FILTER_STD),
        "std_rtr1": Ref(condition=FILTER_STD),
        "std_id2": Ref(condition=eq("filter_mode", "std_dual")),
        "std_mask2": Ref(condition=eq("filter_mode", "std_dual")),
        "std_rtr2": Ref(condition=eq("filter_mode", "std_dual")),
        "ext_id1": Ref(condition=FILTER_EXT),
        "ext_mask1": Ref(condition=FILTER_EXT),
        "ext_rtr1": Ref(condition=eq("filter_mode", "ext_single")),
        "ext_id2": Ref(condition=eq("filter_mode", "ext_dual")),
        "ext_mask2": Ref(condition=eq("filter_mode", "ext_dual")),
    }
    ip.configurations(
        {
            "bitrate": {}, "sample_point": {}, "sjw": {}, "sampling": {}, "bitrate_tolerance": {},
            "auto_retransmission": {}, "self_reception": {}, "error_warning_limit": {},
            **filters,
            "transfer": {}, **{name: {} for name, *_ in sources}, "bus_off_recovery": {},
            "tx1_output": {}, "clkout": {},
        },
        condition=ACTIVE,
    )
    ip.activated(ACTIVE)
    return ip
