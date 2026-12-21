import type { ClockIssue } from './clockCalculation'
import type { Project } from './project'
import type { CoderDumpResponseType, Server } from './server'
import { shallowRef } from 'vue'

export type ProblemSeverity = 'error' | 'warning'
export type ProblemSource = 'pin' | 'clock' | 'generator'

/** One entry of the problems panel; `message` is an i18n key, `params` its arguments */
export interface Problem {
  severity: ProblemSeverity
  source: ProblemSource
  target: string
  message: string
  params: Record<string, string | number>
  route: string
}

export interface GeneratorError {
  file: string
  line: number
  message: string
}

const ERROR_DIRECTIVE = /^\s*#\s*error\b(.*)$/

/** `#error` directives the code generator wrote for settings it could not turn into code */
export function findGeneratorErrors(files: CoderDumpResponseType): GeneratorError[] {
  const errors: GeneratorError[] = []
  for (const [file, { content }] of Object.entries(files)) {
    content.split(/\r?\n/).forEach((text, index) => {
      const match = ERROR_DIRECTIVE.exec(text)
      if (!match)
        return
      let message = match[1].trim()
      if (message.startsWith('"')) {
        try {
          message = JSON.parse(message)
        }
        catch {}
      }
      errors.push({ file, line: index + 1, message })
    })
  }
  return errors
}

/** Result of the last code check, with the configuration revision it was made for */
export const generatorCheck = shallowRef<{ errors: GeneratorError[], revision: number } | null>(null)

export function recordGeneratorOutput(files: CoderDumpResponseType, revision: number) {
  generatorCheck.value = { errors: findGeneratorErrors(files), revision }
}

/** Render the project like a generation would and record its #error directives */
export async function checkGeneratedCode(server: Server, project: Project): Promise<GeneratorError[]> {
  const revision = project.configs.revision.value
  recordGeneratorOutput(await server.coderDump(project.origin, project.path(), false), revision)
  return generatorCheck.value?.errors ?? []
}

/** Signals of enabled peripherals that the pin allocation could not place */
export function pinConflictProblems(conflicts: string[], candidates: (signal: string) => string[]): Problem[] {
  return conflicts.map((signal) => {
    const pins = candidates(signal)
    return {
      severity: 'error',
      source: 'pin',
      target: signal,
      message: pins.length ? 'problems.pinConflict' : 'problems.noPinMapping',
      params: { signal, pins: pins.join(', ') },
      route: '/chipConfigure',
    }
  })
}

/** Pins set to a peripheral function while that peripheral is disabled */
export function inactivePeripheralProblems(
  pins: { name: string, function: string }[],
  ownerOf: (signal: string) => { instance: string, activated: boolean } | undefined,
): Problem[] {
  const problems: Problem[] = []
  for (const pin of pins) {
    const owner = pin.function ? ownerOf(pin.function) : undefined
    if (owner && !owner.activated) {
      problems.push({
        severity: 'warning',
        source: 'pin',
        target: pin.name,
        message: 'problems.inactivePeripheral',
        params: { pin: pin.name, signal: pin.function, instance: owner.instance },
        route: '/chipConfigure',
      })
    }
  }
  return problems
}

const CLOCK_ERRORS = new Set<ClockIssue['reason']>(['cycle', 'invalidValue', 'outOfRange', 'multipleInputs'])

export function clockProblems(issues: ClockIssue[], display: (node: string) => string): Problem[] {
  return issues.map(issue => ({
    severity: CLOCK_ERRORS.has(issue.reason) ? 'error' : 'warning',
    source: 'clock',
    target: display(issue.node),
    message: `configuration.${issue.reason}`,
    params: { node: display(issue.node) },
    route: '/clockConfigure',
  }))
}

export function generatorProblems(errors: GeneratorError[]): Problem[] {
  return errors.map(error => ({
    severity: 'error',
    source: 'generator',
    target: `${error.file}:${error.line}`,
    message: 'problems.generator',
    params: { message: error.message, file: error.file, line: error.line },
    route: '/codeView',
  }))
}

/** Errors first, then by source, keeping the original order inside each group */
export function sortProblems(problems: Problem[]): Problem[] {
  const severity = { error: 0, warning: 1 }
  const source = { pin: 0, clock: 1, generator: 2 }
  return problems
    .map((problem, index) => ({ problem, index }))
    .sort((a, b) => severity[a.problem.severity] - severity[b.problem.severity]
      || source[a.problem.source] - source[b.problem.source]
      || a.index - b.index)
    .map(item => item.problem)
}
