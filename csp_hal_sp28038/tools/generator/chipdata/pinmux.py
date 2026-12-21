"""SP28038 pin multiplexing and LQFP80 pinout.

Sources (SP28038RM.pdf, MPW Draft 0.8):
  * Table 7-3  digital pin signal multiplexing (PORTx_PCRn[MUX] 0..7)
  * Table 7-4  mixed analog/digital pin multiplexing (GPIO46..GPIO59)
  * Table 13-1 analog pins of the 80-pin package
  * Figure 15-1 comparator pins

Signals use the CSP convention ``INSTANCE:SIGNAL`` (for example ``SCI1:TX``) so
that IP definitions can request them with ``${IP_INSTANCE}:TX``.

Known differences between the manual and the vendor ``pin_map.h`` are listed in
``PIN_MAP_H_DIFFERENCES``; the generator uses the manual and therefore encodes
pin configurations itself (see ``pin_config_value``) instead of relying on
``pin_map.h`` macros.
"""

from __future__ import annotations

# --------------------------------------------------------------------------
# Raw transcription of table 7-3 / 7-4: gpio -> {mux: manual signal name}.
# Mux 0 is the reset default. Greyed-out cells of the manual (EPWMSYNCIN on
# GPIO6) are omitted because they are not available on this silicon.
# --------------------------------------------------------------------------
DIGITAL_MUX: dict[int, dict[int, str]] = {
    0: {0: "GPIO0", 1: "EPWM1_A", 2: "LPTIM_3"},
    1: {0: "GPIO1", 1: "EPWM1_B", 2: "LPTIM_2", 4: "OUTPUTXBAR1"},
    2: {0: "GPIO2", 1: "EPWM2_A", 2: "LPTIM_1"},
    3: {0: "GPIO3", 1: "EPWM2_B", 2: "SPI1_SIN", 3: "SPI1_SOUT"},
    4: {0: "GPIO4", 1: "EPWM3_A", 2: "LPTIM_0"},
    5: {0: "GPIO5", 1: "EPWM3_B"},
    6: {0: "GPIO6", 1: "EPWM4_A", 3: "SYNCOUT", 4: "OUTPUTXBAR2"},
    7: {0: "GPIO7", 1: "EPWM4_B", 2: "SCI1_RX"},
    8: {0: "GPIO8", 1: "EPWM5_A", 3: "ADCSOCAO"},
    9: {0: "GPIO9", 1: "EPWM5_B", 2: "SCI1_TX"},
    10: {0: "GPIO10", 1: "EPWM6_A", 3: "ADCSOCBO", 4: "CLKOUT"},
    11: {0: "GPIO11", 1: "EPWM6_B", 2: "SCI2_RX"},
    12: {0: "GPIO12", 2: "SCI2_TX", 3: "SPI2_SIN", 4: "OUTPUTXBAR3", 5: "SPI2_SOUT"},
    13: {0: "GPIO13", 1: "MCAN1_CLK", 2: "MCAN2_TX0", 3: "SPI2_SOUT", 4: "OUTPUTXBAR4", 5: "SPI2_SIN"},
    14: {0: "GPIO14", 2: "SCI3_TX", 3: "SPI2_CLK", 4: "OUTPUTXBAR5"},
    15: {0: "GPIO15", 2: "SCI3_RX", 3: "SPI2_CS0", 4: "OUTPUTXBAR6", 5: "SPI1_CS0"},
    16: {0: "GPIO16", 1: "SPI1_SIN", 2: "SPI1_SOUT", 4: "OUTPUTXBAR7", 5: "SCI1_RX"},
    17: {0: "GPIO17", 1: "SPI1_SOUT", 2: "SPI1_SIN", 4: "OUTPUTXBAR8", 5: "SCI1_TX"},
    18: {0: "GPIO18", 1: "SPI1_CLK", 2: "MCAN1_CLK", 3: "XCLKOUT", 5: "SYNCOUT"},
    19: {0: "GPIO19", 1: "XCLKIN", 2: "SPI1_CS0", 3: "SCI4_RX"},
    20: {0: "GPIO20", 1: "EQEP1A", 4: "OUTPUTXBAR1"},
    21: {0: "GPIO21", 1: "EQEP1B", 2: "COMP1OUT2", 4: "OUTPUTXBAR2"},
    22: {0: "GPIO22", 1: "EQEP1S", 3: "SCI5_TX", 5: "SPI1_CS1"},
    23: {0: "GPIO23", 1: "EQEP1I", 3: "SCI5_RX", 5: "SPI1_CS2"},
    24: {0: "GPIO24", 2: "SPI2_SOUT", 3: "SPI2_SIN", 5: "EWM_IN"},
    25: {0: "GPIO25", 2: "SPI2_SIN", 3: "SPI2_SOUT", 4: "SCI1_CTS", 5: "SCI4_CTS"},
    26: {0: "GPIO26", 3: "SPI2_CLK", 4: "SCI1_RTS", 5: "SCI4_RTS"},
    27: {0: "GPIO27", 3: "SPI2_CS0", 4: "I2C1_DAT"},
    28: {0: "GPIO28", 1: "SCI6_RX", 2: "I2C2_DAT", 4: "OUTPUTXBAR3"},
    29: {0: "GPIO29", 1: "SCI6_TX", 2: "I2C2_CLK", 4: "OUTPUTXBAR4", 5: "SPI4_SIN"},
    30: {0: "GPIO30", 1: "MCAN1_RX", 3: "SD2_C4", 5: "SPI4_SOUT"},
    31: {0: "GPIO31", 1: "MCAN1_TX0", 3: "SD2_D4", 5: "SPI4_CLK"},
    32: {0: "GPIO32", 1: "I2C1_DAT", 3: "ADCSOCAO", 4: "OUTPUTXBAR5", 5: "SPI4_CS"},
    33: {0: "GPIO33", 1: "I2C1_CLK", 2: "SYNCOUT", 3: "ADCSOCBO", 4: "OUTPUTXBAR6", 5: "SCI2_CTS"},
    34: {0: "GPIO34", 2: "MCAN1_TX1", 4: "OUTPUTXBAR7", 5: "SCI2_RTS"},
    # JTAG pins: mux 0 is the debug function, the GPIO lives on mux 1.
    35: {0: "TDI", 1: "GPIO35", 2: "SPI3_SOUT", 3: "SPI3_SIN", 4: "OUTPUTXBAR3"},
    36: {0: "TMS", 1: "GPIO36", 5: "SPI1_CS3"},
    37: {0: "TDO", 1: "GPIO37", 2: "SPI3_SIN", 3: "SPI3_SOUT", 4: "OUTPUTXBAR4", 5: "SYNCOUT"},
    38: {0: "TCK", 1: "GPIO38", 4: "OUTPUTXBAR8"},
    39: {0: "GPIO39", 2: "SPI3_CS0", 3: "SD2_C2", 4: "I2C1_CLK", 5: "EWM_OUT_b"},
    40: {0: "GPIO40", 1: "EPWM7_A", 3: "SD2_D2", 4: "EQEP2S", 5: "SPI1_SIN"},
    41: {0: "GPIO41", 1: "EPWM7_B", 3: "SD2_C3", 4: "EQEP2I", 5: "SPI1_SOUT"},
    42: {0: "GPIO42", 1: "COMP1OUT1", 2: "MCAN2_TX0", 3: "SD2_D3", 4: "OUTPUTXBAR1", 5: "SPI1_CLK"},
    43: {0: "GPIO43", 1: "COMP1OUT2", 2: "MCAN2_RX", 4: "OUTPUTXBAR2", 5: "SPI1_CS0"},
    44: {0: "GPIO44", 2: "SPI3_CLK", 4: "EQEP2B", 5: "SCI3_RTS"},
    45: {0: "GPIO45", 1: "TRST", 4: "EQEP2A", 5: "SCI3_CTS"},
    # Table 7-4: AGPIO, digital part (mux 0/1).
    46: {0: "GPIO46", 1: "SD1_D1"},
    47: {0: "GPIO47", 1: "MCAN2_CLK"},
    48: {0: "GPIO48"},
    49: {0: "GPIO49", 1: "SD1_D2"},
    50: {0: "GPIO50"},
    51: {0: "GPIO51", 1: "SD1_C2"},
    52: {0: "GPIO52", 1: "SD1_D3"},
    53: {0: "GPIO53", 1: "SD1_C3"},
    54: {0: "GPIO54", 1: "SD1_D4"},
    55: {0: "GPIO55"},
    56: {0: "GPIO56", 1: "SD1_C4"},
    57: {0: "GPIO57"},
    58: {0: "GPIO58", 1: "SD2_C1"},
    59: {0: "GPIO59", 1: "SD2_D1"},
}

# Table 7-4 / 13-1 / figure 15-1: analog functions of the AGPIO pins. These are
# not selected through PCR[MUX]; the pin only has to stay a digital-input-less
# GPIO (mux 0, IE = 0, no pulls). "MCAN2_TX1" in table 7-4 ("function 3" of
# GPIO46) is a digital alternate function that the manual misplaced; it is not
# offered because the table gives no mux slot for it.
ANALOG_FUNCTIONS: dict[int, list[str]] = {
    46: ["ADCINA6", "ADCINC14"],
    47: ["ADCINA5", "ADCINC13"],
    48: ["ADCINA4", "ADCINC12", "COMP2A"],
    49: ["ADCINA3", "ADCINC11"],
    50: ["ADCINA2", "ADCINC10", "COMP1A"],
    51: ["ADCINA1", "ADCINC9"],
    52: ["ADCINA0", "ADCINC8"],
    53: ["ADCINB6", "ADCINC6"],
    54: ["ADCINB5", "ADCINC5"],
    55: ["ADCINB4", "ADCINC4", "COMP2B"],
    56: ["ADCINB3", "ADCINC3"],
    57: ["ADCINB2", "ADCINC2", "COMP1B"],
    58: ["ADCINB1", "ADCINC1"],
    59: ["ADCINB0", "ADCINC0"],
}

# Pure analog pins (no GPIO): "ADCINA7 and ADCINB7 are analog-only pins shared
# with ADCINC15 and ADCINC7".
ANALOG_ONLY_PINS: dict[str, list[str]] = {
    "ADCINA7": ["ADCINA7", "ADCINC15"],
    "ADCINB7": ["ADCINB7", "ADCINC7"],
}

# --------------------------------------------------------------------------
# LQFP80 pinout. Positions 23..30 follow table 13-1 of the manual (ADCINB7 on
# pin 23, GPIO53..GPIO59 on pins 24..30); the previous database had that group
# mirrored. Please confirm against the datasheet of the production package.
# --------------------------------------------------------------------------
LQFP80: list[tuple[int, str, str]] = [
    (1, "GPIO22", "I/O"), (2, "GPIO32", "I/O"), (3, "GPIO33", "I/O"), (4, "GPIO23", "I/O"),
    (5, "GPIO42", "I/O"), (6, "GPIO43", "I/O"), (7, "VDD1", "power"), (8, "VSS1", "power"),
    (9, "XRS", "reset"), (10, "GPIO45", "I/O"), (11, "ADCINA7", "monoIO"), (12, "GPIO46", "I/O"),
    (13, "GPIO47", "I/O"), (14, "GPIO48", "I/O"), (15, "GPIO49", "I/O"), (16, "GPIO50", "I/O"),
    (17, "GPIO51", "I/O"), (18, "GPIO52", "I/O"), (19, "VREFHI", "power"), (20, "VDDA", "power"),
    (21, "VSSA", "power"), (22, "VREFLO", "power"), (23, "ADCINB7", "monoIO"), (24, "GPIO53", "I/O"),
    (25, "GPIO54", "I/O"), (26, "GPIO55", "I/O"), (27, "GPIO56", "I/O"), (28, "GPIO57", "I/O"),
    (29, "GPIO58", "I/O"), (30, "GPIO59", "I/O"), (31, "GPIO27", "I/O"), (32, "GPIO31", "I/O"),
    (33, "GPIO30", "I/O"), (34, "GPIO29", "I/O"), (35, "VSS2", "power"), (36, "VDDIO1", "power"),
    (37, "GPIO26", "I/O"), (38, "TEST", "nc"), (39, "GPIO9", "I/O"), (40, "GPIO28", "I/O"),
    (41, "GPIO18", "I/O"), (42, "GPIO17", "I/O"), (43, "GPIO8", "I/O"), (44, "GPIO25", "I/O"),
    (45, "GPIO44", "I/O"), (46, "GPIO16", "I/O"), (47, "GPIO12", "I/O"), (48, "GPIO41", "I/O"),
    (49, "GPIO6", "I/O"), (50, "GPIO7", "I/O"), (51, "X2", "power"), (52, "X1", "power"),
    (53, "VSS3", "power"), (54, "VDD2", "power"), (55, "GPIO19", "I/O"), (56, "GPIO39", "I/O"),
    (57, "GPIO38", "I/O"), (58, "GPIO37", "I/O"), (59, "GPIO35", "I/O"), (60, "GPIO36", "I/O"),
    (61, "GPIO11", "I/O"), (62, "GPIO5", "I/O"), (63, "GPIO4", "I/O"), (64, "GPIO40", "I/O"),
    (65, "GPIO10", "I/O"), (66, "GPIO3", "I/O"), (67, "GPIO2", "I/O"), (68, "GPIO1", "I/O"),
    (69, "GPIO0", "I/O"), (70, "VDDIO2", "power"), (71, "VSS4", "power"), (72, "VDD3", "power"),
    (73, "VREGENZ", "power"), (74, "GPIO34", "I/O"), (75, "GPIO15", "I/O"), (76, "GPIO13", "I/O"),
    (77, "GPIO14", "I/O"), (78, "GPIO20", "I/O"), (79, "GPIO21", "I/O"), (80, "GPIO24", "I/O"),
]


def _canonical(name: str) -> str | None:
    """Translate a manual signal name to ``INSTANCE:SIGNAL``. GPIO entries return None."""
    import re

    if re.fullmatch(r"GPIO\d+", name):
        return None
    fixed = {
        "SYNCOUT": "SYSCTL:SYNCOUT",
        "ADCSOCAO": "SYSCTL:ADCSOCAO",
        "ADCSOCBO": "SYSCTL:ADCSOCBO",
        "CLKOUT": "SYSCTL:CLKOUT",
        "XCLKOUT": "SYSCTL:XCLKOUT",
        "XCLKIN": "SYSCTL:XCLKIN",
        "EWM_IN": "EWM:IN",
        "EWM_OUT_b": "EWM:OUT_B",
        "COMP1OUT1": "CMP1:OUT",
        "COMP1OUT2": "CMP2:OUT",
        "COMP1A": "CMP1:INP",
        "COMP1B": "CMP1:INN",
        "COMP2A": "CMP2:INP",
        "COMP2B": "CMP2:INN",
        "TDI": "JTAG:TDI",
        "TMS": "JTAG:TMS",
        "TDO": "JTAG:TDO",
        "TCK": "JTAG:TCK",
        "TRST": "JTAG:TRST",
    }
    if name in fixed:
        return fixed[name]
    patterns = [
        (r"EPWM(\d)_([AB])", r"EPWM\1:\2"),
        (r"LPTIM_(\d)", r"LPTIM:ALT\1"),
        (r"SPI(\d)_CS", r"SPI\1:CS0"),
        (r"SPI(\d)_(\w+)", r"SPI\1:\2"),
        (r"SCI(\d)_(\w+)", r"SCI\1:\2"),
        (r"MCAN(\d)_(\w+)", r"MCAN\1:\2"),
        (r"EQEP(\d)([ABSI])", r"EQEP\1:\2"),
        (r"I2C(\d)_DAT", r"I2C\1:SDA"),
        (r"I2C(\d)_CLK", r"I2C\1:SCL"),
        (r"OUTPUTXBAR(\d)", r"OUTPUTXBAR:OUT\1"),
        (r"SD(\d)_([DC]\d)", r"SDFM\1:\2"),
        (r"ADCIN([ABC])(\d+)", r"ADC\1:IN\2"),
    ]
    for pattern, replacement in patterns:
        if re.fullmatch(pattern, name):
            return re.sub(pattern, replacement, name)
    raise ValueError(f"no canonical name for manual signal {name!r}")


def gpio_number(pin_name: str) -> int | None:
    if pin_name.startswith("GPIO") and pin_name[4:].isdigit():
        return int(pin_name[4:])
    return None


def gpio_mux(gpio: int) -> int:
    """Mux slot that selects plain GPIO for ``gpio`` (1 on the JTAG pins, else 0)."""
    for mux, name in DIGITAL_MUX[gpio].items():
        if name == f"GPIO{gpio}":
            return mux
    raise KeyError(gpio)


def signal_mux_table() -> dict[int, dict[str, int]]:
    """gpio -> {canonical signal: mux} for the digital alternate functions."""
    table: dict[int, dict[str, int]] = {}
    for gpio, entries in DIGITAL_MUX.items():
        table[gpio] = {}
        for mux, name in entries.items():
            signal = _canonical(name)
            if signal is not None:
                table[gpio][signal] = mux
    return table


SIGNAL_MUX = signal_mux_table()


def analog_signals(gpio_or_pin: int | str) -> list[str]:
    if isinstance(gpio_or_pin, str):
        names = ANALOG_ONLY_PINS.get(gpio_or_pin, [])
    else:
        names = ANALOG_FUNCTIONS.get(gpio_or_pin, [])
    return [_canonical(name) for name in names]  # type: ignore[misc]


def pin_signals(pin_name: str) -> list[str]:
    """All signals of a package pin, digital ones first (in mux order)."""
    gpio = gpio_number(pin_name)
    if gpio is None:
        return analog_signals(pin_name)
    digital = sorted(SIGNAL_MUX[gpio].items(), key=lambda item: item[1])
    return [signal for signal, _mux in digital] + analog_signals(gpio)


def is_analog_signal(signal: str) -> bool:
    instance, _, name = signal.partition(":")
    return instance in ("ADCA", "ADCB", "ADCC") or (instance in ("CMP1", "CMP2") and name in ("INP", "INN"))


def analog_pads(signal: str) -> list[str]:
    """Package pins that carry the analog signal ``signal`` (e.g. ADCA:IN6)."""
    pads = [f"GPIO{gpio}" for gpio in ANALOG_FUNCTIONS if signal in analog_signals(gpio)]
    pads += [name for name in ANALOG_ONLY_PINS if signal in analog_signals(name)]
    return pads


def analog_signal_available(signal: str, pins: dict) -> bool:
    """Whether ``signal`` reaches the converter with the pin functions ``pins`` (configs.pins).

    The analog inputs of one pad work at the same time (RM 13.1.2): a pad
    assigned to another analog function of the same pad (COMP1A while ADCA
    converts ADCINA2) or to GPIO:Analog provides the signal too.
    """
    for pad in analog_pads(signal):
        function = (pins.get(pad) or {}).get("function") or ""
        if function == signal or function == "GPIO:Analog" or (function and is_analog_signal(function)):
            return True
    return False


def pin_config_value(gpio: int, mux: int) -> int:
    """Value accepted by GPIO_setPinConfig(): pin in bits 31..24, mux in 23..16."""
    return (gpio << 24) | (mux << 16)


# Differences found while cross-checking libraries/std_drivers/src/pin_map.h
# against the manual. They are informational; the generator follows the manual.
PIN_MAP_H_DIFFERENCES = """\
pin_map.h lists functions that the manual does not (e.g. GPIO5 SPI1_SOUT/SIN,
GPIO12 MCAN1_TX1/EPWM7_A, GPIO18 SCI4_TX, GPIO20 COMP1_OUT/EPWM7_B, COMP3_*,
I2C3_*, SCI4 on GPIO28/29), lacks some (GPIO13 MCAN1_CLK, GPIO18 MCAN1_CLK,
GPIO24 SPI2_SOUT/SIN, GPIO25/26 SPI2/SCI1 flow control, GPIO33 SYNCOUT, GPIO37
SYNCOUT, GPIO47 MCAN2_CLK) and contains malformed values for the analog pins
(e.g. GPIO_48_ADCINA4 = 0x30700000U).
"""
