"""Every AI call lives here, so tests can swap this module out and the rest
of the app never cares which models or providers are behind it.

- Embeddings: fastembed runs a small open-source model (bge-small) on the CPU.
- Answers: an LLM behind an OpenAI-*style* API. That API format has become
  a standard, so the same client code talks to Ollama (local), Groq, Gemini,
  and others. We use the `openai` Python library purely as an HTTP client;
  no OpenAI account is involved.
- Text-to-speech: Piper, an open-source neural voice that runs on the CPU.
"""
import io
import subprocess
import wave
from collections.abc import AsyncIterator
from functools import lru_cache
from pathlib import Path

import anyio
from openai import AsyncOpenAI, OpenAI

from app.config import get_settings


# ---------- embeddings ----------

@lru_cache
def _embedder():
    # Imported lazily: loading the model takes a second and some memory,
    # so only processes that actually need it pay that cost.
    from fastembed import TextEmbedding

    s = get_settings()
    return TextEmbedding(s.embedding_model, cache_dir=s.model_dir)


def embed(texts: list[str], batch_size: int = 64) -> list[list[float]]:
    """Text -> vectors (384 numbers each for bge-small)."""
    return [vector.tolist() for vector in _embedder().embed(texts, batch_size=batch_size)]


# ---------- answers (LLM) ----------

@lru_cache
def _llm() -> OpenAI:
    s = get_settings()
    return OpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key, timeout=120)


def answer(system_prompt: str, user_prompt: str) -> str:
    response = _llm().chat.completions.create(
        model=get_settings().llm_model,
        temperature=0.2,  # low = stick closely to the provided passages
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    return response.choices[0].message.content or ""


@lru_cache
def _async_llm() -> AsyncOpenAI:
    s = get_settings()
    return AsyncOpenAI(base_url=s.llm_base_url, api_key=s.llm_api_key, timeout=120)


async def answer_stream(system_prompt: str, user_prompt: str) -> AsyncIterator[str]:
    """Like answer(), but yields the reply piece by piece as the model writes it.

    Async on purpose: if the reader leaves (closes the tab or presses Stop),
    the server cancels this generator right where it is waiting for the next
    word, and the finally block closes the connection, which tells Ollama to
    stop generating. A normal (sync) generator runs in a worker thread, which
    can't be cancelled, so Ollama would keep writing for nobody.
    """
    stream = await _async_llm().chat.completions.create(
        model=get_settings().llm_model,
        temperature=0.2,
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        stream=True,
    )
    try:
        async for chunk in stream:
            if chunk.choices and chunk.choices[0].delta.content:
                yield chunk.choices[0].delta.content
    finally:
        # Shielded: while being cancelled, any other await would be cancelled too.
        with anyio.CancelScope(shield=True):
            await stream.close()


def answer_json(system_prompt: str, user_prompt: str) -> str:
    """Like answer(), but asks the model to reply with a JSON object only.
    Still returns raw text: the caller must parse and validate it, because
    small models don't always follow the format."""
    response = _llm().chat.completions.create(
        model=get_settings().llm_model,
        temperature=0.4,  # a little variety, so "Quiz me" twice gives different questions
        response_format={"type": "json_object"},
        messages=[
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    )
    return response.choices[0].message.content or ""


# ---------- text-to-speech ----------

# Friendly names for the voice menu. A voice not listed here shows its id.
VOICE_LABELS = {
    "en_US-lessac-medium": "Lessac (US, female)",
    "en_US-ryan-medium": "Ryan (US, male)",
    "en_GB-alan-medium": "Alan (UK, male)",
    "en_GB-jenny_dioco-medium": "Jenny (UK, female)",
}


def voice_label(voice: str) -> str:
    return VOICE_LABELS.get(voice, voice)


@lru_cache(maxsize=4)  # each loaded voice stays in memory (~100 MB), so keep at most 4
def _voice(name: str):
    from piper import PiperVoice

    s = get_settings()
    model_path = Path(s.model_dir) / f"{name}.onnx"
    if not model_path.exists():
        raise RuntimeError(
            f"Piper voice not found at {model_path}. Download it with: "
            f"python -m piper.download_voices --download-dir {s.model_dir} {name}"
        )
    return PiperVoice.load(model_path)


def wav_to_mp3(wav_bytes: bytes) -> bytes:
    """WAV is uncompressed (~10x bigger than MP3), so convert before caching."""
    result = subprocess.run(
        ["ffmpeg", "-loglevel", "error", "-i", "pipe:0", "-f", "mp3", "-b:a", "64k", "pipe:1"],
        input=wav_bytes,
        capture_output=True,
        check=True,
    )
    return result.stdout


def speak(text: str, voice: str | None = None) -> bytes:
    """Text -> MP3 bytes, in the given voice (or the default one).

    Callers must only pass voices from Settings.voice_list: the name becomes
    part of a file path."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav_file:
        _voice(voice or get_settings().tts_voice).synthesize_wav(text, wav_file)
    return wav_to_mp3(buffer.getvalue())
