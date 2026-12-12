"""Speech to text, and the emphasis measured alongside it.

The engine is self-hosted `faster-whisper`, decided 20 August. What is asserted
here is the **boundary**, not the model: word-level timings in asset time, a
confidence per word, and an emphasis normalised against the speaker rather than
against an absolute level. Swapping the provider must leave every one of these
assertions passing, which is what makes them worth writing.

The tests that need a real transcript skip when the model is not already
cached — it is ~150 MB, and downloading it on every cold CI runner would turn a
thirty-second suite into a several-minute one.
"""

import pathlib

import pytest

from app.services import transcription
from app.services.transcription import Transcript, Word, _window_mean, _with_emphasis


def _word(text: str, start: int, end: int, confidence: float = 0.9) -> Word:
    return Word(text=text, start_ms=start, end_ms=end, confidence=confidence)


# --------------------------------------------------------------------------
# Against the real engine
# --------------------------------------------------------------------------


def test_it_transcribes_real_speech_with_timings(
    spoken_audio: pathlib.Path, whisper_available: bool
) -> None:
    if not whisper_available:
        pytest.skip("transcription model not cached; run a captions job once to warm it")

    transcript = transcription.transcribe(spoken_audio, duration_ms=5_870)

    assert transcript.language == "en"
    assert len(transcript.words) > 8

    # The words the fixture actually says.
    said = " ".join(w.text for w in transcript.words).lower()
    assert "hello" in said
    assert "caption" in said

    for word in transcript.words:
        assert word.end_ms > word.start_ms, f"{word.text} ends before it starts"
        assert 0.0 <= word.confidence <= 1.0
        assert 0.0 <= word.emphasis <= 1.0

    # Ordered, and in asset time - the client converts to timeline time.
    starts = [w.start_ms for w in transcript.words]
    assert starts == sorted(starts)
    assert starts[0] < 2_000  # speech begins near the top of the file


def test_a_file_with_no_speech_is_a_permanent_failure(
    sample_video: pathlib.Path, whisper_available: bool
) -> None:
    """A 440 Hz tone is not speech.

    Permanent, not transient: the same file transcribed three times finds the
    same nothing, and retrying only delays telling the user.
    """
    if not whisper_available:
        pytest.skip("transcription model not cached")

    with pytest.raises(transcription.TranscriptionFailedError):
        transcription.transcribe(sample_video, duration_ms=4_000)


# --------------------------------------------------------------------------
# Emphasis, without the engine
# --------------------------------------------------------------------------


def test_emphasis_is_relative_to_the_speaker_not_an_absolute_level(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A quiet recording still has emphasis, and a loud one is not all emphasis.

    The scale is built from the clip's own percentiles, so the same sentence
    recorded softly and loudly produces the same shape.
    """
    words = [_word("one", 0, 100), _word("two", 100, 200), _word("three", 200, 300)]

    def envelope_for(level: float) -> list[float]:
        # 20 ms windows: five per word.
        return [level * 0.2] * 5 + [level] * 5 + [level * 0.5] * 5

    for level in (0.05, 0.9):
        monkeypatch.setattr(transcription, "_rms_envelope", lambda _s, lvl=level: envelope_for(lvl))
        result = _with_emphasis(
            pathlib.Path("unused"), Transcript(language="en", duration_ms=300, words=words)
        )
        emphases = [w.emphasis for w in result.words]
        assert emphases[1] > emphases[0], f"the loud word should lead at level {level}"
        assert all(0.0 <= e <= 1.0 for e in emphases)


def test_a_failed_envelope_costs_the_animation_not_the_transcript(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Emphasis drives the caption animation. Losing it must not lose the words."""

    def explode(_source: pathlib.Path) -> list[float]:
        raise OSError("ffmpeg is not here")

    monkeypatch.setattr(transcription, "_rms_envelope", explode)
    words = [_word("hello", 0, 200)]

    result = _with_emphasis(
        pathlib.Path("unused"), Transcript(language="en", duration_ms=200, words=words)
    )

    assert [w.text for w in result.words] == ["hello"]
    assert result.words[0].emphasis == 0.0


def test_silence_over_a_word_reads_as_no_emphasis() -> None:
    assert _window_mean([0.0, 0.0, 0.0], 0, 60) == 0.0


def test_a_word_past_the_end_of_the_envelope_does_not_crash() -> None:
    """Whisper's last word can end a few milliseconds past the decoded audio."""
    assert _window_mean([0.5, 0.5], 0, 10_000) == 0.5


# --------------------------------------------------------------------------
# Which model hears which language — no engine needed, the choice is ours
# --------------------------------------------------------------------------


class _FakeModel:
    """Stands in for a `WhisperModel`: records how it was called, answers with
    a fixed language and one word."""

    def __init__(self, name: str, heard: str, text: str) -> None:
        self.name = name
        self.heard = heard
        self.text = text
        self.calls: list[str | None] = []

    def transcribe(self, _path: str, *, language: str | None, **_: object) -> tuple[object, object]:
        from types import SimpleNamespace

        self.calls.append(language)
        word = SimpleNamespace(word=self.text, start=0.0, end=0.5, probability=0.9)
        segment = SimpleNamespace(words=[word], end=0.5)
        info = SimpleNamespace(language=self.heard, duration=1.0)
        return iter([segment]), info


@pytest.fixture
def models(monkeypatch: pytest.MonkeyPatch) -> dict[str, _FakeModel]:
    """A default model that mishears Hindi as Urdu — which is what `base` does —
    and a Hindi model that gets it right."""
    from app.config import settings

    monkeypatch.setattr(settings, "whisper_model", "base")
    monkeypatch.setattr(settings, "whisper_model_hindi", "small")
    fakes = {
        "base": _FakeModel("base", heard="ur", text="اب"),
        "small": _FakeModel("small", heard="hi", text="अब"),
    }
    monkeypatch.setattr(transcription, "_models", dict(fakes))
    return fakes


def _run(language: str) -> Transcript:
    return transcription._transcribe_with_whisper(
        pathlib.Path("x.wav"), language=language, duration_ms=1000, on_progress=None
    )


def test_hindi_is_transcribed_by_the_larger_model_from_the_start(
    models: dict[str, _FakeModel],
) -> None:
    """`base` writes Hindi speech in Urdu script. Asked for Hindi, it must not
    even be tried: the words would be right and the alphabet wrong."""
    result = _run("hi")

    assert models["base"].calls == []
    assert models["small"].calls == ["hi"]
    assert result.language == "hi"
    assert result.words[0].text == "अब"


def test_detected_hindi_restarts_on_the_larger_model(models: dict[str, _FakeModel]) -> None:
    """Detect mode cannot know in advance. The default model listens first —
    detection is the cheap part — and hands over when it hears Hindi, even
    when it calls it Urdu."""
    result = _run("auto")

    assert models["base"].calls == [None]
    assert models["small"].calls == ["hi"]
    assert result.language == "hi"
    assert result.words[0].text == "अब"


def test_english_and_french_never_pay_for_the_larger_model(
    models: dict[str, _FakeModel],
) -> None:
    models["base"].heard = "en"
    models["base"].text = "hello"

    for language in ("en", "auto"):
        assert _run(language).language == "en"

    assert models["small"].calls == []

    models["base"].heard = "fr"
    assert _run("fr").language == "fr"
    assert models["small"].calls == []


def test_one_model_for_everything_is_still_a_valid_configuration(
    models: dict[str, _FakeModel], monkeypatch: pytest.MonkeyPatch
) -> None:
    """`WHISPER_MODEL_HINDI` equal to `WHISPER_MODEL` means no restart and no
    second model — the way to run a small deployment on `small` alone."""
    from app.config import settings

    monkeypatch.setattr(settings, "whisper_model", "small")
    monkeypatch.setattr(settings, "whisper_model_hindi", "small")
    models["small"].heard = "hi"

    assert _run("auto").language == "hi"
    assert models["small"].calls == [None]


def test_a_baked_model_is_opened_by_folder_and_anything_else_by_name(
    tmp_path: pathlib.Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Production has no internet, and a pinned download leaves nothing the
    engine can resolve by *name* offline — so the image's models are opened by
    folder. Without the setting, or without that model in the folder, it falls
    back to the name, which is what a laptop wants."""
    from app.config import settings

    (tmp_path / "small").mkdir()
    (tmp_path / "small" / "model.bin").write_bytes(b"\0")
    (tmp_path / "base").mkdir()  # a folder with no weights in it is not a model

    monkeypatch.setattr(settings, "whisper_models_dir", str(tmp_path))
    assert transcription._model_location("small") == str(tmp_path / "small")
    assert transcription._model_location("base") == "base"
    assert transcription._model_location("medium") == "medium"

    monkeypatch.setattr(settings, "whisper_models_dir", "")
    assert transcription._model_location("small") == "small"
