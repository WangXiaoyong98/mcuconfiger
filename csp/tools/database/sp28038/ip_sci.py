"""SCI1..6 (LPUART style SCI driver: SCI_Init / SCI_config_t)."""

from __future__ import annotations

from ipdsl import IP, AND, Bool, Enum, Int, T, V, ne

from .common import G_ADVANCED, G_BASIC, G_INT, PERIPHERAL, Context

DEFINE = "sp28038_sci"
NO_TX = "'${IP_INSTANCE}' != 'SCI4'"  # RM table 7-3/7-4: SCI4 has no TX pin
SMALL_FIFO = "('${IP_INSTANCE}' == 'SCI5' or '${IP_INSTANCE}' == 'SCI6')"
ACTIVE = ne("mode", "disable")


def build(ctx: Context) -> IP:
    ip = IP("SCI")
    ip.add(
        Enum(
            "mode",
            T("Mode", "模式"),
            [
                V("disable", "Disable", "禁用"),
                V("async", "Asynchronous (TX + RX)", "异步 (TX + RX)", signals={"TX": PERIPHERAL, "RX": PERIPHERAL},
                  enabled=NO_TX),
                V("tx", "Transmit only", "仅发送", signals={"TX": PERIPHERAL}, enabled=NO_TX),
                V("rx", "Receive only", "仅接收", signals={"RX": PERIPHERAL}),
                V("hwfc", "Asynchronous with RTS/CTS", "异步 + RTS/CTS 硬件流控",
                  signals={"TX": PERIPHERAL, "RX": PERIPHERAL, "RTS": PERIPHERAL, "CTS": PERIPHERAL}, enabled=NO_TX),
            ],
            default="disable",
            description=T("Pins are assigned automatically; SCI4 has no TX pin on the LQFP80 package.",
                          "引脚自动分配；LQFP80 封装上 SCI4 没有 TX 引脚。"),
        ),
        Int("baudrate", T("Baud rate (bit/s)", "波特率 (bit/s)"), default=115200, min=110, max=6000000,
            description=T("The generator picks OSR/SBR like SCI_Init() and rejects errors above 3 %.",
                          "生成器按 SCI_Init() 的算法选择 OSR/SBR，误差超过 3% 时报错。"), group=G_BASIC),
        Enum("parity", T("Parity", "校验"),
             [V("none", "None", "无"), V("even", "Even", "偶校验"), V("odd", "Odd", "奇校验")], default="none",
             description=T("8 data bits + parity when enabled.", "使能时为 8 数据位 + 校验位。"), group=G_BASIC),
        Enum("stop_bits", T("Stop bits", "停止位"), [V("1", "1", "1"), V("2", "2", "2")], default="1",
             description=T("Number of stop bits.", "停止位个数。"), group=G_BASIC),
        Enum("bit_order", T("Bit order", "位顺序"), [V("lsb", "LSB first", "低位在前"), V("msb", "MSB first", "高位在前")],
             default="lsb", description=T("Data bit order.", "数据位顺序。"), group=G_BASIC),
        Enum("transfer", T("Transfer mode", "传输方式"),
             [V("polling", "Polling (SCI_WriteBlocking / SCI_ReadBlocking)", "轮询 (SCI_WriteBlocking / SCI_ReadBlocking)"),
              V("interrupt", "Interrupt (transactional handle + callback)", "中断 (传输句柄 + 回调)")],
             default="polling",
             description=T("Interrupt mode creates csp_<sci>_handle and needs the SCIx vector enabled in NVIC.",
                           "中断方式会创建 csp_<sci>_handle，并需要在 NVIC 中使能 SCIx 中断。"), group=G_INT),
        Int("rx_ring_buffer", T("RX ring buffer size (0 = none)", "接收环形缓冲区大小 (0 为不使用)"), default=0, min=0,
            max=4096, description=T("Background reception into a ring buffer (interrupt mode).",
                                    "中断方式下后台接收到环形缓冲区。"), group=G_INT,
            enabled=AND(ne("transfer", "polling"), ne("mode", "tx"))),
        Bool("stdio", T("Retarget printf / scanf", "重定向 printf / scanf"), default=False,
             description=T("Implements _write/_read (GCC newlib) and fputc/fgetc (Arm Compiler) on this SCI.",
                           "在该 SCI 上实现 _write/_read (GCC newlib) 与 fputc/fgetc (Arm Compiler)。"), group=G_BASIC),
        Int("tx_watermark", T("TX FIFO watermark", "发送 FIFO 水位"), default=0, min=0,
            max=f"{SMALL_FIFO} ? 0 : 7", description=T("SCI1..4: 8 entry FIFO, SCI5/6: 1 entry.",
                                                       "SCI1..4 为 8 级 FIFO，SCI5/6 为 1 级。"), group=G_ADVANCED),
        Int("rx_watermark", T("RX FIFO watermark", "接收 FIFO 水位"), default=0, min=0,
            max=f"{SMALL_FIFO} ? 0 : 7", description=T("SCI1..4: 8 entry FIFO, SCI5/6: 1 entry.",
                                                       "SCI1..4 为 8 级 FIFO，SCI5/6 为 1 级。"), group=G_ADVANCED),
        Enum("idle_type", T("Idle detection starts after", "空闲检测起点"),
             [V("start", "Start bit", "起始位"), V("stop", "Stop bit", "停止位")], default="start",
             description=T("SCI_idle_type_select_t", "SCI_idle_type_select_t"), group=G_ADVANCED),
        Enum("idle_chars", T("Idle characters", "空闲字符数"),
             [V(str(n), str(n), str(n)) for n in (1, 2, 4, 8, 16, 32, 64, 128)], default="1",
             description=T("Idle characters before the IDLE flag sets.", "置位 IDLE 标志前的空闲字符数。"), group=G_ADVANCED),
        Bool("loopback", T("Loopback (self test)", "回环 (自测)"), default=False,
             description=T("Internal loop mode (LMOD).", "内部回环模式 (LMOD)。"), group=G_ADVANCED),
    )
    ip.modes(["mode"])
    ip.configurations(
        ["baudrate", "parity", "stop_bits", "bit_order", "stdio", "transfer", "rx_ring_buffer", "tx_watermark",
         "rx_watermark", "idle_type", "idle_chars", "loopback"],
        condition=ACTIVE,
    )
    ip.activated(ACTIVE)
    return ip
