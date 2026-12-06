FROM python:3.12-slim

# System programs: Tesseract does OCR; ffmpeg converts Piper's WAV audio to MP3.
RUN apt-get update \
    && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-eng ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Copy requirements first: Docker caches this layer, so code changes
# don't trigger a slow reinstall of every dependency.
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Download the open-source models at build time (not on the first request),
# so the app starts ready. ~320 MB total (about 63 MB per voice).
ENV MODEL_DIR=/models
# Every voice offered in the player (comma-separated, like the TTS_VOICES setting).
ARG TTS_VOICES=en_US-lessac-medium,en_US-ryan-medium,en_GB-alan-medium,en_GB-jenny_dioco-medium
RUN python -m piper.download_voices --download-dir /models $(echo "${TTS_VOICES}" | tr ',' ' ') \
    && python -c "from fastembed import TextEmbedding; TextEmbedding('BAAI/bge-small-en-v1.5', cache_dir='/models')"

COPY . .

# Run as an ordinary user, not root. The api and worker open untrusted PDFs
# with C libraries (PyMuPDF, Tesseract); if a crafted file ever exploited a
# bug in them, the attacker would get this limited user, not root.
# /data is the uploaded-files volume: it must belong to the same user.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /data && chown -R app:app /data /models
USER app

EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
