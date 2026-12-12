# Phase 1 — Working checklist

**Temporary working file.** Not part of the documentation set in [`docs/`](docs/) — this is the day-to-day task list, meant to be edited constantly and deleted when phase 1 ships.

Scope comes from [`docs/02-scope-v1.md`](docs/02-scope-v1.md), **plus [`docs/13-mvp-direction.md`](docs/13-mvp-direction.md) since 25 August**. Where a task is ambiguous, those two win.

> **The Discord launch, added 25 August — nothing is cut.** *MVP* means phase 1 as listed here, so export and M7 are untouched. What is added lands almost entirely in **M6**: a fifth **`beta` plan at $3.99**, temporary; a **promo-code and commission** block that is new work with no schema behind it; and **templates**, which is small and belongs to the editor rather than the tools. Razorpay ships first, Stripe is deferred. Every scope question was decided the same day — [`docs/13-mvp-direction.md`](docs/13-mvp-direction.md).

> **14 November — phase 1 is finished in code.** The closing pass is in [`docs/25-phase1-completion.md`](docs/25-phase1-completion.md): export download, Hindi on its own model, failure states, text style, and the dependency advisories that had turned the scheduled `Security` run red. What remains is **not code** — the project lead's decisions and the deployment — and §5 there lists it.

---

## How this is ordered

Built for **one full-stack developer**, not parallel teams. That changes the ordering in two ways:

1. **Riskiest thing first.** The compositor is the only part with no library to fall back on. If it resists, everything after it moves — better to know in week one.
2. **Vertical slices, not layers.** Each milestone ends with something that visibly works end to end. Building all the backend then all the frontend means three months before anything runs.

**Legend** — `⚠️` risky or unknown · `🔗` blocks something later · `💤` can be deferred if time is short

---

## M0 · Foundations

*Ends when: `docker compose up` gives you a database, a queue, object storage and two dev servers.*

### Repositories

- [x] Decide repo layout — **monorepo**: `backend/` and `frontend/` inside the existing repository. Shared `openapi.json` and one commit per contract change; splitting later is straightforward
- [x] `.gitignore`, root `README` pointing at `docs/`, `.env.example` with every variable named
- [x] **`dev` is the working branch and stays it.** Merging `docs/` into `main` is dropped outright — nobody builds against `main`, so keeping it in sync is ceremony. **Branch protection on `main` is not dropped, it moves to M7**, which already claims it and is right to: it is a supply-chain control ([`docs/07-security.md`](docs/07-security.md) §5.3). It buys nothing while one person pushes to `dev`, and it matters before anything deploys from `main`

### Backend skeleton — done, verified running

- [x] FastAPI project — `app/`, `api/`, `models/`, `services/`, `workers/`, `scripts/`, `tests/`
- [x] pip + venv, `requires-python = ">=3.12"`, ruff and mypy strict configured
- [x] SQLAlchemy 2.0 + Alembic wired, baseline migration `0001_baseline` installing `pgcrypto` and `citext`
- [x] Settings via `pydantic-settings`, everything from the environment, `assert_production_safe()` refusing to boot production with dev defaults
- [x] Structured JSON logging, `request_id` middleware, `X-Request-ID` echoed back
- [x] `GET /health/live` (never touches dependencies) and `GET /health` (reports Postgres + Redis, 503 when degraded)
- [x] One error envelope for the whole API — every code from the contract §9 defined
- [x] Celery app, queues routed by family, beat schedule for renewals and reconciliation
- [x] `pytest` — 6 tests green · `ruff` clean · `mypy --strict` clean

### Frontend skeleton — done, build verified

- [x] Next.js 15 + TypeScript, App Router, Tailwind v4
- [x] README stating **the editor is client-only**, with the reasoning
- [x] TanStack Query provider; Zustand + Immer declared *(the timeline store lands in M3, once its types can be generated rather than hand-written)*
- [x] Route shells: `/`, `/login`, `/projects`, `/editor/[id]`, `/pricing`, `/settings/billing`
- [x] API client with the error envelope and single-flight token refresh
- [x] `pnpm install` · `pnpm lint` · `pnpm typecheck` · `pnpm build` — all green, 7 routes built
- [x] ESLint flat config built from the plugins directly — `eslint-config-next` loads `@rushstack/eslint-patch`, which fails against ESLint 9, and `next lint` is removed in Next 16

### The thing that keeps both sides honest 🔗

- [x] FastAPI generating `openapi.json`, committed at the repository root
- [x] `make openapi` / `make types` / `make contract-check`, and CI failing on a stale schema
- [x] Frontend types generated from it into `src/lib/api/generated.ts`

> **The mock server and its fixtures moved to M4**, where they are first used. They were listed here on the principle of writing fixtures early, and the principle is right, but the schema they would be written against still has no jobs, no timeline and no projects in it. Writing them now means writing them twice.

### Local infrastructure

- [x] `docker-compose.yml`: Postgres 16, Redis 7, MinIO + bucket bootstrap, api, worker, beat
- [x] Backend `Dockerfile` — multi-stage, ffmpeg included, non-root in production
- [x] `make` targets: setup, up, down, migrate, dev, test, lint, openapi, check
- [x] CI: lint, type-check, migrations apply, tests, contract freshness, frontend build
- [x] Toolchain installed: Docker 28.5, Compose 2.40, ffmpeg 8.1, npm 11 / Node 24
- [x] `make docker-ok` guard — fails early with the actual fix instead of a socket error
- [x] Native fallback documented and `make native-check` added — **Docker Hub is too slow on this connection**, and apt-installed Postgres 18 and Redis 8 behave identically up to M2
- [x] `make migrate` applied `0001_baseline` against the real database — `citext` and `pgcrypto` installed
- [x] Celery `ingest.ping` dispatched and returned `SUCCESS` end to end, queues declared in Redis
- [x] `/health` returning **`ok`** with both dependencies live (was `degraded`/503 with them down — both paths verified)
- [x] MinIO presigned URL flow — **done in M2.** Presigned PUT and GET verified against the real server, including that the signature covers `Content-Type` (a mismatch is a 403) and that the bucket is private without one

> **M0 is complete and verified.** Both quality gates green, contract fresh, infrastructure live, queue proven. The only unexercised piece is object storage, which nothing needs yet.

### Docker: parked, not blocking

Pulling four images at once timed out — one Docker Hub address answers in 4.4 s against 0.8 s over IPv6, and the parallel pull blew past the deadline. Interrupting a pull is harmless: layers are cached and a retry resumes.

Not worth fighting now, because **M0 needs nothing Docker provides that apt does not**. Revisit before M2, when MinIO becomes necessary.

- [x] ~~`sudo usermod -aG docker maxime` is done and recorded; still needs **a new login session** to take effect~~ — the group is in `/etc/group`; a shell that has not picked it up can use `sg docker -c '…'` without logging out
- [x] ~~`make pull` on a better connection, or overnight~~ — **the connection is no longer the problem.** Measured 17 August: `alpine` in 5 s, `minio/minio` + `minio/mc` in 56 s. MinIO is up, the bucket is bootstrapped, and the presigned upload flow is exercised by the test suite and the end-to-end run

---

## M1 · Compositor spike ⚠️

*Ends when: two clips play back to back with a colour grade and a text overlay, in Chrome and Safari.*

**Throwaway code. No state management, no UI, no cleanliness.** The only question is whether the browser can do this. Do it before anything else in the frontend.

Runs at `/spike/compositor` after `make spike-media`. Findings, measurements and the two bugs it caught are written up in [`frontend/src/editor/playback/README.md`](frontend/src/editor/playback/README.md).

- [x] Two hidden `<video>` elements on hardcoded proxy files
- [x] WebGL2 canvas drawing the current frame
- [x] Clock driven by the playing element's `currentTime`, **not** `performance.now()`
- [x] `requestVideoFrameCallback` loop, with a `requestAnimationFrame` fallback — both paths exercised, with a stall watchdog so a callback that never fires cannot kill the loop
- [x] Cut from clip A to clip B with no black flash — **zero black frames** across full playbacks in both modes, sampled after every draw. Needed two fixes: skip the draw rather than paint black when a clip has no frame yet, and hold the playhead instead of sliding on the wall clock while media catches up
- [x] LUT applied as a `TEXTURE_3D` in the fragment shader, with a strength uniform — returns the `.cube` table **exactly** at every grid point (worst delta 0/255)
- [x] Text overlay on a 2D canvas layered above, redrawn only when the visible words change
- [x] Crossfade between the two clips — both on screen at the midpoint, equal-power audio, no discontinuity
- [~] **Test on Safari** — **iPhone verified 2026-08-16**, from a screen recording and a HUD capture:
  - `driver rvfc` · `clock video` · **29.5 fps** · frame cost **8.18 ms** (against 8.42 ms on desktop AMD) · **0 / 89 dropped** · **0 draws skipped** · `primed A✓ B✓` · `play errors none` · GPU `Apple GPU` · canvas 1920×1080
  - **No black frame at the cut**, confirmed across 841 recorded frames of the canvas: minimum luminance **106.6/255**, nothing below 30. The only two picture changes are the cut (117.0 → 107.7) and the loop wrap (106.8 → 117.6), each a single clean step
  - In-point arithmetic exact on device — after the loop wrap the playhead reads 766 ms and the burnt-in timecode reads 1267 ms, against 500 + 766 = **1266 ms**
  - So the three iOS unknowns are answered: `requestVideoFrameCallback` exists, muted priming is not refused, and autoplay does not block
- [x] **Crossfade on iOS** — **verified 2026-08-16.** The engine really is in crossfade mode, not just the button: total duration reads `0:11.100`, which is 12 000 − 900 ms of overlap. Playhead 10 000 ms against a burnt-in `00:00:05.233` on clip B, where 300 + (10 000 − 5 100) = 5 200 ms — one frame. **No black frame across 519 recorded frames**, minimum luminance 63.3/255 and that is the first frame replacing the loading state; steady playback stays above 100. **iOS's cap on simultaneous video playback did not bite** — the risk that could have forced crossfades off mobile entirely
- [ ] **Safari on macOS** 💤 — **blocked on hardware, not on time.** Nobody on the project has a Mac; this waits on borrowing one. Low risk now that iOS, the harder case, passes — but "low risk" is a prediction, and iOS passing is evidence about a different build of the engine, so it stays open rather than being closed on inference
- [x] Measure: does it hold 60 fps at 1080p preview? — **yes, 85 fps**, ~40 % headroom on integrated graphics. 1 dropped frame in 454 at source rate. The cost is the video→texture upload, not the shader: 720p, 1080p and 4K are within a millisecond of each other

### Also landed with it

- [x] `make spike-media` — ffmpeg generates two 480p H.264 faststart proxies and a 17³ `.cube` LUT, gitignored and reproducible
- [x] 45 unit tests on the pure parts: asset-time ↔ timeline-time on trimmed and sped-up clips, the `.cube` parser, letterboxing, and the §4.3 invariants over the spike's own document
- [x] `pnpm test` fixed — it was `vitest` in watch mode, so `make test-frontend` could never have passed in CI

> **Not proven, deliberately:** Safari, the wall-clock fallback (this timeline has no gaps), the three-element decoder pool (two clips, two elements), real ingest proxies, and Web Audio. Each is listed in the spike's README with when it gets covered.

> **If this takes more than a week, stop and say so.** It is the one item on this list that can change the shape of the project.

---

## M2 · Sign up, upload, see it on a timeline

*Ends when: you can register, upload a real video, and see it as a clip with a waveform, and scrub it smoothly.*

**Done and proven, 17 August 2026.** 92 backend tests, 96 frontend tests, and a 29-check end-to-end run driving a real Chromium from an empty database to a clip playing back — three times, no flake. Write-up in [`frontend/e2e/README.md`](frontend/e2e/README.md).

### Backend — schema 🔗

- [x] Migration: `users`, `refresh_tokens`
- [x] Migration: `media_assets` (including `derived_from_asset_id`, `derived_by_job_id`)
- [x] Migration: `projects`, `project_assets`
- [x] Migration: `jobs` (including `priority`)
- [x] Migration: `plans`, `subscriptions`, `payments`, `provider_events`
- [x] Migration: `credit_ledger` with `bucket`, and the unique index on `(job_id, reason, bucket)`
- [x] Seed the four plans with the values from [`docs/03-backend-architecture.md`](docs/03-backend-architecture.md) §5.5
- [x] Repository layer where **every query filters on `user_id`** — enforced structurally: a `ScopedRepository` cannot be built without a user and every query starts from `_select()`, which already carries the filter. Proved from the outside with two accounts against every media endpoint
- [x] `0002_m2_schema` written by hand, not autogenerated — autogenerate silently re-creates native enum types, drops `postgresql_where` from partial indexes, and cannot order the circular FK between `media_assets` and `jobs`. All twelve partial indexes verified present in the live schema
- [x] `alembic check` added to CI — the guard that catches a model and a migration drifting apart. It found two real drifts on the first run: check constraints taking a double `ck_` prefix, and `postgresql_ops` being used for sort order when it carries operator classes

### Backend — auth

- [x] `POST /auth/register` — bcrypt cost 12, free plan + signup allowance granted in the same transaction
- [x] `POST /auth/login` — identical status, code **and message** for wrong password and unknown email, plus a dummy verify so the two take the same time
- [x] `POST /auth/refresh` — rotating tokens; reuse of a rotated token revokes the whole chain
- [x] `POST /auth/logout`, `GET /me` with three balances and plan limits
- [x] JWT middleware, 15-minute access tokens
- [x] Rate limiting: 100/min general, 20/min on auth per IP, with `Retry-After`
- [x] **Contract change:** the refresh token is now an httpOnly cookie rather than a body field — [`docs/05-api-contract.md`](docs/05-api-contract.md) §2, version 1.2. The frontend client written in M0 already assumed a cookie, so the two could not both be right
- [x] Passwords are SHA-256'd before bcrypt, so a passphrase over 72 bytes is neither truncated nor rejected

### Backend — media 🔗

- [x] `POST /media/uploads` — quota check, presigned PUT, 15-minute expiry, idempotency key honoured
- [x] Multipart for files over 100 MB — **both halves, since 28 August.** The server side shipped with M2 and its completion step was broken the whole time: it passed the request's `etag` where S3 wanted the upload id, so every multipart completion failed with `NoSuchUpload`. Nothing caught it because no test went past the reservation. Fixed by keeping the upload id on the asset row (migration `0004`), and the browser now transfers the parts instead of refusing the file. [`docs/19-multipart-and-ci.md`](docs/19-multipart-and-ci.md)
- [x] `POST /media/{id}/complete` — verify object exists and size matches, enqueue ingest
- [x] Ingest worker: `ffprobe` → duration, dimensions, fps, codecs — with display dimensions, so a portrait phone recording does not land on the timeline on its side
- [x] Ingest worker: 480p H.264 faststart **proxy** ⚠️ — and it never upscales: `scale=-2:'min(480,ih)'`
- [x] Ingest worker: thumbnail at ~10%, with a fallback to frame zero for files too short to seek
- [x] Ingest worker: waveform peaks JSON, 100 buckets/second, cross-checked against ffmpeg's own `volumedetect`
- [x] Asset only becomes `ready` when all four exist — and kind-aware, so an audio upload is not held forever waiting for a thumbnail it can never have
- [x] `GET /media/{id}` with signed URLs, 1-hour expiry
- [x] `GET /media` (cursor-paged), `DELETE /media/{id}` with `ASSET_IN_USE` guard
- [x] Reject unreadable media with a reason a person can read
- [x] 🔴 **Fixed 26 August — the ingest worker's retry was decorative.** `process_asset` declared `max_retries=2` but `run_ingest` caught every exception, including infrastructure blips, and wrote `failed` immediately — no code path ever called `self.retry()`. Now mirrors `analysis.py`'s `TransientFailureError` pattern exactly: bad media stays a permanent, immediate `failed`; an S3 or database blip is retried 3× with backoff before giving up. See [`docs/16-pipeline-reliability-notes.md`](docs/16-pipeline-reliability-notes.md)
- [x] 🔴 **Fixed 26 August — `POST /media/{id}/complete` enqueued before its own commit.** A worker could claim the asset on another connection and read it still `pending_upload`, the exact race `POST /jobs`'s own docstring warns against. Commit now happens before `process_asset.delay()`, matching the pattern jobs already used
- [x] **`docker-compose.yml` corrected**: it made `proxies/`, `thumbs/` and `peaks/` anonymously readable, against [`docs/03`](docs/03-backend-architecture.md) §6.3 — *"Everything is private."* Verified: anonymous GET now 403, signed GET 200

### Frontend

- [x] Register / login / logout, token refresh on 401 with one retry
- [x] Upload with real progress from the browser's own events (`XMLHttpRequest` — `fetch` has no upload progress event)
- [x] Media bin showing ingest status, thumbnails, durations; polls only while something is unfinished
- [x] Timeline shell: ruler, playhead, zoom, one video track
- [x] Waveform drawn to `<canvas>` from peaks — **never one DOM node per peak**. Measured in the browser: 3 DOM nodes for 600 peaks, 1679 lit pixels across 239 of 240 columns
- [x] Clip rendered on the track, scrubbable
- [x] Compositor from M1 lifted into `src/editor/playback/` and wired to the real proxy. The 45 M1 tests moved with it and still pass
- [x] **The timeline has no visual identity, deliberately.** No palette, typography or visual states have been delivered, so every colour goes through a token in `globals.css` and every token is a neutral grey. Applying the charter means editing that one block

### What the browser found that nothing else did

Three defects survived a green unit suite, a strict type-check and a clean lint. Each is recorded where it was fixed:

1. **Infinite render loop** — `selectClips` returned a fresh `[]` when there was no video track, so Zustand saw a new reference on every read. Correct in isolation; broken the moment React subscribes, which is the editor's first paint.
2. **The compositor could not draw a real proxy** ⚠️ — `texImage2D` threw `SecurityError: the video element contains cross-origin data`. The proxy comes from storage on another origin and `crossOrigin` was never set on the `<video>`. The element loads, plays and reports `readyState 4`; only the texture upload fails. **Preview against real ingest output is the whole point of M2's frontend, and it was completely broken while every other signal was green.**
3. **The ingest worker died on its second job** — the Celery task calls `asyncio.run()` per job while sharing the module-level pooled engine, so job two got a connection bound to job one's dead loop. A test that ingests one file never reaches the second.

### Deliberately not done in M2

- **No project persistence.** `POST/GET/PATCH /projects` stay in M3, which is titled *"Editing that survives a reload"*. M2's timeline lives in the browser and is gone on reload — the end-to-end run asserts that, so the boundary is checked rather than assumed.
- ~~**Multi-part upload in the browser.**~~ ✅ **Done 28 August.** The warning below stood for eleven days and was right: the 17 August plan limits made a 100 MB client ceiling mean *a paying user cannot upload a file their own plan permits*, with Pro at 1 GB and Studio at 5 GB. The browser now uploads the parts, retries a failed one rather than the whole file, and asks for fresh part URLs when the fifteen-minute signatures expire mid-transfer. The server half turned out to have been broken since M2 as well — [`docs/19-multipart-and-ci.md`](docs/19-multipart-and-ci.md).
- **Storage quota values.** 🟠 The enforcement path is built and tested, but no document states the limit for any tier. The numbers in `app/services/plans.py` are marked `PLACEHOLDER` and must not ship. Same commercial question as the retention policy, and the same owner.
- **The peaks disagreement.** [`docs/03`](docs/03-backend-architecture.md) §6.2 says "min/max amplitude pairs"; the contract §3 says one value per bucket, and its own arithmetic only works that way. The contract is what both sides build against, so one value per bucket ships. §6.2's wording is the one to correct.

---

## M3 · Editing that survives a reload

*Ends when: you can cut, arrange, undo, close the tab, and come back to exactly what you left.*

> **Visual baseline settled 17 August 2026: A2 Studio** — [`docs/ui-directions/ui-directions-modern/`](docs/ui-directions/ui-directions-modern/index.html), written up as [`docs/08-ui-charter.md`](docs/08-ui-charter.md). Dark surfaces, neon yellow accents, rounded translucent chrome, and a deliberately technical grid timeline. The blocker recorded against M3 in `docs/README.md` is cleared.

> 🟢 **Backend projects shipped 18 August. The frontend half is unblocked.** `openapi.json` now carries the five project routes and the whole timeline document — `TimelineDocument`, `MediaTrack`, `TextTrack`, `MediaClip`, `TextClip`, `Transform`, `Crop`, `Transition`, `ColorGradeEffect` — and `make types` has regenerated `frontend/src/lib/api/generated.ts` from it. `tracks` comes out as `MediaTrack | TextTrack`, which a `switch (track.kind)` narrows, so the first task below is generation rather than authorship. **Do not hand-write the timeline type.**

### Frontend — visual charter 🟢

- [x] [`docs/08-ui-charter.md`](docs/08-ui-charter.md) written from A2 — palette, type scale, spacing, radii, the six component states, motion durations and curves. §13 is the block that replaces `@theme`
- [x] `frontend/src/styles/globals.css` `@theme` block replaced with the charter tokens — **no component file touched**. The property held: applying a whole visual identity was one file
- [x] The four states the timeline needs proven against the charter: clip at rest, hover, selected, dragging, plus the muted lane — none distinguished by hue alone. Selected also changes weight, dragging also lifts and rings, a muted lane also shows an `M` in its header
- [x] Blur and translucency confined to the chrome ⚠️ — nothing in the timeline carries a `backdrop-filter`, and the rule and its reason are written into `globals.css` where the next person to add one will read it

### Frontend — the document

- [x] Timeline document type generated from the OpenAPI schema — **same shape as the API**, no client variant. The hand-written M2 subset is gone and swapping it touched no caller, which is what it was written for
- [x] Zustand store: `timeline`, `selection`, `playhead`, `zoom`, `version`, `isDirty`
- [x] `commit(label, recipe)` using `produceWithPatches` — undo/redo from Immer patches, not hand-written inverses. A commit is one undo step however much it changed, which is what M4 needs for 1,800 caption clips
- [x] Undo/redo stacks capped at 200, keyboard bound. The keyboard map is a pure function in `editor/keyboard.ts`, so it is tested without a DOM
- [x] Memoised selectors for anything derived — nothing derived stored in the document. **Memoised on the document's identity, not merely written as functions**: a selector that builds a fresh array each call is an infinite render loop, which this project has now shipped twice. `selector stability` in `store.test.ts` is the test that fails instead of the browser

### Frontend — editing

- [x] Split at playhead, trim both ends, move, reorder, duplicate, delete — pure recipes in `editor/state/operations.ts`, each leaving §4.3 satisfied. **Speed is what makes split and trim non-obvious** and it has its own tests
- [x] **Drags use local state and commit once on drop** — never per pointer move. Proven by a test that fires eleven moves and asserts the history is unchanged until the drop
- [x] Snapping to clip edges, playhead and zero, `alt` to suppress. **The tolerance is in pixels, not milliseconds** — 100 ms is a fifth of a pixel when zoomed out and half the screen when zoomed in, and what the hand judges is distance on screen
- [x] Selection: click, shift-click, marquee. The marquee catches what it *touches* rather than what it encloses — a lasso that only took fully-enclosed clips would miss the long one you dragged across, which is usually the one you meant
- [x] Keyboard: space, `S`, arrow nudge by one frame, plus undo/redo, duplicate, delete, save and escape. Nothing fires while focus is in a text field
- [x] Clip properties: volume, speed, fades, rotate, flip, and reframe — in `editor/inspector/`. ⚠️ **Reframe is two presets (full frame / centre 9:16), not a drag-to-crop.** The operation takes any normalised rectangle; only the handle to draw one is missing
- [x] Audio track: music clip, per-clip volume, fades. An audio-only asset routes to the music lane from the media bin — sending it to the video track would put a soundtrack on the picture track. ⚠️ **Web Audio gain automation is not wired**: the values are in the document and the renderer will honour them, the browser preview does not yet
- [x] Text track — add, edit and position a title, and now **size and colour** (inspector → preview → export, `setTextStyle`; a caption's style applies to every caption). **Font family is deliberately not offered**: `TextStyle` has no font field and the renderer draws one bundled family (Noto Sans, which carries Devanagari) — more fonts is a licensing decision and a contract change, so it is phase 2 (`docs/25-phase1-completion.md` §1.1)
- [x] Transitions: cut, fade to black, cross dissolve, per side, clamped to invariant 7 — and **re-clamped after any edit that changes a duration or a neighbour**, because the bound is a property of two clips and trimming one of them breaks it without touching the transition. A cut is stored as *no* transition rather than a zero-length one, so the renderer never has to ask what a zero-length dissolve means. ⚠️ **The preview draws every join as a cut**: the engine derives a crossfade from overlapping clips and the document forbids overlap, so rendering one needs a contract decision about which side gives up the frames — see [`docs/09-m3-notes.md`](docs/09-m3-notes.md) §5
- [x] Timeline virtualised by time window ⚠️ — clips outside the window plus half a screen of overscan are not rendered at all, and the grid is a repeating background rather than one element per line. Tested at 500 clips

### Backend — projects

- [x] `POST /projects`, `GET /projects`, `GET /projects/{id}` with assets and fresh signed URLs
- [x] `PATCH /projects/{id}` — timeline + version, `409` on stale version. **The check and the bump are one `UPDATE … WHERE version = :expected`** — reading, comparing in Python and then writing leaves a window where two tabs both read 12 and both write 13, which is the exact failure the 409 exists to make visible
- [x] **Timeline validation on every write** — all eight invariants from [`docs/05-api-contract.md`](docs/05-api-contract.md) §4.3, rejecting with the offending clip named. Structure first and with no query at all, then one batched asset lookup for invariants 4 and 5
- [x] `project_assets` rebuilt from the document on each save — diffed rather than deleted-and-reinserted, because autosave runs every two seconds
- [x] `duration_ms` derived on save, never sent by the client
- [x] Duplicate, soft delete. `project_assets` survives a soft delete, so a restore inside the retention window still finds its footage

### Frontend — persistence

- [x] Autosave debounced 2 s, plus on blur and `visibilitychange`
- [x] One save in flight at a time; never mid-drag. Both are tested on fake timers — neither would show up in a click-through
- [x] `409` → a bar with "Keep mine" and "Load the other version", and autosave goes quiet until one is chosen. **No automatic merge**
- [ ] IndexedDB mirror on every commit, restore offer on open 💤
- [x] Last-chance flush on `pagehide` — **`fetch` with `keepalive`, not `sendBeacon`**, which only issues POST and cannot send a PATCH. Correction recorded in [`docs/04-frontend-architecture.md`](docs/04-frontend-architecture.md) §6, including the 64 KB body cap that makes it best-effort

> **M3 is complete bar three things, 18 August — audited and repaired 20 August.** The
> document, the history, the editing operations, persistence and the whole interface over
> them are done, covered by 201 frontend tests and exercised end to end: register, create a
> project, edit, reload, and the edit is still there.
>
> Left open: **the text track's font, size and colour controls** (the style object is in the
> document, so each is a control rather than a change of shape); the **IndexedDB mirror**,
> which the checklist already marked 💤 and which is also the proper answer to the 64 KB cap
> on the unload flush; and **transitions in the preview**, which is not an omission anyone
> chose — it needs a contract decision first.
>
> The audit that followed found nine defects, two of which silently lost the user's work: a
> trim past the end of its media, and a transition left over its bound by a later trim. Both
> were rejected by the server on the next autosave, with the editor then stuck on "Could not
> save". All nine are fixed and written up in [`docs/09-m3-notes.md`](docs/09-m3-notes.md)
> §6, with a test each that fails on the old code.

---

## M4 · The first AI tool works

*Ends when: you run captions on a real clip, watch progress, see the words appear in time, and fix a misspelled name.*

> **Read [`docs/10-m4-readiness.md`](docs/10-m4-readiness.md) first.** Written 19 August
> from a full read of the schema, the workers and the contract — what M4 inherits already
> built (the tables, the enums, the queues, the concurrency limits, the seeded plan
> catalogue), what the contract already specifies in full so it does not need re-deciding
> (every per-tool payload, the large-result split, the WebSocket's fallback contract), and
> **two real open decisions found while preparing this** — which transcription engine
> powers Captions, and the still-blocked language list — with a recommendation for the
> first rather than a decision made without you.

### Backend — job pipeline 🔗

- [x] `POST /jobs` — validate, resolve assets, price, reserve credits, insert, **all in one transaction**. ⚠️ The enqueue is deliberately **after** the commit: sending the task inside the transaction hands a worker an id no other connection can see yet, and the job fails before the user is told it exists
- [x] `allocate()` — plan credits first, then top-up. Two ledger rows when it spans both. Both of the documented examples are tests
- [x] Idempotency key handling, replay returns the original job and charges once
- [x] Per-plan concurrency caps — applied **at the claim**, not at creation: the contract promises the request still succeeds and the job waits for a slot
- [x] Priority bands, queues split per family. Redis has no native priority, so Celery's `priority_steps` are set to the four plans' `queue_priority` values and `apply_async(priority=…)` needs no translation
- [x] Worker claim: `UPDATE ... WHERE status='queued'`, stop if zero rows
- [x] Progress published to Redis at real checkpoints, not on a timer
- [x] Retry transient failures 3× with backoff; permanent failures go straight to `failed`. Bad media is **not** transient — the same file gives the same answer three times. ⚠️ **This was only ever true for analysis.** The identical claim in M2 for ingest was decorative until 26 August — see below
- [x] Refund on failure, **to the buckets it took from**, read back from the reservation rows
- [x] Period-rollover edge case: refund to `topup` instead — with a tolerance, because `jobs.created_at` is the database's clock and `current_period_start` is written by whatever granted it
- [x] `GET /jobs/{id}`, `GET /jobs`, `POST /jobs/{id}/cancel`, `POST /jobs/estimate`
- [x] Results over 256 KB go to S3, `result_key` instead of `result`
- [x] WebSocket `/ws` + Redis pub/sub fan-out. Each socket takes its **own** Redis connection — a `SUBSCRIBE` held for the life of a browser tab would otherwise starve the shared pool that every rate-limit and idempotency call uses
- [x] Nightly ledger reconciliation, alerting on drift. **Reports; does not repair** — silently correcting a balance would hide the bug that caused the drift and destroy the evidence of how much was lost and to whom

### Backend — the three tools

- [x] **Captions** — transcribe, word-level timings, emphasis detection. Engine decided 21 August: **self-hosted `faster-whisper`**, behind one function so a swap is a function body. Emphasis is measured from per-word loudness against the speaker's own baseline, not an absolute level. **Languages confirmed 21 August: English, French and Hindi** — a language accepted is a language we are claiming works, which is why the list is three and not thirty
- [x] **Smart trim** — silence, filler, stutter, repeat detection. Three strengths. Ranges in **asset time**. A transcript that fails does not fail the job: silence detection alone is a useful answer. A filler list per accepted language, Hindi in **both scripts** because real Indian speech is often Hinglish and comes back in Latin
- [x] **Colour analysis** — returns LUT name + strength + alternatives. Sampled frames through `signalstats`, no external dependency, which is why the readiness doc put it first
- [x] Ship 5 LUTs, with the `.cube` files **shared with the frontend** — generated by `make luts`, and a test asserts the server's catalogue and the browser's agree, because a look the server recommends and the browser cannot draw reads as a broken tool rather than a missing file. ⚠️ **One caption style, not three**: `caption_bold`. The other two are design work, not engineering

### Frontend — tools

- [x] ~~Mock server (Prism or MSW)~~ → **`src/lib/api/fixtures.ts`**, answering inside `request()` behind `NEXT_PUBLIC_DEMO=1`. Neither Prism nor MSW: both are a dependency and a second process, and what was needed was for one function to answer from a table. **Typed against `generated.ts`**, so a fixture that drifts from the contract fails `pnpm typecheck` — which it did, four times, while being written
- [~] Fixtures: **a caption result with a deliberately misspelled name** ✅ ("Sara" for Sarah), a **graded clip**, an **asset still ingesting**, and **credits split across two buckets** ✅. Still missing: a smart-trim result, a failing job, and a free account hitting `PLAN_LIMIT_EXCEEDED`
- [x] Estimate on panel open, price on the button — including `blockedBy`, so "Not enough credits" is on the button rather than behind a failed click
- [x] Invoke with idempotency key, editing continues while it runs
- [x] WebSocket progress, polling fallback every 3 s. **The socket only ever makes the poll happen sooner** — every event is a hint to re-read the job, never the job's new state, so a missed event costs latency and nothing else
- [x] Re-sync via `GET /jobs?status=running` on reconnect
- [x] **Captions → one text clip per word, in a single `commit`** — one undo step for 1,800 clips. Re-running replaces the previous run rather than doubling it, and a hand-typed title is never touched
- [x] Smart trim → splits and removals, one `commit`, with the ripple that closes the gaps behind them
- [x] Colour grade → one `effects` entry, replacing any grade already there
- [x] ⚠️ **Asset time → timeline time conversion**, unit-tested on a clip that is both trimmed *and* sped up — the only clip where the two clocks differ enough for a mistake to show
- [x] Caption editing: correct a word, retime, move, split, duplicate and delete. ⚠️ Restyling is the missing caption styles, above. 🔴 **Moving and retiming a text clip did nothing at all until 22 August** — every one of those operations went through a lookup that searched video and audio only, so the gesture ran and the document was never touched. Nine tests now cover the text path that had none
- [x] Low-confidence words flagged visually. **Session state, not document state**: the contract's `TextClip` has no confidence field, because confidence describes how a word was produced rather than what it is
- [x] Failure states mapped from `errorCode`, with retry, saying the credits came back ✅ **14 November**: `editor/tools/failures.ts` — one sentence per failure, the credits that came back, *Try again* where a retry can help; shown in the tool rows and the export dialog. `INTERNAL` is never shown verbatim, and the server no longer sends the exception's text either (M7-32).

---

## M4.5 · The interface pass ✅

*Ends when: the editor can be reached, driven and understood by someone who did not build it.*

**Done 25 August.** Seven items from [`docs/12-m4-5-interface-pass.md`](docs/12-m4-5-interface-pass.md),
all of them found by *using* the editor rather than testing it. Written up in
[`docs/14-m4-5-notes.md`](docs/14-m4-5-notes.md), including the two defects this
pass introduced and the one it found in passing.

- [x] **1 · `/projects` was a dead end** 🔴 — a stub reading *"Built in M3."*, and the only link into the product. It is now the real list: open, create, duplicate, delete-with-confirm, relative times, empty state, and the same account gate the editor uses. The home page also links straight to `/editor/scratch`, which was previously reachable only by knowing the URL
- [x] **2 · The transport moved** out of the application header to under the picture, between the frame it plays and the playhead it moves. Frame-step, jump-to-start and jump-to-end existed as shortcuts with **no visible control**; each has a button now, each naming its shortcut
- [x] **3 · Manual colour and audio control** — a picker over the five shipped `.cube` looks plus a strength field, so warming an image no longer means spending credits on an analysis job and accepting what it recommends. Volume, speed and the fades moved out of the inspector into the Audio mode. ⚠️ **No new effect type**, per the 22 August decision: anything the export renderer does not already implement would make the preview and the file disagree
- [x] **4 · The left panel became a mode rail** — Media · Titles · Audio · Colour · Captions · Smart trim, one active at a time. The right panel went back to being the inspector and nothing else; the stacked tools panel is gone. **The rail grows by one icon per tool** — phase 2's four are one entry each in `rail/modes.ts`
- [x] **5 · Compact numeric fields** replacing full-width range inputs — a row is 34 px instead of 56, every value is typeable, and *"Fade in"* finally says it is the audio ramp and not a video transition
- [x] **6 · The precise zoom is discoverable** — `ctrl + scroll to zoom here` sits beside the slider. Behaviour unchanged per the 22 August decision: plain wheel still scrolls
- [x] **7 · The timeline is part of the page** — its own surface and rule, and **a draggable divider** with a keyboard path, an `Escape` cancel, a double-click reset and a remembered height. Bounded so it can never squeeze the picture off screen
- [x] Gates: **301 tests** (up from 236) · `tsc --noEmit` clean · `eslint` clean · production build green
- [x] Driven in a real browser on Windows through the fixture server — every mode, the grade, the typed field, undo/redo
- [x] **The vivid frame, 28 August** — a neon cyan → magenta → green ring with a bloom around the picture and around the timeline, from a mockup by the project lead. One class in `globals.css`, three tokens, no colour in any component. ⚠️ **It contradicts charter §3.3** — *"one accent, one hex… no secondary brand colour and no gradient"* — so the charter is amended rather than quietly broken: the vivid colours are decoration only and may never carry state, yellow stays the sole meaningful accent ([charter §3.3, v1.1](docs/08-ui-charter.md)). Checked against the mockup in a real browser through the fixture server

### Found by looking, not by testing

- [x] 🔴 **Typing `42` into a field showing `66 %` set the strength to 100 %.** The field's displayed unit and its stored unit had diverged, so the parse clamped to the maximum and wrote a value nobody asked for — silently, from the control added *specifically* so values could be set exactly. Fixed with an explicit scale, and `toDisplay`/`toDocument` are pure and tested, including an exact round trip at all 101 steps
- [x] **The toolbar still read *"AI tools are in the panel on the right"*** after the tools moved to the left rail. A label pointing at a panel that no longer exists, which only opening the editor finds

---

## Pipeline reliability — fixed 26 August ✅

*An outside audit's headline finding, verbatim: "Make the upload → processing →
job pipeline reliable and self-recovering... database state, file storage, and
background workers can get out of sync."*

Read [`docs/16-pipeline-reliability-notes.md`](docs/16-pipeline-reliability-notes.md)
for the full account — what was verified against the running code before
anything was changed, what each fix does, and what is deliberately still open.

- [x] 🔴 **Ingest's retry was decorative** — `run_ingest` caught every exception, including infrastructure blips, and wrote `failed` immediately. `max_retries=2` on the Celery task was never once exercised. Now raises `TransientFailureError` for anything that is not bad media, and `process_asset` retries it 3× with backoff before giving up — the exact pattern `analysis.py` already had
- [x] 🔴 **The upload-complete endpoint enqueued before its own commit** — the same race `POST /jobs`'s own docstring warns against, just never fixed here. `session.commit()` now happens before `process_asset.delay()`
- [x] **`POST /jobs`'s enqueue now logs loudly on failure** rather than only raising — the job and its credit reservation are already committed durable at that point; the log line is what tells anyone the send itself failed, distinct from every other exception trace
- [x] **A pipeline sweep, every 5 minutes** (`app/services/pipeline_reconciliation.py`, its own `reconciliation` queue) — re-sends the Celery message for a job stuck `queued` with no `started_at`, requeues-then-resends a job stuck `running` past a generous ceiling, and fails an upload reservation nobody ever completed. All three re-sends are safe because `claim()`'s `WHERE status='queued'` makes acting on a job that was never actually stuck a harmless no-op
- [x] Thirteen tests — twelve in `tests/test_pipeline_reconciliation.py`, every "acted on" case paired with a "left alone" case at a fresher timestamp since a threshold that is too eager is the actual risk here, plus one in `tests/test_ingest.py` proving a storage blip raises `TransientFailureError` rather than writing `failed`. ✅ **Run, 27 August** — all thirteen pass. See [`docs/17-first-real-test-run.md`](docs/17-first-real-test-run.md) for what the run found, including one of the thirteen that was wrong
- [x] 🔴 **`make watch` never consumed the `reconciliation` queue** — every other worker invocation gained it in this pass (Makefile ×3, `docker-compose.yml`), but `scripts/dev-up.sh`, which is what the README tells you to run, did not. Beat enqueued `sweep_pipeline` every five minutes into a queue with no consumer: the recovery job this whole pass exists to add was silently dead in the main dev flow, which is the same "message nobody is listening for" bug it was written to catch. Found by running the toolchain, not by reading it
- [x] 🔴 **Two defects in this pass's own new code, caught by re-reading it** — `sweep_stuck_running_jobs` sent its Celery messages *before* committing the requeue, the exact bug being fixed two files away; and `sweep()` claimed each check was isolated while running them unguarded in sequence, so one failure would have skipped the rest. Both fixed, both now covered by tests
- [x] ✅ **`media_assets` has the atomic claim now** — the gap above, closed 27 August before M5 rather than after it, because a stuck render costs far more to duplicate than a stuck 480p proxy. Migration `0003_media_asset_claim` adds `worker_id`, `ingest_started_at` and `ingest_attempts`; `run_ingest` claims through `media.claim_for_ingest` and releases on a transient failure; the sweep's report is replaced by two checks mirroring the two job checks — a message that never arrived, and a worker that died holding the claim — bounded by `MAX_INGEST_ATTEMPTS`. **The guard could not be `WHERE status='probing'` as this item assumed**: an asset is already `probing` when its message is sent, so the status matches for every worker. `worker_id IS NULL` carries the claim instead. Full reasoning in [`docs/18-media-asset-claim.md`](docs/18-media-asset-claim.md); 9 tests added, 240 green
- [ ] 🟠 **The `probing` thresholds are guesses until something real runs through them.** 20 minutes for a dead worker and 10 for a message that never arrived are argued from phase-1 tool timeouts, not measured. Revisit with M5, where a render legitimately runs longer than anything ingest does
- [ ] 🟠 Worth deciding once traffic exists: should `pipeline_sweep_ran` page someone, the way ledger drift does, or is a log line enough at phase-1 scale?

---

## M5 · A file comes out

*Ends when: you export a 1080p 9:16 MP4 and it looks exactly like the preview.*


### The competitor-research notes, 30 August

The project lead sent three points from CapCut/InShot/VN reviews. Where they land:

- 🔴 **Hindi/Devanagari captions — folded into M5, and it was not a small check.** It needed two independent things, and a Latin test cannot see either. **Shaping**: `ि` is written *before* the consonant it follows and `न` + `्` + `द` is one conjunct, and `drawtext` — the obvious filter, and what a caption renderer reaches for first — goes through libfreetype with no shaping at all. Captions render through **libass**, which shapes via HarfBuzz. **Coverage**: neither Arial nor DejaVu has a Devanagari block, so perfect shaping still gives empty boxes; `fonts-noto-core` is now installed in the backend image. `tests/test_render_text.py` proves the difference by rendering the same Hindi string both ways and measuring that they differ, rather than asserting a configure flag
- **Billing — M6, unchanged.** Clear pricing and one-click cancel are interface and policy over a schema that already exists (`plans`, `subscriptions`, `payments` are seeded and migrated since M2). `POST /billing/cancel` is already in the contract §10 as *"cancel at period end"*, which is the no-hidden-charges behaviour asked for
- **Privacy — cheap because it is what was already built, not a new feature.** No social feed exists or is planned; the scope doc has no sharing surface. Worth *stating* rather than building: a privacy page saying what is collected. One thing to check before claiming "minimal data collection" — the transcription model is self-hosted (decided 20 August, `docs/11-m4-notes.md` §1), so speech never leaves our infrastructure, which is a stronger claim than any competitor can make and is currently written down nowhere a customer sees

> **Read [`docs/15-m5-readiness.md`](docs/15-m5-readiness.md) first.** Written 25
> August from the code: what export inherits already working, what the contract
> already settles, and 🔴 **the problem to solve in the first hour** — the
> renderer has no way to read a `.cube` file. They live in
> `frontend/public/luts/`, the backend has no path to one, and the container is
> built from the `backend/` context so they are not in the image. `lut3d=file=…`
> has nothing to point at, and it fails at the first graded export rather than at
> build time. Recommendation and two alternatives are in §3.

- [x] 🔴 **The renderer can read the LUTs** — done 28 August, M5's first task. The five `.cube` files moved to `backend/app/assets/luts/`, which is inside the build context; `app/services/luts.py` resolves a look to a path and refuses anything not on disk (the name arrives from a timeline document, so a traversal is client input). The browser's copy under `frontend/public/luts/` is generated by `frontend/scripts/sync-luts.mjs`, run by `pnpm dev|build|test` and by `make luts`, and gitignored — two committed copies of the same bytes is a day when they differ. `tests/test_luts.py` asserts every name in `LOOKS` has a grade **and hands each one to FFmpeg's `lut3d`**, because a `.cube` our own parser likes is not evidence FFmpeg does
- [x] **`ExportInput`, and `export` opened in `PHASE_1_TOOLS`** — `timelineVersion` plus a preset of named values (`720p`/`1080p`/`2160p` — exactly the ladder the seeded plan ceilings name, so no tier is invented in a schema; `9:16`/`1:1`/`16:9`; `draft`/`standard`/`high` mapping to CRF here rather than travelling in the payload, where an old queued job would render at the old meaning). The only input with no `assetId`: an export is of a *project*, and a request without `projectId` is refused by the request model so the client gets a 422 naming the field rather than a 404 for a project it never mentioned
- [x] **`POST /jobs {tool: export}` — `409` on a stale `timelineVersion`, `403` on a resolution above the plan.** `quote()` gained a second branch: an export is priced from the project's duration, not an asset's. `!=` and not `<` — a client ahead of the server is at least as wrong as one behind. The ceiling is *carried* rather than raised so `POST /jobs/estimate` reports it in `blockedBy` and the button can be greyed out with a reason; and it is checked before affordability, because being told to buy credits for a render the plan forbids at any price is the wrong sentence. `requiredPlan` names the upgrade. 12 tests in `tests/test_export_jobs.py`
- [x] **The filter graph, as a pure function** — `app/services/render_graph.py`. Trims, speed (`atempo` *chained* past 2x, because the filter caps at 2.0 and the document allows 4.0 — clamping would run a clip's audio at half the speed of its picture), crop, flip, quarter-turn rotation, the grade, scale-and-pad, concat, watermark, and music delayed to where the user put it on the timeline. 16 tests, two of which render real media and probe the result — an exit code of 0 only says FFmpeg did not crash
- [x] **The grade is `split` + `lut3d` + `blend`, not `lut3d` alone** — `strength` is a fraction and `lut3d` has no opacity. Applying it flat and calling 0.75 close enough would make *every* graded export differ from the preview, which composites the same LUT at the same fraction in a shader
- [x] 🔴 **`drawtext` needs a font *file*, not a family** — found by the watermark test failing with `Fontconfig error: Cannot load default config file` and an exit code that is not an error message. **The same class of problem as the LUTs**: it fails at render time, on a job the user has already paid for. `app/services/fonts.py` resolves a file. ⚠️ **Bundling one in `app/assets/fonts/` is the durable fix** and is a licensing choice, so it is named here rather than made silently; until then it falls back to the platform's own fonts
- [x] `storage.export_key()` — `exports/{user_id}/{job_id}/final.mp4`, keyed by **job** and not by asset: exporting the same project twice gives two files that are both correct, and an asset-keyed path would have the second overwrite the first. `tests/test_storage_keys.py` pins the whole §6.3 layout, which nothing tested before — each prefix carries a retention promise, and a key that drifts does not fail, it quietly gets the wrong lifecycle rule
- [x] **Frame-comparison tolerance decided**: mean absolute error per channel over a downscaled frame, sampled at a handful of playhead positions, with a stated ceiling — the readiness note's own recommendation, taken. The preview composites a 480p proxy and the export uses the original, so an exact match is the wrong target; what the test must catch is *systematic* drift — a LUT at the wrong strength, in the wrong colour space, or not applied
- [x] 🔴 **The comparison is written, and it found a real bug on its first run** — `make parity`, driving a real headless Chrome. Known colours go through **both real implementations**: the exported `FRAGMENT_SRC` and `parseCubeLut` on a GPU context (`/spike/lut-parity`), and the export renderer's own grade filter, read from `app.scripts.grade_filter` so there is one implementation and not a copy. Five grades × three strengths, MAE **0.79-1.33 levels** against a ceiling of 3, worst single channel 3 against 8
- [x] 🔴 **The bug it found: every partial-strength export applied the grade at `1 - strength`.** In FFmpeg's `blend` the *first* input is the top layer and is the one `all_opacity` applies to; the graph passed the ungraded copy first, so the opacity landed on the original. On a desaturating look at 0.6 the blue channel was **41 levels out**. Nothing else could have caught it: full strength skips the blend, so every graph test and every render test passed. Fixed and pinned by a test on the filter string
- [x] **Swatches rather than whole frames, deliberately.** The preview composites a 480p proxy and the export uses the original, and H.264 is lossy on both sides, so a photograph comparison measures mostly compression — noise that either swamps a real drift or forces a tolerance that catches nothing. The one thing the two implement *separately* is the LUT, its interpolation and the mix, so that is what is measured, on flat colours where one level is visible
- [x] **Transitions decided: neither side draws them in M5.** The readiness note framed this as a choice between teaching the preview transitions and letting the export render them with the editor saying so. There is a third, and it is the one that makes the milestone's promise *true* rather than qualified: **the renderer does not draw them either**, so preview and export agree exactly. The document keeps carrying `transitionIn`/`transitionOut` — it is valid, validated and round-trips — and every join is a cut on both sides. Teaching the WebGL engine crossfades means overlapping clips in time, which invariant 1 forbids, so it is a document change and not an engine change
- [x] 🟠 **The editor must say so.** A clip carrying a transition currently looks like it will get one. Small, and it is the half of the decision that is not done — a label on the clip, or the inspector saying "not shown in this version" ✅ **14 November**: the inspector says transitions are saved but played as a cut in both the preview and the export.
- [x] ⚠️ **Infrastructure first.** Nothing in M5 can be verified without Docker or a native Postgres + Redis + MinIO: export is ffmpeg, object storage and a worker, and there is no fixture-server version of it. **Done 27 August** — Docker Desktop 29.7, ffmpeg 9.0.1, Postgres + Redis + MinIO up. `make migrate` and `make test-backend` green (231 passed, 2 skipped); `make e2e` is **still not run**, see [`docs/17-first-real-test-run.md`](docs/17-first-real-test-run.md) §5

- [x] `POST /jobs {tool: export}` — reject stale `timelineVersion` with `409` ✅ Built with the rest of M5 (`services/jobs.py`) and tested in `test_export_jobs.py`; the box was never ticked.
- [x] **Render worker, and `_enqueue` routed by family** — `app/workers/tasks/render.py` on the `render` queue, which M4 already separated from `analysis` precisely so a render holding a worker for minutes could not block a caption that takes seconds. `_enqueue` sent *everything* to `run_analysis` until this landed, so an export was charged for and then failed
- [x] **`render_pipeline.py`** — claim, fetch the **originals** (never the proxies: the proxy is 480p so the browser can scrub, and exporting from it would cap every render at the preview's resolution), render, upload to `storage.export_key`, create the output `media_assets` row with `derived_by_job_id`, settle. Refunds on failure, §5.4. Fewer retries than analysis on purpose: a retry costs a full transcode, so anything that is not a storage blip fails permanently on the first attempt
- [x] **Progress from FFmpeg's `-progress`**, not a clock — `out_time_ms` against the timeline's own duration. ⚠️ It is **microseconds despite the name**, a long-standing quirk; reading it as milliseconds makes a 60-second render report 0.1%. Capped at 90 until the upload finishes, because a bar sitting at 100 while something is still happening is the same lie as one driven by a timer
- [x] **Watermark from the plan, never from the input** — contract §6.2 is explicit the client cannot ask for it to be left off, and an input field it could set would be exactly that
- [x] **`GET /catalog/luts`** — promised by §4.4 since M2 and never implemented. The client hardcoded the five names and a test compared two copies of the same list by hand; the server is the single source now. Public, because the pricing page has to show what the product does before anyone signs up
- [x] **The export dialog** — a header action rather than a rail mode (the rail is one mode at a time and each acts on a selection; an export acts on the project). Price on the button from `/jobs/estimate`, which is the same function that charges; `blockedBy` shown as a sentence naming the plan rather than a greyed-out button with no explanation; the timeline version read at submit rather than at open, so an autosave mid-thought does not become a 409
- [x] One FFmpeg filter graph: trims, concat, transform, crop, LUT at strength, text with per-word timings, transitions, audio mix with fades ✅ `render_graph.py`, `test_render_graph.py`; never ticked.
- [x] Plan gating: resolution ceiling, `PLAN_LIMIT_EXCEEDED` rather than silent downgrade ✅ `test_export_jobs.py`; never ticked.
- [x] Watermark applied server-side when the plan requires it ✅ `test_render_pipeline.py` (free terms watermarked, paid not); never ticked.
- [x] Progress parsed from FFmpeg `-progress` ✅ `render_pipeline._progress`; never ticked.
- [x] Upload to `exports/`, create asset, 30-day expiry ✅ The asset and key are tested. **The 30 days is the bucket's lifecycle rule on `exports/`** — a deployment step (`docs/25-phase1-completion.md` §5, item 6); the download route copes with an expired export.
- [x] ⚠️ **Frame comparison test: browser output vs FFmpeg output on the same grade.** If these drift, users edit one picture and download another ✅ `make parity` — see the entry above that records it and the bug it found.
- [x] Frontend: export dialog, presets gated by plan, progress, download ✅ **14 November**: the dialog stays open after *Export*, shows real progress, and ends on **Download** (`GET /v1/media/{id}/download`, exports only). It had no download until now — found on 6 October.

---

## M6 · Money ✅

*Ends when: you hit the free limit, subscribe, and the new allowance appears within seconds.*

> **Built 31 August; webhook key received and verified 12 September.** Notes in
> [`docs/21-m6-notes.md`](docs/21-m6-notes.md) — what shipped, the six defects,
> and what is still outside the repository. The readiness note that preceded it is
> [`docs/20-m6-readiness.md`](docs/20-m6-readiness.md).
>
> 🔴 **Two items below stay unticked on purpose.** Neither is code, and neither
> can be closed from here: the webhook secret does not exist until an endpoint
> is created in the Razorpay dashboard, and whether the account may charge USD
> is an activation matter. Everything depending on them is written and tested
> against a secret of our own choosing; **nothing has met a live delivery.**

- [~] ~~Stripe and~~ **Razorpay account opened** 🔗 — **test key pair received 25 August**, in the developer's `.env` and nowhere else. Two things still outstanding:
  - [~] **The webhook secret — received 12 September** and in `.env` (gitignored). ✅ Verified *with the real key*, end to end: a correctly signed body is accepted, one byte changed is refused, a forged signature is refused, a redelivery is dropped rather than 500ing, and the plan is granted exactly once. 🔴 **That round trip found the launch-path bug in `docs/21-m6-notes.md` §2.5** — a brand-new account subscribing within an hour of signing up paid and stayed on free. Still open: a delivery **from Razorpay itself**, which needs the real hosting URL
  - [ ] 🔴 ⚠️ **Confirm the account may charge USD.** ✅ `make razorpay-check ARGS=--currency` probes it — a refusal in test mode is conclusive; an acceptance leaves it open until the account goes live. ✅ Meanwhile `BILLING_PROVIDER_FOR_USD` routes dollars to Razorpay, and switching to Stripe is that one variable
- [x] **Production cannot boot with test keys** — eight cases in `tests/test_config.py`
- [ ] Stripe is deferred, so its application can wait
- [x] `billing/providers/` — **the Razorpay adapter**, against the interface designed for two. `base.py` holds the vocabulary and nothing above it knows which provider a user came through. **Eighteen tests, all on our side of the boundary** — the signature, the normalisation, which of our users an event names — because that is the part a live account would not have proved anyway
- [x] `GET /plans` — public, currency suggested by an **edge header** (there is no GeoIP database, and there should not be one), overridable with `?currency=`. ✅ **Filters on `plans.is_public`, and so does the checkout**: hiding a plan from the list without refusing to sell it leaves a bookmarked pricing page still selling it
- [x] `POST /billing/checkout` → hosted checkout URL. A **downgrade returns `checkoutUrl: null`** with `scheduledPlan` and `effectiveAt` rather than a payment page
- [x] `POST /billing/topup`, `/portal`, `/cancel` with the "you will lose X credits" response. ✅ `GET /billing/topup-packs` added — `packCode` had no source, and a client that hardcodes pack codes breaks the day one is renamed. ⚠️ `portalUrl` is **nullable**: Razorpay hosts no customer portal, and saying so beats opening a page that does not exist
- [x] Webhooks: **verify signature → store in `provider_events` → 200 immediately → process async**
- [x] Duplicate events collide on the primary key and are dropped
- [x] Renewal: sweep `plan` + `facemap`, grant the new allowance, **never touch `topup`**, one transaction. ✅ Pinned by a test that was verified by widening the sweep to three buckets and watching five tests fail
- [x] Celery beat hourly sweep as the safety net — and the only path free users have. **One subscription per transaction**, so one bad row cannot roll back five hundred good renewals
- [x] Upgrade immediate and grants **the difference, not the allowance** (stacking would make upgrading twice a way to print credits); downgrade at the period boundary through `subscriptions.pending_plan`
- [x] `GET /credits/ledger` with buckets, cursor-paged
- [x] Cost-per-job metric instrumented ✅ — `jobs.media_duration_ms` records what each job actually chewed through, and `make job-costs` reports the **measured** seconds-per-minute against what `pricing.py` assumes. Median rather than mean, and it **reports without adjusting**. Jobs from before the column are deliberately not backfilled: a guess would be indistinguishable from a measurement in the one report that has to be trusted
- [x] Frontend: pricing page, checkout redirect, **confirming state on return** (never trust the redirect), 30 s fallback that never calls a slow confirmation a failure
- [x] Frontend: balances — one number everywhere except billing, cancellation and face mapping
- [x] Frontend: paywalls that name the unblock and link to it. **No dead ends** — `blockedDetails` was added to the estimate so the client names the plan the *server* chose rather than one hardcoded in the frontend
- [x] Frontend: running out mid-project never blocks plain editing and never loses work

### The `beta` plan — new on 25 August ✅

- [x] Migration: `ALTER TYPE plan_code ADD VALUE 'beta'` and the seeded row — **800 credits · 1080p · watermark `none` · `queue_priority` 0 · 399 cents / 19900 paise**. Written `IF NOT EXISTS … AFTER 'free'`, because migration `0002` builds the type from the *live* Python enum: without the guard this passes on a developer's machine and fails on a fresh CI database
- [x] ⚠️ **`queue_priority` is 0, not 5** — and a test now asserts *every* plan's band is one Celery actually has, so the trap cannot return with plan six
- [x] 🔴 **`beta` in both dictionaries in `app/services/plans.py`** — `{"analysis": 2, "render": 1, "inference": 0}` and 25 GB, `PLACEHOLDER` marker kept. ✅ Both accessors now raise a message naming the file to edit, and `tests/test_plans.py` asserts every `PlanCode` is covered — that guard is about plan six, not this one
- [x] `test_the_four_plans_are_seeded_with_the_documented_values` updated and renamed for five
- [x] **`_plan_for_height` now reads the plans table.** It was a hard-coded ladder that would have sent a free user to Pro at $19.99 for a 1080p export `beta` covers at $3.99 — and would have kept naming `beta` after `is_public` retired it

### Discord referrals — new on 25 August ✅ (except the payout)

- [x] `promo_codes` table — one code per server owner; `is_active` retires one without deleting it, so the attributions pointing at it keep resolving
- [x] Promo-code field at sign-up, checked **before** submitting through `GET /promo/{code}`, and the attribution **stored on the user permanently**. A mistyped code does not fail registration
- [x] The code grants **+300 bonus credits into `topup`** — the bucket that never expires, because a bonus in `plan` would silently vanish at the end of the user's first month
- [x] Commission accrual as **ledger rows**, signed and append-only, **recomputed on every renewal**. A unique index on `(payment_id, reason)` makes a double accrual impossible; a payout is a negative row rather than a status flip, so what is owed is a `SUM` and the history survives
- [x] Owner-facing figures: `GET /promo/{code}/stats` — signups, subscribers, accrued, paid, owed, **per currency and never summed across them**
- [ ] 🔴 Payout: **accrue from day one, pay the first cohort by hand.** The real process — schedule, threshold, channel, tax — is **still unowned**, and is needed by the tenth server owner rather than the first
- [x] Abuse: self-referral refused automatically (M7-23); refunds and chargebacks reverse the commission (M7-23); and **the lead's graduated rule (6 October)**: a first violation (self-use, or a code shared outside the server) cancels that commission and is a warning, a second removes the code. Judged by a person, applied with `python -m app.scripts.promo_violation` (`docs/24-m7-closure.md` §10.2)

### Templates — small, and not an AI tool ✅

- [x] Save the current project's settings as a named template, on the account. `PUT`, so saving over a name replaces it rather than leaving two rows reading identically
- [x] Apply one to another project as **a single `commit`**, so it undoes in one step. Applied through `operations.ts`, so a saved 2-second dissolve landing on a 1-second clip is **clamped** rather than producing a document the server rejects on the next autosave — which would lose the edit just made
- [x] **No worker, no queue, no credits, no new job type** — a `templates` mode on the rail, beside the editing operations

---

## M7 · Cybersecurity ✅ — closed in code 5 October; the cloud-only checks wait for a host

*Ends when: no critical or high finding is open, every fix has a regression test, and the scanners run on every pull request.*

> **Closed 5 October — [`docs/24-m7-closure.md`](docs/24-m7-closure.md).**
> The six findings left open on 29 September are fixed in code, Part B ran on
> a production-shaped **local staging stack** (`make staging-up`,
> `make staging-check` — 30 checks, all passing, plus ZAP and sqlmap), and
> running it found more, all fixed: **CI had not passed since 30 August**
> (a missing font, then lint, then a MinIO image deleted from Docker Hub — and
> three PRs were merged red), **a 12 MB upload could take a worker's whole
> machine** (an 8K decode bomb — uploads above 4K are now refused at the probe),
> and **one address could open 1,200 free accounts an hour** (now ten) — plus
> two smaller ones: scratch left by killed workers, and missing response headers.
> 476 → 524 backend tests, 352 → 368 frontend.
>
> **Still outside the code:** the checks only a real cloud can answer — IMDS,
> IAM roles, the real ALB and S3, a delivery from Razorpay (§4 of the note) —
> and six decisions for the project lead (§7): signing the one accepted risk
> (a lint-tool advisory with no fix), a `security.txt` contact, branch
> protection on `main`, the patch policy, the referral policy, and email
> verification.
>
> **6 October — the lead answered all six** (`docs/24-m7-closure.md` §10):
> `braces` accepted, `security.txt` published with a temporary contact, patch
> policy 24–48 h for Critical/High and a week otherwise, a graduated referral
> policy (now in code), no email verification before launch, and branch
> protection yes, which is a ruleset the owner imports. The first GitHub run of
> both workflows was red: a font missing from the production image that broke
> every Free-plan export, and seven HIGH advisories in its base image. Both are
> fixed.

> **Done 28–29 September — [`docs/23-m7-notes.md`](docs/23-m7-notes.md).**
> 17 findings fixed, two of them Critical — twenty concurrent jobs against a
> balance of one all succeeded, and `next@15.5.23` carried two unauthenticated
> RCE advisories — plus three High. The register is **private and gitignored**
> (this repository is public): keep a copy of `security/findings.md` somewhere
> private.

**The last milestone before launch, and the only one whose job is to break what the previous seven built.** Full plan — scope, rules of engagement, threat model, severity scale — in [`docs/07-security.md`](docs/07-security.md). The map of the code as built is [`docs/22-m7-readiness.md`](docs/22-m7-readiness.md).

### Rules of engagement 🔗

- [~] Staging stack with synthetic accounts and generated media — **a local production-shaped stack** ([`deploy/local-staging/`](deploy/local-staging/compose.yml)): production image, `ENVIRONMENT=production`, TLS edge, an internal network the workers cannot leave. A real host is still needed for the cloud-only checks
- [~] Scope and dates agreed in writing with the project lead — not needed for a stack on the developer's own machine with synthetic data; **needed before anything runs against a real host**
- [ ] AWS (or whichever host's) testing policy re-read **the week the cloud checks run**
- [x] Private findings register at `security/findings.md` — **gitignored**, because the repository is public; keep a private copy

### Part A — code review

- [x] **Every route**: authenticated, ownership enforced at the repository, no cross-user identifier accepted
- [x] **The `ScopedRepository` claim re-proved** for every repository added in M3–M6
- [x] Auth: rotation, reuse-revokes-chain, logout revoking, equal-time login, bcrypt cost, the SHA-256 pre-hash, `alg: none`
- [x] **The timeline validator read as a security control** — bounds on every numeric field; `NaN`/`Infinity` refused
- [x] No f-string SQL, no `text()` with interpolation — semgrep agrees, and **sqlmap on the staging stack** found nothing on login, both cursors and the job filters
- [x] `gitleaks` over the **full history**; `assert_production_safe()` covered by `test_config.py`
- [x] Logs carry no password, token or presigned URL — **the WebSocket now opens with a one-time ticket**, never the access token, and the staging proxy's access log holds `ticket=REDACTED` (M7-19)
- [x] Frontend: httpOnly + `Secure` + `SameSite` on the refresh cookie (verified through the staging edge); the CSRF story decided; no `dangerouslySetInnerHTML`
- [x] Frontend: **a nonce CSP — no `'unsafe-inline'` for scripts** (M7-20), `frame-ancestors`, `Referrer-Policy`, HSTS at the edge; verified in a browser and through the staging edge
- [~] Infra: containers non-root, no Docker socket, Redis authenticated, worker egress to storage only — **all verified on staging**. IMDSv2 hop limit and OIDC in CI need the cloud account
- [~] **Branch protection on `main`**, `CI` and `Security` required. **Approved by the lead on 6 October**, and ready as [`.github/rulesets/protect-main.json`](.github/rulesets/protect-main.json); only the repository owner can import it (`docs/24-m7-closure.md` §10.3). CI was red for five weeks and three PRs merged anyway (§5.3)
- [x] Dependencies: hashed lockfiles on both sides; FFmpeg pinned through the base image digest; Actions pinned by SHA; **MinIO pinned by digest** to a maintained fork

### Part B — penetration test

*Every `[x]` below ran on real Postgres, Redis, storage and FFmpeg, and the deployment checks on the local staging stack. Re-run `make staging-check` against the real hostnames on deployment day.*

- [x] **Cross-account isolation, every resource type** — locally and through the staging edge
- [x] Auth: rotated-token reuse, post-logout refresh, `alg: none`, a foreign signing key, user enumeration
- [x] Storage: **5 GB through a URL issued for 5 MB — found and fixed in M7**; on staging: anonymous GET, listing and PUT refused, an expired PUT refused, a URL bent to another key refused, CORS to the app's origin only, the storage identity unable to see another bucket or delete its own. **Abandoned uploads now cleaned from the bucket** (M7-21)
- [x] ⚠️ **Ingest worker.** HLS and concat refused by name (`-format_whitelist`, M7-22 — concat *had* read the file next to the upload); **a decode bomb found and fixed** (M7-24: 12 MB, every core and 4 GB for 5 minutes; above 4K now refused at the probe); **scratch left by killed workers now removed** (three `docker kill`s left three copies of the upload); egress from inside the container **closed except storage** (staging)
- [x] ⚠️ **Fuzz `ffprobe`** — 10 210 cases, no crash (29 September)
- [x] ⚠️ **Export filter graph**: captions through one escaper into ASS; the watermark a constant; every number bounded
- [x] ⚠️ **Credits** — 20 concurrent jobs against a balance of 1: found and fixed; one idempotency key twenty times: fixed; **cancel at the instant of success, both orders, under a held row lock: settles one way only**
- [x] Webhooks: unsigned, tampered, forged, replayed, oversized; **refunds and lost disputes now reverse referral commission** (M7-23). A delivery from Razorpay itself needs a public URL — §4 of the note
- [x] Jobs and WebSocket: another user's job is 404; one user's events never reach another; **an open socket closes when its token expires, and the client reconnects with a fresh ticket** (M7-18)
- [x] Browser: no HTML sink; CSRF decided; checkout return origin-exact; an injected `onerror` handler refused by the CSP
- [x] Rate limits: `X-Forwarded-For` spoofing fixed, **and re-proved behind a real proxy**; **§6.10 measured — one address opened 1,200 free accounts an hour; now ten** (M7-25). Email verification: **not before launch**, the lead's decision on 6 October; revisit in Phase 2 if spam sign-ups appear

### Automated gates — these stay after M7

*All in [`.github/workflows/security.yml`](.github/workflows/security.yml) and `ci.yml`: every push, every pull request, nightly.*

- [x] `semgrep`, `bandit`, `pip-audit`, `pnpm audit`, `gitleaks`, `trivy` (fs and the built image) — clean
- [x] **CI's backend job green again.** The 5 October mirror passed, but **the first GitHub run did not**: a font missing from the production image (M7-30, which broke every Free-plan export), HIGH advisories in the base image (M7-31), and `semgrep`. The first two were reproduced with the job's exact apt line and fixed on 6 October; the mirror is green (533 passed). `semgrep` had been right all along: this Windows checkout's CRLF had hidden a finding from every local scan. That finding is now waived with its reason, and the Dockerfile is pinned to LF. A `source-map-js` HIGH published the same day is fixed by an override. The last red job came from two async test plugins (pytest-asyncio and anyio) both wrapping fixtures; which one won depended on load order, and on the runner anyio won. Now only pytest-asyncio runs (`docs/24-m7-closure.md` §10.4–10.6)
- [x] `make security` runs the lot locally; **`make staging-check` runs Part B**, with `SCANS=1` for the ZAP baseline and sqlmap

### Fix, retest, hand over

- [x] Every critical and high fixed — none open
- [x] Every fix carries a test that fails without it — each confirmed by reverting the fix
- [x] Retest from the register; the finding closes on evidence
- [x] Any accepted risk written down, time-boxed and signed — **one, accepted by the lead on 6 October**: `braces` (GHSA-vfj7-8cjw-p6xm), a DoS in a lint-tool dependency with no fixed version anywhere, ignored by id until 5 November — **GitHub withdrew the advisory, and the exception was deleted on 14 November** (`docs/25-phase1-completion.md` §5, item 12) (`docs/24-m7-closure.md` §6, §10.1)
- [x] Build notes: [`docs/23-m7-notes.md`](docs/23-m7-notes.md) and [`docs/24-m7-closure.md`](docs/24-m7-closure.md), with the one-page summary for the project lead (§1)
- [x] `security.txt` published: [`frontend/public/.well-known/security.txt`](frontend/public/.well-known/security.txt), with the lead's own address as a **temporary** contact (their choice) until Phase 2 brings a domain and a dedicated `security@`. It expires 6 April 2027
- [x] **Patch policy set by the lead** — Critical and High within **24–48 hours**, everything else within **a week** (`docs/23-m7-notes.md` §5)
- [x] **Referral policy set** — the lead's graduated rule, in code (`docs/24-m7-closure.md` §10.2). The 30-day hold and the reversal on refund or chargeback stay as the defaults of §2.6. **A refund revokes the credits** (the lead, 8 October): the unused part is clawed back, and what was spent stays spent (`docs/24-m7-closure.md` §10.7)

> **Not in M7, on purpose:** facial data and consent (phase 2), GDPR/DPA paperwork, any certification, a bug bounty, and DDoS resilience beyond rate limits. An external penetration test is **recommended once there is revenue** and is the only real correction for M7 being a review of one's own code. Reasoning in [`docs/07-security.md`](docs/07-security.md) §11.

---

## Before calling it done

Walk [`docs/02-scope-v1.md`](docs/02-scope-v1.md) §6 end to end, as someone who has never seen the product. All fourteen steps, no explanations allowed.

- [ ] Safari, Chrome, Firefox
- [ ] A 60-minute upload
- [ ] A project with 500 clips
- [ ] Slow network, dropped socket, closed tab mid-job
- [ ] An account that runs out of credits halfway through
- [x] **No critical or high finding open in `security/findings.md`** — M7's gate, and the one that cannot be waived quietly. Holds since 29 September; re-checked 5 October with every M7 finding closed

---

## Deliberately not in phase 1

Face mapping · lip sync · GPU cluster · noise removal · upscaling · stabilisation · clip finder · speaker tracking · ~~templates~~ · music · mobile · multiple video tracks · caption translation · subtitle files · custom LUTs · teams · publishing to TikTok/YouTube/Instagram · invoicing documents · tax configuration

> **Templates moved in on 25 August**, but only the narrow half of it. *Reuse
> your own project's settings* is phase 1. **A supplied library** — designed
> templates, licensed music, mood detection — is still out, and it is what the
> two commercial problems in [`vision.md`](vision.md) §Features 04 & 05 attach
> to. Reasoning in [`docs/13-mvp-direction.md`](docs/13-mvp-direction.md) §4.

If one of these starts feeling necessary, it is a scope conversation, not a task.

---

## Order to actually work in

1. **M0 foundations** — a day or two, and everything after depends on it
2. **M1 spike** — before any real frontend work
3. **M2 backend before M2 frontend** — the frontend needs real proxies to be worth building against
4. **M3 is the long one.** It is most of the frontend, and it is where a schedule slips quietly
5. **M4, M5, M6** are each self-contained and can be reordered if something external forces it
6. **M7 runs last and cannot move**, because it reviews the whole system and the whole system only exists at the end

Start the Stripe and Razorpay applications during M0 — they take calendar time nobody here controls, and M6 stalls without them.

M7 runs last, but the scanners in its "automated gates" block are cheap to switch on during M0 and expensive to switch on at the end, when the first run returns two hundred findings across six milestones of code. Same for [`docs/07-security.md`](docs/07-security.md) §2 and §8 — the rules and the severity gate are worth agreeing early, because agreeing them after a finding appears is a negotiation.
