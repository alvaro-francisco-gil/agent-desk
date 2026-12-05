import { expect, mock, test } from 'claude-code/testing'

const TOOL = 'mcp__compact-moment__compact_now'

function engine(on: Parameters<Parameters<typeof test>[1]>[1], tokens: { now: number }) {
  on('session.usage', () => ({ value: { startedAt: 0, rateLimits: [], context: { tokens: tokens.now, window: 1_000_000 } } }))
  on('tool.call', () => ({ result: {} }))
}

async function noteAfterBash($: Parameters<Parameters<typeof test>[1]>[0]) {
  const ran = await $.tool.call({ tool: 'Bash', command: 'ls' })
  return ran.context?.[0]
}

test('below 300K Claude hears nothing', async ($, on) => {
  engine(on, { now: 299_000 })
  expect(await noteAfterBash($)).toBeUndefined()
})

test('from 300K it asks once per 50K of growth', async ($, on) => {
  const tokens = { now: 310_000 }
  engine(on, tokens)
  expect(await noteAfterBash($)).toContain('310K')
  tokens.now = 340_000
  expect(await noteAfterBash($)).toBeUndefined()
  tokens.now = 351_000
  expect(await noteAfterBash($)).toContain('351K')
})

test('from 450K the note insists', async ($, on) => {
  engine(on, { now: 460_000 })
  expect(await noteAfterBash($)).toContain('next stopping point')
})

test('compact_now compacts when the turn ends, keeping what Claude asked', async ($, on) => {
  engine(on, { now: 310_000 })
  const instructions: (string | undefined)[] = []
  on('session.compact', (_, e) => {
    instructions.push(e.instructions)
    return { messages: [{ role: 'user', text: 'summary', toolUses: [] }] }
  })
  on('ui.log', () => ({ value: undefined }))
  on('turn.complete', () => ({ text: 'answer' }))
  const clock = mock.clock(on)

  await $.tool.call({ tool: TOOL, keep: 'the plan' })
  expect(instructions).toEqual([])
  await $.turn.complete({ turnId: 't', reason: 'answer', answer: 'answer', durationMs: 1, isAborted: false })
  await clock.advance(1_100)
  expect(instructions).toEqual(['the plan'])
})

test('an interrupted turn drops the request', async ($, on) => {
  engine(on, { now: 310_000 })
  const instructions: unknown[] = []
  on('session.compact', (_, e) => {
    instructions.push(e.instructions)
    return { messages: [] }
  })
  on('turn.complete', () => ({ text: '' }))
  const clock = mock.clock(on)

  await $.tool.call({ tool: TOOL, keep: 'the plan' })
  await $.turn.complete({ turnId: 't', reason: 'aborted', answer: '', durationMs: 1, isAborted: true })
  await clock.advance(1_100)
  expect(instructions).toEqual([])
})
