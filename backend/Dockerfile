# Multi-stage. `dev` mounts the source and reloads; `prod` copies it in.
#
# FFmpeg is installed in both because the ingest and render workers shell out
# to it, and the same image serves the API and the workers — one image to
# build, one to keep patched.

# Pinned by digest, not only by tag (docs/07-security.md §5.4, M7). A tag is a
# pointer its publisher moves on every rebuild; the digest is the exact image
# that was built and scanned. It also pins FFmpeg, which comes from this
# image's Debian release (13, trixie) — the component that parses hostile input
# for us, so its version should change when we decide, not when a tag moves.
# To update: `docker pull python:3.12-slim`, take the new RepoDigest, rebuild,
# and let the `trivy (production image)` job judge it.
#
# Last moved 6 October 2026: the 29 September digest carried seven HIGH
# advisories with Debian fixes (OpenSSL CVE-2026-75804 / CVE-2026-84782 in
# libssl3t64, openssl and openssl-provider-legacy; pcre2 CVE-2026-103111), so
# the first `trivy (production image)` run on GitHub failed. The 6 October
# image ships 3.5.7-1~deb13u3 and 10.46-1~deb13u3.
#
# Moved again 14 November 2026: the scheduled `Security` run had been red on
# `main` since 12 November (four fixable HIGH/CRITICAL advisories in Debian 13.7).
#
# Moved again 13 December 2026 (nine fixable HIGH): the 24 November image,
# Debian 13.8. It still lags the security archive — see the apt-get line below.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016 AS base

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

# `fonts-noto-core` is not cosmetic and not optional. The export renderer draws
# captions with libass, and **Hindi is the product's stated edge**: without a
# font carrying the Devanagari block, every Hindi caption renders as empty boxes
# however correct the shaping is. What ffmpeg pulls in on its own is DejaVu,
# which covers Latin and no Indic script at all — so a Latin caption test passes
# and Hindi ships broken. `fc-cache` so fontconfig can resolve the family name
# the ASS script asks for.
#
# `zlib1g` is named although nothing here asks for it: ffmpeg depends on it, and
# naming it makes apt install the *newest* build rather than the one baked into
# the base image. On 14 November the freshest base digest still carried
# 1.3.1-1+b1 with two HIGH advisories (CVE-2026-76844, CVE-2026-85091) whose fix,
# 1.3.1-1+deb13u1, was already in Debian's security archive. The base image lags
# the archive by days; this line closes the gap, and costs nothing when there is
# none.
#
# The C library, OpenSSL and zstd are named for the same reason (13 December):
# even the 24 November image had not caught up with their Debian security fixes.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg \
        curl \
        fontconfig \
        fonts-noto-core \
        zlib1g \
        libc6 \
        libc-bin \
        libssl3t64 \
        openssl \
        openssl-provider-legacy \
        libzstd1 \
    && fc-cache -f \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Dependencies first so a source change does not invalidate the layer.
#
# Runtime dependencies only. The `[dev]` extras — pytest, ruff, mypy — used to
# be installed here, in the stage `prod` inherits from, so the production image
# shipped a test runner and a type checker it never uses. Every package in the
# image is one more thing to patch and one more thing an intruder can run
# (docs/07-security.md §5.4, found in M7). They belong to the `dev` stage.
#
# **From the lockfile, with its hashes checked.** `pyproject.toml` only states
# ranges (`fastapi>=0.115`), so an image built from it got whatever was newest
# on the day of the build — two builds of the same commit could ship different
# code, and a compromised release would be picked up the moment it appeared.
# `requirements.lock` pins every package, transitive ones included, to a
# version *and* a hash; `--require-hashes` refuses anything that does not
# match. Regenerate with `make lock`.
COPY requirements.lock ./
RUN pip install --upgrade pip && pip install --require-hashes -r requirements.lock

# ------------------------------------------------------------------ dev ----
FROM base AS dev
COPY requirements-dev.lock ./
RUN pip install --require-hashes -r requirements-dev.lock
# Source arrives via a bind mount in docker-compose, so nothing is copied.
#
# Root, on purpose, and only here. This stage is never deployed: it serves
# `docker compose up` and the staging `checks` container, and it writes into
# the developer's bind-mounted checkout (beat's schedule file, test caches) as
# whatever user owns it, which is not uid 1000 on every machine. `prod` below
# runs as `app` and is the image trivy scans. semgrep's rule reads the file
# without knowing stages, so it is waived for this line only. It had flagged
# every GitHub run since M7, and the Windows checkout's CRLF line endings hid it
# locally (docs/24-m7-closure.md §10.5).
# nosemgrep: dockerfile.security.missing-user.missing-user
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload"]

# ----------------------------------------------------------------- prod ----
FROM base AS prod

# The speech models are baked into the image, at build time, at a pinned
# revision. Production workers have no internet (egress is S3 only, so a model
# cannot be fetched on the first captions job), and an unpinned download would
# put whatever the model repository holds *that day* into a deployed image.
# `base` serves English and French, `small` serves Hindi: `base` writes Hindi in
# Urdu script (docs/25-phase1-completion.md).
#
# **Into folders, not the hub cache.** A pinned download leaves no `main`
# reference behind, so with the network off the engine could not resolve the
# model *by name* at all, which a run of the built image with no network found.
# `WHISPER_MODELS_DIR` makes it open the folder instead, and `HF_HUB_OFFLINE`
# turns any attempt to look something up into an immediate, readable error.
# Before the source copy so a code change does not re-download 600 MB.
RUN python -c "from faster_whisper.utils import download_model as d; \
d('base', output_dir='/opt/models/base', revision='ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66'); \
d('small', output_dir='/opt/models/small', revision='536b0662742c02347bc0e980a01041f333bce120')" \
    && chmod -R a+rX /opt/models
ENV WHISPER_MODELS_DIR=/opt/models \
    HF_HUB_OFFLINE=1

COPY . .
# pip is removed once it has done its work. Nothing at runtime installs a
# package, and pip carries vendored copies of other libraries: the M7 image
# scan flagged two HIGH advisories (msgpack 1.1.2, setuptools 70.3.0) that
# existed in this image only as pip's own dependencies. A production container
# with no package manager is also one where an intruder cannot `pip install`
# their tooling.
RUN pip install --no-deps -e . \
    && pip uninstall -y pip

# Run as a non-root user. A container that does not need root should not have it.
RUN useradd --create-home --uid 1000 app && chown -R app:app /app
USER app

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD curl -fsS http://localhost:8000/health/live || exit 1

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
