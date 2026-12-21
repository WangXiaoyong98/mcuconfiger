"""Helpers shared by the SP28038 IP specs."""

from __future__ import annotations

from dataclasses import dataclass, field

from chipdata import device, irq  # noqa: F401  (sys.path set by build.py)
from ipdsl import IP, Bool, C, Enum, Int, T, V, eq, ne  # noqa: F401

PERIPHERAL = "GPIO:Peripheral"  # pin preset used for digital alternate functions
ANALOG = "GPIO:Analog"  # pin preset used for analog functions

G_BASIC = T("Basic parameters", "基本参数")
G_CLOCK = T("Clock", "时钟")
G_INT = T("Interrupts", "中断")
G_DMA = T("DMA", "DMA")
G_PINS = T("Pins", "引脚")
G_ADVANCED = T("Advanced", "高级")


@dataclass
class Context:
    """Information shared between specs while building the database."""

    # instance -> activation expression (with ${IP_INSTANCE} substituted)
    activation: dict[str, str] = field(default_factory=dict)


def activation_of(ip: IP, instance: str) -> str | None:
    expr = ip.dump().get("activated")
    if not expr:
        return None
    name = ip.name
    suffix = instance[len(name):] if instance.startswith(name) else ""
    prefix = instance[: -len(name)] if instance.endswith(name) else ""
    return expr.replace("${IP_INSTANCE}", instance).replace("${IP_SUFFIXED}", suffix).replace("${IP_PREFIXED}", prefix)


def divider_values(prefix: str, values, en: str = "", zh: str = "") -> list[V]:
    return [V(f"{prefix}{v}", f"{prefix}{v}", f"{prefix}{v}") for v in values]


def mode_disable() -> V:
    return V("disable", "Disable", "禁用")
