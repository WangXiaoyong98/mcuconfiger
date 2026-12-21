"""Chip summary (resources/database/summary/StarPower/SP28038.yml)."""

from __future__ import annotations

from chipdata import device, pinmux

GROUP_ORDER = ("System", "Timers", "Analog", "Connectivity", "Computing")


def _pins() -> dict:
    pins: dict = {}
    for position, name, kind in pinmux.LQFP80:
        entry: dict = {"position": position, "type": kind}
        signals = pinmux.pin_signals(name) if kind in ("I/O", "monoIO") else []
        if signals:
            entry["signals"] = signals
        gpio = pinmux.gpio_number(name)
        if gpio is not None:
            modes = ["GPIO:Input", "GPIO:Output"]
            if pinmux.analog_signals(gpio):
                modes.append("GPIO:Analog")
            entry["modes"] = modes
        pins[name] = entry
    return pins


def _modules(available: set[str]) -> dict:
    groups: dict = {}
    for group in GROUP_ORDER:
        children: dict = {}
        for p in sorted(device.PERIPHERALS, key=lambda p: (p.order, p.name)):
            if p.group != group or p.define not in available:
                continue
            for instance in p.instances:
                children[instance] = {"define": p.define}
        if children:
            groups[group] = {"children": children}
    return {"peripherals": groups, "middlewares": {}}


ILLUSTRATE_EN = """\
The **SP28038** is a real-time control MCU built around a **32-bit Arm® Cortex®-M4F** core
(up to 150 MHz; MPW samples are limited to 140 MHz by the vendor SDK) with a C2000-style
control peripheral set.

### Key features
- **Control**: 7 × ePWM, 3 × eCAP, 2 × eQEP, input/output/ePWM X-BAR
- **Analog**: 3 × 12-bit ADC (ADCA/ADCB/ADCC), 2 comparators, voltage and temperature detectors
- **Connectivity**: 6 × SCI, 4 × SPI, 2 × I2C, 2 × CAN (MCAN)
- **System**: 16-channel DMA with DMAMUX, PTIM (4 channels), LPTIM, WWDT, EWM, CRC, DCC
- **Memory**: 256 KB program flash, 2 KB data flash, 32 KB SRAM
- **Clocking**: 8 MHz / 30 kHz internal oscillators, 4–16 MHz crystal, PLL
"""

ILLUSTRATE_ZH = """\
**SP28038** 是基于 **32 位 Arm® Cortex®-M4F** 内核的实时控制 MCU（最高 150 MHz；
MPW 样片受原厂 SDK 限制为 140 MHz），外设体系与 C2000 控制类外设相近。

### 主要特性
- **控制外设**：7 路 ePWM、3 路 eCAP、2 路 eQEP，输入/输出/ePWM X-BAR
- **模拟外设**：3 个 12 位 ADC (ADCA/ADCB/ADCC)、2 个比较器、电压与温度检测
- **通信接口**：6 路 SCI、4 路 SPI、2 路 I2C、2 路 CAN (MCAN)
- **系统资源**：16 通道 DMA + DMAMUX、PTIM (4 通道)、LPTIM、WWDT、EWM、CRC、DCC
- **存储器**：256 KB 程序 Flash、2 KB 数据 Flash、32 KB SRAM
- **时钟**：8 MHz / 30 kHz 内部振荡器、4–16 MHz 外部晶振、PLL
"""


def build(available: set[str]) -> dict:
    io = sum(1 for _, name, _ in pinmux.LQFP80 if pinmux.gpio_number(name) is not None)
    return {
        "name": "SP28038",
        "clockTree": "SP28038",
        "core": "ARM Cortex-M4",
        "frequency": 150,
        "io": io,
        "series": "SP28038",
        "line": "SP28038",
        "vendor": "StarPower",
        "vendorUrl": {"en": "https://www.powersemi.cc/EN/", "zh-cn": "https://www.powersemi.cc/"},
        "documents": {
            "references": {
                "SP28038RM": {
                    "url": {
                        "en": "https://www.powersemi.cc/EN/",
                        "zh-cn": "https://www.powersemi.cc/",
                    },
                    "type": "pdf",
                    "size": "23MB",
                    "version": "1.0",
                }
            }
        },
        "hals": ["csp_hal_sp28038"],
        "hasPowerPad": False,
        "illustrate": {"en": ILLUSTRATE_EN, "zh-cn": ILLUSTRATE_ZH},
        "introduction": {
            "en": "Arm Cortex-M4F real-time control MCU with 256 KB flash, 32 KB SRAM, ePWM/eCAP/eQEP and 3 ADCs",
            "zh-cn": "Arm Cortex-M4F 实时控制 MCU，256 KB Flash、32 KB SRAM、ePWM/eCAP/eQEP 与 3 个 ADC",
        },
        "modules": _modules(available),
        "package": "LQFP80",
        "url": {
            "en": "https://www.powersemi.cc/EN/",
            "zh-cn": "https://www.powersemi.cc/",
        },
        "builders": {
            "XMake": {"v2.8.1": ["gcc-arm-none-eabi"]},
            "CMake": {"v3.7": ["gcc-arm-none-eabi"]},
            "MDK-Arm": {"v5.41": ["default"]},
        },
        "linker": {"defaultHeapSize": "0x200", "defaultStackSize": "0x400"},
        "pins": _pins(),
    }
