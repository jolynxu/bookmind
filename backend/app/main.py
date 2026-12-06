"""FastAPI entry point.  Run with:  uvicorn app.main:app --reload
Interactive API docs are generated automatically at http://localhost:8000/docs
"""
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.config import get_settings
from app.db import init_db
from app.routers import annotations, books, library, voices


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()  # runs once when the server starts
    yield


app = FastAPI(title="BookMind API", lifespan=lifespan)

# CORS: browsers block a page on localhost:3000 from calling an API on
# localhost:8000 unless the API explicitly allows that origin.
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in get_settings().cors_origins.split(",")],
    # Let the browser send its cookie to the API (on another port) and
    # read the answer. Only allowed with an explicit list of origins, never "*".
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    # JavaScript on another origin can only read these response headers if we
    # say so. pdf.js needs them to know it can load the PDF in ranges.
    expose_headers=["Accept-Ranges", "Content-Range", "Content-Length"],
)

app.include_router(books.router)
app.include_router(annotations.router)
app.include_router(library.router)
app.include_router(voices.router)


@app.get("/health")
def health():
    return {"status": "ok"}
