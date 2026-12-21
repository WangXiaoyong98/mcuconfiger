"""NVIC: priority grouping and per-vector enable / priority.

Every interrupt of the IRQn table has ``<IRQ>_enable``, ``<IRQ>_preempt`` and
``<IRQ>_sub``. A row is shown while one of its owning peripherals is
activated (chipdata.irq.IRQ_OWNERS); peripherals check ``NVIC.<IRQ>_enable``
to decide whether they generate their interrupt handler.
"""

from __future__ import annotations

from chipdata import device, irq
from ipdsl import IP, Bool, Enum, Int, T, V

from .common import Context

DEFINE = "sp28038_nvic"

GROUPS = {  # key: preemption bits _ sub-priority bits  -> NVIC_SetPriorityGrouping() argument
    "4_0": 3,
    "3_1": 4,
    "2_2": 5,
    "1_3": 6,
    "0_4": 7,
}


def _max(kind: str) -> str:
    """Expression: largest pre-emption / sub priority for the selected grouping."""
    g = "configs.NVIC.priority_group"
    bits = {"4_0": (4, 0), "3_1": (3, 1), "2_2": (2, 2), "1_3": (1, 3), "0_4": (0, 4)}
    index = 0 if kind == "preempt" else 1
    expr = str((1 << bits["4_0"][index]) - 1)
    for key in ("0_4", "1_3", "2_2", "3_1"):
        expr = f"({g} == '{key}') ? {(1 << bits[key][index]) - 1} : ({expr})"
    return expr


def build(ctx: Context) -> IP:
    ip = IP("NVIC")
    ip.add(
        Enum("priority_group", T("Priority group", "优先级分组"),
             [V(k, f"{k[0]} bits pre-emption, {k[2]} bits sub-priority", f"{k[0]} 位抢占优先级，{k[2]} 位子优先级")
              for k in GROUPS],
             default="4_0", description=T("NVIC_SetPriorityGrouping(); the SP28038 implements 4 priority bits.",
                                          "NVIC_SetPriorityGrouping()；SP28038 实现 4 位优先级。")),
    )
    refs: dict[str, dict] = {"priority_group": {}}
    group_of = {i: p.group for p in device.PERIPHERALS for i in p.instances}
    for num, name, desc in irq.IRQS:
        owners = irq.IRQ_OWNERS[name]
        group_name = owners[0] if owners else "Other"
        group = T(f"{group_name} ({group_of.get(group_name, 'Other')})", f"{group_name} ({group_of.get(group_name, '其他')})")
        ip.add(
            Bool(f"{name}_enable", T(f"{name}: {desc}", f"{name}：{desc}"), default=False,
                 description=T(f"IRQn {num}. Enables the vector in the NVIC.", f"IRQn {num}。在 NVIC 中使能该中断。"),
                 group=group),
            Int(f"{name}_preempt", T(f"{name} pre-emption priority", f"{name} 抢占优先级"), default=0, min=0,
                max=_max("preempt"), description=T("0 = highest", "0 为最高"), group=group,
                enabled=f"configs.NVIC.{name}_enable"),
            Int(f"{name}_sub", T(f"{name} sub-priority", f"{name} 子优先级"), default=0, min=0,
                max=_max("sub"), description=T("0 = highest", "0 为最高"), group=group,
                enabled=f"configs.NVIC.{name}_enable"),
        )
        conditions = []
        unconditional = not owners
        for owner in owners:
            expr = ctx.activation.get(owner, "")
            if expr is None or owner not in ctx.activation:
                unconditional = True  # always active owner, or IP not modelled yet
            elif expr:
                conditions.append(f"({expr})")
        cond = {} if unconditional or not conditions else {"condition": " or ".join(conditions)}
        for suffix in ("enable", "preempt", "sub"):
            refs[f"{name}_{suffix}"] = dict(cond)
    ip.configurations(refs)
    return ip
