"""Tests for the parts of ai.py that don't need a downloaded model."""
import asyncio
import io
import math
import shutil
import struct
import wave

import pytest

from app.services import ai

# Saved before the autouse fake_ai fixture swaps it out, to test the real one.
REAL_ANSWER_STREAM = ai.answer_stream


def make_wav(seconds: float = 0.5, rate: int = 22050) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        frames = b"".join(
            struct.pack("<h", int(8000 * math.sin(2 * math.pi * 440 * i / rate)))
            for i in range(int(seconds * rate))
        )
        w.writeframes(frames)
    return buffer.getvalue()


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")
def test_wav_to_mp3_shrinks_audio():
    wav = make_wav()
    mp3 = ai.wav_to_mp3(wav)
    # MP3 files start with an ID3 tag or an MPEG frame sync
    assert mp3[:3] == b"ID3" or mp3[0] == 0xFF
    assert len(mp3) < len(wav) / 4


def test_missing_voice_gives_helpful_error(monkeypatch, tmp_path):
    monkeypatch.setenv("MODEL_DIR", str(tmp_path))
    ai.get_settings.cache_clear()
    ai._voice.cache_clear()
    try:
        with pytest.raises(RuntimeError, match="download_voices"):
            ai._voice("en_US-lessac-medium")
    finally:
        ai.get_settings.cache_clear()
        ai._voice.cache_clear()


class FakeStream:
    """Stands in for the HTTP stream from the LLM: endless words, and it
    records whether it was closed (closing is what tells Ollama to stop)."""

    def __init__(self):
        self.closed = False

    def __aiter__(self):
        return self

    async def __anext__(self):
        delta = type("Delta", (), {"content": "word "})()
        return type("Chunk", (), {"choices": [type("Choice", (), {"delta": delta})()]})()

    async def close(self):
        self.closed = True


def test_leaving_mid_answer_closes_the_llm_stream(monkeypatch):
    stream = FakeStream()

    async def create(**kwargs):
        assert kwargs["stream"] is True
        return stream

    fake_client = type("Client", (), {})()
    fake_client.chat = type("Chat", (), {"completions": type("Completions", (), {"create": staticmethod(create)})()})()
    monkeypatch.setattr(ai, "_async_llm", lambda: fake_client)

    async def read_two_words_then_leave():
        answer = REAL_ANSWER_STREAM("system", "question")
        words = [await anext(answer), await anext(answer)]
        await answer.aclose()  # what the server does when the reader leaves
        return words

    assert asyncio.run(read_two_words_then_leave()) == ["word ", "word "]
    assert stream.closed  # so the model stops generating
