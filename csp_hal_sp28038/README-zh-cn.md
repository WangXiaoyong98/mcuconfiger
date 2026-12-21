<div align="center">
    <a href="https://csplink.top">
        <img width="160" heigth="160" src="https://csplink.top/images/logo.svg" alt="logo" />
    </a>
    <h1>CSP HAL SP28038</h1>
    <b>CSP: Tools for flexible configuration of chips and boards.</b><br/>
    <i>Chip Support Package for the StarPower SP28038.</i><br/>
</div>

[English](README.md) | **中文**

## ✨ 功能

本软件包让 CSP 可以配置 SP28038（Arm Cortex-M4F），并根据配置生成可直接编译的工程：

- ⏰ **时钟树**：IOSC 8 MHz / XOSC（晶振或外部时钟）/ PLL，系统、总线和 Flash 分频，
  CLKOUT，以及各模块时钟选择（SCI、WWDT、LPTIM、PORTA/PORTB 输入滤波）。频率按芯片限制检查。
  生成的 `csp_sysctl.c` 配置 PLL（带锁定超时）、Flash 等待周期和 `SystemCoreClock`。
- 📌 **Pinmux 与 GPIO**：按手册引脚表生成复用值，方向、上下拉、开漏、输入采样/滤波、
  模拟引脚和用户标签（`#define <LABEL>_PIN`）。
- ⚙️ **系统**：SWD 调试引脚、SysTick、Flash ECC 错误中断、NVIC 优先级，
  并生成中断服务函数和弱定义的用户回调。
- 🔌 **外设**：SCI、SPI、I2C、MCAN（CAN 2.0A/B）、ePWM、eCAP、eQEP、ADC、CMP、PTIM、
  LPTIM、WWDT、EWM、CRC、DCC、PWR、DMA（16 通道 + DMAMUX）、Input/Output/ePWM X-BAR、XINT1..5。
- 🛑 **配置检查**：不可能实现的配置（频率超范围、引脚冲突、缺少 NVIC 中断等）会在界面中提示，
  并在生成的代码中变成 `#error`，错误工程不会悄悄编译通过。
- 🧩 重新生成工程时保留 **用户代码段**。
- 🛠️ **构建系统**：CMake、XMake（arm-none-eabi-gcc），MDK-Arm（Keil）。
- 📚 厂商驱动库（`libraries/std_drivers`、CMSIS 器件头文件、启动文件和链接脚本）。
  驱动中发现的问题已就地修复，并用 `/* CSP fix */` 标注。

## 📦 安装

- CSP 的 Windows 安装包已内置本软件包，首次启动时自动安装。
- 也可以在 CSP 中打开 **软件包 → 从文件夹安装** 并选择本目录，
  或安装用 `csp-server make-pkg csp_hal_sp28038` 打出的 `.csppack`。

## 📂 目录

| 路径                | 内容                                                  |
| ------------------- | ----------------------------------------------------- |
| `documents/`        | SP28038 参考手册                                      |
| `examples/led/`     | LED 闪烁示例工程（`led.csp`，PLL 120 MHz）            |
| `libraries/`        | CMSIS 器件头文件、厂商驱动、工具代码                  |
| `tools/generator/`  | 代码生成器：[开发说明](tools/generator/README.md)     |

CSP 中显示的 IP 数据库由 `csp/tools/database/sp28038/` 中的描述文件生成
（`python csp/tools/database/build.py`）。
