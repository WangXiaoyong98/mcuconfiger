# Changelog ([中文](#中文))

## v0.2.0

- ✨ feat: Port the package to the StarPower SP28038 (device header, vendor drivers, startup, linker scripts)
- ✨ feat: Clock tree: IOSC/XOSC/PLL, system/bus/flash dividers, CLKOUT, SCI/WWDT/LPTIM/port filter clock muxes
- ✨ feat: Pinmux and GPIO from the RM pin tables, SYS (SWD, SysTick, flash ECC) and NVIC with generated handlers
- ✨ feat: SCI, SPI, I2C, MCAN, ePWM, eCAP, eQEP, ADC, CMP, PTIM, LPTIM, WWDT, EWM, CRC, DCC, PWR, DMA, X-BAR, XINT
- ✨ feat: Invalid configurations become `#error` in the generated code
- ✨ feat: CMake, XMake and MDK-Arm projects; LED example
- ✨ feat: `csp_syscalls.c` for GCC projects: weak newlib system calls and an `assert()` handler, projects link without stdio code and without the nosys "is not implemented" warnings
- ✨ feat: CMake projects build the vendor library as system code; `-DCSP_HAL_WARNINGS=ON` shows its warnings
- 🐞 fix: Vendor driver bugs (MCAN bit timing, SPI FIFO/IRQ, ADC PPB, ePWM DC trigger, DCC seeds, X-BAR offsets, GPIO XINT, missing prototypes, SysCtl_setClock flash wait states, GPIO_getQualificationMode), marked `/* CSP fix */`

## v0.1.0

- ✨ feat: Add support for CRC, IWDT, Linker Script, Startup, and WWDT
- ✨ feat: Adapt to csp v0.1.1

## v0.0.1

- ✨ feat: add GPIO, RCM support

<h1 id="中文"></h1>

# 更新日志

## v0.2.0

- ✨ feat: 移植到 StarPower SP28038（器件头文件、厂商驱动、启动文件、链接脚本）
- ✨ feat: 时钟树：IOSC/XOSC/PLL、系统/总线/Flash 分频、CLKOUT、SCI/WWDT/LPTIM/端口滤波时钟选择
- ✨ feat: 按手册引脚表实现 Pinmux 和 GPIO，SYS（SWD、SysTick、Flash ECC），NVIC 自动生成中断函数
- ✨ feat: SCI、SPI、I2C、MCAN、ePWM、eCAP、eQEP、ADC、CMP、PTIM、LPTIM、WWDT、EWM、CRC、DCC、PWR、DMA、X-BAR、XINT
- ✨ feat: 无效配置在生成代码中变为 `#error`
- ✨ feat: 支持 CMake、XMake、MDK-Arm 工程；LED 示例
- ✨ feat: GCC 工程生成 `csp_syscalls.c`：弱定义的 newlib 系统调用和 `assert()` 处理函数，链接时不再带入 stdio 代码，也没有 nosys "is not implemented" 警告
- ✨ feat: CMake 工程把厂商驱动库作为系统代码编译；`-DCSP_HAL_WARNINGS=ON` 可显示其警告
- 🐞 fix: 修复厂商驱动问题（MCAN 位时序、SPI FIFO/中断、ADC PPB、ePWM DC 触发、DCC 种子、X-BAR 偏移、GPIO XINT、缺失的函数声明、SysCtl_setClock 的 Flash 等待周期、GPIO_getQualificationMode），以 `/* CSP fix */` 标注

## v0.1.0

- ✨ feat: 添加 CRC, IWDT, Linker Script, Startup, WWDT 支持
- ✨ feat: 适配至csp v0.1.1

## v0.0.1

- ✨ feat: 添加 GPIO，RCM 支持
