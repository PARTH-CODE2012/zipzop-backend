/**
 * What a failed job says to the person who started it.
 *
 * Until M7 closed, a failed job was a row in the store that nothing drew: the
 * credits had gone back, the progress bar had vanished, and the user was left
 * to guess whether anything had happened. The contract (§5.4) says a failure on
 * our side never costs the user anything — this is where they are told so.
 *
 * Pure, and shared by the AI tool rows and the export dialog, so the two cannot
 * drift into saying different things about the same failure.
 */

export interface FailedRun {
  status: 'failed' | 'cancelled' | 'queued' | 'running' | 'succeeded'
  error: { code: string; message: string } | null
  creditsReserved: number
}

/** The longest server message we will repeat. Ours are one short sentence; a
 * longer one is a library's text, and is not for a person to read. */
const MAX_DETAIL = 120

function creditsBack(credits: number): string {
  if (credits <= 0) return ''
  return ` Your ${credits} credit${credits === 1 ? '' : 's'} ${credits === 1 ? 'was' : 'were'} returned.`
}

/**
 * One or two sentences: what went wrong, and that it was not paid for.
 *
 * `UNSUPPORTED_MEDIA` and `RENDER_FAILED` carry a message we wrote ("We could
 * not find any speech in that file."), so it is shown. `INTERNAL` and anything
 * unrecognised are never shown verbatim: they are whatever failed, and since
 * M7 the server stops sending the exception's own text for them — the client
 * does not rely on that.
 */
export function describeFailure(run: FailedRun): string {
  if (run.status === 'cancelled') return `Cancelled.${creditsBack(run.creditsReserved)}`

  const code = run.error?.code ?? 'INTERNAL'
  const detail = (run.error?.message ?? '').trim()
  const safe = detail.length > 0 && detail.length <= MAX_DETAIL ? detail : ''

  switch (code) {
    case 'UNSUPPORTED_MEDIA':
      return `${sentence(safe || 'We could not work on that clip.')}${creditsBack(run.creditsReserved)}`
    case 'RENDER_FAILED':
      return `${safe ? `We could not render this project: ${lowerFirst(stripStop(safe))}.` : 'We could not render this project.'}${creditsBack(run.creditsReserved)}`
    default:
      return `Something went wrong on our side.${creditsBack(run.creditsReserved)}`
  }
}

/** Whether pressing the button again can plausibly give a different answer. A
 * clip with no speech in it will not grow some; a crash on our side might not
 * happen twice. */
export function isRetryable(run: FailedRun): boolean {
  if (run.status === 'cancelled') return true
  return (run.error?.code ?? 'INTERNAL') !== 'UNSUPPORTED_MEDIA'
}

function sentence(text: string): string {
  const trimmed = text.trim()
  return /[.!?]$/.test(trimmed) ? trimmed : `${trimmed}.`
}

function stripStop(text: string): string {
  return text.trim().replace(/[.!?]+$/, '')
}

function lowerFirst(text: string): string {
  return text.length > 0 ? text[0]!.toLowerCase() + text.slice(1) : text
}
