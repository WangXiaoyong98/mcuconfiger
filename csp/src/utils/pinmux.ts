export interface PinAssignment {
  function?: string
  mode?: string
  locked?: boolean
}

export interface SignalRequest {
  signal: string
  pins: string[]
}

/**
 * Whether `signal` may use `pin` although `owner` already holds it. Used for
 * analog inputs: the analog functions of one pad work at the same time
 * (e.g. ADCINB2 and ADCINC2 on GPIO57 of the SP28038).
 */
export type ShareRule = (signal: string, pin: string, owner: string) => boolean

export interface Allocation {
  /** signal -> pin that gets the signal as its function */
  assignments: Record<string, string>
  /** signal -> pin it shares with the signal that owns the pin (see ShareRule) */
  shared: Record<string, string>
  conflicts: string[]
  success: boolean
}

/** Find a complete assignment before changing any pins. Locked pins are never moved. */
export function allocateSignals(requests: SignalRequest[], current: Record<string, PinAssignment>, canShare?: ShareRule): Allocation {
  const assignments: Record<string, string> = {}
  const shared: Record<string, string> = {}
  const owners = new Map<string, string>()
  const candidates = new Map(requests.map(request => [request.signal, [...new Set(request.pins)]]))
  const fixed = new Set<string>()
  const conflicts = new Set<string>()
  const preferCurrent = (signal: string) => (a: string, b: string) =>
    Number(current[b]?.function === signal) - Number(current[a]?.function === signal)

  for (const [pin, config] of Object.entries(current)) {
    if (config.locked && config.function) {
      owners.set(pin, config.function)
      fixed.add(pin)
      if (candidates.get(config.function)?.includes(pin)) {
        if (assignments[config.function])
          conflicts.add(config.function)
        assignments[config.function] = pin
      }
    }
  }

  function assign(signal: string, visited: Set<string>): boolean {
    const pins = [...(candidates.get(signal) ?? [])].sort(preferCurrent(signal))
    for (const pin of pins) {
      if (visited.has(pin) || fixed.has(pin))
        continue
      visited.add(pin)
      const owner = owners.get(pin)
      if (!owner || assign(owner, visited)) {
        owners.set(pin, signal)
        assignments[signal] = pin
        return true
      }
    }
    return false
  }

  const unplaced: string[] = []
  for (const signal of candidates.keys()) {
    if (!assignments[signal] && !assign(signal, new Set()))
      unplaced.push(signal)
  }
  // after the exclusive matching, so no later step moves the owner of a shared pin
  for (const signal of unplaced) {
    const pins = [...(candidates.get(signal) ?? [])].sort(preferCurrent(signal))
    const host = canShare && pins.find(pin => owners.has(pin) && canShare(signal, pin, owners.get(pin)!))
    if (host)
      shared[signal] = host
    else
      conflicts.add(signal)
  }
  return { assignments, shared, conflicts: [...conflicts], success: conflicts.size === 0 }
}

/** `<pin ip>:Analog` pin mode (GPIO:Analog): set on pins that carry an analog input */
export function isAnalogMode(mode?: string): boolean {
  return mode?.split(':')[1] === 'Analog'
}

/**
 * ShareRule for analog inputs: an analog signal may use a pad whose owner is an
 * analog signal too. `modeOf` gives the pin mode a requested signal needs; an
 * owner that is not requested (a locked pin) counts when the pin keeps its
 * current analog function.
 */
export function sharesAnalogPad(modeOf: (signal: string) => string | undefined, current: Record<string, PinAssignment>): ShareRule {
  return (signal, pin, owner) => isAnalogMode(modeOf(signal))
    && (isAnalogMode(modeOf(owner)) || (current[pin]?.function === owner && isAnalogMode(current[pin]?.mode)))
}

export function pathsOverlap(first: string, second: string): boolean {
  return first === second || first.startsWith(`${second}.`) || second.startsWith(`${first}.`)
}
