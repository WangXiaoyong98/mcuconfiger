# SP28038 code generator

This folder is the code generator of the `csp_hal_sp28038` HAL package. The CSP
server (`csp/server/coder`) loads it, renders the Jinja templates of
`templates/` with the filters of `filters/`, and writes a ready-to-build
project (CMake, XMake or MDK-Arm).

```
generator.py          files_table (which files are generated) + builder hooks
chipdata/             device facts: memory, pinmux, IRQs, clock maths, registry
  device.py           PERIPHERALS registry, CLOCK_GATES, MEMORY, CLOCK_LIMITS
  irq.py              vector table, DRIVER_OWNED_IRQS, IRQ_OWNERS
  pinmux.py           RM table 7-3/7-4 pin mux (SIGNAL_MUX, analog signals)
  clock.py            clock tree maths shared by sysctl.py and the database specs
  defaults.py         GENERATED: parameter defaults of the IP database
  signals.py          GENERATED: pin signals each parameter value claims
filters/              one module per peripheral type + helpers (Jinja filters)
templates/            csp_peripheral.{c,h}.j2 render every peripheral module
```

The IP database the UI shows (`csp/resources/database/ip/peripherals/StarPower/sp28038_*.yml`,
the clock tree and the chip summary) is generated from Python specs in
`csp/tools/database/sp28038/` by `csp/tools/database/build.py`.

## Adding / changing a peripheral

A peripheral type `X` (registered in `chipdata/device.py::PERIPHERALS` with its
`file`, `instances`, `define` and vendor `driver` sources) needs two files:

1. **Database spec** `csp/tools/database/sp28038/ip_<file>.py`

   ```python
   DEFINE = "sp28038_<file>"
   def build(ctx: Context) -> IP: ...
   ```

   Use the DSL of `csp/tools/database/ipdsl.py` (`IP`, `Enum`/`V`, `Int`,
   `Float`, `Bool`, `Str`, `T(en, zh)`, `eq`/`ne`/`AND`/`OR`, `Ref`). One IP
   describes every instance; expressions use `${IP_INSTANCE}` for the instance
   name (`configs.${IP_INSTANCE}.mode`). Rules:

   * `ip.activated(expr)` - the instance becomes part of `project.modules`
     (and gets code) when the expression is true. Without it the IP is always
     active.
   * `ip.modes([...])` - the first page (usually one `mode` enum).
     Enum values can carry `signals={"TX": PERIPHERAL}`: selecting the value
     assigns the pin signal `<instance>:TX` automatically (`ANALOG` for analog
     signals). Signal names must exist in `chipdata/pinmux.py`. Options of
     the configuration form can claim signals the same way (SPI `cs1`,
     MCAN `clkout`, ADC SOC channels, ...).
   * `ip.configurations([...], condition=...)` - the parameter form. Give every
     parameter a `group=` (`G_BASIC`, `G_CLOCK`, `G_INT`, `G_DMA`, ...) and a
     `description=` (tooltip); `enabled=` / `min=` / `max=` accept expressions.
   * Every parameter needs an English and Chinese text: `T("Baud rate", "波特率")`.
   * Repeated blocks (ADC SOCs, DMA channels, ...) are plain Python loops that
     add `soc0_channel`, `soc1_channel`, ...

   Then run `python csp/tools/database/build.py` (`--strict` to stop at the
   first broken spec). It validates everything against
   `csp/resources/database/schema/*.yml`, writes the yml files, adds the module
   to the chip summary module tree, adds the NVIC rows of the IRQs the
   instances own, and regenerates `chipdata/defaults.py` and `chipdata/signals.py`.

2. **Generator** `filters/<file>.py` with

   ```python
   def _model(project, summary=None) -> Model:
   ```

   returning a `filters.common.Model`:

   | field          | goes to                                                     |
   |----------------|-------------------------------------------------------------|
   | `includes`     | `#include` lines of `core/inc/csp_<file>.h`                 |
   | `defines`      | macros in the header                                        |
   | `declarations` | `extern` declarations / prototypes in the header            |
   | `globals`      | definitions at the top of `core/src/csp_<file>.c`           |
   | `functions`    | `Function(name, body, brief, static=..., signature=..., returns=...)` |
   | `init`         | body of `csp_<file>_init()` (called from `csp_main.c`)      |
   | `notes`        | comments in the source header                               |

   `m.call(Function("csp_spi1_init", body, static=True))` adds the function
   and calls it from `csp_<file>_init()`. Every void function gets a user code
   section automatically (`user_code=False` to disable it).

   Helpers (`filters/common.py`):

   * `cfg(project, "SPI1.baudrate")` - reads `configs.<path>` and falls back
     to the database default; `cfg_int`, `cfg_float`, `cfg_bool`,
     `enum_value(project, path, {"value": "C_TEXT"})`.
   * `instances(project, "SPI")` - active instances in chip order.
   * `clock_enable(instance)` - `csp_sysctl_enable_peripheral(...)` lines
     (`device.CLOCK_GATES`); call it unless the vendor `*_Init()` already
     ungates the clock.
   * `filters.sysctl.clock_hz(project, "core" | "bus" | "flash" | "lpo" | "xtal" | "SCI1")`.
   * `irq_enabled(project, "SPI1")` - vector enabled on the NVIC page.
     `irq_handler(model, "I2C1", body)` adds `I2C1_IRQHandler` (skipped for
     `irq.DRIVER_OWNED_IRQS`, which the vendor drivers define). Handlers should
     clear the flags and call a weak `csp_<instance>_..._callback()`. Vectors
     enabled in NVIC that no module handles get a stub in `csp_nvic.c`.
   * Raise `ConfigError("...")` for invalid user input: it becomes an `#error`
     in the generated file, so a bad configuration never builds silently.
   * Pins need no check of their own: `peripheral_model` reports every signal
     the configuration claims (`chipdata/signals.py`, evaluated with the same
     conditions as the UI pin allocation) that has no pin as
     `<instance>: no pin assigned to ...`. JTAG signals are exempt (the debug
     pins reset to JTAG).

   C conventions: C99, `U` suffix on unsigned literals, no warnings with
   `-Wall`, vendor driver API (`std_drivers/src/*.h`) where it works, register
   access through `sp28038.h` names where the driver is wrong or missing (add a
   comment explaining why).

## Testing

```sh
# database
python csp/tools/database/build.py --check

# server tests (generation + arm-none-eabi-gcc build when ARM_GCC_BIN / PATH has it)
cd csp/server && python test.py

# one project, by hand
cd csp/server && python tests/tc_configuration/sp28038_harness.py project.json out_dir --build
```

`project.json` is a `.csp` style document (`modules`, `configs`, `gen`).
`sp28038_harness.py --build` compiles every generated and vendor source with
`-Wall` and links the ELF, so the generated code is checked against the real
vendor headers.
