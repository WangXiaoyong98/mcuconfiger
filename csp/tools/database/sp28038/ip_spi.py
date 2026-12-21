"""SPI1..4 (DSPI style SPI driver: SPI_MasterInit / SPI_SlaveInit, RM chapter 19).

SPI1 has a 4 entry FIFO and four chip selects (CS0..CS3); SPI2..4 have a
1 entry FIFO and CS0 only (RM tables 19-1..19-3). The module runs from the
bus clock (RM 19.1.1), SCK = bus * (1 + DBR) / (PBR * BR) <= bus / 2.
"""

from __future__ import annotations

from ipdsl import AND, Bool, C, Enum, Int, IP, Ref, T, V, any_of, eq, ne

from .common import G_ADVANCED, G_BASIC, G_INT, PERIPHERAL, Context

DEFINE = "sp28038_spi"

MASTER_MODES = ("master", "master_tx", "master_rx")
SLAVE_MODES = ("slave", "slave_tx", "slave_rx")
ACTIVE = ne("mode", "disable")
MASTER = any_of("mode", MASTER_MODES)
IS_SPI1 = "'${IP_INSTANCE}' == 'SPI1'"
G_CS = T("Chip select", "片选")
G_TIMING = T("Timing (master)", "时序 (主机)")


def _cs(index: int) -> Enum:
    name = f"CS{index}"
    return Enum(
        f"cs{index}",
        T(f"Hardware chip select {name}", f"硬件片选 {name}"),
        [
            V("disable", "Not used (software / GPIO chip select)", "不使用 (软件 / GPIO 片选)"),
            V("enable", f"PCS{index} pin ({name})", f"PCS{index} 引脚 ({name})", signals={name: PERIPHERAL}),
        ],
        default="enable" if index == 0 else "disable",
        description=T(
            f"Assigns the {name} pin; the driver asserts PCS{index} during the frames of a transfer that selects it.",
            f"分配 {name} 引脚；选择该片选的传输期间由驱动自动拉起/拉低 PCS{index}。",
        ),
        group=G_CS,
    )


def build(ctx: Context) -> IP:
    ip = IP("SPI")
    ip.add(
        Enum(
            "mode",
            T("Mode", "模式"),
            [
                V("disable", "Disable", "禁用"),
                V("master", "Full-duplex master", "全双工主机",
                  signals={"CLK": PERIPHERAL, "SOUT": PERIPHERAL, "SIN": PERIPHERAL}),
                V("master_tx", "Transmit-only master", "仅发送主机", signals={"CLK": PERIPHERAL, "SOUT": PERIPHERAL}),
                V("master_rx", "Receive-only master", "仅接收主机", signals={"CLK": PERIPHERAL, "SIN": PERIPHERAL}),
                V("slave", "Full-duplex slave", "全双工从机",
                  signals={"CLK": PERIPHERAL, "SOUT": PERIPHERAL, "SIN": PERIPHERAL, "CS0": PERIPHERAL}),
                V("slave_tx", "Transmit-only slave", "仅发送从机",
                  signals={"CLK": PERIPHERAL, "SOUT": PERIPHERAL, "CS0": PERIPHERAL}),
                V("slave_rx", "Receive-only slave", "仅接收从机",
                  signals={"CLK": PERIPHERAL, "SIN": PERIPHERAL, "CS0": PERIPHERAL}),
            ],
            default="disable",
            description=T(
                "SCK/SOUT/SIN pins are assigned automatically; a slave also uses CS0 as its slave select input.",
                "SCK/SOUT/SIN 引脚自动分配；从机还使用 CS0 作为从机选择输入。",
            ),
        ),
        Int("baudrate", T("Baud rate (bit/s)", "波特率 (bit/s)"), default=1000000, min=1, max=30000000,
            description=T(
                "SCK frequency. SPI_MasterInit() picks the fastest PBR/BR/DBR setting that does not exceed it "
                "(bus clock / 2 at most); the generated header shows the actual rate.",
                "SCK 频率。SPI_MasterInit() 选择不超过该值的最快 PBR/BR/DBR 组合 (最高为总线时钟 / 2)；"
                "实际速率见生成的头文件。"),
            group=G_BASIC),
        Int("frame_size", T("Frame size (bits)", "帧长度 (位)"), default=8, min=4, max=16,
            description=T(
                "4..16 bits per frame. Frames above 8 bits use two bytes (little endian) of the transfer buffers.",
                "每帧 4..16 位。超过 8 位的帧在传输缓冲区中占用两个字节 (小端)。"),
            group=G_BASIC),
        Enum("cpol", T("Clock polarity (CPOL)", "时钟极性 (CPOL)"),
             [V("low", "SCK idles low (CPOL = 0)", "SCK 空闲为低 (CPOL = 0)"),
              V("high", "SCK idles high (CPOL = 1)", "SCK 空闲为高 (CPOL = 1)")],
             default="low", description=T("Inactive state of SCK.", "SCK 的空闲电平。"), group=G_BASIC),
        Enum("cpha", T("Clock phase (CPHA)", "时钟相位 (CPHA)"),
             [V("first", "Capture on the first edge (CPHA = 0)", "第一个边沿采样 (CPHA = 0)"),
              V("second", "Capture on the second edge (CPHA = 1)", "第二个边沿采样 (CPHA = 1)")],
             default="first", description=T("SCK edge that captures the data.", "采样数据的 SCK 边沿。"), group=G_BASIC),
        Enum("bit_order", T("Bit order", "位顺序"),
             [V("msb", "MSB first", "高位在前"), V("lsb", "LSB first", "低位在前")], default="msb",
             description=T("Master only: the slave always shifts MSB first (RM 19.6.4).",
                           "仅主机：从机固定高位在前 (RM 19.6.4)。"), group=G_BASIC),
        Enum("transfer", T("Transfer mode", "传输方式"),
             [V("polling", "Polling (SPI_MasterTransferBlocking / FIFO access)", "轮询 (SPI_MasterTransferBlocking / FIFO 访问)"),
              V("interrupt", "Interrupt (transactional handle + callback)", "中断 (传输句柄 + 回调)")],
             default="polling",
             description=T(
                 "Interrupt mode creates csp_<spi>_handle for SPI_Master/SlaveTransferNonBlocking() and needs the "
                 "SPIx vector enabled in NVIC (the vendor driver owns SPIx_IRQHandler).",
                 "中断方式会为 SPI_Master/SlaveTransferNonBlocking() 创建 csp_<spi>_handle，并需要在 NVIC 中使能 "
                 "SPIx 中断 (SPIx_IRQHandler 由厂商驱动实现)。"),
             group=G_INT),
        _cs(0), _cs(1), _cs(2), _cs(3),
        Enum("cs_select", T("Chip select of the transfers", "传输使用的片选"),
             [V(f"cs{i}", f"CS{i}", f"CS{i}", enabled=eq(f"cs{i}", "enable") if i else None) for i in range(4)],
             default="cs0",
             description=T("PCS used by CSP_<SPI>_TRANSFER_FLAGS (spi_transfer_t.configFlags).",
                           "CSP_<SPI>_TRANSFER_FLAGS (spi_transfer_t.configFlags) 使用的 PCS。"), group=G_CS),
        Enum("cs_polarity", T("Chip select polarity", "片选极性"),
             [V("low", "Active low", "低电平有效"), V("high", "Active high", "高电平有效")], default="low",
             description=T("Applies to every hardware chip select (MCFGR.PCSIS).", "作用于所有硬件片选 (MCFGR.PCSIS)。"),
             group=G_CS),
        Bool("cs_continuous", T("Keep CS asserted between frames", "帧间保持片选有效"), default=False,
             description=T("Adds sSPI_MasterPcsContinuous to CSP_<SPI>_TRANSFER_FLAGS (one CS pulse per transfer).",
                           "在 CSP_<SPI>_TRANSFER_FLAGS 中加入 sSPI_MasterPcsContinuous (每次传输只有一个片选脉冲)。"),
             group=G_CS),
        Int("pcs_to_sck_ns", T("CS to first SCK edge delay (ns)", "片选到首个 SCK 边沿延时 (ns)"), default=1000, min=0,
            max=10000000,
            description=T("tCSC = PCSSDP * PCSSCKDS / bus clock; the driver rounds up (0 = minimum, 2 bus clocks).",
                          "tCSC = PCSSDP * PCSSCKDS / 总线时钟；驱动向上取整 (0 = 最小值, 2 个总线时钟)。"),
            group=G_TIMING),
        Int("sck_to_pcs_ns", T("Last SCK edge to CS release delay (ns)", "最后 SCK 边沿到片选释放延时 (ns)"),
            default=1000, min=0, max=10000000,
            description=T("tASC = ASDP * ASDS / bus clock (0 = minimum).", "tASC = ASDP * ASDS / 总线时钟 (0 = 最小值)。"),
            group=G_TIMING),
        Int("frame_delay_ns", T("Delay between frames (ns)", "帧间延时 (ns)"), default=1000, min=0, max=10000000,
            description=T("tDT = DATXP * DATS / bus clock: CS negated time between two frames (0 = minimum).",
                          "tDT = DATXP * DATS / 总线时钟：两帧之间片选无效的时间 (0 = 最小值)。"),
            group=G_TIMING),
        Bool("continuous_sck", T("Continuous SCK", "连续 SCK"), default=False,
             description=T("SCK runs permanently (CONT_SCKE); only supported with CPHA = 1 (RM 19.4.5).",
                           "SCK 持续输出 (CONT_SCKE)；仅支持 CPHA = 1 (RM 19.4.5)。"),
             group=G_ADVANCED, enabled=eq("cpha", "second")),
        Bool("modified_format", T("Modified transfer format", "修改的传输格式"), default=False,
             description=T("MTXFE: shifted data/sample timing for slow peripherals (RM 19.4.4.3).",
                           "MTXFE：为慢速外设调整数据输出/采样时刻 (RM 19.4.4.3)。"), group=G_ADVANCED),
        Enum("sample_point", T("SIN sample point (modified format)", "SIN 采样点 (修改格式)"),
             [V("0", "0 clocks after the SCK edge", "SCK 边沿后 0 个时钟"),
              V("1", "1 clock after the SCK edge", "SCK 边沿后 1 个时钟"),
              V("2", "2 clocks after the SCK edge", "SCK 边沿后 2 个时钟")], default="0",
             description=T("MCFGR.SMPPT, master with modified format and CPHA = 0 only.",
                           "MCFGR.SMPPT，仅用于主机、修改格式且 CPHA = 0。"),
             group=G_ADVANCED, enabled=AND(C("modified_format"), eq("cpha", "first"))),
        Bool("rx_overwrite", T("Overwrite on RX FIFO overflow", "接收 FIFO 溢出时覆盖"), default=False,
             description=T("RFOOE: on overflow the new frame replaces the FIFO data instead of being dropped.",
                           "RFOOE：溢出时新数据覆盖 FIFO 中的数据，而不是被丢弃。"), group=G_ADVANCED),
        Bool("debug_freeze", T("Stop transfers in debug halt", "调试暂停时停止传输"), default=False,
             description=T("MCFGR.FRZ: halt serial transfers at the next frame boundary while the core is halted.",
                           "MCFGR.FRZ：内核调试暂停时在下一帧边界停止串行传输。"), group=G_ADVANCED),
    )
    master_spi1 = AND(MASTER, IS_SPI1)
    ip.modes(["mode"])
    ip.configurations(
        {
            "baudrate": Ref(condition=MASTER),
            "frame_size": Ref(),
            "cpol": Ref(),
            "cpha": Ref(),
            "bit_order": Ref(condition=MASTER),
            "transfer": Ref(),
            "cs0": Ref(condition=MASTER),
            "cs1": Ref(condition=master_spi1),
            "cs2": Ref(condition=master_spi1),
            "cs3": Ref(condition=master_spi1),
            "cs_select": Ref(condition=master_spi1),
            "cs_polarity": Ref(condition=MASTER),
            "cs_continuous": Ref(condition=MASTER),
            "pcs_to_sck_ns": Ref(condition=MASTER),
            "sck_to_pcs_ns": Ref(condition=MASTER),
            "frame_delay_ns": Ref(condition=MASTER),
            "continuous_sck": Ref(condition=MASTER),
            "modified_format": Ref(),
            "sample_point": Ref(condition=MASTER),
            "rx_overwrite": Ref(),
            "debug_freeze": Ref(),
        },
        condition=ACTIVE,
    )
    ip.activated(ACTIVE)
    return ip
