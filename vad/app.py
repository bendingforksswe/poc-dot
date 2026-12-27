"""Silero VAD microservice for FossDot PoC (batch + stateful streaming)."""

import base64
import os
import time
from contextlib import asynccontextmanager
from dataclasses import dataclass, field

import numpy as np
import torch
from fastapi import FastAPI, HTTPException, Query, Request
from silero_vad import VADIterator, get_speech_timestamps, load_silero_vad

DEFAULT_THRESHOLD = float(os.getenv("VAD_THRESHOLD", "0.5"))
DEFAULT_MIN_SPEECH_MS = int(os.getenv("VAD_MIN_SPEECH_MS", "250"))
DEFAULT_MIN_SILENCE_MS = int(os.getenv("VAD_SILENCE_MS", "1200"))
STREAM_SESSION_TTL_SEC = 120.0
SAMPLE_RATE = 16000
WINDOW_SAMPLES = 512  # 32 ms at 16 kHz required by Silero VAD
WINDOW_BYTES = WINDOW_SAMPLES * 2
PAD_SAMPLES = 2400  # 150 ms at 16 kHz

_vad_model = None


@dataclass
class VadStreamSession:
    """Isolated streaming Silero VAD session with its own ONNX state."""

    iterator: VADIterator
    min_speech_samples: int
    remainder: bytearray = field(default_factory=bytearray)
    speech_started: bool = False
    speech_ended: bool = False
    speech_start_sample: int = 0
    last_access: float = field(default_factory=time.monotonic)


_stream_sessions: dict[str, VadStreamSession] = {}


def _purge_expired_sessions() -> None:
    now = time.monotonic()
    expired = [
        sid
        for sid, sess in _stream_sessions.items()
        if now - sess.last_access > STREAM_SESSION_TTL_SEC
    ]
    for sid in expired:
        _stream_sessions.pop(sid, None)


def _create_stream_session(
    threshold: float, min_silence_ms: int, min_speech_ms: int
) -> VadStreamSession:
    model = load_silero_vad(onnx=True)
    iterator = VADIterator(
        model,
        threshold=threshold,
        sampling_rate=SAMPLE_RATE,
        min_silence_duration_ms=min_silence_ms,
    )
    min_speech_samples = max(WINDOW_SAMPLES, int(min_speech_ms * SAMPLE_RATE / 1000))
    return VadStreamSession(iterator=iterator, min_speech_samples=min_speech_samples)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Load Silero VAD ONNX model once on startup."""
    global _vad_model
    _vad_model = load_silero_vad(onnx=True)
    yield
    _stream_sessions.clear()


app = FastAPI(title="FossDot VAD Service", lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    """Return service health status."""
    return {
        "status": "ok" if _vad_model is not None else "loading",
        "service": "vad",
    }


@app.post("/vad/stream/{session_id}/start")
def start_vad_stream(
    session_id: str,
    threshold: float = Query(default=DEFAULT_THRESHOLD),
    min_silence_ms: int = Query(default=DEFAULT_MIN_SILENCE_MS),
    min_speech_ms: int = Query(default=DEFAULT_MIN_SPEECH_MS),
) -> dict:
    """Initialize or reset an isolated streaming VAD session."""
    if _vad_model is None:
        raise HTTPException(status_code=503, detail="VAD model not loaded")
    _purge_expired_sessions()
    _stream_sessions[session_id] = _create_stream_session(
        threshold=threshold,
        min_silence_ms=min_silence_ms,
        min_speech_ms=min_speech_ms,
    )
    return {"status": "started", "session_id": session_id}


@app.post("/vad/stream/{session_id}/chunk")
async def process_vad_chunk(
    session_id: str,
    request: Request,
    threshold: float = Query(default=DEFAULT_THRESHOLD),
    min_silence_ms: int = Query(default=DEFAULT_MIN_SILENCE_MS),
    min_speech_ms: int = Query(default=DEFAULT_MIN_SPEECH_MS),
) -> dict:
    """Feed 16 kHz 16-bit mono PCM bytes to a streaming VAD session."""
    if _vad_model is None:
        raise HTTPException(status_code=503, detail="VAD model not loaded")

    _purge_expired_sessions()
    sess = _stream_sessions.get(session_id)
    if sess is None:
        sess = _create_stream_session(
            threshold=threshold,
            min_silence_ms=min_silence_ms,
            min_speech_ms=min_speech_ms,
        )
        _stream_sessions[session_id] = sess

    sess.last_access = time.monotonic()
    raw_bytes = await request.body()
    if len(raw_bytes) % 2 != 0:
        raise HTTPException(status_code=400, detail="Expected 16-bit PCM byte stream")

    if raw_bytes and not sess.speech_ended:
        sess.remainder.extend(raw_bytes)
        offset = 0
        total = len(sess.remainder)
        while offset + WINDOW_BYTES <= total:
            frame_bytes = bytes(sess.remainder[offset : offset + WINDOW_BYTES])
            offset += WINDOW_BYTES
            pcm_i16 = np.frombuffer(frame_bytes, dtype=np.int16)
            window_f32 = torch.from_numpy(pcm_i16.astype(np.float32) / 32768.0)
            event = sess.iterator(window_f32, return_seconds=False)
            if not event:
                continue
            if "start" in event:
                sess.speech_started = True
                sess.speech_start_sample = int(event["start"])
            if "end" in event and sess.speech_started:
                duration_samples = int(event["end"]) - sess.speech_start_sample
                if duration_samples >= sess.min_speech_samples:
                    sess.speech_ended = True
                    break
                # Transient click/noise shorter than min_speech_ms: keep listening.
                sess.speech_started = False

        if offset > 0:
            del sess.remainder[:offset]

    return {
        "speech_started": sess.speech_started,
        "speech_ended": sess.speech_ended,
    }


@app.delete("/vad/stream/{session_id}")
def stop_vad_stream(session_id: str) -> dict:
    """Release streaming VAD session state."""
    _stream_sessions.pop(session_id, None)
    return {"status": "stopped", "session_id": session_id}


@app.post("/vad")
async def detect_speech(
    request: Request,
    sample_rate: int = Query(default=SAMPLE_RATE),
    threshold: float = Query(default=DEFAULT_THRESHOLD),
    min_speech_ms: int = Query(default=DEFAULT_MIN_SPEECH_MS),
) -> dict:
    """Detect speech segments in raw 16-bit mono PCM audio and trim non-speech."""
    if _vad_model is None:
        raise HTTPException(status_code=503, detail="VAD model not loaded")
    if sample_rate != SAMPLE_RATE:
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
