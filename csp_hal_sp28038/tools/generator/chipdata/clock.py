"""SP28038 clock tree model (RM 4.2 / 4.5.2).

Shared by the database build (clock tree yml + SYSCTL IP) and the code
generator (register values, derived frequencies for baud rate / prescaler
calculations). Node names are the SYSCTL IP parameter names.

    IOSC8M --+                                  +--> SYSDIV --> core/system clock
             |-- CLKSRCSEL -- PREDIV --+--------|                 (Cortex-M4, DMA, ADC SYSCLK)
    XTAL ----+   (OSCCLK)   (PREPLLCLK)|        |
                                       +-> PLL -+-- PLLCLKSEL -- SCGCLKSEL --> PLLSYSCLK --+--> BUSDIV --> bus clock
                                                               IOSC30K --/                 +--> FTFDIV --> flash clock
    PLLCLK = clkin * IMULT / (REFDIV * 2^ODIV), clkin / REFDIV in [4, 16] MHz
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from . import device

L = device.CLOCK_LIMITS

# parameter name -> default value (as stored in the project configs)
DEFAULTS: dict[str, Any] = {
    "xosc_mode": "off",  # off | crystal | external
    "xosc_startup_us": 2000,
    "iosc8m_freq": float(L["intosc_hz"]),
    "iosc30k_freq": float(L["intosc30k_hz"]),
    "lpo_freq": float(L["lpo_hz"]),
    "xtal_freq": 16_000_000.0,
    "clksrcsel": "IOSC8M",
    "prediv": "/1",
    "pll_refdiv": "/1",
    "pll_imult": "*30",
    "pll_odiv": "/2",
    "pllclksel": "PREPLLCLK",
    "scgclksel": "MAIN",
    "sysdiv": "/1",
    "busdiv": "/1",
    "ftfdiv": "/1",
    "clkout": "disable",  # disable | enable (CLKOUT pin, GPIO10)
    "clkoutsel": "IOSC8M",
    "flash_rdcycle": "auto",
    **{f"sci{i}clksrc": "BUS" for i in range(1, 7)},
    "wwdt_clksrc": "LPO",  # RM 4.2.5.2: WWDT_STCTRLH[CLKSRC]
    "lptim_clksrc": "LPO",  # RM 4.2.5.4: LPTIM_PSR[PCS]
    "porta_filtclk": "BUS",  # RM 4.2.5.3: PORTA_DFCR[CS]
    "portb_filtclk": "BUS",  # RM 4.2.5.3: PORTB_DFCR[CS]
}

WWDT_CLOCK_SOURCES = ("LPO", "BUS")
LPTIM_CLOCK_SOURCES = ("LPO", "IOSC30K", "IOSC8M", "XOSC")
PORT_FILTER_CLOCK_SOURCES = {"BUS": 0, "LPO": 1}  # PORTx_DFCR[CS] encoding

SCI_CLOCK_SOURCES = {  # SCICLKSEL.SCIxCLKSRC encoding
    "BUS": 0,
    "IOSC8M": 1,
    "XOSC": 2,
    "BUS_UNGATED": 3,
}
CLKOUT_SOURCES = {"LPO": 3, "IOSC30K": 5, "IOSC8M": 6}  # CLKOUTSEL.CLKOUTSEL encoding
XOSC_MODES = {"crystal": 0, "external": 1}  # XOSCBYPASS bit 0


def _div(text: Any, prefix: str = "/") -> int:
    text = str(text)
    if not text.startswith(prefix):
        raise ValueError(f"expected '{prefix}<n>', got {text!r}")
    return int(text[len(prefix):])


@dataclass
class Clocks:
    """Derived frequencies (Hz) and register field values."""

    xosc_on: bool
    xtal: float
    oscclk: float
    preplclk: float
    pll_clkin: float
    pllclk: float
    pllsysclk: float
    core: float
    bus: float
    flash: float
    lpo: float
    iosc30k: float
    iosc8m: float
    sci: dict[str, float] = field(default_factory=dict)
    clkout: float = 0.0
    wwdt: float = 0.0  # WWDT counter clock (RM 4.2.5.2)
    lptim: float = 0.0  # LPTIM prescaler clock (RM 4.2.5.4), 0 when the source is off
    mcan: float = 0.0  # CAN bit clock = SOSC_CLK (RM 4.2.1.1, fig. 4-1)
    adc: float = 0.0  # ADC SYSCLK (RM 14.2.1)
    port_filter: dict[str, float] = field(default_factory=dict)  # 'A'/'B' -> digital filter clock (RM 4.2.5.3)
    # register fields
    prediv: int = 0  # PREPLLDIV.SDIV (divider - 1)
    refdiv: int = 1  # PLLCFG.REFDIV (divider)
    imult: int = 2  # PLLCFG.IMULT
    odiv: int = 0  # PLLCFG.ODIV (log2 divider)
    sysdiv: int = 0  # CLKDIV.SYSDIV (divider - 1)
    busdiv: int = 0
    ftfdiv: int = 0
    use_xtal: bool = False
    use_pll: bool = False
    use_30k: bool = False
    rdcycle: int = 1
    errors: list[str] = field(default_factory=list)


def compute(get: Callable[[str], Any]) -> Clocks:
    """``get(name)`` returns the SYSCTL parameter value (or None for the default)."""

    def value(name: str) -> Any:
        v = get(name)
        return DEFAULTS[name] if v is None else v

    errors: list[str] = []
    iosc8m = float(L["intosc_hz"])
    iosc30k = float(L["intosc30k_hz"])
    lpo = float(L["lpo_hz"])
    xosc_mode = str(value("xosc_mode"))
    xosc_on = xosc_mode in XOSC_MODES
    xtal = float(value("xtal_freq")) if xosc_on else 0.0
    if xosc_on and not (L["xtal_min_hz"] <= xtal <= L["xtal_max_hz"]):
        errors.append(f"external oscillator {xtal:g} Hz is outside 4..16 MHz")

    use_xtal = value("clksrcsel") == "XTAL"
    if use_xtal and not xosc_on:
        errors.append("CLKSRCSEL selects XTAL but the external oscillator is disabled")
    oscclk = xtal if use_xtal else iosc8m

    prediv = _div(value("prediv"))
    refdiv = _div(value("pll_refdiv"))
    imult = _div(value("pll_imult"), "*")
    odiv_div = _div(value("pll_odiv"))
    if not 1 <= prediv <= 32:
        errors.append(f"PREPLLDIV /{prediv} out of range")
    if not 1 <= refdiv <= 63:
        errors.append(f"PLL REFDIV /{refdiv} out of range")
    if not 2 <= imult <= 255:
        errors.append(f"PLL IMULT *{imult} out of range")
    if odiv_div not in (1, 2, 4, 8):
        errors.append(f"PLL ODIV /{odiv_div} invalid")
    preplclk = oscclk / prediv
    pll_clkin = preplclk / refdiv
    pllclk = preplclk * imult / (refdiv * odiv_div)

    use_pll = value("pllclksel") == "PLLCLK"
    use_30k = value("scgclksel") == "IOSC30K"
    if use_pll and not (L["pll_ref_min_hz"] <= pll_clkin <= L["pll_ref_max_hz"]):
        errors.append(f"PLL input clock {pll_clkin:g} Hz (PREPLLCLK/REFDIV) must be within 4..16 MHz")
    main = pllclk if use_pll else preplclk
    pllsysclk = iosc30k if use_30k else main
    if pllsysclk > L["pllsysclk_max_hz"]:
        errors.append(f"PLLSYSCLK {pllsysclk:g} Hz exceeds 500 MHz")

    sysdiv = _div(value("sysdiv"))
    busdiv = _div(value("busdiv"))
    ftfdiv = _div(value("ftfdiv"))
    core = pllsysclk / sysdiv
    bus = pllsysclk / busdiv
    flash = pllsysclk / ftfdiv
    if core > L["core_max_hz"]:
        errors.append(f"core clock {core:g} Hz exceeds {L['core_max_hz']:g} Hz")
    if bus > L["bus_max_hz"]:
        errors.append(f"bus clock {bus:g} Hz exceeds {L['bus_max_hz']:g} Hz")
    if flash > L["flash_max_hz"]:
        errors.append(f"flash clock {flash:g} Hz exceeds {L['flash_max_hz']:g} Hz")
    # RM table 4-4: bus/flash clocks are integer fractions of (and not faster than) the core clock
    if busdiv % sysdiv:
        errors.append(f"bus divider /{busdiv} must be a multiple of the core divider /{sysdiv}")
    if ftfdiv % sysdiv:
        errors.append(f"flash divider /{ftfdiv} must be a multiple of the core divider /{sysdiv}")

    sci: dict[str, float] = {}
    for i in range(1, 7):
        src = value(f"sci{i}clksrc")
        if src in ("BUS", "BUS_UNGATED"):
            sci[f"SCI{i}"] = bus
        elif src == "IOSC8M":
            sci[f"SCI{i}"] = iosc8m
        else:
            sci[f"SCI{i}"] = xtal
            if not xosc_on:
                errors.append(f"SCI{i} clock source XOSC needs the external oscillator")

    clkout = 0.0
    if value("clkout") == "enable":
        clkout = {"LPO": lpo, "IOSC30K": iosc30k, "IOSC8M": iosc8m}[str(value("clkoutsel"))]

    wwdt = lpo if str(value("wwdt_clksrc")) == "LPO" else bus
    lptim = {"LPO": lpo, "IOSC30K": iosc30k, "IOSC8M": iosc8m, "XOSC": xtal}.get(str(value("lptim_clksrc")), 0.0)
    port_filter = {port: (lpo if str(value(f"port{port.lower()}_filtclk")) == "LPO" else bus) for port in ("A", "B")}

    rdcycle_cfg = str(value("flash_rdcycle"))
    if rdcycle_cfg == "auto":
        # vendor formula (sysctl.c): flash reads run at <= 33 MHz
        rdcycle = min(3, int(3 * flash) // 100_000_000 + 1)
    else:
        rdcycle = int(rdcycle_cfg)

    return Clocks(
        xosc_on=xosc_on,
        xtal=xtal,
        oscclk=oscclk,
        preplclk=preplclk,
        pll_clkin=pll_clkin,
        pllclk=pllclk,
        pllsysclk=pllsysclk,
        core=core,
        bus=bus,
        flash=flash,
        lpo=lpo,
        iosc30k=iosc30k,
        iosc8m=iosc8m,
        sci=sci,
        clkout=clkout,
        wwdt=wwdt,
        lptim=lptim,
        mcan=xtal,
        adc=core,
        port_filter=port_filter,
        prediv=prediv - 1,
        refdiv=refdiv,
        imult=imult,
        odiv={1: 0, 2: 1, 4: 2, 8: 3}.get(odiv_div, 0),
        sysdiv=sysdiv - 1,
        busdiv=busdiv - 1,
        ftfdiv=ftfdiv - 1,
        use_xtal=use_xtal,
        use_pll=use_pll,
        use_30k=use_30k,
        rdcycle=rdcycle,
        errors=errors,
    )


# Reset state (RM 4.5.2.1: SYSDIV=/2, BUSDIV=/2, FTFDIV=/3, IOSC8M, no PLL).
RESET_CORE_HZ = L["intosc_hz"] // 2
