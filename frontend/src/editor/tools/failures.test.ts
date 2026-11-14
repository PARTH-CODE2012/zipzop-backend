/**
 * What a failed job tells the user. The two things worth pinning: it always says
 * the credits came back (the contract's promise, §5.4), and it never repeats
 * text the server did not write for a person.
 */

import { describe, expect, it } from 'vitest'

import { describeFailure, isRetryable, type FailedRun } from './failures'

const failed = (code: string, message: string, creditsReserved = 4): FailedRun => ({
  status: 'failed',
  error: { code, message },
  creditsReserved,
})

describe('describeFailure', () => {
  it('repeats our own message and says the credits came back', () => {
    expect(
      describeFailure(failed('UNSUPPORTED_MEDIA', 'We could not find any speech in that file.')),
    ).toBe('We could not find any speech in that file. Your 4 credits were returned.')
  })

  it('says "credit" in the singular', () => {
    expect(describeFailure(failed('UNSUPPORTED_MEDIA', 'No speech.', 1))).toBe(
      'No speech. Your 1 credit was returned.',
    )
  })

  it('names a render failure without shouting the server text', () => {
    expect(describeFailure(failed('RENDER_FAILED', 'This timeline references no media.'))).toBe(
      'We could not render this project: this timeline references no media. Your 4 credits were returned.',
    )
  })

  it('never shows an internal error, whatever text came with it', () => {
    const text = describeFailure(
      failed('INTERNAL', 'could not connect to postgres://admin:PLACEHOLDER@10.0.3.5:5432/prod'),
    )
    expect(text).toBe('Something went wrong on our side. Your 4 credits were returned.')
    expect(text).not.toContain('PLACEHOLDER')
  })

  it('treats a code it has never seen like an internal one', () => {
    expect(describeFailure(failed('SOMETHING_NEW', 'x'.repeat(40)))).toMatch(
      /^Something went wrong/,
    )
  })

  it('drops a message too long to be ours', () => {
    const text = describeFailure(failed('RENDER_FAILED', 'x'.repeat(500)))
    expect(text).toBe('We could not render this project. Your 4 credits were returned.')
  })

  it('does not promise a refund of nothing', () => {
    expect(describeFailure(failed('INTERNAL', '', 0))).toBe('Something went wrong on our side.')
  })

  it('says a cancelled job was refunded too', () => {
    expect(describeFailure({ status: 'cancelled', error: null, creditsReserved: 2 })).toBe(
      'Cancelled. Your 2 credits were returned.',
    )
  })
})

describe('isRetryable', () => {
  it('does not offer a retry for a clip that cannot be worked on', () => {
    expect(isRetryable(failed('UNSUPPORTED_MEDIA', 'No speech.'))).toBe(false)
  })

  it('offers one after a crash, a failed render or a cancel', () => {
    expect(isRetryable(failed('INTERNAL', ''))).toBe(true)
    expect(isRetryable(failed('RENDER_FAILED', ''))).toBe(true)
    expect(isRetryable({ status: 'cancelled', error: null, creditsReserved: 1 })).toBe(true)
  })
})
