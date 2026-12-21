"""SP28038 device facts: memory map, clock limits and the peripheral registry."""

from __future__ import annotations

from dataclasses import dataclass, field

# RM chapter 3: 256 KB program flash, 1 KB data flash, 5 KB boot flash, 32 KB SRAM.
MEMORY = {
    "flash": {"addr": 0x08000000, "size": 0x00040000},
    "dflash": {"addr": 0x0C000000, "size": 0x00000800},
    "ram": {"addr": 0x20000000, "size": 0x00008000},
}
VECTOR_TABLE_SIZE = 0x400  # 16 core + 114 external vectors, padded to the VTOR alignment

# RM 4.2.3 / 4.5.2 clock limits (MPW silicon; sysctl.c rejects > 140 MHz core).
CLOCK_LIMITS = {
    "intosc_hz": 8_000_000,
    "intosc30k_hz": 30_000,
    "lpo_hz": 1_000,
    "xtal_min_hz": 4_000_000,
    "xtal_max_hz": 16_000_000,
    "pll_ref_min_hz": 4_000_000,  # clkin / REFDIV
    "pll_ref_max_hz": 16_000_000,
    "pllsysclk_max_hz": 500_000_000,
    "core_max_hz": 140_000_000,
    "bus_max_hz": 60_000_000,
    "flash_max_hz": 60_000_000,
}


@dataclass(frozen=True)
class Peripheral:
    """One peripheral type and how the generator emits code for it.

    name       IP name used in the database (``name:`` of the IP yml)
    file       stem of the generated files: core/{inc,src}/csp_<file>.{h,c}
    instances  instance names as they appear in project.modules
    order      initialisation order inside csp_main.c (low first)
    group      module tree group in the chip summary
    define     IP yml file stem (resources/database/ip/peripherals/StarPower)
    driver     vendor driver sources needed in the build (std_drivers/src)
    """

    name: str
    file: str
    instances: tuple[str, ...]
    order: int
    group: str
    define: str
    driver: tuple[str, ...] = field(default_factory=tuple)
    always: bool = False  # generated even when not listed in project.modules


PERIPHERALS: tuple[Peripheral, ...] = (
    Peripheral("SYSCTL", "sysctl", ("SYSCTL",), 0, "System", "sp28038_sysctl", ("sysctl.c",), always=True),
    Peripheral("SYS", "sys", ("SYS",), 1, "System", "sp28038_sys", (), always=True),
    Peripheral("PWR", "pwr", ("PWR",), 2, "System", "sp28038_pwr", ("sysctl.c",)),
    Peripheral("GPIO", "gpio", ("GPIO",), 10, "System", "sp28038_gpio", ("gpio.c",), always=True),
    Peripheral("XBAR", "xbar", ("XBAR",), 11, "System", "sp28038_xbar", ("xbar.c",)),
    Peripheral("XINT", "xint", ("XINT1", "XINT2", "XINT3", "XINT4", "XINT5"), 12, "System", "sp28038_xint", ("gpio.c", "xbar.c")),
    Peripheral("DMA", "dma", ("DMA",), 20, "System", "sp28038_dma", ("dma.c", "dmamux.c")),
    Peripheral("CRC", "crc", ("CRC",), 30, "Computing", "sp28038_crc", ("crc.c",)),
    Peripheral("PTIM", "ptim", ("PTIM",), 40, "Timers", "sp28038_ptim", ("ptim.c",)),
    Peripheral("LPTIM", "lptim", ("LPTIM",), 41, "Timers", "sp28038_lptim", ("lptim.c",)),
    Peripheral("EPWM", "epwm", tuple(f"EPWM{i}" for i in range(1, 8)), 42, "Timers", "sp28038_epwm", ("epwm.c",)),
    Peripheral("ECAP", "ecap", ("ECAP1", "ECAP2", "ECAP3"), 43, "Timers", "sp28038_ecap", ("ecap.c",)),
    Peripheral("EQEP", "eqep", ("EQEP1", "EQEP2"), 44, "Timers", "sp28038_eqep", ("eqep.c",)),
    Peripheral("ADC", "adc", ("ADCA", "ADCB", "ADCC"), 50, "Analog", "sp28038_adc", ("adc.c",)),
    Peripheral("CMP", "cmp", ("CMP1", "CMP2"), 51, "Analog", "sp28038_cmp", ()),
    Peripheral("SCI", "sci", tuple(f"SCI{i}" for i in range(1, 7)), 60, "Connectivity", "sp28038_sci", ("sci.c",)),
    Peripheral("SPI", "spi", ("SPI1", "SPI2", "SPI3", "SPI4"), 61, "Connectivity", "sp28038_spi", ("spi.c",)),
    Peripheral("I2C", "i2c", ("I2C1", "I2C2"), 62, "Connectivity", "sp28038_i2c", ("i2c.c",)),
    Peripheral("MCAN", "mcan", ("MCAN1", "MCAN2"), 63, "Connectivity", "sp28038_mcan", ("mcan.c",)),
    Peripheral("DCC", "dcc", ("DCC1", "DCC2"), 70, "System", "sp28038_dcc", ("dcc.c",)),
    Peripheral("WWDT", "wwdt", ("WWDT",), 80, "System", "sp28038_wwdt", ("wwdt.c",)),
    Peripheral("EWM", "ewm", ("EWM",), 81, "System", "sp28038_ewm", ("ewm.c",)),
    Peripheral("NVIC", "nvic", ("NVIC",), 90, "System", "sp28038_nvic", (), always=True),
)


def by_name() -> dict[str, Peripheral]:
    return {p.name: p for p in PERIPHERALS}


def by_instance() -> dict[str, Peripheral]:
    return {instance: p for p in PERIPHERALS for instance in p.instances}


# Driver sources that every generated project compiles (startup support, clock,
# pin mux, debug console). Peripheral specific ones come from Peripheral.driver.
BASE_DRIVERS = ("sysctl.c", "gpio.c")


# SysCtl_enablePeripheral() gate of every instance (sysctl.h names; SCI1..3 are
# SCIA..C, SCI4..6 SCID..F, SPI1..4 SPIA..D, I2C1/2 I2CA/B, MCAN1/2 CANA/B).
CLOCK_GATES: dict[str, tuple[str, ...]] = {
    **{f"SCI{i}": (f"SYSCTL_PERIPH_CLK_SCI{'ABCDEF'[i - 1]}",) for i in range(1, 7)},
    **{f"SPI{i}": (f"SYSCTL_PERIPH_CLK_SPI{'ABCD'[i - 1]}",) for i in range(1, 5)},
    "I2C1": ("SYSCTL_PERIPH_CLK_I2CA",),
    "I2C2": ("SYSCTL_PERIPH_CLK_I2CB",),
    "MCAN1": ("SYSCTL_PERIPH_CLK_CANA",),
    "MCAN2": ("SYSCTL_PERIPH_CLK_CANB",),
    "ADCA": ("SYSCTL_PERIPH_CLK_ADCA",),
    "ADCB": ("SYSCTL_PERIPH_CLK_ADCB",),
    "ADCC": ("SYSCTL_PERIPH_CLK_ADCC",),
    "CMP1": ("SYSCTL_PERIPH_CLK_CMPSS1",),
    "CMP2": ("SYSCTL_PERIPH_CLK_CMPSS1",),
    **{f"EPWM{i}": (f"SYSCTL_PERIPH_CLK_EPWM{i}",) for i in range(1, 8)},
    **{f"ECAP{i}": (f"SYSCTL_PERIPH_CLK_ECAP{i}",) for i in range(1, 4)},
    "EQEP1": ("SYSCTL_PERIPH_CLK_EQEP1",),
    "EQEP2": ("SYSCTL_PERIPH_CLK_EQEP2",),
    "DMA": ("SYSCTL_PERIPH_CLK_DMA", "SYSCTL_PERIPH_CLK_DMAMUX"),
    "LPTIM": ("SYSCTL_PERIPH_CLK_LPTIM",),
    "PTIM": ("SYSCTL_PERIPH_CLK_PTIM",),
    "XBAR": ("SYSCTL_PERIPH_CLK_XBAR",),
    **{f"XINT{i}": ("SYSCTL_PERIPH_CLK_XINT", "SYSCTL_PERIPH_CLK_XBAR") for i in range(1, 6)},
    "CRC": ("SYSCTL_PERIPH_CLK_CRC",),
    "EWM": ("SYSCTL_PERIPH_CLK_EWM",),
    "GPIO": ("SYSCTL_PERIPH_CLK_GPIOA", "SYSCTL_PERIPH_CLK_GPIOB"),
}
