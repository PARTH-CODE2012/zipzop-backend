'use client'

/**
 * The export dialog — contract §6.2.
 *
 * **A header action, not a rail mode.** The rail is one mode at a time and each
 * mode acts on a selection; an export acts on the whole project, so putting it
 * there would mean a seventh icon that behaves unlike the other six
 * (`docs/15-m5-readiness.md` §5).
 *
 * Three things it has to get right, and each is a way this goes wrong:
 *
 * **The price is on the button before the click.** `POST /jobs/estimate` is the
 * same function `POST /jobs` prices with — contract §6.1 calls it *"exact, not
 * indicative"* — so what is shown is what is charged. A price that appears
 * after the click is the bug users report as theft.
 *
 * **`blockedBy` is shown as a reason, not as a disabled button.** A greyed-out
 * 4K option with no explanation is indistinguishable from a broken one; the
 * server already says *which* plan is needed, so the dialog says it too.
 *
 * **The timeline version goes with the request.** If the document has moved
 * since the dialog opened — an autosave landing mid-thought — the server
 * answers `409` rather than rendering something the user is no longer looking
 * at. The dialog re-reads the version at submit rather than at open, so the
 * ordinary case never trips it, and the conflict that remains is a real one.
 */

import { useCallback, useEffect, useMemo, useState } from 'react'
import Link from 'next/link'

import {
  createJob,
  estimateJob,
  getExportDownload,
  type EstimateResponse,
  type JobResponse,
} from '@/lib/api/endpoints'
import { paywallFor } from '@/billing/paywall'
import { useEditor } from '@/editor/state/store'
import { describeFailure, isRetryable } from '@/editor/tools/failures'
import { pollJob } from '@/editor/tools/job-watch'
import { isRunning, useTools, type ToolRun } from '@/editor/tools/jobs-store'

export const RESOLUTIONS = [
  { value: '720p', label: '720p', height: 720 },
  { value: '1080p', label: '1080p', height: 1080 },
  { value: '2160p', label: '4K', height: 2160 },
] as const

export const ASPECTS = [
  { value: '9:16', label: 'Vertical' },
  { value: '1:1', label: 'Square' },
  { value: '16:9', label: 'Wide' },
] as const

export type Resolution = (typeof RESOLUTIONS)[number]['value']
export type Aspect = (typeof ASPECTS)[number]['value']

export interface ExportDialogProps {
  open: boolean
  onClose: () => void
  /** Called with the created job so the caller can follow its progress. */
  onStarted?: (job: JobResponse) => void
}

/** The sentence for a `blockedBy` code, or `null` when nothing is blocking. */
export function blockedReason(estimate: EstimateResponse | null): string | null {
  if (!estimate || !estimate.blockedBy) return null
  switch (estimate.blockedBy) {
    case 'PLAN_LIMIT_EXCEEDED':
      return 'This resolution is not included in your plan.'
    case 'INSUFFICIENT_CREDITS':
      return 'Not enough credits for this export.'
    case 'FAIR_USE_EXCEEDED':
      return 'This account has passed its monthly fair-use ceiling.'
    default:
      // A code we do not have a sentence for is still shown rather than
      // swallowed: an unexplained disabled button is worse than a bare code.
      return estimate.blockedBy
  }
}

export function ExportDialog({ open, onClose, onStarted }: ExportDialogProps) {
  const projectId = useEditor((state) => state.projectId)
  const [resolution, setResolution] = useState<Resolution>('1080p')
  const [aspect, setAspect] = useState<Aspect>('9:16')
  const [estimate, setEstimate] = useState<EstimateResponse | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  // The export being followed. **The dialog stays open once it starts** and shows
  // the job through to the file: until it did, an export finished somewhere the
  // user was never told about, and there was no way to get the file out.
  const [jobId, setJobId] = useState<string | null>(null)
  const run = useTools((state) => (jobId ? state.runs[jobId] : undefined))
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState<string | null>(null)

  // The socket normally says when it is done. The poll is what makes it true
  // when the socket is down — contract §8: the stream is an optimisation, never
  // the source of truth. It runs even with the dialog closed (the component
  // stays mounted), so reopening it shows the finished file.
  useEffect(() => {
    if (!jobId) return
    const abort = new AbortController()
    pollJob(jobId, {
      signal: abort.signal,
      onUpdate: (job) => useTools.getState().ingest(job),
    }).catch(() => {
      // Aborted on unmount, or the network is down: the socket and the next
      // open both read the job again, so nothing is lost by stopping here.
    })
    return () => abort.abort()
  }, [jobId])

  const request = useCallback(
    (version: number) => ({
      tool: 'export' as const,
      projectId,
      input: {
        timelineVersion: version,
        preset: {
          resolution,
          aspectRatio: aspect,
          quality: 'high' as const,
          format: 'mp4' as const,
        },
      },
    }),
    [projectId, resolution, aspect],
  )

  // Re-priced whenever the preset changes, because the ceiling depends on it:
  // 1080p may be affordable and allowed where 4K is neither.
  useEffect(() => {
    if (!open || !projectId) return
    let cancelled = false
    setEstimate(null)
    const version = useEditor.getState().version
    estimateJob(request(version) as never)
      .then((result) => {
        if (!cancelled) setEstimate(result)
      })
      .catch(() => {
        if (!cancelled) setEstimate(null)
      })
    return () => {
      cancelled = true
    }
  }, [open, projectId, request])

  const blocked = useMemo(() => blockedReason(estimate), [estimate])
  // The way out of the block, from the same code the sentence came from.
  const wall = useMemo(
    () => paywallFor(estimate?.blockedBy ?? null, estimate?.blockedDetails ?? {}),
    [estimate],
  )

  async function submit() {
    if (!projectId) return
    setBusy(true)
    setError(null)
    try {
      // The version is read *now*, not when the dialog opened: an autosave
      // between the two is an ordinary thing that should not become a 409.
      const version = useEditor.getState().version
      const job = await createJob(request(version) as never, crypto.randomUUID())
      useTools.getState().ingest(job)
      setSaveError(null)
      setJobId(job.id)
      onStarted?.(job)
    } catch (cause) {
      const code = (cause as { code?: string }).code
      setError(
        code === 'VERSION_CONFLICT'
          ? 'This project changed while the dialog was open. Close it and try again.'
          : ((cause as Error).message ?? 'The export could not be started.'),
      )
    } finally {
      setBusy(false)
    }
  }

  async function download() {
    if (!run?.outputAssetId) return
    setSaving(true)
    setSaveError(null)
    try {
      const link = await getExportDownload(run.outputAssetId)
      saveFile(link.downloadUrl, link.filename)
    } catch (cause) {
      const code = (cause as { code?: string }).code
      setSaveError(
        code === 'NOT_FOUND'
          ? ((cause as Error).message ?? 'This export is no longer available.')
          : 'The download could not be started. Try again.',
      )
    } finally {
      setSaving(false)
    }
  }

  if (!open) return null

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center"
      style={{ background: 'rgba(0,0,0,0.6)' }}
      data-testid="export-dialog"
    >
      <div
        className="flex w-80 flex-col gap-4 p-5"
        style={{
          background: 'var(--color-surface-2)',
          border: '1px solid var(--color-rule)',
          borderRadius: 'var(--radius-lg)',
        }}
      >
        <h2 className="text-sm font-semibold">Export</h2>

        {run ? (
          <ExportStatus
            run={run}
            saving={saving}
            saveError={saveError}
            onDownload={() => void download()}
            onCancel={() => void useTools.getState().cancel(run.jobId)}
            onReset={() => setJobId(null)}
            onClose={onClose}
          />
        ) : (
          <>
            <Choice
              label="Resolution"
              options={RESOLUTIONS}
              value={resolution}
              onChange={(next) => setResolution(next as Resolution)}
              testId="export-resolution"
            />
            <Choice
              label="Shape"
              options={ASPECTS}
              value={aspect}
              onChange={(next) => setAspect(next as Aspect)}
              testId="export-aspect"
            />

            {blocked && (
              <div
                className="flex flex-col gap-1 text-xs"
                style={{ color: 'var(--color-warning)' }}
                data-testid="export-blocked"
              >
                <span>{blocked}</span>
                {/* **No dead ends.** A greyed-out button with a sentence and
                nowhere to press is where somebody decides the product is not
                worth it. `paywallFor` reads the plan the *server* named, so
                this link follows a repricing without being edited. */}
                {wall && (
                  <Link
                    href={wall.href}
                    className="self-start underline"
                    style={{ color: 'var(--color-accent)' }}
                    data-testid="export-unblock"
                  >
                    {wall.action}
                  </Link>
                )}
              </div>
            )}
            {error && (
              <p
                className="text-xs"
                style={{ color: 'var(--color-danger)' }}
                data-testid="export-error"
              >
                {error}
              </p>
            )}

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="px-3 py-1.5 text-xs"
                style={{ border: '1px solid var(--color-rule)', borderRadius: 'var(--radius-sm)' }}
                data-testid="export-cancel"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={submit}
                disabled={busy || !!blocked || !estimate}
                className="ml-auto px-3 py-1.5 text-xs font-semibold"
                style={{
                  background:
                    blocked || !estimate ? 'var(--color-surface-3)' : 'var(--color-accent)',
                  color: blocked || !estimate ? 'var(--color-ink-3)' : 'var(--color-accent-ink)',
                  borderRadius: 'var(--radius-sm)',
                }}
                data-testid="export-start"
              >
                {/* The price on the button itself, which is the whole point of
                pricing before the click. */}
                {busy
                  ? 'Starting…'
                  : estimate
                    ? `Export · ${estimate.credits} credits`
                    : 'Pricing…'}
              </button>
            </div>
          </>
        )}
      </div>
    </div>
  )
}

function ExportStatus({
  run,
  saving,
  saveError,
  onDownload,
  onCancel,
  onReset,
  onClose,
}: {
  run: ToolRun
  saving: boolean
  saveError: string | null
  onDownload: () => void
  onCancel: () => void
  onReset: () => void
  onClose: () => void
}) {
  if (isRunning(run)) {
    return (
      <div className="flex flex-col gap-3" data-testid="export-running">
        <div className="flex items-baseline justify-between text-xs">
          <span>{run.status === 'queued' ? 'Waiting for a free slot…' : 'Exporting…'}</span>
          <span className="tnum" style={{ color: 'var(--color-ink-3)' }}>
            {run.progress}%
          </span>
        </div>
        {/* Real checkpoints from the renderer's own progress, not a timer. */}
        <div
          className="h-1 overflow-hidden rounded"
          style={{ background: 'var(--color-rule)' }}
          role="progressbar"
          aria-valuenow={run.progress}
          aria-valuemin={0}
          aria-valuemax={100}
        >
          <div
            className="h-full transition-[width] duration-300"
            style={{ width: `${run.progress}%`, background: 'var(--color-accent-line)' }}
          />
        </div>
        <p className="text-xs" style={{ color: 'var(--color-ink-3)' }}>
          You can close this and keep editing; the file will be here when it is done.
        </p>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onCancel}
            className="px-3 py-1.5 text-xs"
            style={{ border: '1px solid var(--color-rule)', borderRadius: 'var(--radius-sm)' }}
            data-testid="export-cancel-job"
          >
            Cancel export
          </button>
          <button
            type="button"
            onClick={onClose}
            className="ml-auto px-3 py-1.5 text-xs"
            style={{ border: '1px solid var(--color-rule)', borderRadius: 'var(--radius-sm)' }}
            data-testid="export-hide"
          >
            Close
          </button>
        </div>
      </div>
    )
  }

  if (run.status === 'succeeded') {
    return (
      <div className="flex flex-col gap-3" data-testid="export-done">
        <p className="text-xs">
          {run.outputAssetId
            ? 'Your export is ready.'
            : 'The export finished, but its file is not available. Export again.'}
        </p>
        {saveError && (
          <p
            className="text-xs"
            style={{ color: 'var(--color-danger)' }}
            data-testid="export-save-error"
          >
            {saveError}
          </p>
        )}
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={onReset}
            className="px-3 py-1.5 text-xs"
            style={{ border: '1px solid var(--color-rule)', borderRadius: 'var(--radius-sm)' }}
            data-testid="export-again"
          >
            Export again
          </button>
          {run.outputAssetId && (
            <button
              type="button"
              onClick={onDownload}
              disabled={saving}
              className="ml-auto px-3 py-1.5 text-xs font-semibold disabled:opacity-60"
              style={{
                background: 'var(--color-accent)',
                color: 'var(--color-accent-ink)',
                borderRadius: 'var(--radius-sm)',
              }}
              data-testid="export-download"
            >
              {saving ? 'Preparing…' : 'Download'}
            </button>
          )}
        </div>
      </div>
    )
  }

  // failed or cancelled: said plainly, with the credits.
  return (
    <div className="flex flex-col gap-3" data-testid="export-failed">
      <p role="alert" className="text-xs" style={{ color: 'var(--color-danger)' }}>
        {describeFailure(run)}
      </p>
      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onClose}
          className="px-3 py-1.5 text-xs"
          style={{ border: '1px solid var(--color-rule)', borderRadius: 'var(--radius-sm)' }}
        >
          Close
        </button>
        <button
          type="button"
          onClick={onReset}
          className="ml-auto px-3 py-1.5 text-xs font-semibold"
          style={{
            background: 'var(--color-accent)',
            color: 'var(--color-accent-ink)',
            borderRadius: 'var(--radius-sm)',
          }}
          data-testid="export-retry"
        >
          {isRetryable(run) ? 'Try again' : 'Back'}
        </button>
      </div>
    </div>
  )
}

/**
 * Hand the browser a link that saves.
 *
 * A plain anchor, not `fetch`: the file is tens of megabytes and lives on
 * another origin, and the signed URL already carries `attachment`, so the
 * browser downloads it without leaving the page or reading it into memory.
 */
function saveFile(url: string, filename: string): void {
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  anchor.rel = 'noopener'
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
}

function Choice({
  label,
  options,
  value,
  onChange,
  testId,
}: {
  label: string
  options: readonly { value: string; label: string }[]
  value: string
  onChange: (next: string) => void
  testId: string
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-xs" style={{ color: 'var(--color-ink-2)' }}>
        {label}
      </span>
      <div className="flex gap-1.5" data-testid={testId}>
        {options.map((option) => (
          <button
            key={option.value}
            type="button"
            onClick={() => onChange(option.value)}
            aria-pressed={value === option.value}
            className="flex-1 px-2 py-1.5 text-xs"
            style={{
              // Charter rule 3: never hue alone. The active choice changes its
              // fill *and* its edge *and* its weight.
              background: value === option.value ? 'var(--color-accent-soft)' : 'transparent',
              border: `1px solid ${value === option.value ? 'var(--color-accent-line)' : 'var(--color-rule)'}`,
              color: value === option.value ? 'var(--color-ink)' : 'var(--color-ink-2)',
              fontWeight: value === option.value ? 600 : 400,
              borderRadius: 'var(--radius-sm)',
            }}
          >
            {option.label}
          </button>
        ))}
      </div>
    </div>
  )
}
