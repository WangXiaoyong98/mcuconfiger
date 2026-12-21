# Changelog ([中文](#中文))

## Unreleased

- ✨ feat: Complete SP28038 support: clock tree with module clock muxes, pinmux/GPIO presets, NVIC and all peripherals of the chip
- ✨ feat: IP database generated from Python specs (`tools/database/build.py`), parameter groups and descriptions in the form
- ✨ feat: Invalid configurations become `#error` in the generated code
- ✨ feat: The installer bundles the SP28038 HAL and installs it on first start (`pnpm release:packages`)
- 🐞 fix: Conditional parameters are hidden until their condition holds
- 🐞 fix: Expression cache and pin preset selection, server start-up logging
- ✨ feat: Problems panel: pin conflicts, pins of inactive peripherals, clock tree errors and `#error` lines of the generated code, each linked to the page that fixes it; checked again after every generation
- 🐞 fix: Project files are read with the YAML 1.2 core rules of the app that writes them: unquoted values such as the NVIC priority group `4_0` were loaded as the number 40 and generated `#error` (Ctrl+G, `csp-server gen`)
- 🐞 fix: The code diff ignores the generation time in file headers
- 🐞 fix: The clock page shows the SYSCTL settings (oscillator mode, CLKOUT, flash wait states)
- 🐞 fix: Generated CMake projects use `cmake_minimum_required(VERSION <min>...3.31)`, no deprecation warning with CMake 3.31 and later

## v0.1.2

- 🐞 fix: Remove the pull parameter for GPIO in Output mode
- ✨ feat: Add single-file execution support for csp-server
- 🐞 fix: Fix the issue where os.path.dirname returns an empty string, causing it to become the root path

## v0.1.1

- ✨ feat: Add build package feature
- 🐞 fix: Fix the package dump error

## v0.1.0

- ✨ feat: Add code preview feature
- ✨ feat: Add code generation feature
- ✨ feat: Add clock configuration feature
- ✨ feat: Add project creation feature

<h1 id="中文"></h1>

# 更新日志

## 未发布

- ✨ feat: 完成 SP28038 支持：带模块时钟选择的时钟树、Pinmux/GPIO 预设、NVIC 及芯片全部外设
- ✨ feat: IP 数据库改由 Python 描述文件生成（`tools/database/build.py`），参数表支持分组和说明提示
- ✨ feat: 无效配置在生成代码中变为 `#error`
- ✨ feat: 安装包内置 SP28038 HAL，首次启动自动安装（`pnpm release:packages`）
- 🐞 fix: 条件参数在条件满足前隐藏
- 🐞 fix: 表达式缓存、引脚预设选择和后端启动日志
- ✨ feat: 问题面板：引脚冲突、未启用外设的引脚、时钟树错误和生成代码中的 `#error`，点击跳转到对应页面；每次生成后自动重新检查
- 🐞 fix: 按写入工程文件时的 YAML 1.2 core 规则读取工程：未加引号的 NVIC 优先级分组 `4_0` 等值曾被读成数字 40，生成 `#error`（Ctrl+G、`csp-server gen`）
- 🐞 fix: 代码差异忽略文件头中的生成时间
- 🐞 fix: 时钟页面显示 SYSCTL 设置（振荡器模式、CLKOUT、Flash 等待周期）
- 🐞 fix: 生成的 CMake 工程使用 `cmake_minimum_required(VERSION <min>...3.31)`，CMake 3.31 及以上不再提示弃用警告

## v0.1.2

- 🐞 fix: 删除gpio在Output的pull参数
- ✨ feat: 增加csp-server单文件执行功能
- 🐞 fix: 修复os.path.dirname会返回空字符串从而变成根路径的bug

## v0.1.1

- ✨ feat: 添加构建包功能
- 🐞 fix: 修复package dump的错误

## v0.1.0

- ✨ feat: 添加代码预览功能
- ✨ feat: 添加代码生成功能
- ✨ feat: 添加时钟配置功能
- ✨ feat: 添加工程创建功能
