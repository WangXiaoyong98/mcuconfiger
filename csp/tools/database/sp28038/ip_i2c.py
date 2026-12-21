"""I2C1/I2C2 (RM chapter 21: LPC style I2C with CONSET/CONCLR/STAT state machine).

The bit clock comes from the bus clock: FSCL = bus / (2^M * (N + 1) * 10)
(RM 21.1.2, CLK register); the RM specifies up to 400 kbit/s. The vendor
driver only provides the state machine steps (I2C_Master_XferHandler), so the
generator adds blocking / interrupt transfer helpers and a slave event
callback.
"""

from __future__ import annotations

from ipdsl import AND, Bool, C, Enum, Int, IP, Ref, T, V, eq, ne

from .common import G_BASIC, G_INT, PERIPHERAL, Context

DEFINE = "sp28038_i2c"
ACTIVE = ne("mode", "disable")
MASTER = eq("mode", "master")
SLAVE = eq("mode", "slave")
TEN_BIT = eq("address_mode", "10bit")
G_SLAVE = T("Slave address", "从机地址")


def build(ctx: Context) -> IP:
    ip = IP("I2C")
    pins = {"SDA": PERIPHERAL, "SCL": PERIPHERAL}
    ip.add(
        Enum(
            "mode",
            T("Mode", "模式"),
            [
                V("disable", "Disable", "禁用"),
                V("master", "Master", "主机", signals=pins),
                V("slave", "Slave", "从机", signals=pins),
            ],
            default="disable",
            description=T(
                "SDA/SCL pins are assigned automatically; the init code switches them to open drain "
                "(external pull-up resistors are required).",
                "SDA/SCL 引脚自动分配；初始化代码会把它们配置为开漏 (需要外部上拉电阻)。"),
        ),
        Enum("speed", T("Speed mode", "速率模式"),
             [V("standard", "Standard mode (100 kbit/s)", "标准模式 (100 kbit/s)"),
              V("fast", "Fast mode (400 kbit/s)", "快速模式 (400 kbit/s)"),
              V("custom", "Custom bit rate", "自定义速率")],
             default="standard",
             description=T("The RM specifies the I2C module up to 400 kbit/s (no Fast-mode Plus).",
                           "参考手册规定 I2C 最高 400 kbit/s (不支持 Fast-mode Plus)。"),
             group=G_BASIC),
        Int("bitrate", T("Bit rate (bit/s)", "速率 (bit/s)"), default=100000, min=1000, max=400000,
            description=T("SCL = bus / (2^M * (N + 1) * 10); the generator picks the closest rate not above it.",
                          "SCL = 总线时钟 / (2^M * (N + 1) * 10)；生成器选择不高于该值的最接近速率。"),
            group=G_BASIC, enabled=eq("speed", "custom")),
        Enum("transfer", T("Transfer mode", "传输方式"),
             [V("polling", "Polling", "轮询"), V("interrupt", "Interrupt (callbacks)", "中断 (回调)")],
             default="polling",
             description=T(
                 "Master: csp_i2c_master_transfer() (blocking) or csp_<i2c>_master_transfer_it() + "
                 "csp_<i2c>_master_callback(). Slave: csp_<i2c>_slave_callback() is called from "
                 "csp_<i2c>_slave_poll() or from the I2Cx interrupt. Interrupt mode needs the I2Cx vector in NVIC.",
                 "主机：csp_i2c_master_transfer() (阻塞) 或 csp_<i2c>_master_transfer_it() + "
                 "csp_<i2c>_master_callback()。从机：csp_<i2c>_slave_callback() 由 csp_<i2c>_slave_poll() 或 I2Cx "
                 "中断调用。中断方式需要在 NVIC 中使能 I2Cx 中断。"),
             group=G_INT),
        Enum("address_mode", T("Own address length", "本机地址长度"),
             [V("7bit", "7-bit", "7 位"), V("10bit", "10-bit", "10 位")], default="7bit",
             description=T("10-bit addresses use XADR0/XADRMASK0 (RM 21.3.2.9).", "10 位地址使用 XADR0/XADRMASK0 (RM 21.3.2.9)。"),
             group=G_SLAVE),
        Int("own_address", T("Own address", "本机地址"), default=0x10,
            min=f"{TEN_BIT} ? 0 : 8", max=f"{TEN_BIT} ? 1023 : 119",
            description=T("Slave address without the R/W bit (7-bit: 0x08..0x77).",
                          "不含读写位的从机地址 (7 位：0x08..0x77)。"), group=G_SLAVE),
        Int("address_mask", T("Address compare mask", "地址比较掩码"), default=0x7F, min=0, max=0x7F,
            description=T("ADRMASK0: address bits set to 1 must match, bits set to 0 are don't care (0x7F = exact).",
                          "ADRMASK0：为 1 的地址位必须匹配，为 0 的位忽略 (0x7F = 完全匹配)。"),
            group=G_SLAVE, enabled=ne("address_mode", "10bit")),
        Bool("general_call", T("Acknowledge general call", "响应广播呼叫"), default=False,
             description=T("ADR0.GC: respond to the general call address 0x00.", "ADR0.GC：响应广播地址 0x00。"),
             group=G_SLAVE),
        Bool("address2_enable", T("Second own address", "第二本机地址"), default=False,
             description=T("Also respond to a second 7-bit address (ADR1, exact match).",
                           "同时响应第二个 7 位地址 (ADR1，完全匹配)。"), group=G_SLAVE),
        Int("address2", T("Second address", "第二地址"), default=0x11, min=8, max=119,
            description=T("7-bit address without the R/W bit.", "不含读写位的 7 位地址。"), group=G_SLAVE,
            enabled=C("address2_enable")),
    )
    ip.modes(["mode"])
    ip.configurations(
        {
            "speed": Ref(condition=MASTER),
            "bitrate": Ref(condition=MASTER),
            "transfer": Ref(),
            "address_mode": Ref(condition=SLAVE),
            "own_address": Ref(condition=SLAVE),
            "address_mask": Ref(condition=SLAVE),
            "general_call": Ref(condition=SLAVE),
            "address2_enable": Ref(condition=SLAVE),
            "address2": Ref(condition=AND(SLAVE, C("address2_enable"))),
        },
        condition=ACTIVE,
    )
    ip.activated(ACTIVE)
    return ip
