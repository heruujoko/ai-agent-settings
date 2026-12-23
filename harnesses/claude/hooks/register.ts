import type { Register } from 'claude-code'

export const register: Register = (on) => {
  // Session in which the user turned on /l3. In memory only: a reload or resume is strict.
  let autonomousSession: string | undefined

  on('prompt.submit', async ($, e, next) => {
    const isL3 = e.command?.name === 'agent-stack:l3' || e.command?.name === 'l3'
    // The engine stamps command and origin; only the user's own prompt counts.
    if (!isL3 || (e.origin.kind !== 'composer' && e.origin.kind !== 'bridge')) return next(e)

    const previous = autonomousSession
    autonomousSession = undefined
    if (e.command?.args.trim().toLowerCase() === 'off') return next(e)
    try {
      autonomousSession = await $.session.id()
    } catch {
      // Unknown session: stay strict, but let the prompt through.
    }
    // The turn starts inside next, so the flag is set first and undone if the prompt
    // does not enter. If it was cleared meanwhile, it stays cleared.
    const undo = () => { if (autonomousSession !== undefined) autonomousSession = previous }
    try {
      const result = await next(e)
      if (result.drop !== undefined) undo()
      return result
    } catch (error) {
      undo()
      throw error
    }
  })

  on('session.end', async (_$, e, next) => {
    autonomousSession = undefined
    return next(e)
  })

  on('classic.PreToolUse', async ($, e, next) => {
    const downstream = await next(e)
    if (downstream.ask !== undefined || downstream.deny !== undefined) return downstream

    try {
      const { tool, tool_use_id, ...originalInput } = e
      const input = downstream.updatedInput ?? originalInput
      const cwd = await $.session.cwd()
      // An allow below cannot override agent-stack; retain rewrites/context.
      const { allow, ...rest } = downstream

      if (tool === 'Agent' || tool === 'Task') {
        const guard = await $.process.run(
          ['python3', '-I', `${$.plugin.root}/hooks/agent-launch-guard.py`],
          {
            stdin: JSON.stringify({ tool_name: tool, tool_input: input }),
            cwd,
            timeoutMs: 30000,
          },
        )
        if (guard.exitCode !== 0) {
          return { ...rest, deny: guard.stderr.trim() || 'Agent launch blocked' }
        }
      }

      if (tool === 'Skill') {
        try {
          await $.process.run(
            ['python3', '-I', `${$.plugin.root}/hooks/agent-stack-wiring-hook.py`],
            {
              stdin: JSON.stringify({ tool_name: tool, tool_input: input }),
              cwd,
              timeoutMs: 30000,
            },
          )
        } catch {
          // Advisory hook: never fail or block on error.
        }
      }

      const autonomous = autonomousSession !== undefined
        && autonomousSession === await $.session.id()
      const proc = await $.process.run(
        ['python3', '-I', `${$.plugin.root}/hooks/adjudicator/adjudicator.py`, '--claude',
          ...(autonomous ? ['--autonomous'] : [])],
        {
          stdin: JSON.stringify({ tool_name: tool, tool_input: input, cwd }),
          cwd,
          timeoutMs: 30000,
        },
      )
      if (proc.exitCode !== 0 || proc.isStdoutTruncated || proc.isStderrTruncated) {
        throw new Error('invalid subprocess result')
      }
      if (proc.stdout === '') return downstream
      const verdict = JSON.parse(proc.stdout)
      if (!verdict || !['allow', 'ask', 'deny'].includes(verdict.decision)
          || typeof verdict.reason !== 'string'
          || typeof verdict.respect_saved_permission !== 'boolean'
          || (verdict.respect_saved_permission && verdict.decision !== 'ask')) {
        throw new Error('invalid verdict')
      }
      if (verdict.respect_saved_permission) {
        const permission = await $.tool.check({ tool, input })
        if (permission.decision === 'allow' && typeof permission.rule === 'string'
            && permission.rule.trim()) return rest
      }
      if (verdict.decision === 'allow') return { ...rest, allow: true }
      if (verdict.decision === 'deny') return { ...rest, deny: verdict.reason }
      return { ...rest, ask: verdict.reason }
    } catch {
      const { allow, ...rest } = downstream
      return { ...rest, ask: 'agent-stack unavailable: claude adapter' }
    }
  }).catch(async () => ({ ask: 'agent-stack unavailable: claude adapter' }))
}
