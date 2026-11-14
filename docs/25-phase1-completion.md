# Phase 1, finished in code — what changed, and what is left for whoever deploys

**Written 14 November 2026.** [`24-m7-closure.md`](24-m7-closure.md) closed M7 with the code
done and the *product* not quite: a user could export a video and had no way to
download it, a failed job said nothing, and Hindi — the product's stated edge —
came out in the wrong alphabet. This note records the closing pass. It ends with
the list of things that are **not code** and belong to the project lead and the
person who deploys, so that "finished" has a precise meaning.

---

## 1. What was missing, and is now there

| | Gap | Now |
|---|---|---|
| 1 | **An export could not be downloaded.** No route, no button; found while filming the ad on 6 October | `GET /v1/media/{id}/download` mints a one-hour link that makes the browser *save* the file. The export dialog stays open after *Export*, shows the render's real progress, and ends on a **Download** button |
| 2 | **Hindi captions came out in Urdu script** with the default model (`base`) | Hindi, requested or detected, runs on `small` (`WHISPER_MODEL_HINDI`). English and French keep `base`. §3 |
| 3 | **A failed job left only a vanished progress bar** | Every failure is said, with the credits that came back and, when it can help, a *Try again* (`editor/tools/failures.ts`) |
| 4 | **The inspector offered transitions that nothing draws** | A line says so: saved with the project, played as a cut in the preview *and* the export |
| 5 | **A text clip's size and colour could not be changed** | Size and colour in the inspector, in the preview **and** the export (which already honoured them). A caption's style applies to every caption, because a run is one clip per word |
| 6 | **An unexpected crash sent the exception's own text to the browser** | The user is told it was on our side and that the credits came back. §4 |
| 7 | **Production workers could not load a speech model** (no internet) | Both models are baked into the image at a pinned revision. §3 |
| 8 | **Boxes ticked wrong in `PHASE1-TASKS.md`** | The M5 export items were built and tested long ago and never ticked; they are now, each against its test |

Everything above has tests: 559 backend (was 540) and 384 frontend, with `ruff`,
`mypy`, `tsc` and `eslint` clean.

### 1.1 Not done, on purpose

* **A font picker.** `TextStyle` has no font field, the export draws with one
  bundled family (Noto Sans, which carries Devanagari), and offering a choice
  means bundling more fonts — a licensing decision, and a contract change. Size
  and colour were the part that needed no new asset.
* **The IndexedDB mirror** (`PHASE1-TASKS.md`, M3, marked 💤 *can be deferred*).
  Autosave already writes to the server within two seconds; the mirror protects
  the last two seconds of a crashed tab.
* **Transitions are not drawn.** Decided on 26 August: preview and export agree
  because both cut. The inspector now says so instead of implying otherwise.

---

## 2. The download route, and why it is shaped the way it is

* **Exports only.** The row must have been produced by a job *and* sit under
  `exports/`. An upload is the user's own file; a link for every asset would turn
  the route into a way to sign any object in the bucket. Anything else is the
  same `404` a stranger's asset gets.
* **The filename is built from our own columns** (`zipzop-1080x1920-20261114.mp4`)
  and passed through `attachment_filename`, which keeps `[A-Za-z0-9._-]`. The name
  ends up in a response header that S3 builds from the signed query string, so a
  quote or a line break in a user-chosen name would be a way to end the header
  early. `test_a_download_name_cannot_end_the_header_early` pins it.
* **The object is checked before the link is signed.** Exports expire after 30
  days by lifecycle rule (§5, item 6); the row outlives the object, and a signed
  link to a missing object is a page of XML.
* **Minted on click, never on completion.** The link lives an hour.

---

## 3. Speech models

Measured on 8 October 2026 with Microsoft neural voices, through the same call
the worker makes: clear Hindi with `language="hi"` on `base` is written in
**Urdu (Perso-Arabic) script**; a Devanagari prompt forces the script and makes
the words wrong; `small` writes correct Devanagari on every line.

* `WHISPER_MODEL=base` (English, French) and `WHISPER_MODEL_HINDI=small`.
* **Detect mode** listens with `base` first — language detection happens before a
  single segment is produced, so looking is cheap — and restarts on `small` if it
  hears Hindi, **including when it calls it Urdu**: we support English, French
  and Hindi (`languages.py`), so an `ur` is a Hindi speaker the detector was
  unsure about. The transcript reports `hi`.
* **Cost.** `small` is about twice as slow on CPU, so a Hindi caption minute costs
  about 40 s of worker time against 20 s. The credit price is the same; the
  margin on a heavy Hindi user is thinner. `make job-costs` measures it once real
  jobs exist.
* **In the image.** `backend/Dockerfile` downloads both models at build time, at
  a pinned revision, into `/opt/models/{base,small}`, and sets
  `WHISPER_MODELS_DIR` and `HF_HUB_OFFLINE=1`. **Into folders, not the hub cache:**
  a pinned download leaves no `main` reference behind, so with the network off the
  engine could not resolve a model *by name* — which the first build of this change
  found, by running the image with `--network none`. Both models now load there,
  as the non-root `app` user. The image grows by about 600 MB.
* Warm-start cost: each model loads once per worker process, on first use.

---

## 4. Security review of this change set

| | Finding | Verdict |
|---|---|---|
| **S-1** 🟡 | **Information exposure.** The two pipelines failed a crashing job with `str(exc)[:500]` as the user-visible message. For a database error that is a host, a port, sometimes a query; it went to the browser verbatim | **Fixed.** `INTERNAL_FAILURE_MESSAGE`; the traceback is in the log line beside it. Pinned by a test that crashes a render with a connection string in the exception. The client also refuses to show an `INTERNAL` message, so it does not depend on the server |
| **S-2** | **Download route**: IDOR, signing arbitrary keys, header injection through the filename, a link to a deleted object | Ownership through `get_visible` (a stranger gets `404`, not `403`); exports-only on two row properties; server-built filename, sanitised; existence checked first. Tests for each |
| **S-3** | The 11 model files in the image come from a public model hub | Pinned to a commit hash, so a changed or compromised repository does not change the image; downloaded at build time, never at runtime (`HF_HUB_OFFLINE=1`) |

The scanners ran on the commit before it was pushed — see §6.

---

## 5. What is not code: the project lead and the deployer

None of these needs a change to the repository, and none of them can be done
from it. They are the list [`24-m7-closure.md`](24-m7-closure.md) §8 started,
completed.

| | Who | What |
|---|---|---|
| 1 | Deployer | **The deployment checklist** ([`24`](24-m7-closure.md) §8): `ENVIRONMENT=production`, RS256 keys, `TRUSTED_PROXY_HOPS`, `NEXT_PUBLIC_MEDIA_ORIGIN`, S3 CORS exposing `ETag`, Redis with a password, worker health check. The website runs under `next start` — it needs a Node server, not static hosting |
| 2 | Lead | **Storage quotas and retention.** The numbers in `services/plans.py` are marked `PLACEHOLDER — must not ship as-is`. Storage is the largest recurring cost; the figures are a commercial decision |
| 3 | Lead | **Razorpay**: activate the live account, create the webhook with the real URL, confirm the account may charge USD (`make razorpay-check ARGS=--currency`). Production refuses test keys |
| 4 | Lead | **Referral payouts**: the schedule, threshold, channel and tax are unowned. Commission accrues from day one; this is needed by the tenth server owner, not the first |
| 5 | Lead | Import the branch ruleset ([`.github/rulesets/protect-main.json`](../.github/rulesets/protect-main.json)) — approved 6 October, only the owner can |
| 6 | Deployer | **S3 lifecycle rules**: `exports/` expires after **30 days**; `originals/` is never auto-deleted; `AbortIncompleteMultipartUpload` after a day. The download route already copes with an expired export |
| 7 | Deployer | **The cloud-only security checks** ([`24`](24-m7-closure.md) §4): IMDSv2 and hop limit, IAM roles, the real ALB's `X-Forwarded-For`, bucket policy, CloudFront signed URLs, a webhook delivered by Razorpay itself, and the host's testing policy re-read the week they run |
| 8 | Deployer | **Backups.** Postgres holds the credit ledger and the billing history; nothing in the repository schedules a backup. Daily, with a restore actually tried once |
| 9 | Deployer | A **domain and TLS**: the refresh cookie is `Secure`, and the CSP is nonce-based per response |
| 10 | Either | **The manual pass** in `PHASE1-TASKS.md` ("Before calling it done"): Safari, Chrome and Firefox; a 60-minute upload; a 500-clip project; a dropped socket mid-job; credits running out halfway. Safari on macOS waits for a Mac |
| 11 | Deployer | After the first real traffic: `make job-costs`, and revisit the two guesses the checklist marks 🟠 (the `probing` thresholds; whether `pipeline_sweep_ran` should page) |
| 12 | Lead | The `braces` exception expires **5 November 2026** (`24` §10.1); it has passed, so the ignore must be re-judged or removed |

### 5.1 Sizing — what to ask the host for

*Estimates, not measurements: the per-minute work figures are the heuristics in
`services/pricing.py` (`SECONDS_PER_MINUTE_OF_MEDIA`), the prices are from
memory, and `make job-costs` replaces the first once real jobs exist.*

| Component | Minimum that works (beta, ~100 users) | Comfortable (~500 users) | What breaks if smaller |
|---|---|---|---|
| Worker (Celery: Whisper + FFmpeg) | 4 vCPU **dedicated**, 8 GB RAM, 40 GB SSD | 2–3 of the same | Exports and captions killed out of memory, or far too slow |
| API (FastAPI) | 2 vCPU, 2 GB | 2 × (2 vCPU, 2 GB) | Slow responses, dropped sockets |
| Website (Next.js) | 1 vCPU, 1 GB | 2 × (1 vCPU, 1 GB) | Pages do not render |
| PostgreSQL 16 | 2 vCPU, 2–4 GB, 20 GB SSD, daily backup | 4 GB, 50 GB, managed | Credit and billing data at risk |
| Redis 7 (password, persistence) | 512 MB | 1 GB | Queue lost, jobs stuck |
| Object storage (S3-compatible) | ~250 GB | ~2.5 TB | Uploads refused |
| Bandwidth out (CDN) | 0.5–1 TB/month | 2.5–5 TB/month | Preview and downloads cost more |
| GPU | none | none | Phase 2 only (face mapping, lip sync) |

On **one** machine (beta only): 8 vCPU, 16 GB, 100 GB SSD. **Must have:**
dedicated CPU (not burstable), always-on servers, a persistent disk, WebSocket
support, jobs that can run 15 minutes (so not serverless). **Will not work:**
free tiers with 512 MB–1 GB of RAM or a fraction of a CPU, hosts that put the app
to sleep, or an ephemeral-disk-only host. A worker holds `base` (~0.5 GB) and
`small` (~1 GB) in memory once each has been used, on top of whatever FFmpeg is
decoding — which is why 8 GB is the floor, not a comfort.

A worker serves roughly 100–400 paying users. One heavy beta user (800 credits,
all spent) is about 3 hours of worker time a month; at the $3.99 price that is
about $3.28 net, so a cheap host leaves a margin and a full AWS topology at 100
users nearly does not.

---

## 6. How this was checked

* `pytest`: 559 passed, `ruff check`, `ruff format --check`, `mypy app` clean.
* `vitest`: 384 passed; `tsc --noEmit` and `eslint` clean.
* `openapi.json` regenerated; the contract check passes.
* The production image built, and **both models load with `--network none`**.
* **The security gates, on the committed content** (the same tools and versions
  as `make security` and the `Security` workflow, semgrep and trivy on a
  `git archive` so the Windows checkout's CRLF cannot skew them): `bandit` clean;
  `pip-audit` on both lockfiles and `pnpm audit` report nothing; `gitleaks` over
  all 55 commits, no leaks; `semgrep` clean; `trivy fs` clean; `trivy image` on
  the rebuilt production image, **0 HIGH, 0 CRITICAL**. Details of the findings
  they replaced are M7-32 and M7-33 in `security/findings.md` (private).
* **What turned the scheduled `Security` run red, and how it was closed.** It had
  failed daily on `main` since 12 November on four jobs. Next.js ≤ 15.5.27 carried
  an unauthenticated remote code execution (GHSA-2464-fhr4-w9xw) and an App
  Router denial of service; four more Python packages and two Debian packages
  (`zlib1g`, whose fix was in Debian's security archive but not yet in the
  freshest `python:3.12-slim`) had advisories too. The Dockerfile now names
  `zlib1g` so apt installs the newest build whatever the base image lags by.
  **`main` still runs the old code**: its next scheduled run goes green only
  once `dev` is merged into it.

---

*Build note · 14 November 2026.*
