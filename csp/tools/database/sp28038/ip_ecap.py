"""ECAP1..3 enhanced capture (RM chapter 18, vendor ecap.h).

One ``mode`` enum (disable / capture / APWM) on the modes page; the
configuration page shows the capture or the APWM block. The eCAP has no pins
of its own: the capture input comes from the Input X-BAR (the XBAR page routes
the GPIO), the Output X-BAR, ADC events or GPIO8/9/22/23 (RM table 18-1); the
APWM output reaches a pin through the Output X-BAR (ECAPx_OUT). The counter
runs from the bus clock (RM figure 4-1).
"""

from __future__ import annotations

from ipdsl import IP, Bool, C, Enum, Float, Ref, T, V, any_of, eq, ne

from .common import G_ADVANCED, G_DMA, G_INT, Context

DEFINE = "sp28038_ecap"

G_CAPTURE = T("Capture", "捕获")
G_EVENTS = T("Capture events", "捕获事件")
G_APWM = T("APWM output", "APWM 输出")
G_SYNC = T("Synchronization and phase", "同步与相位")

CAPTURE = eq("mode", "capture")
APWM = eq("mode", "apwm")
ACTIVE = ne("mode", "disable")

# ECCTL0.INPUTSEL, RM table 18-1 (identical for ECAP1..3; 127 duplicates INPUTXBAR7/8/9)
INPUTS: list[tuple[str, str, str]] = (
    [(f"inputxbar{i}", f"Input X-BAR INPUT{i}", f"输入 X-BAR INPUT{i}") for i in range(1, 17)]
    + [(f"outputxbar{i}", f"Output X-BAR OUTPUT{i}", f"输出 X-BAR OUTPUT{i}") for i in range(1, 9)]
    + [(f"adc{a}evt{n}", f"ADC{a.upper()} event {n} (ADC{a.upper()}EVT{n})", f"ADC{a.upper()} 事件 {n} (ADC{a.upper()}EVT{n})")
       for a in "cba" for n in range(1, 5)]
    + [(f"gpio{g}", f"GPIO{g} (direct)", f"GPIO{g} (直连)") for g in (8, 9, 22, 23)]
)

SYNC_IN = (
    [V("disable", "Disabled", "禁用")]
    + [V(f"epwm{i}", f"EPWM{i} SYNCOUT", f"EPWM{i} SYNCOUT") for i in range(1, 8)]
    + [V(f"ecap{i}", f"ECAP{i} SYNCOUT", f"ECAP{i} SYNCOUT") for i in range(1, 4)]
    + [V("inputxbar5", "Input X-BAR INPUT5", "输入 X-BAR INPUT5"), V("inputxbar6", "Input X-BAR INPUT6", "输入 X-BAR INPUT6")]
)

PRESCALERS = ["1"] + [str(n) for n in range(2, 63, 2)]


def _events_at_least(n: int) -> str:
    """Expression: the capture sequence uses event ``n``."""
    return any_of("events", [str(i) for i in range(n, 5)])


def build(ctx: Context) -> IP:
    ip = IP("ECAP")
    ip.add(
        Enum(
            "mode",
            T("Mode", "模式"),
            [
                V("disable", "Disable", "禁用"),
                V("capture", "Capture (time stamps of input edges)", "捕获 (输入边沿时间戳)"),
                V("apwm", "APWM (single channel PWM output)", "APWM (单通道 PWM 输出)"),
            ],
            default="disable",
            description=T(
                "The eCAP has no dedicated pins: the capture input is selected on the configuration page (route the "
                "GPIO on the XBAR page), the APWM output goes to a pin through the Output X-BAR (ECAPx_OUT).",
                "eCAP 没有专用引脚：捕获输入在配置页选择 (GPIO 在 XBAR 页路由)，APWM 输出经输出 X-BAR (ECAPx_OUT) 连接到引脚。"),
        ),
        # ---------------------------------------------------------------- capture
        Enum("input", T("Capture input", "捕获输入"), [V(k, en, zh) for k, en, zh in INPUTS], default="inputxbar7",
             description=T(
                 "ECCTL0.INPUTSEL (RM table 18-1). Input X-BAR inputs need the GPIO routed to that INPUT on the XBAR "
                 "page; GPIO8/9/22/23 are read directly and only need the pin configured (e.g. GPIO:Input).",
                 "ECCTL0.INPUTSEL (RM 表 18-1)。使用输入 X-BAR 时需在 XBAR 页把 GPIO 路由到该 INPUT；GPIO8/9/22/23 "
                 "直接连接，只需配置该引脚 (例如 GPIO:Input)。"),
             group=G_CAPTURE),
        Enum("capture_mode", T("Capture mode", "捕获模式"),
             [V("continuous", "Continuous (circular buffer CAP1..CAPn)", "连续 (CAP1..CAPn 循环缓冲)"),
              V("one_shot", "One-shot (stop after the last event, re-arm to restart)", "单次 (最后一个事件后停止，重新装备后再启动)")],
             default="continuous",
             description=T("ECCTL2.CONT_ONESHT. One-shot needs ECAP_reArm() for every new sequence.",
                           "ECCTL2.CONT_ONESHT。单次模式每个新序列都需要调用 ECAP_reArm()。"), group=G_CAPTURE),
        Enum("events", T("Events per sequence", "每个序列的事件数"), [V(str(n), str(n), str(n)) for n in range(1, 5)],
             default="4",
             description=T("ECCTL2.STOP_WRAP: number of capture registers used (wrap event in continuous mode, "
                           "stop event in one-shot mode).",
                           "ECCTL2.STOP_WRAP：使用的捕获寄存器个数 (连续模式的回绕事件，单次模式的停止事件)。"),
             group=G_CAPTURE),
        Enum("prescaler", T("Event prescaler", "事件预分频"), [V(p, f"/{p}", f"/{p}") for p in PRESCALERS], default="1",
             description=T("ECCTL1.PRESCALE: divides the input edges by 1 (bypass) or 2..62 before the edge detection.",
                           "ECCTL1.PRESCALE：边沿检测前将输入按 1 (旁路) 或 2..62 分频。"), group=G_CAPTURE),
    )
    for n in range(1, 5):
        enabled = _events_at_least(n) if n > 1 else None
        ip.add(
            Enum(f"event{n}_polarity", T(f"Event {n} edge", f"事件 {n} 边沿"),
                 [V("rising", "Rising edge", "上升沿"), V("falling", "Falling edge", "下降沿")],
                 default="rising" if n % 2 else "falling",
                 description=T(f"ECCTL1.CAP{n}POL: edge that loads CAP{n}.", f"ECCTL1.CAP{n}POL：装载 CAP{n} 的边沿。"),
                 group=G_EVENTS, enabled=enabled),
            Bool(f"event{n}_reset", T(f"Reset counter after event {n}", f"事件 {n} 后复位计数器"), default=False,
                 description=T(f"ECCTL1.CTRRST{n}: reset TSCTR after capturing event {n} (delta / difference mode); "
                               "off = absolute time stamps.",
                               f"ECCTL1.CTRRST{n}：捕获事件 {n} 后复位 TSCTR (差值模式)；关闭为绝对时间戳。"),
                 group=G_EVENTS, enabled=enabled),
        )
    ip.add(
        Enum("dma_event", T("DMA trigger event", "DMA 触发事件"),
             [V(str(n), f"CEVT{n}", f"CEVT{n}") for n in range(1, 5)], default="1",
             description=T("ECCTL2.DMAEVTSEL: capture event that raises the ECAPx DMA request (select the request "
                           "on the DMA page).",
                           "ECCTL2.DMAEVTSEL：产生 ECAPx DMA 请求的捕获事件 (在 DMA 页选择该请求)。"), group=G_DMA),
        # ---------------------------------------------------------------- APWM
        Float("apwm_frequency", T("PWM frequency (Hz)", "PWM 频率 (Hz)"), default=10000.0, min=0.02, max=30000000.0,
              description=T("CAP1 (period) = bus clock / frequency - 1. Rejected when the error exceeds 1 %.",
                            "CAP1 (周期) = 总线时钟 / 频率 - 1。误差超过 1% 时报错。"), group=G_APWM),
        Float("apwm_duty", T("Duty cycle (%)", "占空比 (%)"), default=50.0, min=0.0, max=100.0,
              description=T("CAP2 (compare) = duty x (CAP1 + 1): active time of the output; 100 % = always active.",
                            "CAP2 (比较值) = 占空比 x (CAP1 + 1)：输出有效时间；100% 为始终有效。"), group=G_APWM),
        Enum("apwm_polarity", T("Output polarity", "输出极性"),
             [V("active_high", "Active high (compare = high time)", "高有效 (比较值为高电平时间)"),
              V("active_low", "Active low (compare = low time)", "低有效 (比较值为低电平时间)")],
             default="active_high", description=T("ECCTL2.APWMPOL", "ECCTL2.APWMPOL"), group=G_APWM),
        # ---------------------------------------------------------------- sync
        Enum("sync_in", T("Sync-in source", "同步输入源"), SYNC_IN, default="disable",
             description=T("SYNCINSEL.SEL: signal that loads the phase value into the counter (when enabled below).",
                           "SYNCINSEL.SEL：将相位值装载到计数器的同步信号 (需在下方使能)。"), group=G_SYNC),
        Bool("phase_load", T("Load phase on sync-in", "同步输入时装载相位"), default=False,
             description=T("ECCTL2.SYNCI_EN: TSCTR = CTRPHS on a sync-in or software sync event.",
                           "ECCTL2.SYNCI_EN：同步输入或软件同步事件时 TSCTR = CTRPHS。"), group=G_SYNC),
        Float("phase_us", T("Phase offset (us)", "相位偏移 (us)"), default=0.0, min=0.0,
              description=T("CTRPHS in bus clock counts; in APWM mode it must be below the period.",
                            "CTRPHS (总线时钟计数)；APWM 模式下必须小于周期。"), group=G_SYNC, enabled=C("phase_load")),
        Enum("sync_out", T("Sync-out", "同步输出"),
             [V("syncin", "Sync-in / software sync (pass through)", "同步输入 / 软件同步 (直通)"),
              V("prd", "Counter = period (APWM only)", "计数器 = 周期 (仅 APWM)"),
              V("disable", "Disabled", "禁用")],
             default="disable",
             description=T("ECCTL2.SYNCO_SEL: ECAPxSYNCOUT drives the sync-in of other eCAP modules.",
                           "ECCTL2.SYNCO_SEL：ECAPxSYNCOUT 驱动其他 eCAP 模块的同步输入。"), group=G_SYNC),
        # ---------------------------------------------------------------- interrupts
        *[Bool(f"int_cevt{n}", T(f"Capture event {n} interrupt", f"捕获事件 {n} 中断"), default=False,
               description=T(f"ECEINT.CEVT{n} (capture mode). Needs the ECAPx vector enabled in NVIC; the handler "
                             "calls csp_ecapx_callback().",
                             f"ECEINT.CEVT{n} (捕获模式)。需在 NVIC 中使能 ECAPx 中断；中断处理函数调用 csp_ecapx_callback()。"),
               group=G_INT, enabled=_events_at_least(n) if n > 1 else None) for n in range(1, 5)],
        Bool("int_ctrovf", T("Counter overflow interrupt", "计数器溢出中断"), default=False,
             description=T("ECEINT.CTROVF: TSCTR wrapped from 0xFFFFFFFF to 0.", "ECEINT.CTROVF：TSCTR 从 0xFFFFFFFF 回绕到 0。"),
             group=G_INT),
        Bool("int_ctr_prd", T("Counter = period interrupt", "计数器 = 周期中断"), default=False,
             description=T("ECEINT.CTR_EQ_PRD (APWM mode).", "ECEINT.CTR_EQ_PRD (APWM 模式)。"), group=G_INT),
        Bool("int_ctr_cmp", T("Counter = compare interrupt", "计数器 = 比较中断"), default=False,
             description=T("ECEINT.CTR_EQ_CMP (APWM mode).", "ECEINT.CTR_EQ_CMP (APWM 模式)。"), group=G_INT),
        # ---------------------------------------------------------------- advanced
        Bool("start", T("Start at initialisation", "初始化时启动"), default=True,
             description=T("Start the counter (and arm the capture sequence) at the end of csp_ecap_init(); "
                           "otherwise call ECAP_startCounter() / ECAP_reArm() later.",
                           "在 csp_ecap_init() 末尾启动计数器 (并装备捕获序列)；否则稍后调用 ECAP_startCounter() / ECAP_reArm()。"),
             group=G_ADVANCED),
        Enum("emulation", T("Debug halt behaviour", "调试暂停行为"),
             [V("stop", "Stop immediately", "立即停止"), V("run_to_zero", "Run until 0", "运行到 0 后停止"),
              V("free", "Free run", "自由运行")],
             default="free", description=T("ECCTL1.FREE_SOFT", "ECCTL1.FREE_SOFT"), group=G_ADVANCED),
    )
    ip.modes(["mode"])
    common_sync = {"sync_in": {}, "phase_load": {}, "phase_us": {}}
    capture_refs = {
        "input": {}, "capture_mode": {}, "events": {}, "prescaler": {},
        **{f"event{n}_{p}": {} for n in range(1, 5) for p in ("polarity", "reset")},
        **common_sync,
        "sync_out": Ref(values=["syncin", "disable"]),  # CTR=PRD only exists in APWM mode
        **{f"int_cevt{n}": {} for n in range(1, 5)}, "int_ctrovf": {},
        "dma_event": {}, "start": {}, "emulation": {},
    }
    apwm_refs = {
        "apwm_frequency": {}, "apwm_duty": {}, "apwm_polarity": {},
        **common_sync,
        "sync_out": {},
        "int_ctr_prd": {}, "int_ctr_cmp": {}, "int_ctrovf": {},
        "start": {}, "emulation": {},
    }
    ip.configurations(capture_refs, condition=CAPTURE)
    ip.configurations(apwm_refs, condition=APWM)
    ip.activated(ACTIVE)
    return ip
