"""SP28038 external interrupts (CMSIS IRQn numbers, sp28038.h / RM table 2-x)."""

# (IRQn, name, description). Handler symbol: f"{name}_IRQHandler".
IRQS: list[tuple[int, str, str]] = [
    (0, "DMA0", "DMA Channel 0 Transfer Complete"),
    (1, "DMA1", "DMA Channel 1 Transfer Complete"),
    (2, "DMA2", "DMA Channel 2 Transfer Complete"),
    (3, "DMA3", "DMA Channel 3 Transfer Complete"),
    (4, "DMA4", "DMA Channel 4 Transfer Complete"),
    (5, "DMA5", "DMA Channel 5 Transfer Complete"),
    (6, "DMA6", "DMA Channel 6 Transfer Complete"),
    (7, "DMA7", "DMA Channel 7 Transfer Complete"),
    (8, "DMA8", "DMA Channel 8 Transfer Complete"),
    (9, "DMA9", "DMA Channel 9 Transfer Complete"),
    (10, "DMA10", "DMA Channel 10 Transfer Complete"),
    (11, "DMA11", "DMA Channel 11 Transfer Complete"),
    (12, "DMA12", "DMA Channel 12 Transfer Complete"),
    (13, "DMA13", "DMA Channel 13 Transfer Complete"),
    (14, "DMA14", "DMA Channel 14 Transfer Complete"),
    (15, "DMA15", "DMA Channel 15 Transfer Complete"),
    (16, "DMA_Error", "DMA Error Interrupt"),
    (21, "WWDT_EWM", "WWDT, EWM Interrupt"),
    (24, "I2C1", "I2C 1 interrupt"),
    (25, "I2C2", "I2C 2 interrupt"),
    (26, "SPI1", "SPI 1 interrupt"),
    (27, "SPI2", "SPI 2 interrupt"),
    (28, "SPI3", "SPI 3 interrupt"),
    (29, "SPI4", "SPI 4 interrupt"),
    (30, "SCI1", "SCI 1 interrupt"),
    (31, "SCI2", "SCI 2 interrupt"),
    (32, "SCI3", "SCI 3 interrupt"),
    (33, "SCI4", "SCI 4 interrupt"),
    (34, "SCI5", "SCI 5 interrupt"),
    (35, "SCI6", "SCI 6 interrupt"),
    (36, "ADCA_INT1", "ADC 1 interrupt 1"),
    (37, "ADCA_INT2", "ADC 1 interrupt 2"),
    (38, "ADCA_INT3", "ADC 1 interrupt 3"),
    (39, "ADCA_INT4", "ADC 1 interrupt 4"),
    (40, "ADCA_EVT", "ADC 1 event interrupt"),
    (41, "ADCB_INT1", "ADC 2 interrupt 1"),
    (42, "ADCB_INT2", "ADC 2 interrupt 2"),
    (43, "ADCB_INT3", "ADC 2 interrupt 3"),
    (44, "ADCB_INT4", "ADC 2 interrupt 4"),
    (45, "ADCB_EVT", "ADC 2 event interrupt"),
    (46, "ADCC_INT1", "ADC 3 interrupt 1"),
    (47, "ADCC_INT2", "ADC 3 interrupt 2"),
    (48, "ADCC_INT3", "ADC 3 interrupt 3"),
    (49, "ADCC_INT4", "ADC 3 interrupt 4"),
    (50, "ADCC_EVT", "ADC 3 event interrupt"),
    (51, "CMP1", "Comparator interrupt 1"),
    (52, "CMP2", "Comparator interrupt 2"),
    (53, "VDT1", "Voltage Detect 1 interrupt"),
    (54, "VDT2", "Voltage Detect 2 interrupt"),
    (55, "MCAN1", "CAN 1 interrupt"),
    (56, "MCAN2", "CAN 2 interrupt"),
    (57, "EPWM1", "EPWM 1 interrupt"),
    (58, "EPWM2", "EPWM 2 interrupt"),
    (59, "EPWM3", "EPWM 3 interrupt"),
    (60, "EPWM4", "EPWM 4 interrupt"),
    (61, "EPWM5", "EPWM 5 interrupt"),
    (62, "EPWM6", "EPWM 6 interrupt"),
    (63, "EPWM7", "EPWM 7 interrupt"),
    (65, "EPWM1_TZ", "EPWM 1 Trip Zone interrupt"),
    (66, "EPWM2_TZ", "EPWM 2 Trip Zone interrupt"),
    (67, "EPWM3_TZ", "EPWM 3 Trip Zone interrupt"),
    (68, "EPWM4_TZ", "EPWM 4 Trip Zone interrupt"),
    (69, "EPWM5_TZ", "EPWM 5 Trip Zone interrupt"),
    (70, "EPWM6_TZ", "EPWM 6 Trip Zone interrupt"),
    (71, "EPWM7_TZ", "EPWM 7 Trip Zone interrupt"),
    (73, "XINT1", "XINT 1 interrupt"),
    (74, "XINT2", "XINT 2 interrupt"),
    (75, "XINT3", "XINT 3 interrupt"),
    (76, "XINT4", "XINT 4 interrupt"),
    (77, "XINT5", "XINT 5 interrupt"),
    (78, "GPIOA", "GPIOA interrupt"),
    (79, "GPIOB", "GPIOB interrupt"),
    (81, "ECAP1", "ECAP 1 interrupt"),
    (82, "ECAP2", "ECAP 2 interrupt"),
    (83, "ECAP3", "ECAP 3 interrupt"),
    (85, "TDTLT", "TDT low temprature interrupt"),
    (86, "TDTHT", "TDT high temprature interrupt"),
    (87, "FLASH_ECCERR", "Flash ECC error interrupt"),
    (90, "EQEP1", "EQEP 1 interrupt"),
    (91, "EQEP2", "EQEP 2 interrupt"),
    (92, "PTIM_CH0", "PTIM channel 0 interrupt"),
    (93, "PTIM_CH1", "PTIM channel 1 interrupt"),
    (94, "PTIM_CH2", "PTIM channel 2 interrupt"),
    (95, "PTIM_CH3", "PTIM channel 3 interrupt"),
    (97, "SDFM1_DR0", "SDFM1 DR0"),
    (99, "SDFM1_DR2", "SDFM1 DR2"),
    (103, "SDFM2_DR1", "SDFM2 DR1"),
    (105, "SDFM2_DR3", "SDFM2 DR3"),
    (107, "SDFM2", "SDFM2"),
    (108, "LPTIM", "Low power timer interrupt"),  # RM table 2-x; LPTIM_IRQn in sp28038.h
    (109, "DCC1_INTR", "DCC1 INTR"),
    (110, "DCC2_INTR", "DCC2 INTR"),
    (111, "DCC1_ERR", "DCC1 ERR"),
    (112, "DCC2_ERR", "DCC2 ERR"),
    (113, "CORDIC", "CORDIC"),
]

IRQ_COUNT = 114  # number of external vectors implemented by the NVIC

# Handlers that the vendor drivers already define (std_drivers/src/{sci,spi,dma}.c).
# They dispatch to the transactional driver handles, so the generator must not
# emit its own handler for these vectors (duplicate symbol) and peripherals that
# use them in interrupt mode must create the driver handle with a callback.
DRIVER_OWNED_IRQS: frozenset[str] = frozenset(
    [f"SCI{i}" for i in range(1, 7)] + [f"SPI{i}" for i in range(1, 5)] + [f"DMA{i}" for i in range(16)]
)

DRIVER_OWNED_IRQS_HANDLERS: frozenset[str] = frozenset(f"{name}_IRQHandler" for name in DRIVER_OWNED_IRQS)

CORE_EXCEPTIONS: list[tuple[str, str]] = [
    ("NMI_Handler", "Non maskable interrupt"),
    ("HardFault_Handler", "Hard fault"),
    ("MemManage_Handler", "Memory management fault"),
    ("BusFault_Handler", "Bus fault"),
    ("UsageFault_Handler", "Usage fault"),
    ("SVC_Handler", "Supervisor call"),
    ("DebugMon_Handler", "Debug monitor"),
    ("PendSV_Handler", "Pendable service request"),
    ("SysTick_Handler", "System tick timer"),
]


def by_name() -> dict[str, int]:
    return {name: num for num, name, _ in IRQS}


def vector_table() -> list[str | None]:
    """Handler symbol for every external vector slot (None = reserved)."""
    slots: list[str | None] = [None] * IRQ_COUNT
    for num, name, _ in IRQS:
        slots[num] = f"{name}_IRQHandler"
    return slots


def _owner(name: str) -> tuple[str, ...]:
    """Peripheral instance(s) whose configuration owns IRQ ``name``."""
    if name.startswith("DMA"):
        return ("DMA",)
    if name == "WWDT_EWM":
        return ("WWDT", "EWM")
    if name.startswith(("ADCA", "ADCB", "ADCC")):
        return (name[:4],)
    if name.startswith("EPWM"):
        return (name.split("_")[0],)
    if name.startswith("PTIM"):
        return ("PTIM",)
    if name in ("GPIOA", "GPIOB"):
        return ("GPIO",)
    if name in ("VDT1", "VDT2", "TDTLT", "TDTHT"):
        return ("PWR",)
    if name == "FLASH_ECCERR":
        return ("SYS",)
    if name.startswith("DCC1"):
        return ("DCC1",)
    if name.startswith("DCC2"):
        return ("DCC2",)
    if name.startswith(("SDFM", "CORDIC")):
        return ()  # no driver on this silicon: only a weak handler
    return (name,)  # SCIx, SPIx, I2Cx, MCANx, CMPx, XINTx, ECAPx, EQEPx


# IRQ name -> owning instances (empty: not tied to a configurable peripheral)
IRQ_OWNERS: dict[str, tuple[str, ...]] = {name: _owner(name) for _, name, _ in IRQS}
