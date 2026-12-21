"""Helpers shared by every SP28038 peripheral generator.

How peripheral code is generated
--------------------------------
Each peripheral type listed in ``chipdata.device.PERIPHERALS`` has a filter
module ``filters/<file>.py`` that implements::

    def _model(project, summary) -> Model

The generic templates ``csp_peripheral.c.j2`` / ``csp_peripheral.h.j2`` call
the ``peripheral_model`` filter, which imports the module and renders the
returned ``Model``. Functions whose name starts with ``_`` are not exported as
Jinja filters, so every module can use the same ``_model`` name.

Raise ``ConfigError`` for invalid user configuration: the message is emitted
as ``#error`` into the generated file (so the build stops with a readable
message) and logged by the server.

``peripheral_model`` also checks that every pin signal the configuration
claims (modes and options with ``signals`` in the IP database, exported to
``chipdata/signals.py``) is assigned to a pin, so the modules need no pin
checks of their own.
"""

from __future__ import annotations

import ast
import importlib
import math
import re
import traceback
from dataclasses import dataclass, field
from typing import Any, Iterable

from csp.project import Project

from ..chipdata import device, irq, pinmux, signals
from ..chipdata.defaults import DEFAULTS, INSTANCE_DEFINES


class ConfigError(ValueError):
    """Invalid user configuration detected while generating code."""


@dataclass
class Function:
    name: str
    body: list[str]
    brief: str = ""
    static: bool = False
    signature: str = "void"
    returns: str = "void"
    user_code: bool = True  # user code section at the end of the body (void functions)

    @property
    def prototype(self) -> str:
        prefix = "static " if self.static else ""
        return f"{prefix}{self.returns} {self.name}({self.signature})"


@dataclass
class Model:
    """Everything a peripheral contributes to core/{inc,src}/csp_<file>.{h,c}."""

    includes: list[str] = field(default_factory=list)  # in the .h (driver headers)
    defines: list[str] = field(default_factory=list)  # macros in the .h
    declarations: list[str] = field(default_factory=list)  # extern declarations in the .h
    globals: list[str] = field(default_factory=list)  # definitions in the .c
    functions: list[Function] = field(default_factory=list)  # helper/instance functions in the .c
    init: list[str] = field(default_factory=list)  # body of csp_<file>_init()
    errors: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # comments placed in the .c header block

    def call(self, function: Function) -> None:
        """Add an instance function and call it from csp_<file>_init()."""
        self.functions.append(function)
        self.init.append(f"{function.name}();")


# ----------------------------------------------------------------------------
# configuration access
# ----------------------------------------------------------------------------
_MISSING = object()


def ip_default(path: str) -> Any:
    """Database default of ``<instance>[.<channel>].<parameter>`` (None if unknown)."""
    parts = path.split(".")
    define = INSTANCE_DEFINES.get(parts[0])
    if define is None or len(parts) < 2:
        return None
    return DEFAULTS.get(define, {}).get(parts[-1])


def cfg(project: Project, path: str, default: Any = _MISSING) -> Any:
    """Read ``configs.<path>``.

    The project file only stores values the user changed, so a missing value
    falls back to ``default`` or, when no default is given, to the IP database
    default of that parameter (chipdata/defaults.py).
    """
    try:
        value = project.configs.get(path, None)
    except (TypeError, KeyError):
        value = None
    if value is None:
        value = ip_default(path) if default is _MISSING else default
    return value


def cfg_int(project: Project, path: str, default: Any = _MISSING) -> int:
    value = cfg(project, path, default)
    try:
        return int(round(float(value)))
    except (TypeError, ValueError):
        raise ConfigError(f"{path}: expected a number, got {value!r}")


def cfg_float(project: Project, path: str, default: Any = _MISSING) -> float:
    value = cfg(project, path, default)
    try:
        return float(value)
    except (TypeError, ValueError):
        raise ConfigError(f"{path}: expected a number, got {value!r}")


def cfg_bool(project: Project, path: str, default: Any = _MISSING) -> bool:
    value = cfg(project, path, default)
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on", "enable", "enabled")
    return bool(value)


def instances(project: Project, peripheral: str) -> list[str]:
    """Activated instances of a peripheral type, in chip order."""
    p = device.by_name()[peripheral]
    modules = set(project.modules)
    return [i for i in p.instances if i in modules]


def is_active(project: Project, instance: str) -> bool:
    return instance in set(project.modules)


# ----------------------------------------------------------------------------
# C formatting
# ----------------------------------------------------------------------------
def c_bool(value: Any) -> str:
    return "true" if value else "false"


def c_u32(value: int) -> str:
    if value < 0 or value > 0xFFFFFFFF:
        raise ConfigError(f"value {value} does not fit in uint32_t")
    return f"{int(value)}U"


def c_hex(value: int, width: int = 8) -> str:
    return f"0x{int(value):0{width}X}U"


def c_float(value: float) -> str:
    text = repr(float(value))
    if "e" not in text and "." not in text:
        text += ".0"
    return f"{text}f"


def c_string(value: str) -> str:
    return '"' + str(value).replace("\\", "\\\\").replace('"', '\\"') + '"'


def c_ident(value: str) -> str:
    ident = re.sub(r"\W", "_", str(value))
    if not ident or ident[0].isdigit():
        ident = f"_{ident}"
    return ident


def flags(items: Iterable[str], empty: str = "0U") -> str:
    items = [i for i in items if i]
    return " | ".join(items) if items else empty


def hz(value: float) -> str:
    """Human readable frequency for comments."""
    value = float(value)
    for unit, scale in (("MHz", 1e6), ("kHz", 1e3)):
        if value >= scale:
            return f"{value / scale:g} {unit}"
    return f"{value:g} Hz"


def div_round(a: float, b: float) -> int:
    return int(math.floor(a / b + 0.5))


# ----------------------------------------------------------------------------
# Jinja entry point
# ----------------------------------------------------------------------------
def peripheral_model(project: Project, name: str, summary: Any = None) -> Model:
    """Build the Model of peripheral ``name`` (see module docstring)."""
    p = device.by_name()[name]
    package = __name__.rsplit(".", 1)[0]
    try:
        module = importlib.import_module(f"{package}.{p.file}")
    except Exception as error:  # missing or broken generator module
        return Model(errors=[f"no code generator for {name} (filters/{p.file}.py: {error})"])
    try:
        model = module._model(project, summary)
    except ConfigError as error:
        model = Model(errors=[str(error)])
    except Exception as error:  # generator bug: fail the build with a readable message
        trace = traceback.format_exc().replace("*/", "* /").splitlines()
        model = Model(errors=[f"internal generator error: {type(error).__name__}: {error}"], notes=trace[-12:])
    for instance in instances(project, name):
        # signals a module error already names (modules with their own pin checks) are not repeated
        missing = [s for s in unassigned_signals(project, instance) if not any(s in e for e in model.errors)]
        if missing:
            model.errors.append(f"{instance}: no pin assigned to {', '.join(missing)}")
    return model


# ----------------------------------------------------------------------------
# pin signals claimed by the configuration
# ----------------------------------------------------------------------------
def _placeholders(define: str, instance: str) -> dict[str, str]:
    name = signals.IP_NAMES.get(define, "")
    return {
        "${IP_INSTANCE}": instance,
        "${IP_SUFFIXED}": instance[len(name):] if name and instance.startswith(name) else "",
        "${IP_PREFIXED}": instance[: -len(name)] if name and instance.endswith(name) else "",
    }


def _substitute(text: str, placeholders: dict[str, str]) -> str:
    for key, value in placeholders.items():
        text = text.replace(key, value)
    return text


def _config_path(node: ast.AST) -> str | None:
    """``configs.A.b`` -> ``"A.b"``."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name) and node.id == "configs" and parts:
        return ".".join(reversed(parts))
    return None


_COMPARE = {
    ast.Eq: lambda a, b: a == b,
    ast.NotEq: lambda a, b: a != b,
    ast.Lt: lambda a, b: a < b,
    ast.LtE: lambda a, b: a <= b,
    ast.Gt: lambda a, b: a > b,
    ast.GtE: lambda a, b: a >= b,
}


def evaluate_condition(project: Project, expression: str) -> Any:
    """Evaluate an IP database expression (``configs.X.y == 'v' and ...``).

    Only the subset the database uses is supported (and/or/not, comparisons,
    literals and ``configs.<path>`` reads); anything else raises ValueError.
    """

    def value(node: ast.AST) -> Any:
        if isinstance(node, ast.BoolOp):
            results = [value(v) for v in node.values]
            return all(results) if isinstance(node.op, ast.And) else any(results)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            return not value(node.operand)
        if isinstance(node, ast.Compare):
            left = value(node.left)
            for op, comparator in zip(node.ops, node.comparators):
                compare = _COMPARE.get(type(op))
                if compare is None:
                    raise ValueError(f"unsupported operator in {expression!r}")
                right = value(comparator)
                if not compare(left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name) and node.id in ("true", "false", "True", "False"):
            return node.id.lower() == "true"
        path = _config_path(node)
        if path is not None:
            return cfg(project, path)
        raise ValueError(f"unsupported expression {expression!r}")

    return value(ast.parse(expression.strip(), mode="eval").body)


def required_signals(project: Project, instance: str) -> list[str]:
    """Pin signals (``INST:SIGNAL``) the configuration of ``instance`` claims."""
    define = INSTANCE_DEFINES.get(instance)
    out: list[str] = []
    placeholders = _placeholders(define, instance)
    for entry in signals.SIGNALS.get(define, ()):
        conditions = entry["conditions"]
        if not any(c is None or evaluate_condition(project, _substitute(c, placeholders)) for c in conditions):
            continue
        value = str(cfg(project, f"{instance}.{entry['parameter']}"))
        for signal in entry["values"].get(value, ()):
            signal = _substitute(signal, placeholders)
            if signal not in out:
                out.append(signal)
    return out


def assigned_functions(project: Project) -> set[str]:
    pins = cfg(project, "pins", {}) or {}
    return {(item or {}).get("function") or "" for item in pins.values()} - {""}


def unassigned_signals(project: Project, instance: str) -> list[str]:
    """Claimed signals of ``instance`` without a pin.

    JTAG signals are exempt: the debug pins power up in their JTAG function.
    An analog signal is also provided by its pad when the pad has another
    analog function (pinmux.analog_signal_available).
    """
    pins = cfg(project, "pins", {}) or {}
    assigned = assigned_functions(project)
    missing = []
    for signal in required_signals(project, instance):
        if signal in assigned or signal.startswith("JTAG:"):
            continue
        if pinmux.is_analog_signal(signal) and pinmux.analog_signal_available(signal, pins):
            continue
        missing.append(signal)
    return missing


def peripheral_info(name: str) -> device.Peripheral:
    return device.by_name()[name]


def generated_modules(project: Project) -> list[device.Peripheral]:
    """Peripheral types that get a csp_<file>.{c,h} pair, in init order."""
    modules = set(project.modules)
    out = [p for p in device.PERIPHERALS if p.always or any(i in modules for i in p.instances)]
    return sorted(out, key=lambda p: p.order)


# ----------------------------------------------------------------------------
# clocks / interrupts
# ----------------------------------------------------------------------------
def clock_enable(instance: str) -> list[str]:
    """Statements that ungate the module clock(s) of ``instance``."""
    return [f"csp_sysctl_enable_peripheral({gate});" for gate in device.CLOCK_GATES.get(instance, ())]


def irq_enabled(project: Project, name: str) -> bool:
    return cfg_bool(project, f"NVIC.{name}_enable", False)


def irq_handler(model: "Model", name: str, body: list[str], brief: str = "") -> bool:
    """Add ``<name>_IRQHandler`` to ``model`` when the vector is enabled in NVIC.

    Handlers owned by the vendor drivers (DRIVER_OWNED_IRQS) are never
    generated; returns whether a handler was added.
    """
    if name in irq.DRIVER_OWNED_IRQS:
        return False
    model.functions.append(
        Function(f"{name}_IRQHandler", list(body), brief or f"{name} interrupt handler")
    )
    return True


def enum_value(project: Project, path: str, allowed: dict[str, Any]) -> Any:
    """Map an enum parameter to C text; unknown values raise ConfigError."""
    value = cfg(project, path)
    if value not in allowed:
        raise ConfigError(f"{path}: unsupported value {value!r} (expected one of {', '.join(map(str, allowed))})")
    return allowed[value]
