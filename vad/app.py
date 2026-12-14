"""Silero VAD microservice for FossDot PoC."""

import base64
import os
from contextlib import asynccontextmanager

import numpy as np
import torch
from fastapi import FastAPI, HTTPException, Query, Request
from silero_vad import get_speech_timestamps, load_silero_vad

DEFAULT_THRESHOLD = float(os.getenv("VAD_THRESHOLD", "0.5"))
DEFAULT_MIN_SPEECH_MS = int(os.getenv("VAD_MIN_SPEECH_MS", "250"))
PAD_SAMPLES = 2400  # 150 ms at 16 kHz

_vad_model = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Load Silero VAD ONNX model once on startup."""
    global _vad_model
    _vad_model = load_silero_vad(onnx=True)
    yield


app = FastAPI(title="FossDot VAD Service", lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    """Return service health status."""
    return {
        "status": "ok" if _vad_model is not None else "loading",
        "service": "vad",
    }


@app.post("/vad")
async def detect_speech(
    request: Request,
    sample_rate: int = Query(default=16000),
    threshold: float = Query(default=DEFAULT_THRESHOLD),
    min_speech_ms: int = Query(default=DEFAULT_MIN_SPEECH_MS),
) -> dict:
    """Detect speech segments in raw 16-bit mono PCM audio and trim non-speech."""
    if _vad_model is None:
        raise HTTPException(status_code=503, detail="VAD model not loaded")
    if sample_rate != 16000:
        raise HTTPException(status_code=400, detail="Only 16000 Hz sample rate is supported")

    raw_bytes = await request.body()
    if len(raw_bytes) < 2 or len(raw_bytes) % 2 != 0:
        raise HTTPException(status_code=400, detail="Expected non-empty 16-bit PCM byte stream")

    pcm_i16 = np.frombuffer(raw_bytes, dtype=np.int16)
    audio_f32 = torch.from_numpy(pcm_i16.astype(np.float32) / 32768.0)

    timestamps = get_speech_timestamps(
        audio_f32,
        _vad_model,
        sampling_rate=sample_rate,
        threshold=threshold,
        min_speech_duration_ms=min_speech_ms,
    )

    if not timestamps:
        return {
            "speech_detected": False,
            "segments": [],
            "trimmed_pcm_base64": "",
        }

    # Merge nearby segments with small padding so STT does not clip word boundaries.
    chunks = []
    segments = []
    n_samples = len(pcm_i16)
    for seg in timestamps:
        start = max(0, int(seg["start"]) - PAD_SAMPLES)
        end = min(n_samples, int(seg["end"]) + PAD_SAMPLES)
        chunks.append(pcm_i16[start:end])
        segments.append(
            {
                "start_ms": int(seg["start"] * 1000 / sample_rate),
                "end_ms": int(seg["end"] * 1000 / sample_rate),
            }
        )

    trimmed_bytes = np.concatenate(chunks).tobytes()
    return {
        "speech_detected": True,
        "segments": segments,
        "trimmed_pcm_base64": base64.b64encode(trimmed_bytes).decode("ascii"),
    }
