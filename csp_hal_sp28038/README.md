<div align="center">
    <a href="https://csplink.top">
        <img width="160" heigth="160" src="https://csplink.top/images/logo.svg" alt="logo" />
    </a>
    <h1>CSP HAL SP28038</h1>
    <b>CSP: Tools for flexible configuration of chips and boards.</b><br/>
    <i>Chip Support Package for the StarPower SP28038.</i><br/>
</div>

**English** | [中文](README-zh-cn.md)

## ✨ Features

The package lets CSP configure an SP28038 (Arm Cortex-M4F) and generate a
ready-to-build project from the configuration:

- ⏰ **Clock tree**: IOSC 8 MHz / XOSC (crystal or external clock) / PLL, system,
  bus and flash dividers, CLKOUT, and the module clock muxes (SCI, WWDT, LPTIM,
  PORTA/PORTB input filter). Frequencies are checked against the chip limits.
  The generated `csp_sysctl.c` programs the PLL with lock time-out, flash wait
  states and `SystemCoreClock`.
- 📌 **Pinmux and GPIO**: pin mux values from the RM pin tables, direction, pull,
  open drain, input qualification/filter, analog pins and user labels
  (`#define <LABEL>_PIN`).
- ⚙️ **System**: SWD debug pins, SysTick, flash ECC error interrupt, NVIC
  priorities with generated interrupt handlers and weak user callbacks.
- 🔌 **Peripherals**: SCI, SPI, I2C, MCAN (CAN 2.0A/B), ePWM, eCAP, eQEP, ADC,
  CMP, PTIM, LPTIM, WWDT, EWM, CRC, DCC, PWR, DMA (16 channels + DMAMUX),
  Input/Output/ePWM X-BAR and XINT1..5.
- 🛑 **Checked configurations**: impossible settings (frequency out of range,
  pin conflicts, missing NVIC vector, ...) are shown in the UI and become
  `#error` lines in the generated code, so a wrong project never builds silently.
- 🧩 **User code sections** are kept when the project is generated again.
- 🛠️ **Build systems**: CMake and XMake (arm-none-eabi-gcc), MDK-Arm (Keil).
- 📚 Vendor driver library (`libraries/std_drivers`, CMSIS device header,
  startup and linker scripts). Bugs found in the vendor drivers are fixed in
  place and marked with `/* CSP fix */`.

## 📦 Installation

- The CSP Windows installer ships this package and installs it on first start.
- Otherwise open **Packages → Install from folder** in CSP and pick this folder,
  or install a `.csppack` built with `csp-server make-pkg csp_hal_sp28038`.

## 📂 Layout

| Path                | Content                                                           |
| ------------------- | ----------------------------------------------------------------- |
| `documents/`        | SP28038 reference manual                                          |
| `examples/led/`     | LED blink example project (`led.csp`, PLL 120 MHz)                |
| `libraries/`        | CMSIS device header, vendor drivers, utilities                    |
| `tools/generator/`  | code generator: [developer guide](tools/generator/README.md)      |

The IP database shown in CSP is generated from the specs in
`csp/tools/database/sp28038/` (`python csp/tools/database/build.py`).
