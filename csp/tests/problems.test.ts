import assert from 'node:assert/strict'
import { it } from 'node:test'
import {
  clockProblems,
  findGeneratorErrors,
  generatorProblems,
  inactivePeripheralProblems,
  pinConflictProblems,
  sortProblems,
} from '../src/utils/problems'

it('the code check finds every #error directive with its file and line', () => {
  const errors = findGeneratorErrors({
    'core/src/csp_sci.c': {
      content: '#include "csp_sci.h"\r\n#error "SCI1: no pin assigned to SCI1:RX"\n#  error plain text\n',
      diff: '',
    },
    'core/src/csp_main.c': { content: 'int main(void) { return 0; }\n', diff: '' },
  })
  assert.deepEqual(errors, [
    { file: 'core/src/csp_sci.c', line: 2, message: 'SCI1: no pin assigned to SCI1:RX' },
    { file: 'core/src/csp_sci.c', line: 3, message: 'plain text' },
  ])
})

it('conflicts tell apart busy pins from signals without any mapping', () => {
  const problems = pinConflictProblems(['SCI1:TX', 'SCI4:TX'], signal => signal === 'SCI1:TX' ? ['GPIO12', 'GPIO28'] : [])
  assert.deepEqual(problems.map(problem => [problem.severity, problem.message, problem.params.pins]), [
    ['error', 'problems.pinConflict', 'GPIO12, GPIO28'],
    ['error', 'problems.noPinMapping', ''],
  ])
})

it('pins of disabled peripherals are warnings, GPIO and debug functions are not', () => {
  const owners: Record<string, { instance: string, activated: boolean }> = {
    'SCI1:TX': { instance: 'SCI1', activated: false },
    'SPI1:CLK': { instance: 'SPI1', activated: true },
  }
  const problems = inactivePeripheralProblems([
    { name: 'GPIO12', function: 'SCI1:TX' },
    { name: 'GPIO13', function: 'SPI1:CLK' },
    { name: 'GPIO35', function: 'JTAG:TMS' },
    { name: 'GPIO0', function: '' },
  ], signal => owners[signal])
  assert.deepEqual(problems.map(problem => [problem.target, problem.severity, problem.params.instance]), [['GPIO12', 'warning', 'SCI1']])
})

it('problems are sorted errors first and keep their order inside a group', () => {
  const problems = sortProblems([
    ...clockProblems([{ node: 'SYSCLK', reason: 'disabledSource' }, { node: 'PLLCLK', reason: 'outOfRange' }], node => `${node} clock`),
    ...generatorProblems([{ file: 'a.c', line: 3, message: 'm' }]),
    ...pinConflictProblems(['SCI1:TX'], () => ['GPIO12']),
  ])
  assert.deepEqual(problems.map(problem => `${problem.severity}:${problem.source}:${problem.target}`), [
    'error:pin:SCI1:TX',
    'error:clock:PLLCLK clock',
    'error:generator:a.c:3',
    'warning:clock:SYSCLK clock',
  ])
  assert.equal(problems[1].message, 'configuration.outOfRange')
  assert.equal(problems[2].route, '/codeView')
})
