# HAL

## StarPower

### csp_hal_sp28038

SP28038（Arm Cortex-M4F）芯片支持包，包含 CMSIS 器件头文件、厂商驱动、启动文件、链接脚本、代码生成器和 LED 示例。

- Windows 安装包已内置，首次启动 CSP 时自动安装，无需手动导入。
- 从源码运行时，在“软件包”页面选择“从文件夹安装”，选择仓库中的 `csp_hal_sp28038` 文件夹；
  或用 `csp-server make-pkg csp_hal_sp28038` 打包后安装生成的 `.csppack`。
- 功能列表和开发说明见 `csp_hal_sp28038/README.md` 与 `csp_hal_sp28038/tools/generator/README.md`。
