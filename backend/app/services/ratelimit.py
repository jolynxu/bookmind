"""Rate limits: how often one IP address may do something expensive.

Anyone with the link can use BookMind (there's no sign-up), so without
limits one person could keep the CPU busy for everyone: OCR on endless
uploads, speech for every page in every voice, or a stream of LLM questions.

"Sliding window": for each IP we remember when its recent requests happened,
forget the ones older than the window, and refuse a request (429 Too Many
Requests) if the window is already full.

Kept in memory, which is fine for one API process. With several processes or
servers, each would count separately; the usual fix is to keep the counts in
Redis (INCR + EXPIRE), which this project already runs.
"""
import time
from collections import defaultdict, deque
from threading import Lock

from fastapi import HTTPException, Request, status

from app.config import get_settings

HOUR = 60 * 60


class RateLimit:
    def __init__(self, what: str, limit: int, per_seconds: int = HOUR):
        self.what = what  # for the error message, e.g. "uploads"
        self.limit = limit
        self.per_seconds = per_seconds
        self.hits: dict[str, deque[float]] = defaultdict(deque)
        # FastAPI runs normal (def) endpoints in several threads at once.
        self.lock = Lock()

    def check(self, request: Request) -> None:
        """Count this request, or raise 429 if the IP is over its limit."""
        # The client's address. Behind a proxy (Caddy) this is the visitor's
        # address only if uvicorn trusts the proxy: see FORWARDED_ALLOW_IPS.
        ip = request.client.host if request.client else "unknown"
        now = time.monotonic()  # a clock that never jumps back
        with self.lock:
            hits = self.hits[ip]
            while hits and hits[0] <= now - self.per_seconds:
                hits.popleft()  # older than the window: forget it
            if len(hits) >= self.limit:
                # Wait until the oldest request leaves the window. A limit of 0
                # (switched off) has no oldest request: wait a whole window.
                wait = int(hits[0] + self.per_seconds - now) + 1 if hits else self.per_seconds
                raise HTTPException(
                    status.HTTP_429_TOO_MANY_REQUESTS,
                    f"Too many {self.what}. Try again in {wait // 60 + 1} min.",
                    headers={"Retry-After": str(wait)},  # seconds, for programs
                )
            hits.append(now)

    # Lets an instance be used as a FastAPI dependency: Depends(upload_limit)
    def __call__(self, request: Request) -> None:
        self.check(request)

    def reset(self) -> None:
        with self.lock:
            self.hits.clear()


_settings = get_settings()
upload_limit = RateLimit("uploads", _settings.uploads_per_hour)
ai_limit = RateLimit("questions", _settings.ai_requests_per_hour)  # ask + quiz (the LLM)
audio_limit = RateLimit("pages read aloud", _settings.audio_pages_per_hour)  # new audio only
claim_limit = RateLimit("code attempts", _settings.claims_per_hour)  # stops guessing transfer codes

ALL = (upload_limit, ai_limit, audio_limit, claim_limit)
