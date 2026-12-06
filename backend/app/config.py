"""App settings, read from environment variables (or a .env file).

pydantic-settings maps each field to an env var of the same name
(case-insensitive), e.g. DATABASE_URL -> database_url.
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=(".env", "../.env"), extra="ignore")

    database_url: str = "postgresql+psycopg://bookmind:bookmind@localhost:5432/bookmind"
    redis_url: str = "redis://localhost:6379/0"

    # Storage: "local" writes to a folder; "s3" uses an AWS S3 bucket.
    storage_backend: str = "local"
    local_storage_dir: str = "./data"
    s3_bucket: str = ""
    aws_region: str = "us-east-1"

    # Where downloaded local models live (embedding model + Piper voice)
    model_dir: str = "./models"

    # Embeddings: a small open-source model that runs locally (fastembed / ONNX).
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384

    # LLM for answers: any server that speaks the OpenAI-style chat API.
    # Default = Ollama running on your own machine (free, no key).
    # Free hosted options for deployment: Groq or Google Gemini (see .env.example).
    llm_base_url: str = "http://localhost:11434/v1"
    llm_api_key: str = "not-needed"  # Ollama ignores it
    llm_model: str = "llama3.2"

    # Text-to-speech: Piper, open-source voice models that run locally.
    tts_voice: str = "en_US-lessac-medium"  # the default voice
    # Voices offered in the player, comma-separated. The same TTS_VOICES value
    # is used by the Dockerfile to download them, so the two can't drift apart.
    tts_voices: str = "en_US-lessac-medium,en_US-ryan-medium,en_GB-alan-medium,en_GB-jenny_dioco-medium"

    # Processing knobs
    ocr_min_chars: int = 25  # pages with less text than this get OCR'd
    garbled_threshold: float = 0.02  # text layers with more broken-looking words than this get OCR'd too
    chunk_size: int = 800
    chunk_overlap: int = 120
    top_k: int = 5

    cors_origins: str = "http://localhost:3000"

    # Limits, so one visitor can't keep the server busy for everyone
    # (see services/ratelimit.py). Per IP address, per hour:
    uploads_per_hour: int = 10
    ai_requests_per_hour: int = 60  # questions + quizzes
    audio_pages_per_hour: int = 100  # pages turned into speech (cached audio doesn't count)
    # Per browser / per book:
    max_books_per_browser: int = 50
    max_pages_per_book: int = 1000
    # "Use on another device" codes
    transfer_code_minutes: int = 10  # how long a code works
    claims_per_hour: int = 10  # code attempts per IP: makes guessing hopeless

    # Secure cookies are only sent over HTTPS. Off for http://localhost and
    # the plain-HTTP demo server; turn on (COOKIE_SECURE=true) once there's HTTPS.
    cookie_secure: bool = False

    @property
    def voice_list(self) -> list[str]:
        """The allowed voices (always including the default)."""
        voices = [v.strip() for v in self.tts_voices.split(",") if v.strip()]
        return voices if self.tts_voice in voices else [self.tts_voice, *voices]


@lru_cache
def get_settings() -> Settings:
    return Settings()
