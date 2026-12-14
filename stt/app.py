"""Faster-Whisper STT microservice for FossDot PoC."""

import io
import os
import wave
from contextlib import asynccontextmanager

import numpy as np
from fastapi import FastAPI, HTTPException, Query, Request
from faster_whisper import WhisperModel

MODEL_NAME = os.getenv("WHISPER_MODEL", "base")
COMPUTE_TYPE = os.getenv("WHISPER_COMPUTE_TYPE", "int8")
DEFAULT_LANGUAGE = os.getenv("WHISPER_LANGUAGE", "it")
DOWNLOAD_ROOT = os.getenv("WHISPER_DOWNLOAD_ROOT", "/models")

_stt_model: WhisperModel | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Load Faster-Whisper model once on startup (cached in /models volume)."""
    global _stt_model
    os.makedirs(DOWNLOAD_ROOT, exist_ok=True)
    _stt_model = WhisperModel(
        MODEL_NAME,
        device="cpu",
        compute_type=COMPUTE_TYPE,
        download_root=DOWNLOAD_ROOT,
    )
    yield


app = FastAPI(title="FossDot STT Service", lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    """Return service health status."""
    return {
        "status": "ok" if _stt_model is not None else "loading",
        "service": "stt",
        "model": MODEL_NAME,
    }


def _decode_pcm16(raw_bytes: bytes) -> np.ndarray:
    """Convert raw 16-bit mono PCM or WAV bytes to float32 normalized [-1, 1]."""
    if raw_bytes[:4] == b"RIFF":
        with wave.open(io.BytesIO(raw_bytes), "rb") as wf:
            if wf.getsampwidth() != 2 or wf.getnchannels() != 1:
                raise HTTPException(
                    status_code=400,
                    detail="WAV input must be 16-bit mono PCM",
                )
            pcm_bytes = wf.readframes(wf.getnframes())
    else:
        if len(raw_bytes) < 2 or len(raw_bytes) % 2 != 0:
            raise HTTPException(
                status_code=400,
                detail="Expected 16-bit PCM byte stream",
            )
        pcm_bytes = raw_bytes

    return np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32) / 32768.0


@app.post("/transcribe")
async def transcribe(
    request: Request,
    language: str = Query(default=DEFAULT_LANGUAGE),
) -> dict:
    """Transcribe 16 kHz 16-bit mono PCM audio into text."""
    if _stt_model is None:
        raise HTTPException(status_code=503, detail="STT model not loaded")

    raw_bytes = await request.body()
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Empty audio payload")

    audio_f32 = _decode_pcm16(raw_bytes)
    segments, info = _stt_model.transcribe(
        audio_f32,
        language=language or None,
        beam_size=5,
    )
    text = " ".join(seg.text.strip() for seg in segments).strip()

    return {
        "text": text,
        "language": info.language,
    }
