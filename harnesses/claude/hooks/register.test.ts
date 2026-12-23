import type { Register } from 'claude-code'
import { test, expect } from 'claude-code/testing'

// Observe the permission result itself: this harness lets an ask reach the mock tool.
const observer = {
  name: 'permission-observer',
  tier: 'prepend' as const,
  register: ((on) => {
    on('classic.PreToolUse', async ($, e, next) => {
      const result = await next(e)
      await $.store.set('observed', result)
      return result
    })
  }) satisfies Register,
}

const ask = { decision: 'ask', reason: 'jev: human_ask', respect_saved_permission: true }

for (const [name, permission, expected] of [
  ['saved allow', { decision: 'allow', rule: 'Bash(make)' }, undefined],
  ['mode allow', { decision: 'allow' }, 'jev: human_ask'],
  ['empty rule', { decision: 'allow', rule: '' }, 'jev: human_ask'],
  ['native ask', { decision: 'ask', rule: 'Bash(make)' }, 'jev: human_ask'],
  ['native deny', { decision: 'deny', rule: 'Bash(make)' }, 'jev: human_ask'],
] as const) {
  test(name, { plugins: [observer] }, async ($, on) => {
    let observed: unknown
    on('store.set', async (_$, e) => { observed = e.value; return { value: undefined } })
    on('classic.PreToolUse', async () => ({}))
    on('session.cwd', async () => ({ value: '/tmp' }))
    on('process.run', async (_$, e) => {
      expect(e.argv[0]).toBe('python3')
      expect(e.argv[1]).toBe('-I')
      expect(e.argv[2]).toMatch(/\/hooks\/adjudicator\/adjudicator\.py$/)
      expect(e.argv[3]).toBe('--claude')
      expect(JSON.parse(e.init!.stdin!)).toEqual({
        tool_name: 'Bash', tool_input: { command: 'make' }, cwd: '/tmp',
      })
      return { value: { exitCode: 0, stdout: JSON.stringify(ask), stderr: '',
               isStdoutTruncated: false, isStderrTruncated: false } }
    })
    on('tool.check', async () => permission)
    on('tool.call', async () => ({ result: 'mock' }))
    await $.tool.call({ tool: 'Bash', command: 'make' })
    expect(observed).toEqual(expected ? { ask: expected } : {})
  })
}

for (const verdict of [
  { decision: 'deny', reason: 'jev rejected', respect_saved_permission: false },
  { decision: 'allow', reason: 'jev allowed', respect_saved_permission: false },
  { decision: 'ask', reason: 'provider failed', respect_saved_permission: false },
]) {
  test(verdict.reason, { plugins: [observer] }, async ($, on) => {
    let observed: unknown
    on('store.set', async (_$, e) => { observed = e.value; return { value: undefined } })
    on('classic.PreToolUse', async () => ({}))
    on('session.cwd', async () => ({ value: '/tmp' }))
    on('process.run', async () => ({ value: { exitCode: 0, stdout: JSON.stringify(verdict),
      stderr: '', isStdoutTruncated: false, isStderrTruncated: false } }))
    on('tool.check', async () => { throw new Error('must not query') })
    on('tool.call', async () => ({ result: 'mock' }))
    await $.tool.call({ tool: 'Bash', command: 'make' })
    expect(observed).toEqual(verdict.decision === 'allow' ? { allow: true } :
      { [verdict.decision]: verdict.reason })
  })
}

for (const restriction of [{ ask: 'other hook' }, { deny: 'other hook' }]) {
  test('preserves ' + Object.keys(restriction)[0], { plugins: [observer] }, async ($, on) => {
    let observed: unknown
    on('store.set', async (_$, e) => { observed = e.value; return { value: undefined } })
    on('classic.PreToolUse', async () => restriction)
    on('process.run', async () => { throw new Error('must not run') })
    on('tool.call', async () => ({ result: 'mock' }))
    await $.tool.call({ tool: 'Bash', command: 'make' })
    expect(observed).toEqual(restriction)
  })
}

for (const failure of ['downstream', 'cwd', 'query', 'process', 'exit', 'truncated',
                       'stderr', 'json', 'shape', 'eligibility']) {
  test('fails to human: ' + failure, { plugins: [observer] }, async ($, on) => {
    let observed: unknown
    on('store.set', async (_$, e) => { observed = e.value; return { value: undefined } })
    on('classic.PreToolUse', async () => {
      if (failure === 'downstream') throw new Error('downstream unavailable')
      return { allow: true }
    })
    on('session.cwd', async () => {
      if (failure === 'cwd') throw new Error('cwd unavailable')
      return { value: '/tmp' }
    })
    on('process.run', async () => {
      if (failure === 'process') throw new Error('timeout or cannot spawn')
      return { value: { exitCode: failure === 'exit' ? 1 : 0,
        stdout: failure === 'json' ? 'invalid' : JSON.stringify(failure === 'shape' ? {} :
          failure === 'eligibility' ? { ...ask, decision: 'allow' } : ask),
        stderr: '', isStdoutTruncated: failure === 'truncated',
        isStderrTruncated: failure === 'stderr' } }
    })
    on('tool.check', async () => { throw new Error('query unavailable') })
    on('tool.call', async () => ({ result: 'mock' }))
    await $.tool.call({ tool: 'Bash', command: 'make' })
    expect(observed).toEqual({ ask: 'agent-stack unavailable: claude adapter' })
  })
}

test('checks effective rewritten input and preserves context', { plugins: [observer] }, async ($, on) => {
  let observed: unknown
  on('store.set', async (_$, e) => { observed = e.value; return { value: undefined } })
  const downstream = { updatedInput: { command: 'make && something-else' },
                       additionalContext: ['another hook'] }
  on('classic.PreToolUse', async () => downstream)
  on('session.cwd', async () => ({ value: '/tmp' }))
  on('process.run', async (_$, e) => {
    expect(JSON.parse(e.init!.stdin!).tool_input).toEqual(downstream.updatedInput)
    return { value: { exitCode: 0, stdout: JSON.stringify(ask), stderr: '',
             isStdoutTruncated: false, isStderrTruncated: false } }
  })
  on('tool.check', async (_$, e) => {
    expect(e.input).toEqual(downstream.updatedInput)
    return { decision: 'ask' }
  })
  on('tool.call', async () => ({ result: 'mock' }))
  await $.tool.call({ tool: 'Bash', command: 'make' })
  expect(observed).toEqual({ ...downstream, ask: 'jev: human_ask' })
})

for (const toolName of ['Agent', 'Task'] as const) {
  test(`agent-launch-guard denies ${toolName} with stderr reason`, { plugins: [observer] }, async ($, on) => {
    let observed: unknown
    const calls: string[] = []
    on('store.set', async (_$, e) => { observed = e.value; return { value: undefined } })
    on('classic.PreToolUse', async () => ({ allow: true }))
    on('session.cwd', async () => ({ value: '/tmp' }))
    on('process.run', async (_$, e) => {
      calls.push(e.argv[2])
      expect(e.argv[0]).toBe('python3')
      expect(e.argv[1]).toBe('-I')
      expect(e.argv[2]).toMatch(/\/hooks\/agent-launch-guard\.py$/)
      expect(JSON.parse(e.init!.stdin!)).toEqual({
        tool_name: toolName,
        tool_input: { isolation: 'worktree', prompt: 'hi' },
      })
      return { value: { exitCode: 2, stdout: '', stderr: 'Agent launch blocked: omit isolation.\n',
               isStdoutTruncated: false, isStderrTruncated: false } }
    })
    on('tool.call', async () => ({ result: 'mock' }))
    await $.tool.call({ tool: toolName, isolation: 'worktree', prompt: 'hi' })
    expect(calls).toHaveLength(1)
    expect(observed).toEqual({ deny: 'Agent launch blocked: omit isolation.' })
  })
}

test('agent-launch-guard uses fallback message when stderr is empty', { plugins: [observer] }, async ($, on) => {
  let observed: unknown
  on('store.set', async (_$, e) => { observed = e.value; return { value: undefined } })
  on('classic.PreToolUse', async () => ({}))
  on('session.cwd', async () => ({ value: '/tmp' }))
  on('process.run', async () => ({
    value: { exitCode: 2, stdout: '', stderr: '   ',
             isStdoutTruncated: false, isStderrTruncated: false },
  }))
  on('tool.call', async () => ({ result: 'mock' }))
  await $.tool.call({ tool: 'Agent', effort: 'high' })
  expect(observed).toEqual({ deny: 'Agent launch blocked' })
})

test('agent-stack-wiring-hook is advisory and passes through to adjudicator', { plugins: [observer] }, async ($, on) => {
  let observed: unknown
  const calls: string[] = []
  const downstream = { additionalContext: ['existing'] }
  on('store.set', async (_$, e) => { observed = e.value; return { value: undefined } })
  on('classic.PreToolUse', async () => downstream)
  on('session.cwd', async () => ({ value: '/tmp' }))
  on('process.run', async (_$, e) => {
    calls.push(e.argv[2])
    if (e.argv[2].endsWith('/hooks/agent-stack-wiring-hook.py')) {
      throw new Error('wiring hook crashed')
    }
    return {
      value: {
        exitCode: 0,
        stdout: JSON.stringify({ decision: 'allow', reason: 'jev allowed', respect_saved_permission: false }),
        stderr: '',
        isStdoutTruncated: false,
        isStderrTruncated: false,
      },
    }
  })
  on('tool.call', async () => ({ result: 'mock' }))
  await $.tool.call({ tool: 'Skill', skill: 'codework' })
  expect(calls).toHaveLength(2)
  expect(calls[0]).toMatch(/\/hooks\/agent-stack-wiring-hook\.py$/)
  expect(calls[1]).toMatch(/\/hooks\/adjudicator\/adjudicator\.py$/)
  expect(observed).toEqual({ ...downstream, allow: true })
})

type Kit = Parameters<NonNullable<Parameters<typeof test>[2]>>
type Submit = Parameters<Kit[0]['prompt']['submit']>[0]

// Mocks everything beneath the adapter; `argv` holds the last adjudicator flags.
const session = (on: Kit[1]) => {
  const state = { id: 's1', idFails: false, drop: false, submitFails: false,
                  during: async () => {}, argv: [] as readonly string[], observed: undefined as unknown }
  on('store.set', async (_$, e) => { state.observed = e.value; return { value: undefined } })
  on('classic.PreToolUse', async () => ({}))
  on('session.cwd', async () => ({ value: '/tmp' }))
  on('session.id', async () => {
    if (state.idFails) throw new Error('id unavailable')
    return { value: state.id }
  })
  on('session.end', async (_$, e) => ({ sessionId: e.sessionId }))
  on('prompt.submit', async (_$, e) => {
    await state.during()
    if (state.submitFails) throw new Error('submit failed')
    return state.drop ? { drop: 'blocked' } : { text: e.text, origin: e.origin }
  })
  on('process.run', async (_$, e) => {
    if (e.argv[2]?.endsWith('/adjudicator.py')) state.argv = e.argv.slice(3)
    return { value: { exitCode: 0, stderr: '', isStdoutTruncated: false, isStderrTruncated: false,
      stdout: JSON.stringify({ decision: 'allow', reason: 'ok', respect_saved_permission: false }) } }
  })
  on('tool.call', async () => ({ result: 'mock' }))
  return state
}

const l3 = (args = '', kind = 'composer', name = 'agent-stack:l3') => ({
  text: `/${name} ${args}`.trim(), command: { name, args }, wait: false, origin: { kind },
}) as Submit

const flags = async ($: Kit[0], state: ReturnType<typeof session>) => {
  state.argv = []
  await $.tool.call({ tool: 'Bash', command: 'make' })
  return state.argv
}

const STRICT = ['--claude']
const RELAXED = ['--claude', '--autonomous']

for (const [name, prompt] of [
  ['typed /agent-stack:l3', l3('fix the bug')],
  ['typed /l3', l3('', 'composer', 'l3')],
  ['bridge /agent-stack:l3', l3('', 'bridge')],
] as const) {
  test('autonomous on: ' + name, { plugins: [observer] }, async ($, on) => {
    const state = session(on)
    expect(await flags($, state)).toEqual(STRICT)
    expect(await $.prompt.submit(prompt)).toEqual({ text: prompt.text, origin: prompt.origin })
    expect(await flags($, state)).toEqual(RELAXED)
  })
}

for (const [name, prompt] of [
  ['peer', l3('', 'peer')],
  ['scheduled-trigger', l3('', 'scheduled-trigger')],
  ['sdk', l3('', 'sdk')],
  ['plain text', { text: 'please run /l3 and /agent-stack:l3', wait: false,
                   origin: { kind: 'composer' } } as Submit],
  ['another command', l3('l3', 'composer', 'other:l3')],
] as const) {
  test('autonomous stays off: ' + name, { plugins: [observer] }, async ($, on) => {
    const state = session(on)
    await $.prompt.submit(prompt)
    expect(await flags($, state)).toEqual(STRICT)
  })
}

test('autonomous stays off: Skill tool call', { plugins: [observer] }, async ($, on) => {
  const state = session(on)
  await $.tool.call({ tool: 'Skill', skill: 'agent-stack:l3' })
  expect(state.argv).toEqual(STRICT)
  expect(await flags($, state)).toEqual(STRICT)
})

test('autonomous is on for calls made while the prompt is entering', { plugins: [observer] }, async ($, on) => {
  const state = session(on)
  let inside: readonly string[] = []
  state.during = async () => { inside = await flags($, state) }
  await $.prompt.submit(l3())
  expect(inside).toEqual(RELAXED)
})

for (const args of ['off', '  OFF ']) {
  test(`/l3 ${JSON.stringify(args)} restores strict`, { plugins: [observer] }, async ($, on) => {
    const state = session(on)
    await $.prompt.submit(l3())
    expect(await flags($, state)).toEqual(RELAXED)
    await $.prompt.submit(l3(args))
    expect(await flags($, state)).toEqual(STRICT)
  })
}

test('a dropped /l3 off still restores strict', { plugins: [observer] }, async ($, on) => {
  const state = session(on)
  await $.prompt.submit(l3())
  state.drop = true
  await $.prompt.submit(l3('off'))
  expect(await flags($, state)).toEqual(STRICT)
})

test('session.end restores strict', { plugins: [observer] }, async ($, on) => {
  const state = session(on)
  await $.prompt.submit(l3())
  expect(await flags($, state)).toEqual(RELAXED)
  await $.session.end({ reason: 'clear', sessionId: 's1' } as Parameters<typeof $.session.end>[0])
  expect(await flags($, state)).toEqual(STRICT)
})

test('a changed session id is strict', { plugins: [observer] }, async ($, on) => {
  const state = session(on)
  await $.prompt.submit(l3())
  state.id = 's2'
  expect(await flags($, state)).toEqual(STRICT)
})

test('a dropped prompt does not activate', { plugins: [observer] }, async ($, on) => {
  const state = session(on)
  state.drop = true
  expect(await $.prompt.submit(l3())).toEqual({ drop: 'blocked' })
  expect(await flags($, state)).toEqual(STRICT)
})

test('a dropped repeat keeps the earlier activation', { plugins: [observer] }, async ($, on) => {
  const state = session(on)
  await $.prompt.submit(l3())
  state.drop = true
  await $.prompt.submit(l3('again'))
  expect(await flags($, state)).toEqual(RELAXED)
})

test('a failed prompt does not activate', { plugins: [observer] }, async ($, on) => {
  const state = session(on)
  state.submitFails = true
  try { await $.prompt.submit(l3()) } catch { /* the engine may surface it */ }
  expect(await flags($, state)).toEqual(STRICT)
})

test('an unreadable session id at activation stays strict and passes the prompt', { plugins: [observer] }, async ($, on) => {
  const state = session(on)
  state.idFails = true
  expect(await $.prompt.submit(l3())).toEqual({ text: '/agent-stack:l3', origin: { kind: 'composer' } })
  state.idFails = false
  expect(await flags($, state)).toEqual(STRICT)
})

test('an unreadable session id at a tool call asks', { plugins: [observer] }, async ($, on) => {
  const state = session(on)
  await $.prompt.submit(l3())
  state.idFails = true
  expect(await flags($, state)).toEqual([])
  expect(state.observed).toEqual({ ask: 'agent-stack unavailable: claude adapter' })
})

test('empty adjudicator output preserves the downstream result', { plugins: [observer] }, async ($, on) => {
  let observed: unknown
  const downstream = { allow: true, updatedInput: { command: 'make' }, additionalContext: ['existing'] }
  on('store.set', async (_$, e) => { observed = e.value; return { value: undefined } })
  on('classic.PreToolUse', async () => downstream)
  on('session.cwd', async () => ({ value: '/tmp' }))
  on('process.run', async () => ({ value: { exitCode: 0, stdout: '', stderr: '',
    isStdoutTruncated: false, isStderrTruncated: false } }))
  on('tool.call', async () => ({ result: 'mock' }))
  await $.tool.call({ tool: 'Bash', command: 'make' })
  expect(observed).toEqual(downstream)
})
