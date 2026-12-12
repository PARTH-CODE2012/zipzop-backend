'use client'

/**
 * The inspector — clip properties, contract §4.2 and scope §3.3.
 *
 * Every control here writes through an operation in `editor/state/operations.ts`
 * that already clamps to the range the contract allows, so this file validates
 * nothing itself. That is deliberate: a range enforced in a component is a range
 * that only holds while that component is the way in, and M4's tools are
 * another way in.
 *
 * Charter §8: every control shows its value as a number as well as a position,
 * because a slider alone cannot tell you that speed is exactly 1.00. Since M4.5
 * it shows the number *first* — `NumberField` makes it typeable, which is what
 * item 5 was about.
 *
 * **What left in M4.5 item 4.** Volume, speed and the two audio fades moved to
 * the rail's Audio mode, and the AI tools moved to the rail as modes of their
 * own. What is left is the one job this panel does well and will keep doing at
 * this size: *the properties of whatever is selected*. That is the whole point
 * of the split — the rail grows by an icon per tool, and this panel's job never
 * changes shape.
 */

import { NumberField } from '@/editor/controls/NumberField'
import { IconCrop, IconTransition } from '@/editor/icons'
import { DEFAULT_TEXT_SIZE } from '@/editor/playback/timeline-adapter'
import { useRail } from '@/editor/rail/rail-store'
import { TEXT_SIZE_MAX, TEXT_SIZE_MIN } from '@/editor/state/operations'
import { selectSelectedAnyClip, useEditor } from '@/editor/state/store'
import { useTools } from '@/editor/tools/jobs-store'
import type { AnyClip, MediaClip, TextClip } from '@/editor/state/timeline-document'

export function Inspector() {
  const clip = useEditor(selectSelectedAnyClip)
  const selectionSize = useEditor((state) => state.selection.size)

  if (!clip) {
    return (
      <Shell>
        <p style={{ color: 'var(--color-ink-3)' }}>
          {selectionSize > 1
            ? `${selectionSize} clips selected — pick one to edit its properties`
            : 'Nothing selected'}
        </p>
      </Shell>
    )
  }

  return (
    <Shell>{isText(clip) ? <TextProperties clip={clip} /> : <MediaProperties clip={clip} />}</Shell>
  )
}

function isText(clip: AnyClip): clip is TextClip {
  return 'text' in clip
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <aside
      className="flex flex-col gap-3 overflow-y-auto px-4 py-3 text-xs"
      style={{ borderTop: '1px solid var(--color-rule)', color: 'var(--color-ink-2)' }}
      data-testid="inspector"
    >
      {children}
    </aside>
  )
}

function MediaProperties({ clip }: { clip: MediaClip }) {
  const store = useEditor.getState
  const transform = clip.transform

  return (
    <>
      <Header title="Clip" subtitle={clip.assetId} />

      {/* Volume, speed and the fades live in the rail's Audio mode since M4.5.
          A line saying where they went, rather than silently removing four
          controls someone had learned the position of. */}
      <button
        type="button"
        onClick={() => useRail.getState().setMode('audio')}
        className="self-start"
        style={{ color: 'var(--color-accent)' }}
        data-testid="go-audio"
      >
        Volume, speed and fades are in Audio &rarr;
      </button>

      <Row label="Rotate" icon={<IconTransition size={13} />}>
        {([0, 90, 180, 270] as const).map((rotation) => (
          <Chip
            key={rotation}
            active={(transform?.rotation ?? 0) === rotation}
            onClick={() => store().setClipProperties(clip.id, { rotation })}
          >
            {rotation}&deg;
          </Chip>
        ))}
      </Row>

      <Row label="Flip" icon={<IconCrop size={13} />}>
        <Chip
          active={transform?.flipH ?? false}
          onClick={() =>
            store().setClipProperties(clip.id, { flipH: !(transform?.flipH ?? false) })
          }
        >
          Horizontal
        </Chip>
        <Chip
          active={transform?.flipV ?? false}
          onClick={() =>
            store().setClipProperties(clip.id, { flipV: !(transform?.flipV ?? false) })
          }
        >
          Vertical
        </Chip>
      </Row>

      <Row label="Reframe" icon={<IconCrop size={13} />}>
        {/* Normalised, never pixels — contract §4.3. A crop written in pixels
            puts the subject somewhere else at export than in the preview. */}
        <Chip
          active={!transform?.crop}
          onClick={() => store().setClipProperties(clip.id, { crop: null })}
        >
          Full frame
        </Chip>
        <Chip
          active={Boolean(transform?.crop)}
          onClick={() =>
            store().setClipProperties(clip.id, {
              crop: { x: 0.1565, y: 0, width: 0.687, height: 1 },
            })
          }
        >
          Centre 9:16
        </Chip>
      </Row>

      <TransitionRow clip={clip} side="in" />
      <TransitionRow clip={clip} side="out" />
      {/* **Said out loud, because the controls above imply otherwise.** A
          transition is saved with the project, and neither the preview nor the
          export draws it yet: every join is a cut on both sides, so what you see
          is what you get. The half of the 26 August decision that was left open
          (docs/14-m4-5-notes.md) — a label that is true beats a control that
          quietly does nothing. */}
      {(clip.transitionIn || clip.transitionOut) && (
        <p style={{ color: 'var(--color-warning, #fbbf24)' }} data-testid="transition-note">
          Transitions are saved but not shown in this version: the preview and the export both play
          this join as a cut.
        </p>
      )}
    </>
  )
}

/**
 * Transitions — scope §3.3: cut, fade to black, cross dissolve, and nothing else
 * in phase 1.
 *
 * `cut` is stored as no transition at all rather than as a zero-length one, so
 * the renderer never has to ask whether a zero-length dissolve means anything.
 */
function TransitionRow({ clip, side }: { clip: MediaClip; side: 'in' | 'out' }) {
  const current = side === 'in' ? clip.transitionIn : clip.transitionOut
  const type = current?.type ?? 'cut'
  const store = useEditor.getState

  return (
    <Row
      label={side === 'in' ? 'Transition in' : 'Transition out'}
      icon={<IconTransition size={13} />}
    >
      {(['cut', 'fade', 'dissolve'] as const).map((option) => (
        <Chip
          key={option}
          active={type === option}
          onClick={() =>
            store().setTransition(
              clip.id,
              side,
              option === 'cut'
                ? null
                : // Clamped to half the shorter clip by the operation, which is
                  // invariant 7. Asking for 400 ms on a 300 ms clip is allowed
                  // here and comes back as 150.
                  { type: option, durationMs: Math.min(400, Math.floor(clip.durationMs / 2)) },
            )
          }
        >
          {option === 'fade' ? 'Fade to black' : option === 'dissolve' ? 'Dissolve' : 'Cut'}
        </Chip>
      ))}
      {current && <span className="tnum ml-auto">{current.durationMs} ms</span>}
    </Row>
  )
}

function TextProperties({ clip }: { clip: TextClip }) {
  const store = useEditor.getState
  // Contract §6.2: a word the recogniser was unsure about is worth checking,
  // and a misheard name is the single most likely thing to be wrong — which is
  // the whole reason captions are editable clips rather than a burn-in.
  const uncertain = useTools((state) => state.uncertain.has(clip.id))

  return (
    <>
      <Header title={clip.kind === 'caption' ? 'Caption' : 'Title'} subtitle={clip.styleId} />
      <label className="flex flex-col gap-1">
        <span className="flex items-center gap-1.5" style={{ color: 'var(--color-ink-3)' }}>
          Text
          {uncertain && (
            <span
              title="The recogniser was not confident about this word"
              style={{ color: 'var(--color-warning, #fbbf24)' }}
              data-testid="low-confidence"
            >
              ● check
            </span>
          )}
        </span>
        <input
          value={clip.text}
          onChange={(event) => store().setText(clip.id, event.target.value)}
          className="px-2 py-1"
          style={{
            background: 'var(--color-surface-3)',
            border: uncertain
              ? '1px solid var(--color-warning, #fbbf24)'
              : '1px solid var(--color-rule)',
            borderRadius: 'var(--radius-sm)',
            color: 'var(--color-ink)',
          }}
          data-testid="text-input"
        />
      </label>

      {clip.kind === 'caption' && (
        <NumberField
          label="Start"
          hint="Where this word begins on the timeline, in milliseconds."
          value={clip.startMs}
          min={0}
          max={Math.max(clip.startMs + 5_000, 10_000)}
          step={10}
          suffix="ms"
          format={(v) => `${Math.round(v)}`}
          onChange={(startMs) => store().moveClip(clip.id, startMs)}
          data-testid="field-caption-start"
        />
      )}

      <NumberField
        label="Size"
        hint={
          clip.kind === 'caption'
            ? 'How tall the letters are, as a share of the picture. Applies to every caption.'
            : 'How tall the letters are, as a share of the picture.'
        }
        value={clip.style?.fontSize ?? DEFAULT_TEXT_SIZE}
        min={TEXT_SIZE_MIN}
        max={TEXT_SIZE_MAX}
        step={0.002}
        scale={100}
        suffix="%"
        format={(v) => `${(v * 100).toFixed(1)} %`}
        onChange={(fontSize) => store().setTextStyle(clip.id, { fontSize })}
        data-testid="field-text-size"
      />
      <Row label="Colour">
        <input
          type="color"
          value={clip.style?.color ?? '#ffffff'}
          onChange={(event) => store().setTextStyle(clip.id, { color: event.target.value })}
          aria-label={clip.kind === 'caption' ? 'Caption colour (every caption)' : 'Text colour'}
          className="h-6 w-10 cursor-pointer"
          style={{ background: 'transparent', border: '1px solid var(--color-rule)' }}
          data-testid="text-colour"
        />
        {clip.style?.color && (
          <Chip active={false} onClick={() => store().setTextStyle(clip.id, { color: null })}>
            Reset
          </Chip>
        )}
        {clip.kind === 'caption' && (
          <span className="ml-auto" style={{ color: 'var(--color-ink-faint)' }}>
            every caption
          </span>
        )}
      </Row>

      <p style={{ color: 'var(--color-ink-3)' }}>
        Position {clip.position?.x.toFixed(2) ?? '0.50'} / {clip.position?.y.toFixed(2) ?? '0.82'} —
        normalised to the canvas, so the preview and the export agree.
      </p>
      {clip.sourceJobId && <p style={{ color: 'var(--color-ink-faint)' }}>From Captions</p>}
    </>
  )
}

// --------------------------------------------------------------------------
// Controls
// --------------------------------------------------------------------------

function Header({ title, subtitle }: { title: string; subtitle: string }) {
  return (
    <div className="flex items-baseline gap-2">
      <span style={{ color: 'var(--color-ink)', fontWeight: 600 }}>{title}</span>
      <span className="tnum truncate" style={{ color: 'var(--color-ink-3)' }}>
        {subtitle}
      </span>
    </div>
  )
}

function Row({
  label,
  icon,
  children,
}: {
  label: string
  icon?: React.ReactNode
  children: React.ReactNode
}) {
  return (
    <div className="flex items-center gap-2">
      <span
        className="flex w-24 shrink-0 items-center gap-1.5"
        style={{ color: 'var(--color-ink-3)' }}
      >
        {icon && (
          <span aria-hidden="true" style={{ color: 'var(--color-ink-faint)' }}>
            {icon}
          </span>
        )}
        {label}
      </span>
      {children}
    </div>
  )
}

function Chip({
  active,
  onClick,
  children,
}: {
  active: boolean
  onClick: () => void
  children: React.ReactNode
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className="px-2 py-1"
      style={{
        borderRadius: 'var(--radius-sm)',
        // Charter §8: active is a tint plus the accent ink, never colour alone —
        // `aria-pressed` carries it for anyone not seeing the tint.
        background: active ? 'var(--color-accent-soft)' : 'var(--color-surface-3)',
        color: active ? 'var(--color-accent)' : 'var(--color-ink-2)',
        fontWeight: active ? 600 : 400,
        transition: 'background var(--duration-micro) ease-out',
      }}
    >
      {children}
    </button>
  )
}
