"""Uploads and the media bin — contract §3.

These talk to a real MinIO. The presigned URLs are actually used: a signature
that does not verify, a path-style mismatch, a `Content-Type` that is not part
of the signature — none of those can be caught by asserting on a URL string,
and all of them are 403s in a browser.
"""

import uuid
from typing import Any

import httpx
import pytest
import sqlalchemy as sa
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.api import ids
from app.config import settings
from app.models import (
    AssetKind,
    AssetStatus,
    Job,
    JobFamily,
    JobStatus,
    JobTool,
    MediaAsset,
    Project,
)
from app.models.project import ProjectAsset
from app.services import storage

V1 = "/v1"
pytestmark = pytest.mark.storage


async def _account(client: AsyncClient) -> tuple[dict[str, str], uuid.UUID]:
    body = (
        await client.post(
            f"{V1}/auth/register",
            json={
                "email": f"{uuid.uuid4().hex[:12]}@example.com",
                "password": "hunter2hunter2",
                "displayName": "Sam",
            },
        )
    ).json()
    headers = {"Authorization": f"Bearer {body['accessToken']}"}
    return headers, uuid.UUID(body["user"]["id"].removeprefix("usr_"))


async def _reserve(
    client: AsyncClient,
    headers: dict[str, str],
    *,
    size_bytes: int,
    content_type: str = "video/mp4",
    filename: str = "clip.mp4",
    idempotency_key: str | None = None,
) -> httpx.Response:
    extra = {"Idempotency-Key": idempotency_key} if idempotency_key else {}
    return await client.post(
        f"{V1}/media/uploads",
        headers={**headers, **extra},
        json={"filename": filename, "sizeBytes": size_bytes, "contentType": content_type},
    )


async def _put(url: str, payload: bytes, content_type: str) -> int:
    """Upload exactly as a browser would: no Authorization header, and the
    Content-Type the API told us to send."""
    async with httpx.AsyncClient(timeout=60) as raw:
        response = await raw.put(url, content=payload, headers={"Content-Type": content_type})
        return response.status_code


async def _upload(
    client: AsyncClient, headers: dict[str, str], payload: bytes, *, filename: str = "clip.mp4"
) -> str:
    """Reserve, PUT, complete. Returns the public asset id."""
    reserved = (await _reserve(client, headers, size_bytes=len(payload), filename=filename)).json()
    assert await _put(reserved["uploadUrl"], payload, "video/mp4") == 200
    completed = await client.post(
        f"{V1}/media/{reserved['assetId']}/complete", headers=headers, json={"etag": None}
    )
    assert completed.status_code == 202, completed.text
    return str(reserved["assetId"])


# --------------------------------------------------------------------------
# Reserving an upload
# --------------------------------------------------------------------------


async def test_uploads_returns_a_presigned_url_that_actually_works(
    client: AsyncClient, s3: Any, sample_video: Any
) -> None:
    headers, _ = await _account(client)
    payload = sample_video.read_bytes()

    response = await _reserve(client, headers, size_bytes=len(payload))
    assert response.status_code == 201
    body = response.json()

    assert body["assetId"].startswith("ast_")
    assert body["method"] == "PUT"
    assert body["headers"]["Content-Type"] == "video/mp4"
    assert body["multipart"] is None

    # The point of the test: the signature verifies against the real server.
    assert await _put(body["uploadUrl"], payload, "video/mp4") == 200


async def test_the_upload_url_signature_covers_the_content_type(
    client: AsyncClient, s3: Any
) -> None:
    """`Content-Type` is signed, so sending a different one is a 403.

    This is why the contract returns `headers` rather than leaving the client
    to guess — a browser that sets its own type gets an opaque failure.
    """
    headers, _ = await _account(client)
    body = (await _reserve(client, headers, size_bytes=10)).json()
    assert await _put(body["uploadUrl"], b"0123456789", "application/octet-stream") == 403


async def test_an_unsupported_type_is_refused_before_presigning(client: AsyncClient) -> None:
    """Rejected in a round trip rather than after two gigabytes have moved."""
    headers, _ = await _account(client)
    response = await _reserve(client, headers, size_bytes=100, content_type="application/pdf")
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "UNSUPPORTED_MEDIA"
    assert "video/mp4" in response.json()["error"]["details"]["supported"]


async def test_a_file_over_the_limit_is_refused(client: AsyncClient) -> None:
    headers, _ = await _account(client)
    response = await _reserve(client, headers, size_bytes=settings.max_upload_bytes + 1)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "FILE_TOO_LARGE"


async def test_going_over_the_storage_quota_is_refused(
    client: AsyncClient, db: AsyncSession
) -> None:
    """402 STORAGE_QUOTA_EXCEEDED with usedBytes and limitBytes, per §9."""
    from app.models import PlanCode
    from app.services.plans import STORAGE_QUOTA_BYTES

    headers, user_id = await _account(client)
    free_limit = STORAGE_QUOTA_BYTES[PlanCode.FREE]

    # A row that already fills the account.
    db.add(
        MediaAsset(
            user_id=user_id,
            kind=AssetKind.VIDEO,
            status=AssetStatus.READY,
            storage_key="originals/x/y/source.mp4",
            size_bytes=free_limit,
        )
    )
    await db.flush()

    response = await _reserve(client, headers, size_bytes=1024)
    assert response.status_code == 402
    assert response.json()["error"]["code"] == "STORAGE_QUOTA_EXCEEDED"
    details = response.json()["error"]["details"]
    assert details["usedBytes"] == free_limit
    assert details["limitBytes"] == free_limit


async def test_replaying_an_idempotency_key_reserves_nothing_new(
    client: AsyncClient, db: AsyncSession
) -> None:
    """contract §1: a retry after a network timeout is indistinguishable from a
    second request, so the key has to make them the same request."""
    headers, user_id = await _account(client)
    key = str(uuid.uuid4())

    first = (await _reserve(client, headers, size_bytes=1000, idempotency_key=key)).json()
    second = (await _reserve(client, headers, size_bytes=1000, idempotency_key=key)).json()
    assert first["assetId"] == second["assetId"]

    rows = await db.scalar(
        sa.select(sa.func.count()).select_from(MediaAsset).where(MediaAsset.user_id == user_id)
    )
    assert rows == 1


async def test_a_large_file_is_offered_multipart(client: AsyncClient, s3: Any) -> None:
    """Over 100 MB the contract carries per-part URLs instead.

    A single PUT of a 2 GB file over a phone connection is one timeout away
    from starting again from zero.
    """
    headers, _ = await _account(client)
    size = settings.multipart_threshold_bytes + 1
    body = (await _reserve(client, headers, size_bytes=size)).json()

    assert body["multipart"] is not None
    plan = body["multipart"]
    assert plan["partSizeBytes"] >= 8 * 1024 * 1024
    expected_parts = -(-size // plan["partSizeBytes"])
    assert len(plan["parts"]) == expected_parts
    assert plan["parts"][0]["partNumber"] == 1


# --------------------------------------------------------------------------
# Multipart, all the way through
#
# `test_a_large_file_is_offered_multipart` above covers the reservation and
# stops there, which is exactly how a broken completion survived a green suite:
# `POST /complete` passed `body.etag` where S3 wanted the upload id, so every
# multipart upload failed at the last step and no test ever took that step.
# These go the whole way — real parts, to real presigned URLs, against real
# MinIO — because the assembled object is the only evidence that counts.
# --------------------------------------------------------------------------


def _small_multipart_threshold(monkeypatch: pytest.MonkeyPatch) -> None:
    """Trigger multipart on a few MB rather than the real 100.

    The part *size* is untouched — S3 refuses any part but the last under
    5 MB, so a test that shrank that would prove the completion works in a
    configuration the real thing can never be in.
    """
    monkeypatch.setattr(settings, "multipart_threshold_bytes", 1024 * 1024)


async def _put_part(url: str, payload: bytes) -> tuple[int, str]:
    """A part goes up with no Content-Type — unlike the single-PUT path, the
    part URLs are not signed with one. Returns the status and the ETag, which
    is what completion has to hand back to S3."""
    async with httpx.AsyncClient(timeout=120) as raw:
        response = await raw.put(url, content=payload)
        return response.status_code, response.headers.get("ETag", "")


async def test_a_multipart_upload_completes_and_assembles_the_whole_object(
    client: AsyncClient, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The test that was missing. Found by audit, 27 August 2026.

    Every byte announced is uploaded in parts and the assembled object is read
    back and compared, because `complete` returning 202 proves only that the
    endpoint did not raise — the object being whole and correct is the claim.
    """
    _silence_celery(monkeypatch)
    _small_multipart_threshold(monkeypatch)
    headers, _ = await _account(client)

    # Two parts: one full 8 MB part and a short final one. A single-part
    # multipart upload would not exercise ordering or the 5 MB floor.
    part_size = 8 * 1024 * 1024
    payload = bytes(range(256)) * ((part_size + 4096) // 256)
    reserved = (await _reserve(client, headers, size_bytes=len(payload))).json()

    plan = reserved["multipart"]
    assert plan is not None, "a file over the patched threshold must be offered multipart"
    assert plan["partSizeBytes"] == part_size
    assert len(plan["parts"]) == 2

    uploaded = []
    for part in plan["parts"]:
        number = part["partNumber"]
        chunk = payload[(number - 1) * part_size : number * part_size]
        status_code, etag = await _put_part(part["url"], chunk)
        assert status_code == 200, f"part {number} was rejected"
        uploaded.append({"partNumber": number, "etag": etag})

    completed = await client.post(
        f"{V1}/media/{reserved['assetId']}/complete",
        headers=headers,
        json={"etag": None, "parts": uploaded},
    )
    assert completed.status_code == 202, completed.text

    # The object S3 assembled, not the row we wrote about it.
    asset_id = ids.decode(ids.ASSET, reserved["assetId"])
    stored = s3.get_object(Bucket=settings.s3_bucket, Key=_storage_key_of(s3, asset_id))
    assert stored["Body"].read() == payload


def _storage_key_of(s3: Any, asset_id: uuid.UUID) -> str:
    """The key the API chose for this asset, found in the bucket rather than
    recomputed — recomputing it here would test this test's copy of the rule."""
    listing = s3.list_objects_v2(Bucket=settings.s3_bucket, Prefix="originals/")
    for entry in listing.get("Contents", []):
        if str(asset_id) in entry["Key"]:
            return str(entry["Key"])
    raise AssertionError(f"nothing in the bucket for asset {asset_id}")


async def test_completing_with_parts_the_upload_never_started_is_refused(
    client: AsyncClient, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A single-PUT reservation has no upload id on its row. Sending parts for
    one used to reach S3 with an empty string where the upload id belongs; it
    is now refused before any call goes out."""
    _silence_celery(monkeypatch)
    headers, _ = await _account(client)

    reserved = (await _reserve(client, headers, size_bytes=64)).json()
    assert reserved["multipart"] is None

    refused = await client.post(
        f"{V1}/media/{reserved['assetId']}/complete",
        headers=headers,
        json={"etag": None, "parts": [{"partNumber": 1, "etag": '"deadbeef"'}]},
    )
    # 422 `UNSUPPORTED_MEDIA`, the same answer the size-mismatch check in this
    # handler gives: the client has told us something about this upload that
    # does not add up.
    assert refused.status_code == 422, refused.text
    assert refused.json()["error"]["code"] == "UNSUPPORTED_MEDIA"


async def test_a_replayed_reservation_reuses_the_same_multipart_upload(
    client: AsyncClient, db: AsyncSession, s3: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An idempotent replay must not start a second upload.

    It did until 28 August: the replay branch called `start_multipart` again,
    so every retry created a fresh upload id and left the parts already sent
    against the previous one orphaned in the bucket, billed, with nothing able
    to complete or abort them. The part URLs expire in fifteen minutes and the
    upload id does not, so a replay hands back fresh URLs for the *same*
    upload.
    """
    _small_multipart_threshold(monkeypatch)
    headers, _ = await _account(client)
    key = uuid.uuid4().hex

    first = (await _reserve(client, headers, size_bytes=9_000_000, idempotency_key=key)).json()
    second = (await _reserve(client, headers, size_bytes=9_000_000, idempotency_key=key)).json()

    assert first["assetId"] == second["assetId"]
    assert first["multipart"]["uploadId"] == second["multipart"]["uploadId"]

    # And the row agrees, which is what `complete` will read.
    stored = await db.scalar(
        sa.select(MediaAsset.multipart_upload_id).where(
            MediaAsset.id == ids.decode(ids.ASSET, first["assetId"])
        )
    )
    assert stored == first["multipart"]["uploadId"]

    # Exactly one upload is open against that key, not two.
    open_uploads = s3.list_multipart_uploads(Bucket=settings.s3_bucket).get("Uploads", [])
    matching = [u for u in open_uploads if first["assetId"].removeprefix("ast_") in u["Key"]]
    assert len(matching) == 1

    s3.abort_multipart_upload(
        Bucket=settings.s3_bucket, Key=matching[0]["Key"], UploadId=matching[0]["UploadId"]
    )


async def test_a_filename_cannot_escape_its_key_prefix(
    client: AsyncClient, db: AsyncSession
) -> None:
    """The filename is user input. A path separator in it must not put the
    object somewhere else in the bucket."""
    headers, user_id = await _account(client)
    body = (
        await _reserve(client, headers, size_bytes=10, filename="../../../../etc/passwd.mp4")
    ).json()

    asset = await db.get(MediaAsset, uuid.UUID(body["assetId"].removeprefix("ast_")))
    assert asset is not None
    assert asset.storage_key.startswith(f"originals/{user_id}/")
    assert ".." not in asset.storage_key
    assert asset.original_filename == "passwd.mp4"


# --------------------------------------------------------------------------
# Completing an upload
# --------------------------------------------------------------------------


async def test_complete_verifies_the_object_is_really_there(client: AsyncClient, s3: Any) -> None:
    """A client saying it finished is not evidence that it did."""
    headers, _ = await _account(client)
    reserved = (await _reserve(client, headers, size_bytes=100)).json()

    response = await client.post(
        f"{V1}/media/{reserved['assetId']}/complete", headers=headers, json={"etag": None}
    )
    assert response.status_code == 404


async def test_the_upload_url_refuses_more_bytes_than_were_reserved(
    client: AsyncClient, s3: Any
) -> None:
    """docs/07-security.md §6.3: *"Upload 5 GB through a URL issued for 5 MB."*

    Found in M7. The signature covered the key and the type and not the size,
    so this PUT used to return 200 and store every byte — the quota had been
    checked against 10. `Content-Length` is now signed, and storage refuses
    the mismatch before keeping anything.
    """
    headers, _ = await _account(client)
    reserved = (await _reserve(client, headers, size_bytes=10)).json()

    assert await _put(reserved["uploadUrl"], b"x" * 5000, "video/mp4") == 403
    listing = s3.list_objects_v2(Bucket=settings.s3_bucket, Prefix="originals/").get("Contents", [])
    assert not [o for o in listing if reserved["assetId"].removeprefix("ast_") in o["Key"]]

    # And the honest upload through the same URL still works.
    assert await _put(reserved["uploadUrl"], b"x" * 10, "video/mp4") == 200


async def test_a_part_url_refuses_a_part_of_the_wrong_size(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, s3: Any
) -> None:
    """The multipart half of the same hole: each part URL is signed for that
    part's exact length, so a part cannot be stuffed either."""
    _small_multipart_threshold(monkeypatch)
    headers, _ = await _account(client)
    part_size = 8 * 1024 * 1024
    reserved = (await _reserve(client, headers, size_bytes=part_size + 4096)).json()
    first = reserved["multipart"]["parts"][0]["url"]

    # Refused either way: a 403, or — on a fast link with a body this size —
    # the server answering 403 from the headers and dropping the connection
    # before the client has finished sending, which the client sees as a reset.
    # Which of the two arrives depends on timing (Windows got the 403, the
    # Linux CI runner the reset), so the assertion that counts is the next one.
    try:
        status_code: int | None = (await _put_part(first, b"x" * (part_size + 1)))[0]
    except (httpx.NetworkError, httpx.RemoteProtocolError):
        status_code = None
    assert status_code in (403, None)

    asset_uuid = reserved["assetId"].removeprefix("ast_")
    uploads = [
        upload
        for upload in s3.list_multipart_uploads(Bucket=settings.s3_bucket).get("Uploads", [])
        if asset_uuid in upload["Key"]
    ]
    assert uploads, "the reservation opened no multipart upload"
    for upload in uploads:
        stored = s3.list_parts(
            Bucket=settings.s3_bucket, Key=upload["Key"], UploadId=upload["UploadId"]
        ).get("Parts", [])
        s3.abort_multipart_upload(
            Bucket=settings.s3_bucket, Key=upload["Key"], UploadId=upload["UploadId"]
        )
        assert stored == [], "the stuffed part was kept"


async def test_complete_rejects_an_object_of_the_wrong_size(client: AsyncClient, s3: Any) -> None:
    """Reserving one byte against the quota and uploading a gigabyte must not
    work.

    The upload URL now refuses the mismatch itself (the test above), so the
    wrong-size object is written straight into the bucket here: this is the
    second line of defence, for an object that arrives by any other route.
    """
    headers, user_id = await _account(client)
    reserved = (await _reserve(client, headers, size_bytes=10)).json()
    key = _reserved_key(user_id, reserved["assetId"])
    s3.put_object(Bucket=settings.s3_bucket, Key=key, Body=b"x" * 5000, ContentType="video/mp4")

    response = await client.post(
        f"{V1}/media/{reserved['assetId']}/complete", headers=headers, json={"etag": None}
    )
    assert response.status_code == 422
    assert response.json()["error"]["details"] == {"announcedBytes": 10, "actualBytes": 5000}

    # The half of the property this test used to describe and not check. The
    # rejected reservation has to be *gone*: left behind it counts 10 bytes
    # against the quota while 5,000 sit in storage, which is the evasion the
    # size check exists to stop. It survived until 18 August because the
    # rollback that discarded the delete was invisible to the test harness.
    after = await client.get(f"{V1}/media/{reserved['assetId']}", headers=headers)
    assert after.status_code == 404

    # And — M7 — the bytes are gone as well as the row. Before, they stayed
    # under `originals/`, which nothing ever cleans, counted against nobody.
    with pytest.raises(s3.exceptions.ClientError):
        s3.head_object(Bucket=settings.s3_bucket, Key=key)


def _reserved_key(user_id: uuid.UUID, public_id: str) -> str:
    """The key the reservation chose: `originals/{user}/{asset}/source.mp4`
    for an `.mp4` upload (`tests/test_storage_keys.py` pins the layout)."""
    return f"originals/{user_id}/{public_id.removeprefix('ast_')}/source.mp4"


async def test_complete_twice_is_harmless(
    client: AsyncClient, s3: Any, sample_video: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A duplicated call from a flaky network returns the asset rather than an
    error."""
    _silence_celery(monkeypatch)
    headers, _ = await _account(client)
    payload = sample_video.read_bytes()
    asset_id = await _upload(client, headers, payload)

    again = await client.post(
        f"{V1}/media/{asset_id}/complete", headers=headers, json={"etag": None}
    )
    assert again.status_code == 202


def _silence_celery(monkeypatch: pytest.MonkeyPatch) -> None:
    """Stop `complete` from enqueueing to a broker no test is draining.

    Ingest itself is tested by calling the pipeline directly — see
    tests/test_ingest.py — so the only thing lost here is the `.delay()` call.
    """
    from app.workers.tasks import ingest as task_module

    monkeypatch.setattr(task_module.process_asset, "delay", lambda *a, **k: None)


# --------------------------------------------------------------------------
# Reading media back
# --------------------------------------------------------------------------


async def test_signed_urls_are_returned_and_fetchable(
    client: AsyncClient, db: AsyncSession, s3: Any, sample_video: Any
) -> None:
    """contract §3: three signed URLs, one hour. The test fetches them, because
    a URL that is merely present proves nothing."""
    headers, user_id = await _account(client)

    proxy_key = f"proxies/{user_id}/probe/proxy.mp4"
    s3.put_object(Bucket=settings.s3_bucket, Key=proxy_key, Body=b"not-really-a-video")

    asset = MediaAsset(
        user_id=user_id,
        kind=AssetKind.VIDEO,
        status=AssetStatus.READY,
        storage_key="originals/x/y/source.mp4",
        proxy_key=proxy_key,
        duration_ms=4000,
    )
    db.add(asset)
    await db.flush()

    body = (
        await client.get(f"{V1}/media/{ids.encode(ids.ASSET, asset.id)}", headers=headers)
    ).json()
    assert body["proxyUrl"] is not None
    assert body["thumbnailUrl"] is None  # no key, no URL

    async with httpx.AsyncClient(timeout=30) as raw:
        fetched = await raw.get(body["proxyUrl"])
    assert fetched.status_code == 200
    assert fetched.content == b"not-really-a-video"


async def test_an_unsigned_url_is_refused(client: AsyncClient, db: AsyncSession, s3: Any) -> None:
    """docs/03 §6.3: *"Everything is private."*

    If this ever fails, the bucket has been made public and every proxy in the
    system is readable by anyone who can guess a UUID.
    """
    _, user_id = await _account(client)
    key = f"proxies/{user_id}/private/proxy.mp4"
    s3.put_object(Bucket=settings.s3_bucket, Key=key, Body=b"secret")

    # Built from the endpoint and the bucket actually in use, not from
    # CDN_BASE_URL — that setting names the production bucket and would 404
    # here for the wrong reason, turning a real security assertion into a
    # test that passes by accident.
    direct = f"{settings.s3_endpoint_url.rstrip('/')}/{settings.s3_bucket}/{key}"
    async with httpx.AsyncClient(timeout=30) as raw:
        response = await raw.get(direct)
    assert response.status_code in (401, 403), (
        f"{direct} answered {response.status_code}: the bucket is readable without a signature"
    )


async def test_media_is_listed_newest_first_and_pages_by_cursor(
    client: AsyncClient, db: AsyncSession
) -> None:
    headers, user_id = await _account(client)
    for index in range(5):
        db.add(
            MediaAsset(
                user_id=user_id,
                kind=AssetKind.VIDEO,
                status=AssetStatus.READY,
                storage_key=f"originals/x/{index}/source.mp4",
                original_filename=f"{index}.mp4",
            )
        )
    await db.flush()

    first = (await client.get(f"{V1}/media?limit=2", headers=headers)).json()
    assert len(first["items"]) == 2
    assert first["nextCursor"]

    second = (
        await client.get(f"{V1}/media?limit=2&cursor={first['nextCursor']}", headers=headers)
    ).json()
    assert len(second["items"]) == 2

    seen = {item["id"] for item in first["items"]} | {item["id"] for item in second["items"]}
    assert len(seen) == 4  # no repeats across the page boundary

    last = (
        await client.get(f"{V1}/media?limit=2&cursor={second['nextCursor']}", headers=headers)
    ).json()
    assert len(last["items"]) == 1
    assert last["nextCursor"] is None


async def test_a_bad_cursor_is_a_validation_error_not_a_crash(client: AsyncClient) -> None:
    headers, _ = await _account(client)
    response = await client.get(f"{V1}/media?cursor=not-base64-at-all", headers=headers)
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "VALIDATION_ERROR"


# --------------------------------------------------------------------------
# Deleting
# --------------------------------------------------------------------------


async def test_an_asset_used_by_a_project_cannot_be_deleted(
    client: AsyncClient, db: AsyncSession
) -> None:
    """409 ASSET_IN_USE, naming the projects — contract §3."""
    headers, user_id = await _account(client)
    asset = MediaAsset(
        user_id=user_id,
        kind=AssetKind.VIDEO,
        status=AssetStatus.READY,
        storage_key="originals/x/y/s.mp4",
    )
    project = Project(user_id=user_id, title="Holiday")
    db.add_all([asset, project])
    await db.flush()
    db.add(ProjectAsset(project_id=project.id, asset_id=asset.id))
    await db.flush()

    response = await client.delete(f"{V1}/media/{ids.encode(ids.ASSET, asset.id)}", headers=headers)
    assert response.status_code == 409
    error = response.json()["error"]
    assert error["code"] == "ASSET_IN_USE"
    assert error["details"]["projectIds"] == [ids.encode(ids.PROJECT, project.id)]


async def test_deleting_an_unused_asset_hides_it(client: AsyncClient, db: AsyncSession) -> None:
    headers, user_id = await _account(client)
    asset = MediaAsset(
        user_id=user_id,
        kind=AssetKind.VIDEO,
        status=AssetStatus.READY,
        storage_key="originals/x/y/s.mp4",
    )
    db.add(asset)
    await db.flush()
    public_id = ids.encode(ids.ASSET, asset.id)

    assert (await client.delete(f"{V1}/media/{public_id}", headers=headers)).status_code == 204
    assert (await client.get(f"{V1}/media/{public_id}", headers=headers)).status_code == 404

    # Soft delete: the row survives so the objects can be swept later, and an
    # accidental delete has a window.
    await db.refresh(asset)
    assert asset.deleted_at is not None


# --------------------------------------------------------------------------
# Scoping — the data-leak test
# --------------------------------------------------------------------------


async def test_no_endpoint_returns_another_accounts_media(
    client: AsyncClient, db: AsyncSession
) -> None:
    """PHASE1-TASKS.md M2: *"a route that forgets is a data leak."*

    One asset, two accounts, every media endpoint. The owner sees it and the
    stranger cannot see, read, page, or delete it — and gets 404 rather than
    403, which would confirm the id exists.
    """
    owner_headers, owner_id = await _account(client)
    stranger_headers, _ = await _account(client)

    asset = MediaAsset(
        user_id=owner_id,
        kind=AssetKind.VIDEO,
        status=AssetStatus.READY,
        storage_key="originals/x/y/s.mp4",
        peaks_key="peaks/x/y/peaks.json",
    )
    db.add(asset)
    await db.flush()
    public_id = ids.encode(ids.ASSET, asset.id)

    assert (await client.get(f"{V1}/media/{public_id}", headers=owner_headers)).status_code == 200

    assert (
        await client.get(f"{V1}/media/{public_id}", headers=stranger_headers)
    ).status_code == 404
    assert (
        await client.delete(f"{V1}/media/{public_id}", headers=stranger_headers)
    ).status_code == 404
    assert (
        await client.get(f"{V1}/media/{public_id}/peaks", headers=stranger_headers)
    ).status_code == 404

    listed = (await client.get(f"{V1}/media", headers=stranger_headers)).json()
    assert listed["items"] == []


async def test_a_malformed_asset_id_is_a_404_not_a_500(client: AsyncClient) -> None:
    """Telling a malformed id apart from a hidden one would leak whether it
    exists."""
    headers, _ = await _account(client)
    for bad in ("nonsense", "ast_not-a-uuid", "prj_" + str(uuid.uuid4())):
        response = await client.get(f"{V1}/media/{bad}", headers=headers)
        assert response.status_code == 404, bad


async def test_media_endpoints_need_an_account(client: AsyncClient) -> None:
    assert (await client.get(f"{V1}/media")).status_code == 401
    assert (
        await client.post(
            f"{V1}/media/uploads",
            json={"filename": "a.mp4", "sizeBytes": 1, "contentType": "video/mp4"},
        )
    ).status_code == 401


# --------------------------------------------------------------------------
# Downloading a finished export — contract §6.2's `downloadUrl`
# --------------------------------------------------------------------------


async def _finished_export(
    db: AsyncSession, owner_id: uuid.UUID, *, payload: bytes | None = b"not really an mp4"
) -> tuple[str, str]:
    """An export as the render worker leaves it: a succeeded job, a row derived
    from it, and — unless `payload` is `None` — the object itself in the bucket.
    Returns the public asset id and the storage key."""
    job = Job(
        user_id=owner_id,
        tool=JobTool.EXPORT,
        family=JobFamily.RENDER,
        status=JobStatus.SUCCEEDED,
        input={},
        credits_reserved=0,
    )
    db.add(job)
    await db.flush()
    key = storage.export_key(str(owner_id), str(job.id))
    if payload is not None:
        storage.put_bytes(key, payload, "video/mp4")
    asset = MediaAsset(
        user_id=owner_id,
        kind=AssetKind.VIDEO,
        status=AssetStatus.READY,
        storage_key=key,
        original_filename=f"export-{job.id}.mp4",
        mime_type="video/mp4",
        size_bytes=len(payload or b""),
        width=1080,
        height=1920,
        derived_by_job_id=job.id,
    )
    db.add(asset)
    await db.flush()
    return ids.encode(ids.ASSET, asset.id), key


async def test_an_export_can_be_downloaded_through_a_saving_link(
    client: AsyncClient, db: AsyncSession
) -> None:
    """The product gap found on 6 October: an export existed, and nothing
    handed the user the file. The link is used for real — what matters is that
    the browser *saves* it, under a sane name, and that the bytes are ours."""
    headers, owner_id = await _account(client)
    public_id, key = await _finished_export(db, owner_id)
    try:
        response = await client.get(f"{V1}/media/{public_id}/download", headers=headers)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["sizeBytes"] == len(b"not really an mp4")
        assert body["filename"].startswith("zipzop-1080x1920-")
        assert body["filename"].endswith(".mp4")

        async with httpx.AsyncClient(timeout=60) as raw:
            fetched = await raw.get(body["downloadUrl"])
        assert fetched.status_code == 200
        assert fetched.content == b"not really an mp4"
        # Saved, not played, and under the name the server chose.
        disposition = fetched.headers["content-disposition"]
        assert disposition.startswith("attachment;")
        assert body["filename"] in disposition
        assert fetched.headers["content-type"] == "video/mp4"
    finally:
        storage.delete(key)


async def test_nobody_else_can_download_an_export(client: AsyncClient, db: AsyncSession) -> None:
    owner_headers, owner_id = await _account(client)
    stranger_headers, _ = await _account(client)
    public_id, key = await _finished_export(db, owner_id)
    try:
        assert (
            await client.get(f"{V1}/media/{public_id}/download", headers=stranger_headers)
        ).status_code == 404
        assert (
            await client.get(f"{V1}/media/{public_id}/download", headers=owner_headers)
        ).status_code == 200
        assert (await client.get(f"{V1}/media/{public_id}/download")).status_code == 401
    finally:
        storage.delete(key)


async def test_only_exports_get_a_download_link(client: AsyncClient, db: AsyncSession) -> None:
    """An upload is the user's own file and they already have it. A link for
    every asset would turn this route into a way to sign any object in the
    bucket, so the row has to say a job made the file *and* that it sits under
    `exports/` — either alone is not enough."""
    headers, owner_id = await _account(client)

    upload = MediaAsset(
        user_id=owner_id,
        kind=AssetKind.VIDEO,
        status=AssetStatus.READY,
        storage_key=f"originals/{owner_id}/x/clip.mp4",
    )
    # Produced by a job, but stored somewhere other than `exports/`.
    job = Job(
        user_id=owner_id,
        tool=JobTool.EXPORT,
        family=JobFamily.RENDER,
        status=JobStatus.SUCCEEDED,
        input={},
        credits_reserved=0,
    )
    db.add_all([upload, job])
    await db.flush()
    elsewhere = MediaAsset(
        user_id=owner_id,
        kind=AssetKind.VIDEO,
        status=AssetStatus.READY,
        storage_key=f"originals/{owner_id}/y/clip.mp4",
        derived_by_job_id=job.id,
    )
    db.add(elsewhere)
    await db.flush()

    for row in (upload, elsewhere):
        response = await client.get(
            f"{V1}/media/{ids.encode(ids.ASSET, row.id)}/download", headers=headers
        )
        assert response.status_code == 404, row.storage_key


async def test_an_expired_export_says_so_instead_of_signing_a_dead_link(
    client: AsyncClient, db: AsyncSession
) -> None:
    """Exports expire after thirty days by lifecycle rule; the row outlives the
    object. A signed link to a missing object is a page of XML, not a sentence."""
    headers, owner_id = await _account(client)
    public_id, _ = await _finished_export(db, owner_id, payload=None)

    response = await client.get(f"{V1}/media/{public_id}/download", headers=headers)

    assert response.status_code == 404
    assert "expired" in response.json()["error"]["message"]


@pytest.mark.parametrize(
    ("hostile", "expected"),
    [
        ('a"; filename="evil.exe', "afilenameevil.exe"),
        ("line\r\nSet-Cookie: x=1", "lineSet-Cookiex1"),
        ("../../etc/passwd", "etcpasswd"),
        ("vidéo été.mp4", "vidot.mp4"),
        ("....", "zipzop-export.mp4"),
        ("", "zipzop-export.mp4"),
        (None, "zipzop-export.mp4"),
    ],
)
def test_a_download_name_cannot_end_the_header_early(hostile: str | None, expected: str) -> None:
    assert storage.attachment_filename(hostile) == expected
