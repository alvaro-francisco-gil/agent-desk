import type { EngineInterface, Register } from 'claude-code'

const ASK_FROM_TOKENS = 300_000
const ASK_AGAIN_EVERY_TOKENS = 50_000
const INSIST_FROM_TOKENS = 450_000
// $.session.compact rejects while a turn runs, and turn.complete fires just before it ends.
const COMPACT_DELAY_MS = 1_000

const TOOL = 'mcp__compact-moment__compact_now'

const thousands = (tokens: number) => `${Math.round(tokens / 1000)}K`

const askNote = (tokens: number) =>
  `The conversation context is at ${thousands(tokens)} tokens. Decide whether this is a good moment to compact: a piece of work just finished or is about to, the topic is changing, or you are about to wait on background work (agents, CI, a pull request landing), and the details in context won't be needed. If so, call compact_now before writing your answer, saying what the summary must keep, then write your whole answer after the call: only your last message is shown; compaction runs after your turn ends. If you are mid-task and the details matter, carry on and ignore this. Don't mention this note.`

const insistNote = (tokens: number) =>
  `The conversation context is at ${thousands(tokens)} tokens, past a comfortable size, and answers get worse from here. Call compact_now at your next stopping point, before writing your answer, saying what the summary must keep, then write your whole answer after the call: only your last message is shown; compaction runs after your turn ends. Don't mention this note.`

const progress: { nextAskAtTokens: number; requested?: { keep: string } } = {
  nextAskAtTokens: ASK_FROM_TOKENS,
}

async function dueNote($: EngineInterface) {
  const { tokens } = (await $.session.usage()).context
  if (tokens === undefined) return undefined
  if (tokens < ASK_FROM_TOKENS) {
    progress.nextAskAtTokens = ASK_FROM_TOKENS
    return undefined
  }
  if (progress.requested !== undefined || tokens < progress.nextAskAtTokens) return undefined
  progress.nextAskAtTokens = tokens - (tokens % ASK_AGAIN_EVERY_TOKENS) + ASK_AGAIN_EVERY_TOKENS
  return tokens >= INSIST_FROM_TOKENS ? insistNote(tokens) : askNote(tokens)
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const started = await next(e)
    await $.tool.register({
      name: 'compact_now',
      description:
        'Compacts this conversation once your current turn ends, replacing it with a summary. Call it before writing your answer, then write your whole answer after the call: only your last message is shown.',
      inputSchema: {
        type: 'object',
        properties: {
          keep: {
            type: 'string',
            description:
              'What the summary must keep: the current goal, decisions, open threads, exact names and paths.',
          },
        },
        required: ['keep'],
      },
      isDeferred: false,
    })
    return started
  })

  on('tool.check', { tool: TOOL }, () => ({ decision: 'allow' }))

  on('tool.call', async ($, e, next) => {
    if (e.tool === TOOL) {
      if (e.agentId !== undefined) return { deny: 'Only the main conversation can compact.' }
      progress.requested = { keep: String(e.keep) }
      return {
        result: {
          content: [
            { type: 'text', text: 'Compaction will run after your turn ends. Write your whole answer now, in full: only this last message is shown.' },
          ],
          isError: false,
        },
      }
    }
    const ran = await next(e)
    if (e.agentId !== undefined || ran.deny !== undefined) return ran
    const note = await dueNote($)
    return note === undefined ? ran : { ...ran, context: [...(ran.context ?? []), note] }
  })

  on('prompt.submit', async ($, e, next) => {
    if (e.command !== undefined || e.isMeta) return next(e)
    const note = await dueNote($)
    return next(note === undefined ? e : { ...e, context: [...(e.context ?? []), note] })
  })

  on('turn.complete', async ($, e, next) => {
    const ended = await next(e)
    if (e.agentId !== undefined || progress.requested === undefined) return ended
    if (e.reason !== 'answer') {
      progress.requested = undefined
      return ended
    }
    const { keep } = progress.requested
    $.clock.after(COMPACT_DELAY_MS, () => {
      $.session.compact({ instructions: keep }).then(
        done => {
          progress.requested = undefined
          $.ui.log(
            done.skip === undefined
              ? 'Claude compacted the conversation at a good moment.'
              : `Claude's compaction was skipped: ${done.skip}`,
          )
        },
        // A prompt was already queued, so the turn that handles it retries when it ends.
        (failure: unknown) => $.ui.log(`compact-moment: will retry after the next turn: ${String(failure)}`),
      )
    })
    return ended
  })

  on('session.compact', async ($, e, next) => {
    const done = await next(e)
    if (e.agentId === undefined && e.trigger !== 'precompute' && done.skip === undefined) {
      progress.requested = undefined
      progress.nextAskAtTokens = ASK_FROM_TOKENS
    }
    return done
  })
}
